"""Purpose-based asset discovery within a disclosed, versioned universe."""
import openai_ai
from investment_agents import obj, text_schema, validate_schema

VERSION = 'purpose-universe-2'
# Descriptions are asset categories, not current market claims or return forecasts.
UNIVERSE = [
    ('069500.KS', 'KODEX 200', '한국 대형주 지수 ETF'),
    ('005930.KS', '삼성전자', '한국 개별 주식 · 반도체·전자'),
    ('AAPL', 'Apple', '미국 개별 주식 · 기술'),
    ('MSFT', 'Microsoft', '미국 개별 주식 · 기술'),
    ('SPY', 'SPDR S&P 500 ETF', '미국 대형주 지수 ETF'),
    ('QQQ', 'Invesco QQQ', '미국 나스닥100 ETF · 성장주 집중'),
    ('VTI', 'Vanguard Total Stock Market ETF', '미국 주식시장 ETF'),
    ('VEA', 'Vanguard FTSE Developed Markets ETF', '미국 외 선진국 주식 ETF'),
    ('BND', 'Vanguard Total Bond Market ETF', '미국 종합 채권 ETF · 금리 위험'),
    ('SHY', 'iShares 1-3 Year Treasury Bond ETF', '미국 단기 국채 ETF · 환율 위험'),
    ('IEF', 'iShares 7-10 Year Treasury Bond ETF', '미국 중기 국채 ETF · 금리 위험'),
    ('GLD', 'SPDR Gold Shares', '금 ETF · 가격·환율 위험'),
]

def select(profile, purpose, capital, monthly, start, end):
    universe=[dict(symbol=s,name=n,category=c) for s,n,c in UNIVERSE]
    schema=obj({'assets':{'type':'array','minItems':2,'maxItems':5,'items':obj({
        'symbol':{'type':'string','enum':[a['symbol'] for a in universe]},
        'reason':text_schema(300)})},'summary':text_schema(500)})
    value=openai_ai.chat(openai_ai.MODEL,schema,{
        'purpose':purpose,'capital':capital,'monthly':monthly,
        'evaluationStart':str(start),'evaluationEnd':str(end),'universe':universe},
        'Select 2 to 5 distinct assets ONLY from the supplied universe for this investment purpose. '
        'Write Korean selection reasons based ONLY on asset categories and diversification. '
        'Consider bond duration, equity concentration and KRW/USD currency exposure. '
        'Do not claim current fundamentals, news, past performance or future returns. '
        'No evaluation prices are available. Avoid hindsight or knowledge of events in the evaluation period. '
        'This is a hypothetical historical comparison, not a forecast. Capital preservation purposes should favor '
        'short duration over volatile equities, while retaining at least two distinct assets.',research_report=True)
    validate_schema(value,schema)
    symbols=[a['symbol'] for a in value['assets']]
    if len(set(symbols))!=len(symbols):raise openai_ai.AIError('AI 자동 선정에 중복 종목이 포함되었습니다. 다시 실행하거나 직접 선택하세요.')
    catalog={a['symbol']:a for a in universe}
    return {**value,'assets':[{**catalog[a['symbol']],**a} for a in value['assets']],
        'status':'success','version':VERSION,'universe':universe,
        'limitation':'등록된 12개 주식·ETF 안에서 투자 목적과 자산 유형으로 선정했습니다. 전체 시장 탐색이나 미래 수익 예측이 아닙니다. 이후 실제 가격으로 계산하며 자료가 부족하면 중단합니다. 현재의 후보 목록과 AI 학습 지식으로 인한 과거 선택 편향이 남을 수 있습니다.'}
