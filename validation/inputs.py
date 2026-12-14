"""Input snapshot canonicalization, SHA-256 hashing, and market data quality checks."""
from __future__ import annotations

import hashlib
import json
import math
from datetime import date, timedelta

import data_service as data
import experiment_lab as lab


def canonical_hash(obj) -> str:
    """Deterministic SHA-256 hash over sorted-key canonical JSON."""
    raw = json.dumps(obj, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def series_fingerprint(series_map, fx_bars=None) -> str:
    """Compute a normalized SHA-256 fingerprint of the exact market data used in a run."""
    def _safe_price(val):
        if isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val):
            return round(float(val), 8)
        return str(val)

    canon_series = {}
    for sym in sorted(series_map or {}):
        item = series_map[sym] or {}
        bars = sorted(item.get('bars') or [], key=lambda b: b.get('ts', 0) if isinstance(b.get('ts'), (int, float)) else 0)
        canon_series[sym] = dict(
            currency=item.get('currency'),
            adjustment=item.get('adjustment', 'total_return'),
            bars=[(b.get('ts'), b.get('date'), _safe_price(b.get('price'))) for b in bars if b.get('price') is not None],
        )
    canon_fx = [
        (b.get('ts'), b.get('date'), _safe_price(b.get('price')))
        for b in sorted(fx_bars or [], key=lambda x: x.get('ts', 0) if isinstance(x.get('ts'), (int, float)) else 0)
        if b.get('price') is not None
    ]
    return canonical_hash(dict(series=canon_series, fx=canon_fx))


def inspect_series_quality(series_map, fx_bars, start_str: str, end_str: str, symbols: list[str], data_checks=None):
    """Audit raw price & FX series for duplicates, invalid values, gaps, outliers, stale cache and market holidays."""
    issues = []
    warnings = []
    per_symbol = {}
    has_usd = False

    if not series_map:
        return dict(
            status='unverifiable',
            summary='실행 당시 원본 시세 스냅샷이 없어 원천 데이터 무결성을 완전히 재검증할 수 없습니다.',
            issues=[],
            warnings=[],
            perSymbol={},
            inputHash=None,
        )

    for sym in symbols:
        item = series_map.get(sym)
        if not item or not item.get('bars'):
            issues.append(dict(symbol=sym, date=start_str, kind='missing_series', message=f'{sym}: 시세 데이터가 누락되었습니다.'))
            continue
        if item.get('currency') == 'USD':
            has_usd = True
        bars = item['bars']
        seen_ts = set()
        dup_dates = []
        bad_prices = []
        gap_days = []
        outliers = []
        in_range = []

        ordered = sorted(bars, key=lambda b: b.get('ts', 0))
        prev_in = None
        for b in ordered:
            ts = b.get('ts')
            d = b.get('date', '')
            p = b.get('price')
            if ts in seen_ts:
                dup_dates.append(d or str(ts))
            seen_ts.add(ts)
            if not isinstance(p, (int, float)) or isinstance(p, bool) or not math.isfinite(p) or p <= 0:
                bad_prices.append(d or str(ts))
                continue
            if start_str and end_str and start_str <= d <= end_str:
                in_range.append(b)
                if prev_in is not None:
                    try:
                        delta_d = (date.fromisoformat(d) - date.fromisoformat(prev_in['date'])).days
                    except ValueError:
                        delta_d = 0
                    if delta_d > 8:
                        issues.append(dict(symbol=sym, date=d, kind='large_gap', message=f'{sym}: {prev_in["date"]}~{d} ({delta_d}일) 8일 초과 공백이 있습니다.'))
                    elif delta_d >= 5:
                        gap_days.append(dict(fromDate=prev_in['date'], toDate=d, days=delta_d))
                    ret = abs(p / prev_in['price'] - 1.0)
                    if ret > 0.30:
                        outliers.append(dict(date=d, pct=round((p / prev_in['price'] - 1.0) * 100.0, 2)))
                prev_in = b

        if dup_dates:
            issues.append(dict(symbol=sym, date=dup_dates[0], kind='duplicate_timestamp', message=f'{sym}: 중복 시각({dup_dates[0]} 등 {len(dup_dates)}건)이 발견되었습니다.'))
        if bad_prices:
            issues.append(dict(symbol=sym, date=bad_prices[0], kind='invalid_price', message=f'{sym}: 0 이하 또는 비정상 가격({bad_prices[0]} 등 {len(bad_prices)}건)이 발견되었습니다.'))
        if not in_range:
            issues.append(dict(symbol=sym, date=start_str, kind='empty_period', message=f'{sym}: 평가 기간({start_str}~{end_str}) 내 거래일 시세가 없습니다.'))
        if outliers:
            warnings.append(f'{sym}: 일간 변동 ±30% 초과 관측 {len(outliers)}건({outliers[0]["date"]} {outliers[0]["pct"]:+.1f}%) — 분할/배당 또는 급변 여부를 확인하세요.')
        if gap_days:
            warnings.append(f'{sym}: 5~8일 거래 공백 {len(gap_days)}건({gap_days[0]["fromDate"]}~{gap_days[0]["toDate"]}) — 연휴·휴장 여부를 확인하세요.')
        if item.get('stale'):
            warnings.append(f'{sym}: 실시간 조회 대신 이전 저장 캐시를 사용했습니다.')

        per_symbol[sym] = dict(
            symbol=sym,
            name=item.get('name', sym),
            currency=item.get('currency'),
            adjustment=item.get('adjustment', 'total_return'),
            barsInPeriod=len(in_range),
            firstDate=in_range[0]['date'] if in_range else None,
            lastDate=in_range[-1]['date'] if in_range else None,
            gaps=len(gap_days),
            outliers=len(outliers),
            stale=bool(item.get('stale')),
            source=item.get('source', ''),
        )

    # FX completeness for USD assets
    if has_usd:
        fx_list = sorted(fx_bars or [], key=lambda b: b.get('ts', 0))
        if not fx_list:
            issues.append(dict(symbol='KRW=X', date=start_str, kind='missing_fx', message='미국 자산이 포함되어 있으나 원/달러 환율(KRW=X) 데이터가 없습니다.'))
        else:
            bad_fx = [b.get('date', '') for b in fx_list if not isinstance(b.get('price'), (int, float)) or not math.isfinite(b.get('price')) or b.get('price') <= 0]
            if bad_fx:
                issues.append(dict(symbol='KRW=X', date=bad_fx[0], kind='invalid_fx', message=f'환율(KRW=X)에 비정상 값({bad_fx[0]})이 포함되어 있습니다.'))

    # Cross-market holiday carry-forward estimate
    if len(per_symbol) >= 2:
        date_sets = {s: {b['date'] for b in (series_map[s].get('bars') or []) if start_str <= b.get('date', '') <= end_str} for s in per_symbol}
        union_days = set().union(*date_sets.values()) if date_sets else set()
        if union_days:
            mismatch = sum(1 for d in union_days if not all(d in ds for ds in date_sets.values()))
            if mismatch > 0:
                warnings.append(f'종목 간 거래일 차이(한·미 휴장일 등) {mismatch}/{len(union_days)}일 — 휴장 종목은 직전 종가로 평가하고 다음 개장 종가에 체결합니다.')

    # Check data_checks stale flags if present
    for chk in (data_checks or []):
        if isinstance(chk, dict) and chk.get('stale'):
            msg = f'{chk.get("symbol", "")}: 이전 가격 캐시 사용'
            if msg not in warnings:
                warnings.append(msg)

    status = 'fail' if issues else ('warning' if warnings else 'pass')
    summary = (
        issues[0]['message'] if issues
        else (f'시세·환율 무결성 통과 (참고 경고 {len(warnings)}건)' if warnings else f'{len(per_symbol)}개 종목 시세·환율 무결성 통과 (중복·음수·장기 공백 없음)')
    )
    return dict(
        status=status,
        summary=summary,
        issues=issues,
        warnings=warnings,
        perSymbol=per_symbol,
        inputHash=series_fingerprint(series_map, fx_bars),
    )


