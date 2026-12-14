"""Portfolio valuation, concentration/risk analytics, and direct specialist review."""
import hashlib
import json
import math
import statistics
from datetime import date, datetime, timedelta, timezone

import data_service as data
import recommendations
import stock_analysis
import portfolio_agents as agents
from backtest_types import InputError, number

VERSION = 'portfolio-2.0'
PURPOSES = {
    '': '미입력 (구성 중심 진단)',
    'growth': '장기 자산 증식',
    'income': '배당·현금흐름',
    'goal': '목돈 마련',
    'preserve': '자산 보존·변동성 완화',
    'balance': '수익·위험 균형',
}
LOSS_LEVELS = {
    '': '미입력',
    'low': '낮음 (최대 -10% 이내 선호)',
    'medium': '보통 (-10% ~ -20% 감내)',
    'high': '높음 (-20% 이상 변동 감내)',
}
SCOPES = {
    '': '미입력',
    'all': '전체 투자 자산',
    'partial': '일부 포트폴리오',
}
CONSTRAINTS = {
    'keep_core': '핵심 종목 유지 우선',
    'minimize_selling': '기존 보유 매도 최소화',
    'no_new_assets': '새 종목 추가 금지',
}


def finite_pos(value, label, lo=1e-9, hi=1e12):
    if type(value) not in (int, float) or not math.isfinite(value) or not lo <= value <= hi:
        raise InputError(f'{label}은(는) {lo} 이상의 유효한 양수여야 합니다.')
    return float(value)


def validate(raw):
    if not isinstance(raw, dict):
        raise InputError('포트폴리오 입력 형식을 확인해 주세요.')
    if 'retryId' in raw:
        key=raw['retryId']
        if not isinstance(key,str) or len(key)!=20 or not all(c in '0123456789abcdef' for c in key):
            raise InputError('진단 식별자가 올바르지 않습니다.')
        return dict(retryId=key)
    rows = raw.get('holdings')
    if not isinstance(rows, list) or not 1 <= len(rows) <= 10:
        raise InputError('보유 종목은 1~10개 입력해 주세요.')
    holdings = []
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get('symbol'), str):
            raise InputError('종목 정보를 확인해 주세요.')
        sym = data.normalize(row['symbol'])
        if sym in seen:
            raise InputError(f'{sym}: 중복된 종목입니다. 기존 행의 수량을 수정하거나 합쳐 주세요.')
        seen.add(sym)
        qty = number(row.get('quantity'), f'{sym} 보유 수량', 1e-6, 1e10)
        avg_raw = row.get('avgPrice')
        avg_price = None if avg_raw in (None, '') else number(avg_raw, f'{sym} 평균 매수가', 1e-6, 1e10)
        holdings.append(dict(symbol=sym, quantity=qty, avgPrice=avg_price))

    cash_krw = number(raw.get('cashKRW', 0) or 0, '원화 현금', 0, 1e12)
    cash_usd = number(raw.get('cashUSD', 0) or 0, '달러 현금', 0, 1e10)

    # All investment conditions are optional; never assume an arbitrary risk profile when omitted
    purpose = str(raw.get('purpose') or '').strip()
    if purpose not in PURPOSES:
        raise InputError('투자 목적 선택 값을 확인해 주세요.')
    horizon_raw = raw.get('horizonMonths')
    horizon_months = None if horizon_raw in (None, '') else int(number(horizon_raw, '투자 기간(개월)', 1, 600))
    loss = str(raw.get('lossTolerance') or '').strip()
    if loss not in LOSS_LEVELS:
        raise InputError('감내 가능한 손실 수준을 확인해 주세요.')
    monthly_raw = raw.get('monthlyContribution')
    monthly = 0.0 if monthly_raw in (None, '') else number(monthly_raw, '월 추가 투자금', 0, 1e9)
    scope = str(raw.get('assetScope') or '').strip()
    if scope not in SCOPES:
        raise InputError('자산 범위 선택 값을 확인해 주세요.')
    constraints_raw = raw.get('constraints') or []
    if not isinstance(constraints_raw, list) or any(c not in CONSTRAINTS for c in constraints_raw):
        raise InputError('투자 제약 항목을 확인해 주세요.')
    constraints = list(dict.fromkeys(constraints_raw))
    run_ai = bool(raw.get('runAI', True))

    return dict(
        kind='portfolio', mode='live', holdings=holdings,
        cashKRW=cash_krw, cashUSD=cash_usd,
        purpose=purpose, horizonMonths=horizon_months, lossTolerance=loss,
        monthlyContribution=monthly, assetScope=scope, constraints=constraints,
        runAI=run_ai,
    )


def fetch_current_quote(symbol):
    """Fetch unadjusted current/latest close price for valuation (NOT backtest Adj Close)."""
    inst = data.instrument(symbol)
    try:
        import yfinance as yf
        ticker = yf.Ticker(symbol)
        hist = ticker.history(period='10d', interval='1d', auto_adjust=False)
        if hist is not None and not hist.empty and 'Close' in hist.columns:
            closes = hist['Close'].dropna()
            if not closes.empty:
                price = float(closes.iloc[-1])
                if math.isfinite(price) and price > 0:
                    idx = closes.index[-1]
                    as_of = idx.date().isoformat() if hasattr(idx, 'date') else str(idx)[:10]
                    sector = None
                    asset_class = inst.get('type') or '미분류'
                    try:
                        info = ticker.get_info() or {}
                        sector = info.get('sector') or info.get('category') or None
                        if asset_class in ('미분류', '확인 전', '직접 입력'):
                            qt = info.get('quoteType')
                            asset_class = 'ETF' if qt == 'ETF' else ('주식' if qt == 'EQUITY' else '미분류')
                    except Exception:
                        pass
                    return dict(
                        symbol=symbol, name=inst['name'], market=inst['market'], currency=inst['currency'],
                        price=price, priceBasis='unadjusted_close',
                        priceBasisLabel='최근 거래일 비수정 종가 (Close)',
                        asOf=as_of, source='Yahoo Finance · yfinance (비수정 종가)',
                        assetClass=asset_class, sector=sector or '미분류',
                    )
    except Exception:
        pass
    return None


def fetch_fx_quote():
    """Fetch latest USD/KRW exchange rate for KRW valuation."""
    try:
        import yfinance as yf
        hist = yf.Ticker('KRW=X').history(period='10d', interval='1d', auto_adjust=False)
        if hist is not None and not hist.empty and 'Close' in hist.columns:
            closes = hist['Close'].dropna()
            if not closes.empty:
                rate = float(closes.iloc[-1])
                if math.isfinite(rate) and rate > 0:
                    idx = closes.index[-1]
                    as_of = idx.date().isoformat() if hasattr(idx, 'date') else str(idx)[:10]
                    return dict(rate=rate, asOf=as_of, source='Yahoo Finance · KRW=X')
    except Exception:
        pass
    return None