def load_run_inputs(data_obj, owner_id=None):
    """Load frozen snapshot series & fx_bars for verification without mutating DB or calling external networks."""
    run_id = data_obj.get('id')
    if run_id and owner_id:
        try:
            snap_series, snap_fx = lab.snapshot_load(run_id, owner_id)
            if isinstance(snap_series, dict) and snap_series:
                return snap_series, snap_fx or [], 'snapshot'
        except Exception:
            pass

    # Fallback: read-only check of local SQLite datasets cache — ONLY verify hash if dataVersions match
    cfg = data_obj.get('config') or {}
    symbols = cfg.get('symbols') or []
    start_str = cfg.get('start') or ''
    end_str = cfg.get('end') or ''
    if not symbols or not data_obj.get('inputHash'):
        return None, None, 'none'

    # Collect expected dataVersions from engine metadata if available
    expected_versions = {}
    for r in (data_obj.get('results') or []):
        dv = (r.get('engine') or {}).get('dataVersions') or {}
        expected_versions.update(dv)

    series_map = {}
    fx_bars = []
    version_mismatch = False
    try:
        with data.connection() as con:
            for sym in symbols:
                row = con.execute('SELECT payload FROM datasets WHERE key=?', ('upload:' + sym,)).fetchone()
                cand = json.loads(row[0]) if row else None
                if cand is None:
                    rows = con.execute('SELECT payload FROM datasets WHERE symbol=? ORDER BY updated DESC LIMIT 10', (sym,)).fetchall()
                    for r in rows:
                        obj = json.loads(r[0])
                        if expected_versions.get(sym) and obj.get('version') == expected_versions[sym]:
                            cand = obj
                            break
                        bars = obj.get('bars') or []
                        if cand is None and bars and bars[0].get('date', '') <= start_str and bars[-1].get('date', '') >= end_str:
                            cand = obj
                if cand is not None:
                    if expected_versions.get(sym) and cand.get('version') != expected_versions[sym]:
                        version_mismatch = True
                    series_map[sym] = cand
            if any(v.get('currency') == 'USD' for v in series_map.values()):
                rows = con.execute('SELECT payload FROM datasets WHERE symbol=? ORDER BY updated DESC LIMIT 5', ('KRW=X',)).fetchall()
                for r in rows:
                    obj = json.loads(r[0])
                    bars = obj.get('bars') or []
                    if bars and bars[0].get('date', '') <= start_str and bars[-1].get('date', '') >= end_str:
                        fx_bars = bars
                        break
    except Exception:
        return None, None, 'none'

    if len(series_map) < len(symbols) or version_mismatch:
        return None, None, 'cache_mismatch' if version_mismatch else 'none'
    return series_map, fx_bars, 'cache_verified'