def compute_valuation(cfg, quote_fn=fetch_current_quote, fx_fn=fetch_fx_quote):
    """Compute exact portfolio valuation, weights, concentration and exposures in Python."""
    needs_fx = cfg['cashUSD'] > 0 or any(data.instrument(h['symbol'])['currency'] == 'USD' for h in cfg['holdings'])
    fx_info = fx_fn() if needs_fx else None
    fx_missing = needs_fx and fx_info is None

    valued_rows = []
    missing_prices = []
    total_assets_krw = cfg['cashKRW'] + (cfg['cashUSD'] * fx_info['rate'] if (cfg['cashUSD'] > 0 and fx_info) else 0.0)
    if cfg['cashUSD'] > 0 and fx_missing:
        missing_prices.append(dict(symbol='KRW=X', reason='달러 현금 원화 환산을 위한 실제 환율을 확보하지 못했습니다.'))

    for h in cfg['holdings']:
        sym = h['symbol']
        q = quote_fn(sym)
        if q is None:
            missing_prices.append(dict(symbol=sym, reason='현재 평가용 실제 비수정 가격을 확보하지 못했습니다. 0원 처리하지 않았습니다.'))
            continue
        if q['currency'] == 'USD' and fx_missing:
            missing_prices.append(dict(symbol=sym, reason='미국 종목 원화 환산을 위한 실제 환율(KRW=X)을 확보하지 못했습니다.'))
            continue
        fx_rate = fx_info['rate'] if q['currency'] == 'USD' else 1.0
        val_local = q['price'] * h['quantity']
        val_krw = val_local * fx_rate
        total_assets_krw += val_krw

        # Only compute simple P&L when avgPrice was explicitly provided
        pnl_local = None
        pnl_krw = None
        pnl_rate = None
        if h['avgPrice'] is not None:
            cost_local = h['avgPrice'] * h['quantity']
            pnl_local = val_local - cost_local
            pnl_krw = pnl_local * fx_rate
            pnl_rate = (q['price'] / h['avgPrice'] - 1) if h['avgPrice'] > 0 else None

        is_etf = 'ETF' in str(q.get('assetClass', '')).upper()
        listing_note = (
            '한국 상장 ETF (상장 시장과 실제 투자 지역이 다를 수 있음)' if (is_etf and q['market'] == 'KR')
            else ('미국 상장 ETF (상장 시장과 실제 투자 지역이 다를 수 있음)' if (is_etf and q['market'] == 'US')
                  else ('한국 상장' if q['market'] == 'KR' else '미국 상장'))
        )
        valued_rows.append(dict(
            symbol=sym, name=q['name'], market=q['market'], listingLabel=listing_note,
            currency=q['currency'], assetClass=q.get('assetClass') or '미분류', sector=q.get('sector') or '미분류',
            quantity=h['quantity'], avgPrice=h['avgPrice'],
            currentPrice=q['price'], priceBasis=q['priceBasis'], priceBasisLabel=q['priceBasisLabel'],
            priceAsOf=q['asOf'], priceSource=q['source'],
            valueLocal=val_local, valueKRW=val_krw, weight=0.0,
            pnlLocal=pnl_local, pnlKRW=pnl_krw, pnlRate=pnl_rate,
        ))

    valuation_complete = (len(missing_prices) == 0 and total_assets_krw > 0)
    if total_assets_krw > 0:
        for row in valued_rows:
            row['weight'] = row['valueKRW'] / total_assets_krw

    cash_krw_val = cfg['cashKRW']
    cash_usd_krw = cfg['cashUSD'] * fx_info['rate'] if (cfg['cashUSD'] > 0 and fx_info) else 0.0
    total_cash_krw = cash_krw_val + cash_usd_krw
    cash_weight = (total_cash_krw / total_assets_krw) if total_assets_krw > 0 else 0.0

    # Concentration & HHI across all valued holdings + cash
    sorted_weights = sorted([r['weight'] for r in valued_rows], reverse=True)
    all_weights = [r['weight'] for r in valued_rows] + ([cash_weight] if cash_weight > 0 else [])
    hhi = sum(w * w for w in all_weights) if all_weights else 0.0
    eff_n = (1.0 / hhi) if hhi > 1e-12 else 0.0

    # Exposures (explicitly keep listing market separate from investment region)
    by_listing = {}
    by_currency = {}
    by_class = {}
    by_sector = {}
    for r in valued_rows:
        m_key = '한국 상장' if r['market'] == 'KR' else '미국 상장'
        by_listing[m_key] = by_listing.get(m_key, 0.0) + r['weight']
        by_currency[r['currency']] = by_currency.get(r['currency'], 0.0) + r['weight']
        by_class[r['assetClass']] = by_class.get(r['assetClass'], 0.0) + r['weight']
        by_sector[r['sector']] = by_sector.get(r['sector'], 0.0) + r['weight']
    if cash_krw_val > 0 and total_assets_krw > 0:
        w = cash_krw_val / total_assets_krw
        by_currency['KRW'] = by_currency.get('KRW', 0.0) + w
        by_class['현금'] = by_class.get('현금', 0.0) + w
    if cash_usd_krw > 0 and total_assets_krw > 0:
        w = cash_usd_krw / total_assets_krw
        by_currency['USD'] = by_currency.get('USD', 0.0) + w
        by_class['현금'] = by_class.get('현금', 0.0) + w

    return dict(
        asOf=datetime.now(timezone.utc).isoformat(),
        valuationComplete=valuation_complete,
        targetWeightProposalAllowed=valuation_complete,
        fx=fx_info,
        totals=dict(
            totalKRW=total_assets_krw,
            holdingsKRW=total_assets_krw - total_cash_krw,
            cashKRW=cash_krw_val,
            cashUSD=cfg['cashUSD'],
            cashTotalKRW=total_cash_krw,
            cashWeight=cash_weight,
            holdingCount=len(cfg['holdings']),
            valuedCount=len(valued_rows),
        ),
        concentration=dict(
            top1Weight=sorted_weights[0] if sorted_weights else 0.0,
            top3Weight=sum(sorted_weights[:3]),
            hhi=hhi,
            effectiveHoldings=eff_n,
        ),
        exposures=dict(
            listingMarket=by_listing,
            currency=by_currency,
            assetClass=by_class,
            sector=by_sector,
            regionNote='ETF의 상장 시장은 실제 투자 지역(예: 한국 상장 미국 지수 ETF)과 다를 수 있습니다.',
        ),
        holdings=valued_rows,
        missingPrices=missing_prices,
    )


def compute_historical_risk(valuation, series_fn=data.get_series):
    """Compute 1-year volatility, MDD and pairwise correlations using adjusted closes."""
    end = datetime.now(timezone.utc).date()
    start = end - timedelta(days=365)
    per_asset = {}
    return_maps = {}
    warnings = []

    for h in valuation['holdings']:
        sym = h['symbol']
        bars = []
        try:
            series = series_fn(sym, start - timedelta(days=14), end)
            bars = sorted([b for b in series['bars'] if start.isoformat() <= b['date'] <= end.isoformat()], key=lambda b: b['date'])
        except Exception:
            # Fallback for symbols whose raw yfinance history contains occasional NaN rows
            if series_fn is data.get_series:
                try:
                    import yfinance as yf
                    hist = yf.Ticker(sym).history(start=(start - timedelta(days=14)).isoformat(), end=(end + timedelta(days=1)).isoformat(), interval='1d', auto_adjust=False)
                    if hist is not None and not hist.empty and 'Adj Close' in hist.columns:
                        for idx, val in hist['Adj Close'].dropna().items():
                            p = float(val)
                            d = idx.date().isoformat() if hasattr(idx, 'date') else str(idx)[:10]
                            if math.isfinite(p) and p > 0 and start.isoformat() <= d <= end.isoformat():
                                bars.append({'date': d, 'price': p})
                        bars.sort(key=lambda b: b['date'])
                except Exception:
                    bars = []
        if len(bars) < 30:
            warnings.append(f'{sym}: 최근 1년 수정종가 관측치가 30개 미만으로 위험 지표를 계산하지 않았습니다.')
            continue
        prices = [b['price'] for b in bars]
        rets = [b / a - 1 for a, b in zip(prices, prices[1:])]
        vol = statistics.stdev(rets) * math.sqrt(252) if len(rets) > 1 else None
        peak = prices[0]; mdd = 0.0
        for p in prices:
            peak = max(peak, p); mdd = min(mdd, p / peak - 1)
        per_asset[sym] = dict(
            observations=len(bars), return1Y=prices[-1] / prices[0] - 1,
            volatility252=vol, mdd1Y=mdd, priceBasis='adjusted_close',
            firstDate=bars[0]['date'], lastDate=bars[-1]['date'],
        )
        return_maps[sym] = {b['date']: b['price'] / a['price'] - 1 for a, b in zip(bars, bars[1:])}

    symbols = list(return_maps)
    correlations = {}
    high_corr_pairs = []
    for i, a in enumerate(symbols):
        correlations[a] = {}
        for j, b in enumerate(symbols):
            if i == j:
                correlations[a][b] = 1.0
                continue
            common = sorted(set(return_maps[a]) & set(return_maps[b]))
            if len(common) < 20:
                correlations[a][b] = None
                continue
            xs = [return_maps[a][d] for d in common]
            ys = [return_maps[b][d] for d in common]
            sx = statistics.stdev(xs); sy = statistics.stdev(ys)
            if sx < 1e-12 or sy < 1e-12:
                correlations[a][b] = None
                continue
            mx = statistics.mean(xs); my = statistics.mean(ys)
            corr = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / ((len(common) - 1) * sx * sy)
            corr = max(-1.0, min(1.0, corr))
            correlations[a][b] = round(corr, 3)
            if i < j and corr >= 0.75:
                high_corr_pairs.append(dict(pair=[a, b], correlation=round(corr, 3), commonDays=len(common)))

    return dict(
        window=dict(start=start.isoformat(), end=end.isoformat(), priceBasis='adjusted_close (과거 위험·상관 분석 전용)'),
        perAsset=per_asset,
        correlations=correlations,
        highCorrelationPairs=high_corr_pairs,
        warnings=warnings,
    )


def collect_supplementary(valuation, supp_fn=stock_analysis.supplementary):
    """Collect real Korean/US recent news & current financial snapshots via existing adapter."""
    today = datetime.now(timezone.utc).date()
    items = {}
    missing = []
    for h in valuation['holdings']:
        sym = h['symbol']
        try:
            extra = supp_fn(sym, today)
            items[sym] = dict(
                financial=extra.get('financial'),
                financialSource=extra.get('financialSource'),availableAt=extra.get('availableAt'),
                news=(extra.get('news') or [])[:5],
                warnings=extra.get('warnings') or [],
            )
            if not extra.get('financial'):
                missing.append(f'{sym}: 재무 자료 없음')
            if not extra.get('news'):
                missing.append(f'{sym}: 최근 30일 뉴스 없음')
        except Exception:
            items[sym] = dict(financial=None, news=[], warnings=['보충 자료를 가져오지 못했습니다.'])
            missing.append(f'{sym}: 뉴스·재무 수집 실패')
    return dict(asOf=today.isoformat(), bySymbol=items, missing=missing)


def run(raw, progress=lambda *a: None, owner_id=None, *,
        quote_fn=fetch_current_quote, fx_fn=fetch_fx_quote,
        series_fn=data.get_series, supp_fn=stock_analysis.supplementary):
    if not owner_id:
        raise InputError('로그인이 필요합니다.')
    cfg = validate(raw)
    if 'retryId' in cfg:
        out=recommendations.saved(cfg['retryId'],owner_id=owner_id)
        prior=out.get('tradingAgents') or {}
        if (out.get('kind')!='portfolio' or out.get('version')!=VERSION or
                prior.get('engine')!=agents.ENGINE or prior.get('status') not in ('partial','failed')):
            raise InputError('재시도할 분석이 없습니다. 기존 진단은 새로 실행해 주세요.')
        out['tradingAgents']=agents.review(out['valuation'],out['quant'],out['conditions'],
                                          prior['retryInputs'],progress,prior)
        with data.LOCK, data.connection() as con:
            con.execute('UPDATE research_runs SET payload=? WHERE id=? AND owner_id=?',
                        (json.dumps(out,ensure_ascii=False,allow_nan=False),cfg['retryId'],owner_id))
        return out
    progress('data', '실제 현재 가격(비수정)·환율과 포트폴리오 현황을 계산합니다.')
    valuation = compute_valuation(cfg, quote_fn=quote_fn, fx_fn=fx_fn)

    progress('quant', '최근 1년 수정종가로 변동성·낙폭·상관관계를 계산합니다.')
    quant = compute_historical_risk(valuation, series_fn=series_fn)

    progress('evidence', '한국·미국 종목의 실제 재무 스냅샷·최근 뉴스 자료를 수집합니다.')
    supplement = collect_supplementary(valuation, supp_fn=supp_fn)

    conditions = dict(
        purpose=cfg['purpose'], purposeLabel=PURPOSES[cfg['purpose']],
        horizonMonths=cfg['horizonMonths'],
        lossTolerance=cfg['lossTolerance'], lossToleranceLabel=LOSS_LEVELS[cfg['lossTolerance']],
        monthlyContribution=cfg['monthlyContribution'],
        assetScope=cfg['assetScope'], assetScopeLabel=SCOPES[cfg['assetScope']],
        constraints=[CONSTRAINTS[c] for c in cfg['constraints']],
        profileAssumed=False,
        note=(
            '선택 투자 조건이 비어 있어 임의 투자성향을 가정하지 않고 현재 포트폴리오 구성 중심으로 진단합니다.'
            if not (cfg['purpose'] or cfg['horizonMonths'] or cfg['lossTolerance'])
            else '입력한 투자 목적·기간·손실 감내 수준·제약을 진단에 반영합니다.'
        ),
    )

    if cfg['runAI'] and not valuation['holdings']:
        ta_result=dict(status='unavailable',engine=agents.ENGINE,agents=[],advice=None,sources=[],
                       usage=dict(calls=0,inputTokens=0,outputTokens=0),
                       error='평가 가능한 종목이 없어 AI 호출을 생략했습니다. 시세와 환율을 확인한 뒤 다시 진단하세요.')
    elif cfg['runAI']:
        inputs=agents.packets(valuation,quant,supplement,conditions)
        ta_result=agents.review(valuation,quant,conditions,inputs,progress)
    else:
        ta_result=dict(status='disabled',engine=agents.ENGINE,error=None,agents=[],
                       advice=None,sources=[],usage=dict(calls=0,inputTokens=0,outputTokens=0))

    out = dict(
        kind='portfolio', version=VERSION,
        createdAt=datetime.now(timezone.utc).isoformat(),
        config=cfg,
        conditions=conditions,
        valuation=valuation,
        quant=quant,
        supplementarySummary=dict(asOf=supplement['asOf'], missing=supplement['missing'],
            coverage=[dict(symbol=s,financial=i.get('financialSource'),news=len(i['news']),
                           sources=sorted({n.get('source','') for n in i['news']}))
                      for s,i in supplement['bySymbol'].items()]),
        tradingAgents=ta_result,
        limitations=[
            '현재 보유 평가금액은 최근 거래일 비수정 종가(Close)와 실제 환율(KRW=X) 기준이며, 최근 1년 변동성·낙폭·상관관계는 배당·분할 수정종가(Adj Close)를 사용합니다.',
            '평균 매수가를 입력하지 않은 종목은 매입 대비 손익·수익률을 계산하거나 표시하지 않습니다.',
            '가격을 확보하지 못한 종목은 0원 처리하거나 조용히 제외하지 않으며, 평가가 불완전한 경우 전체 목표 비중 제안을 제한합니다.',
            'ETF의 상장 시장(한국/미국)은 실제 투자 지역과 다를 수 있으며, 자산군·업종 정보가 없으면 미분류로 표시합니다.',
            'AI 진단은 Finvestige에서 OpenAI 모델에 직접 요청합니다. 거시경제 분석은 수집된 뉴스와 자산 노출에 근거한 조건부 설명입니다. 투자 자문이나 매매 지시가 아닙니다.',
        ],
    )
    ident = hashlib.sha256(json.dumps([owner_id, out], sort_keys=True, allow_nan=False).encode()).hexdigest()[:20]
    out['id'] = ident
    with data.LOCK, data.connection() as con:
        recommendations.ensure_research_schema(con)
        con.execute(
            'INSERT OR REPLACE INTO research_runs(id,created,payload,owner_id) VALUES(?,?,?,?)',
            (ident, out['createdAt'], json.dumps(out, ensure_ascii=False, allow_nan=False), owner_id),
        )
    return out
