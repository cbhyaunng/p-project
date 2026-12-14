# Finvestige 기능·기술 명세서

> v2.1 실제 데이터 전용 버전의 현재 동작과 후속 보완 항목

| 항목 | 내용 |
| --- | --- |
| 문서 버전·최종 수정일 | 1.69 / 2026-12-14 |
| 기준 소스 | 현재 작업 폴더 `folio-lab` |
| 주 실행 화면 | `/` 랜딩 → 투자전략·백테스트·종목 분석 |
| 기존 분석 화면 | `/research` 전략 연구실 · `/backtest` 수동 A/B 비교 |
| 문서 용도 | 개발 인계, 계산 검증, API 연동, 오류 재현 |
| 관련 문서 | `FolioLab_기획서.md`, `FolioLab_PRD.md` |

이 문서는 현재 코드의 동작을 기술한다. ‘보완 필요’로 표시한 항목은 아직 구현·검증이 끝나지 않았다. 문서의 JSON 예시는 요청 형식 설명이며 실제 시장 데이터로 계산한 결과가 아니다.

## AI 투자 실험실 결과 가독성 개선 (1.69 · 2026-12-14)

- `static/experiment.js`, `static/experiment-results.js`, `static/experiment.css`: `buildMaps()`/`labelFor()`/`cleanRationale()`/`renderBullets()`/`classifyEvidence()`/`renderCiteBadges()`를 추가해 판단 근거의 내부 대괄호 태그(`[price:AAPL]`, `[해시:0]`) 제거, 종목 코드 → 기업명 치환·조사 보정, 해시 `evidenceIds` → 한국어 출처 배지(`주가`/`재무·공시`/`뉴스`) 변환을 적용했다. 모델 간 판단 차이에 `전체 / 방향 차이만` 필터·이전/다음 이동·4칸 요약 바·비중 칩·불릿 근거 카드를, 상세 기록에 비중 요약·매수/매도 배지·비중 조정 표·출처 목록 우선 표시를, `experiment-results.js` `explain()`에 2문장 이상 불릿 리스트 분리를 적용했다.
- `static/experiment-results.js`, `static/experiment.css`: `buildStrategyChartData()` 및 `renderStrategyVisuals()`를 추가해 `AI 조건별 성과` 탭(`#erp-1`) 진입 시 ECharts 차트 3종(순위 비교 가로 막대그래프, `|MDD|` 대비 누적수익률 산점도, `모델·입력 길이 × 데이터` 히트맵)을 지연 렌더링하고 `누적수익률 / MDD / 샤프지수` 전환 및 `기준 전략 함께 표시` 토글을 지원한다.
- `tests/test_experiment_display.js`, `tests/test_experiment_results.js` 회귀 테스트 추가 포함 Python 263개·JavaScript 47개 테스트, `build_standalone.py`, `git diff --check` 통과.

## 내 투자 전략 vs AI 가독성 개선 · 최근 저장 기록 표시 안정화 (1.68 · 2026-12-13)

- `static/service.js`, `recommendations.py`, `static/strategy_hub.js`, `static/portfolio.js`, `static/stock.js`, `static/experiment.js`: `initRecentRuns()`가 `window.FolioAccount?.ready` 준비 전 조기 종료하던 레이스 컨디션을 `refreshRecentRuns()` 재시도(최대 5초)·`window.load`·`A.onChange` 구독·경로 슬래시 정규화·요청 시퀀스 토큰으로 해결하고, 4개 페이지의 작업 완료(`job.status === 'done'`) 직후 `window.FinUX?.refreshRecentRuns?.()`를 호출해 드롭다운을 중복 없이 갱신한다. `recommendations.saved()` 목록 반환에 최상위 `kind`를 추가하고 상한을 100건으로 확대했다.
- `static/strategy_charts.js`, `static/strategy_hub.css`, `static/strategy_hub.js`, `weekly_hub.py`: `buildNameMap()`/`labelFor()`/`shortName()`/`cleanProse()`/`renderBulletsHtml()`/`METRIC_KEY_LABELS`를 추가해 상단 메타 바·접힘 요약·매매 기록·자산 배분·AI 매매 판단·AI 종합 해설 전반에서 영문 내부 키 괄호·대괄호 태그 제거, 종목 코드 → 기업명 치환·한국어 조사 보정, 불릿 리스트 분리, 한국어 지표명 배지, 시장 데이터 칩·비중 태그·판단 근거 강조 카드를 적용했다. 날짜별 AI 판단 비교에는 `dayMeta` 기반 `전체 / 매수·매도만 / 매수 / 매도` 필터, 드롭다운 매매 상태 라벨, `◀ 이전 / 다음 ▶` 이동, `AI 매매 체결일` 바로가기 칩을 추가했다. `weekly_hub.py`는 캐시 호환을 위해 `TRADE_TASK`를 유지하고 `REPORT_TASK` 프롬프트만 보강했다.
- `tests/test_service.js`, `tests/test_strategy_display.js` 회귀 테스트 추가 포함 Python 263개·JavaScript 43개 테스트, `build_standalone.py`, `git diff --check` 통과.

## AI 포트폴리오 진단 · AI 종목 분석 가독성 고도화 (1.67 · 2026-12-13)

- `portfolio_agents.py`, `static/portfolio.js`, `static/portfolio.css`, `static/portfolio.html`: 예시 포트폴리오 3종을 3·5·7종목으로 확장하고, `clean_text()`/`clean_advice()` 및 프론트엔드 `cleanText()`/`humanizeMetrics()`/`fixParticle()`/`renderBulletsHtml()`로 내부 대괄호 태그 제거, 종목 코드 → 기업명 치환·조사 보정, 소수 비율 → 백분율(%) 변환, 문장 불릿 분리 및 카드 구조화를 구현했다.
- `stock_analysis.py`, `static/stock.js`, `static/stock.css`: 프롬프트에 백분율(%)·합쇼체·본문 대괄호 태그 금지 지침을 추가하고, 프론트엔드 `cleanProse()`/`renderBullets()`/`fmtPrice()`/`fmtBigMoney()`/`evLabel()`로 기존 저장 결과까지 가독성을 개선했다. `상충 의견 / 추가 확인 사항` 2단 카드, `참고 뉴스` 섹션 분리, `FinUX.collapseForm()` 자동 접기, `결과 다운로드`를 추가했다.
- `tests/test_portfolio_view.js`, `tests/test_portfolio_diagnosis.py` 회귀 테스트 포함 Python 263개·JavaScript 41개 테스트, `build_standalone.py`, `git diff --check` 통과.

## AI 종목 분석 시각화와 지표 설명 (1.66 · 2026-12-13)

- 종목별로 수정종가, 수익률, 최대 낙폭, 변동성을 먼저 보여준다. 종합 의견은 원형 그래프, 분야별 의견은 막대와 판단 근거로 표시한다. 종합 점수를 산출할 수 없으면 사유와 함께 ‘—’를 표시한다.
- 주가와 이동평균, RSI, MACD, 낙폭 차트를 전환하고 표시 기간을 바꿔 추세를 살펴볼 수 있다. 시장 베타에는 비교 대상과 관측 수를 자료가 있는 경우 함께 표시한다.
- MACD, 시장 베타, ROE 등 지표 이름과 분석 문장 속 주요 용어에 마우스를 올리거나 키보드로 초점을 이동하거나 터치하면 뜻과 해석 방법이 나온다. Esc로 닫을 수 있다.
- 기존 분석 기록과 가격 자료를 사용한다. 차트와 설명을 볼 때 AI 호출이나 토큰 비용이 추가되지 않는다.
- stock-insights.js가 수정종가로 20·60일 이동평균, 14일 RSI, MACD(12·26·9), 고점 대비 낙폭을 계산한다. stock.js가 ECharts SVG로 표시한다. 저장 기록 12건으로 기존 계산값과 대조했고 신규 유료 분석은 실행하지 않았다.

## 내 투자 전략 vs AI와 AI 투자 실험실 역할 분리 (1.65 · 2026-12-13)

- ‘내 투자 전략 vs AI’(/strategy-hub)에서는 사용자의 규칙, 매수 후 보유, 이동평균, RSI 및 AI의 주간 매매를 비교한다. 신규 자율 투자는 한 모델만 선택하며 기본값은 GPT-5.4 mini다. 매주 시장 지표와 계좌의 현금·보유 비중을 반영한다. 검산 가능한 내 전략과 단일 AI의 누적수익률 및 격차(%p)를 함께 표시한다. 규칙만 비교 기능은 유지한다.
- ‘AI 투자 실험실’(/experiment-lab)에서는 모델, 뉴스·재무정보, 입력 길이를 바꿔 목표 비중·성과·비용을 비교한다. 주간 비교와 달리 현재 보유 계좌를 판단 입력에 포함하지 않는다. 모델 비교 화면은 mini와 nano를 기본 선택하고 두 모델 이상을 요구한다. 단일 모델로 정보나 길이를 비교할 수 있다.
- 실험 요약은 같은 모델·자료 종류·입력 길이의 비교 가능한 실행을 묶어 평균 수익률과 추정 API 비용을 나란히 보여준다. 수익률 격차는 조건별 평균의 최댓값과 최솟값 차이다. 기존 알고리즘은 필요할 때 열어 보는 기준선으로 제공한다.
- 이전 다중 모델 결과와 중단한 작업의 설정은 유지한다. 기존 결과에서 새 비교를 시작하면 첫 모델만 선택한다. 홈, 공통 메뉴, 마이페이지의 표시명을 통일하고 URL과 저장 식별자는 유지한다. 이전 버전 기록에는 당시 화면 이름을 보존한다.
- Python 262개, JavaScript 35개 통과. 격리 브라우저에서 주간 단일 선택, 실험실 기본 복수 선택, 저장한 실험의 수익률·비용 요약 및 6개 탭을 확인했다. 신규 유료 호출과 실시간 외부 시세 수집은 하지 않았다.
- weekly_hub.trade_models는 신규 비교와 시세 확인에서 길이 1인 목록을 받는다. 다중 모델 예외는 계정별로 불러온 기존 작업 재개에만 적용하고, 요청 본문의 saved 값은 사용하지 않는다.

## AI 성능 실험실 결과 시각화 (1.64 · 2026-12-13)

- 종합 결과 첫 문장에서 AI 실행별 누적수익률의 산술평균과 매수 후 보유 수익률의 차이를 %p로 제시한다. 요약 카드에는 두 수익률, AI 실행별 최대 낙폭의 평균, 기준 수익률을 초과한 실행 수를 표시한다. 선택한 차트 선과 무관하게 전체 비교 가능 기록을 집계한다.
- 성과 그래프는 누적수익률·고점 대비 낙폭·원화 평가금액을 전환한다. AI 조건을 최대 세 가지 선택하고 범례로 개별 경로와 기준 전략을 표시한다. 원본 표, 검증 세부 내역, 판단 근거는 펼쳐서 확인한다.
- 전략별 수익률과 정보 추가 전후 차이는 0을 중심으로 막대를 그린다. 매수 후 보유의 월별 국면과 국면별 성과는 색과 수치를 함께 표시한다. 추정 비용, 평균 현금 비중, 실제 체결 건수는 막대 길이와 숫자로 비교한다. 실행 방식과 AI 요청 횟수는 그대로 유지한다.
- 저장 기록을 사용한 격리 브라우저에서 1280px·390px 화면의 6개 탭 및 데스크톱 평가금액 전환을 확인했다. Python 261개, JavaScript 34개 검사를 통과했다. 신규 외부 시세와 유료 AI는 호출하지 않았다.
- static/experiment-results.js의 eligible을 요약과 추이 차트에 공통 적용한다. 구버전 참고 자료는 경고와 함께 표시하고 초과 건수 집계에서 제외한다. static/experiment.js는 로컬 ECharts SVG 렌더러와 ResizeObserver를 사용하고 재표시 전에 이전 그래프와 관찰자를 해제한다.

## 사용자 편의성 7종 개선 (1.63 · 2026-12-13)

- `recommendations.py`, `server.py`: `saved()` 목록 항목에 `status`, `symbols`, `strategyCount` 메타데이터를 추가하고(최대 50건), 소유권·CSRF·Origin 검사가 적용된 `POST /api/research/delete`(`delete_saved()`) 엔드포인트를 추가했다(`experiment_snapshots` 동반 정리 포함).
- `static/candidate-picker.js`, `static/investment.css`: 모달 내 선택 종목 칩 바(`.candidate-dialog-selected`), 기선택 종목 토글 해제(`✓ 해제`), 배경 클릭 닫기를 추가했다.
- `static/service.js`, `static/service.css`: `FinUX.formatKRW`/`refreshHints`(금액 입력 한글 단위 힌트), 투자 기간 빠른 선택 바(`.fin-period-bar`), `FinUX.collapseForm`/`expandForm`(결과 시 폼 자동 접기 요약 바), 4개 주요 페이지 상단 최근 저장 기록 드롭다운(`.fin-recent-select`)을 구현했다.
- `static/strategy_hub.html`, `static/weekly.js`, `static/strategy_hub.js`, `static/strategy_hub.css`, `static/portfolio.js`, `static/account.js`, `static/home.css`: 예시 전략 3버튼을 `#hub-preset-menu` 단일 드롭다운 메뉴로 통합하고, 최초 매수 비중 합계 실시간 표시(`#w-weight-sum`)·균등 배분(`#w-equal-weights`), 빠른 문장 예시 칩(`[data-w-snippet]`), 결과 시 폼 접기/펼치기, 마이페이지 유형별 필터 탭·종목 요약·개별 삭제를 연결했다.
- Python 261개, JavaScript 32개 테스트, `build_standalone.py`, `git diff --check`, 격리 브라우저 검증(콘솔 오류 0건) 통과.

## 내 투자 방법 2탭 분리 (1.62 · 2026-12-13)

- `static/strategy_hub.html`, `static/weekly.js`, `static/strategy_hub.css`: ‘내 투자 방법’ 섹션에 `#w-tab-ai`(AI로 전략 작성)·`#w-tab-manual`(직접 전략 설정) 탭과 `#w-ai-box`·`#w-manual-box`·`#w-rules-wrap` 래퍼를 도입했다.
- `syncMethodView()` / `setMode()`: `ai` 모드에서는 초기 및 문장 수정 직후(`aiGenerated === false`) `#w-rules-wrap`을 숨겨 자연어 입력창만 표시하고, `/api/hub/interpret` 성공 또는 텍스트 포함 예시·저장 복원 시 `aiGenerated = true`로 전환해 상세 규칙을 펼친다. `manual` 모드에서는 선택 종목이 있으면 즉시 상세 규칙을 펼치고 `text: ''`로 전송해 AI 해석 없이 실행한다.
- `tests/test_strategy_display.js`에 2탭 상태 전환 및 규칙 노출 회귀 테스트를 추가해 Python 260개·JavaScript 31개 테스트 및 `build_standalone.py` 통과.

## 투자 전략 비교 간소화 (1.61 · 2026-12-13)

- 홈과 투자 전략 비교에서 포트폴리오 전략 비교 진입점과 입력 화면을 제거했다. 기존 링크도 주간 비교를 열고 과거 비교 기록은 조회할 수 있다. AI 포트폴리오 진단은 유지한다.
- 종목별 규칙과 주간 매매 기준 확인 체크박스를 없앴다. 유효한 규칙은 바로 비교할 수 있다. 문장을 수정한 뒤에는 규칙을 다시 만들거나 직접 설정한다. 잘못된 비중과 규칙은 계속 검사한다.
- 2025년 한 해, 초기 1,000만 원으로 삼성전자·애플 하락 매수, 삼성전자·SK하이닉스 4주 간격 분할매수, SPY·QQQ 60일 이동평균 추세 매매 중 하나를 선택한다. 예시는 종목과 규칙만 채우며 실제 시세로 계산한다. 예시 선택과 ‘규칙만 비교’는 AI를 호출하지 않는다.
- 세 예시 모두 확인 필드 없이 서버 입력 검사를 통과했다. Python 260개, JavaScript 30개 테스트 통과. 실제 외부 시세 수집과 유료 AI 실행, 브라우저 시연은 이번 검사에서 제외했다.
- static/strategy_hub.js에서 주간 설정을 복원하고 static/weekly.js가 비교 요청을 보낸다. weekly_hub.validate는 confirmed 필드를 요구하지 않으며 규칙 검증과 재개 시 retry 검사는 유지한다.

## AI 성능 실험실 결과 탭 (1.60 · 2026-12-13)

- 한 실험의 저장 결과를 종합 결과, 전략 성과 비교, 시장 국면 분석, 정보 기여도 분석, 비용 효율성 분석, 의사결정 분석으로 나눈다. 탭 전환과 환율 변경에 서버 요청이나 AI 호출이 없다. 실행 조건과 기존 반복 설정은 유지하고 자동 반복·다중 기간 기능을 추가하지 않는다.
- 매수 후 보유·동일 비중 조정·SMA 60과 AI를 비교한다. 선택 종목의 매수 후 보유 월수익률이 +2% 이상이면 상승, −2% 이하면 하락, 그 사이는 횡보로 분류한다. 부분 월을 포함해 국면별 월수익률의 산술평균을 표시한다.
- 같은 모델·입력 길이·회차에서 정보 조합별 수익률과 MDD 차이를 %p로 표시한다. 인과 효과를 단정하지 않는다. 판단 일관성은 연속 판단 간 목표 비중 전체가 같은 비율이다.
- 저장된 토큰과 모델별 참고 단가로 비용을 추정한다. 환율 기본값은 1,500원/USD이며 화면에서 바꿀 수 있다. 동일 입력 해시·일자·조건의 모델끼리 추가 비용을 양의 수익률 차이로 나눠 손익분기 투자금을 계산한다. 사용량이나 대응 조건이 없으면 값을 추정하지 않는다.
- 검증 실패는 비교에서 제외한다. 원장 없는 unified-1.1 검증 불가 기록은 참고용으로 표시하고 순위에서 제외한다. 저장 원본은 수정하지 않는다. Python 260개와 JavaScript 30개 테스트 및 기존 기록 3건의 화면 계산을 확인했다. 실제 브라우저 검수는 남았다.
- static/experiment-results.js가 응답의 cells, baselines, validation을 읽는다. 입력·캐시 입력·출력의 백만 토큰당 USD 단가는 GPT-5.4 2.5/0.25/15, mini 0.75/0.075/4.5, nano 0.2/0.02/1.25다. 입력에서 캐시 분량을 차감하고 캐시 요율을 적용한다.

## AI 포트폴리오 진단의 전문 분석 직접 실행 (1.59 · 2026-12-13)

- AI 진단을 선택하고 평가 가능한 보유 종목이 있으면 기업·정량·거시경제·위험 분석을 GPT-5.4-mini에 각각 병렬 요청한다. Finvestige가 TradingAgents의 역할 구성을 참고해 OpenAI API를 직접 호출한다. 이전 CLI 진단은 기존 실행 상태로 열람한다.
- 서버가 평가액과 위험 지표를 계산하고 각 영역에 필요한 자료만 전달한다. 거시경제 분석은 제공된 뉴스·환율·통화 및 산업 노출을 기준으로 조건부 영향을 설명한다. 별도 실시간 금리·경기 지표는 수집하지 않는다. 시세 누락 시 목표 비중을 제시하지 않는다.
- GPT-5.4는 성공한 의견을 종합하고 일치점·차이점, 종목별 평가, 유지·신규 자금·재조정 시나리오를 작성한다. 전문 분석이 모두 실패하면 종합 호출을 생략한다. AI를 끈 경우에도 호출하지 않는다.
- 일부 실패 시 해당 계정의 원래 자료로 실패한 영역만 수동 재시도한다. 새 의견을 얻거나 종합 분석이 실패했을 때만 종합 분석을 다시 요청한다. 재시도 결과는 같은 저장 ID에 반영하고, 재열람에는 AI를 호출하지 않는다.
- 최초 진단은 최대 5회, 입력과 출력을 합해 25,000토큰 이내를 목표로 한다. 출력 제한은 전문 분석당 1,050, 종합 분석 3,800토큰이다. 입력 길이는 로컬에서 추산하므로 실제 사용량을 보장하지 않으며 수동 재시도는 별도다.
- Python 260개와 JavaScript 25개 테스트 통과. 격리 HTTP 서버에서 모의 응답으로 3개 완료 후 실패 영역과 종합만 재실행하고 4개 완료 및 재조회 일치를 확인했다. 새 구조의 유료 AI 호출·실시간 외부 시세·실제 브라우저 검증은 진행하지 않았다.

`portfolio_agents.py`의 `direct-1` 엔진을 `portfolio_diagnosis.py`의 `portfolio-2.0`에서 사용한다. `GET /api/portfolio/status`는 API 키 설정 상태만 검사한다. `POST /api/recommend`에 `kind=portfolio`와 `retryId`를 전달하면 서버가 계정별 원본을 읽는다. 기존 응답 필드 `tradingAgents`를 유지하며 `engine`, `agents`, `synthesis`, `retryRoles`, `usage`로 실행 및 누적 사용량을 확인한다. 재시도용 입력은 작업 응답과 저장 결과 조회에서 제외한다.

## 백테스트 검증 오류 보완 (1.58 · 2026-12-13)

- AI 후보 선택을 끈 비교도 실행·저장·재조회할 수 있다. 검증기 `val-1.1`은 주문별 체결과 원장을 일대일로 대조하고 수량, 금액, 잔액, 매매·환전 수수료와 요율을 확인한다.
- 신호와 체결은 시작일 UTC 0시부터 종료일 다음 날 UTC 0시 직전까지만 허용한다. 마지막 평가점은 종료일 다음 날 0시다. 일별 날짜·누적 지수·낙폭과 월별 수익률을 다시 계산해 대조한다.
- 검증 실패 또는 검증 불가 전략은 순위와 AI 종합 해설에서 제외한다. 공통 원본에 문제가 있으면 해당 자료를 사용한 전략 전체에 적용한다. 검증 가능한 전략이 없으면 해설 호출을 생략한다. 기존 기록은 열람할 수 있으나 제외 전략이 섞였을 가능성이 있는 저장 해설은 숨긴다.
- 주간 비교와 AI 성능 실험실은 저장된 해시와 시세·환율이 다르면 재개 전에 중단한다. 이전 기록의 원본을 덮어쓰지 않는다.
- Python 254개와 JavaScript 24개 테스트 통과. 임시 DB에서 AI 비활성 전략 3개의 실행·재조회와 순위 일치를 확인했다. 이번 점검은 외부 시세 제공처, 유료 AI, 실사용 브라우저를 대상으로 하지 않았다.

## 백테스트 계산 정확성·신뢰성 검증 강화 구현 (1.57 · 2026-12-13)

- **엔진 변경 (`backtest_engine.py`, `ENGINE_VERSION = "unified-1.2"`)**: `timing`, `quarterly`, `dynamic`, `band` 경로에서 미래 거래일 배열(`times[s]`) 존재 여부를 사전 조회하던 로직 4곳을 제거하고, 기간 종료 미체결 주문은 `expiredOrders` 및 원장 `kind='expired'`로 분리했다. 모든 입금·매수·매도·만료 이벤트를 `ledger`(`sequence`, `eventId`, `signalId`, `orderId`, `accountId`, `cashDeltaKRW`, `cashDeltaUSD`, `unitsDelta`, `feeKRW`, `fxFeeKRW`)에 기록하고 `points`에 종목별 보유 수량(`units`)을 저장한다.
- **독립 검산 패키지 (`validation/`, `VALIDATOR_VERSION = "val-1.0"`)**:
  - `validation/inputs.py`: 정규화 JSON SHA-256 해시(`canonical_hash`, `series_fingerprint`), 시세·환율 품질 검사(`inspect_series_quality`: 중복 시각·0 이하/비유한 가격·8일 초과 공백·5~8일 경고·±30% 이상치·환율 누락·이종 시장 휴장 시차), 동결 스냅샷 및 로컬 캐시 버전 대조(`load_run_inputs`, 버전/해시 불일치 시 `cache_mismatch` 반환).
  - `validation/ledger.py`: `backtest_engine` 함수 미공유 독립 `Decimal` 원장 재생기(`verify_ledger`) — 이벤트/주문 중복, 음수 잔고·수량, 개별 매수/매도 현금 차분 vs `gross ± (fee+fxFee)` 항등식, 최종 잔고·수량·누적 납입·비용 합계, `signalAt < date` 및 원천 체결가 일치, 일별 100% 비중 합계 검증.
  - `validation/metrics.py`: `points`와 `trades` 기반 독립 지표 재계산(`recompute_metrics`, `verify_metrics`) — 최종액·납입·손익·단순수익률·TWR·월별 복리 TWR 일치·CAGR(365일)·MDD·변동성·샤프·하방변동성·소르티노·수수료 반영 평균원가 승률 대조.
  - `validation/checks.py`: `validate_run()` 및 `validate_experiment()` — 9개 항목(`data_integrity`, `lookahead_time`, `execution_timing`, `ledger_balance`, `cost_accuracy`, `metrics_accuracy`, `fairness_comparison`, `period_adequacy`, `ai_bias_limitation`), 5상태 판정 + 한계 안내(`pass`/`warning`/`fail`/`unverifiable`/`not_applicable`/`limitation`), 전략별 `blockedFromRanking` 및 `blockedStrategyIds` 산출.
- **백엔드·프론트엔드 연결**: `strategy_hub.py`(스냅샷·`inputHash` 저장), `weekly_hub.py`(`inputHash` 저장 및 실패 전략 AI 해설 입력 차단), `strategy_analytics.py`(`validation` 첨부, 실패 전략 순위·하이라이트 제외, `priceSeriesMismatch` 시 불일치 캐시 가격선 차단), `server.py`(실험실 저장/완료 결과 `validate_experiment` 첨부), `static/strategy_charts.js`·`static/strategy_hub.css`(상단 3요약 바, `계산 검증` 탭, 클릭 상세, 전략별 표, 일별 회계 원장 CSV `buildDailyLedgerCsv`), `static/experiment.js`(실험 검증 요약).
- **검증**: `tests/test_backtest_validation.py`(기준 시험 12종 `CASH-01`~`FAIL-01` + 로컬 DB 구버전 호환) 포함 Python **246개**, JavaScript **24개**, `build_standalone.py`, `git diff --check`, 격리 브라우저 E2E(정상/변조 실패 차단, 콘솔 오류 0건, 유료 AI 호출 0회) 통과.

## 백테스트 검증 강화 설계 (1.56 · 2026-12-13)

- [백테스트 계산 정확성·신뢰성 강화 설계서](BACKTEST_VALIDATION.md)에 기획, 기술 구조, 독립 검산식과 기준 시험 12개를 정리했다. 설계 단계이며 기존 계산과 화면은 유지한다.
- 통합 엔진 16개·전략 분석 5개 시험이 통과했지만, 격리 실험에서 미래 시세 행 하나를 제거했을 때 전날 매도가 생략되는 사례를 재현했다. 사전 공지된 거래 일정과 사후 관측값을 분리하는 작업을 우선한다.
- 체결과 현금 흐름을 독립적으로 재생하고, 계산·자료·비교 조건을 따로 판정한다. 원본 없는 과거 실행은 검증 불가로 표시하고, 필수 검사 실패 시 순위와 AI 성과 해설에서 제외할 계획이다.

## 보고서 인쇄 기능 제거 및 차오르는 진행률 로딩바 전환 (1.55 · 2026-12-13)

- `static/portfolio.js`, `static/portfolio.css`, `static/stock.js`, `static/stock.css`, `static/service.css`: `#pf-print`, `#stock-print`, `window.print()`, `beforeprint`/`afterprint` 리스너 및 `@media print` 블록을 제거했다.
- `server.py`: `start_research()` 작업 상태(`JOBS[ident]`)에 작업 유형·단계·세부 횟수(`n/m`) 기반 단조 증가 `progress`(5~100%) 필드를 추가했다.
- `static/service.js`, `static/service.css`, `static/strategy_hub.js`, `static/weekly.js`, `static/portfolio.js`, `static/stock.js`, `static/experiment.js`: `bar.removeAttribute('value')`를 제거해 불확정 로딩바를 없애고, 서버 `progress`·단계 기본값·완만한 보간 타이머로 `.fin-bar-fill`이 항상 0~100%로 차오르도록 개선했다. `tests/test_service.js`에 확정 진행률 및 4개 화면 인쇄 기능 부재 테스트를 추가해 Python 233개·JavaScript 24개 테스트 통과.

## 공통 화면과 분석 안내 개선 (1.54 · 2026-12-13)

- 10개 화면 템플릿에 공통 글꼴·색상·여백과 검색 가능한 금융 용어 도움말 18개를 적용했다. 설명을 줄이되 데이터 기간·외부 전송·분석 한계 안내는 유지했다.
- 종목·실험실·전략 비교의 선 그래프에서 포인터, 터치 또는 방향키로 날짜별 값을 확인한다. 종료 평가에는 조회 종료일과 실제 평가 시각을 구분한다. 기존 대화형 차트의 툴팁은 유지한다.
- 분석 중 서버 단계와 현재 처리 순번을 표시한다. 전체 건수를 모르는 단계는 진행 중으로 표시하며, 완료·오류 시 진행 막대를 제거한다. 연결 실패·세션 만료·가격 오류 등은 후속 조치를 안내한다.
- 공통 파일은 static/service.js와 static/service.css다. 독립 실행용 HTML도 다시 생성했다. 계산 방식·저장 형식·AI 호출 횟수는 변경하지 않았다.
- Python 233개, JavaScript 23개 통과. 격리 브라우저에서 390px 화면 10종의 가로 넘침, 저장된 종목·실험 결과, MDD 검색과 종료일 표시를 확인했다. 진행과 오류는 시험용 상태로 검증했다. 실제 Google 로그인과 신규 유료 분석은 실행하지 않았다.

## AI 포트폴리오 진단 시각화 (1.53 · 2026-12-13)

- 가장 큰 종목의 비중, 현금 비중과 AI가 우선 지적한 위험을 먼저 보여준다. 도넛 차트는 종목·통화·상장 시장·자산군·업종별로 전환하며 금액과 비중을 함께 표시한다.
- 종목별 최근 1년 변동성·최대 낙폭은 비교 막대, 일별 수익률 상관계수는 색상과 숫자로 표시한다. 자료가 부족하면 해당 지표의 수치를 생략한다. 개선 시나리오에 유효한 목표가 있을 때 현재 비중과 AI 제안 비중의 차이를 퍼센트포인트로 표시한다.
- 기존 저장 결과의 평가액과 정량 분석을 재사용한다. 가격·환율이 누락되면 평가 가능한 금액으로 한정하고 목표 비교를 숨긴다. 전문 분석 완료 수를 종합 의견과 구분한다. 기존 에이전트 생략 문제는 별도 과제다.
- JavaScript 19개와 포트폴리오 Python 6개 통과. 기존 통합 시험 결과로 격리 브라우저에서 1280px 및 390px 화면을 점검했다. 신규 유료 호출과 실제 로그인은 검증 범위에서 제외했다.

## 투자 전략 비교 결과 화면 고도화 (1.52 · 2026-12-13)

- **신규 백엔드 모듈 (`strategy_analytics.py`)**:
  - `enrich_hub_result(data_obj, owner_id)`: `server.py`의 `GET /api/research/saved/<id>` 및 `start_research()` 완료 시 `kind=='hub'` 응답에 읽기 전용으로 `analytics`와 `priceSeries`를 동적 첨부(DB 원본 미수정, 추가 AI 호출 0회).
  - **지표 계산 규칙 (365일 달력일 연환산, `riskFree` 설정 반영)**:
    - 하방 변동성: 일별 초과수익률 음수 부분의 제곱평균제곱근 × $\sqrt{365}$. 소르티노지수: `(일별 평균수익률 - 일별 무위험수익률) / 일별 하방편차 × √365` (하방편차 $\le 10^{-12}$ 또는 관측치 부족 시 `None`).
    - 실현 거래 승률: 종목별 원화 기준 수량 가중 평균매입단가(매수 수수료·환전비용 포함) 대비 매도 순수입(매도 수수료 차감) 실현손익 > 0 비율(매도 0건 시 `None`). 신규/분할·추가 매수 및 부분/전량 매도 구분, 일별 스냅샷 기준 거래 전·후 비중 및 저장된 AI 판단 근거 매칭.
    - 낙폭 상세(`compute_drawdown_analysis`): 고점일·저점일·회복일(미회복 구분)·하락 일수·회복 일수·최대 고점 미만 지속 일수·최대 연속 손실 일수.
    - 월별 수익률(`compute_monthly_details`): TWR NAV 월말 기준 복리 연결, 첫/마지막 달 부분 기간(`isPartial`) 검출, 최고/최악 월·상승 월 비율·월간 변동성.
    - 자산 배분·현금(`compute_cash_and_allocation`): 일별 `points`에 `cashKRWPct`, `cashUSDPct`, `cashPct` 보강 및 100% 합계 편차(`maxSumErrorPct`) 검증.
    - 회전율: `(총 매매대금 ÷ 2) ÷ 기간 평균 평가액`.
    - 순위(`compute_rankings_and_highlights`): 경쟁 순위(1, 1, 3)로 공동 순위 처리, `None` 제외(전액 현금 0-변동성 전략 샤프 제외).
    - AI 비교(`compute_ai_comparison`): 모델별 행동 지표, 주차별 시장·보유·판단·체결·무거래 3상태(`hold`, `target_no_fill`, `failed_or_missing`), 모델 쌍별 일치율(유효 주차만 분모, `±0.5%p` 기준으로 HOLD와 매도 분리).
  - `load_price_series(data_obj, owner_id)`: 주간 스냅샷(`lab.snapshot_load`) 우선, 미존재 시 로컬 SQLite `datasets` 캐시에서 수정종가 + SMA20/SMA60 로드(임의 OHLC 미생성; 실제 `open/high/low/close/volume` 존재 시에만 `hasOHLC`/`hasVolume` 활성화).
- **차트 라이브러리 및 프론트엔드 (`static/strategy_charts.js`, `static/vendor/echarts.min.js`, `static/strategy_hub.*`, `static/weekly.js`)**:
  - `package.json`에 `echarts@5.6.0` (Apache-2.0) 고정 설치, CSP(`script-src 'self'`) 준수를 위해 `static/vendor/echarts.min.js` 및 `static/vendor/ECHARTS-LICENSE.txt` 배치.
  - `window.StrategyDashboard`가 7개 탭 지연 렌더링, `ResizeObserver` 반응형 리사이즈, `disposeCharts()` 정리, CSV(성과표/매매내역)·JSON 다운로드를 담당하며 기존 `weekly.js`와 Node 테스트(`test_strategy_display.js`) 계약을 유지.
- **검증**: `tests/test_strategy_analytics.py` 5개 회귀 테스트 추가(Python 233개·JavaScript 17개·JS 구문 검사·`git diff --check` 통과), 기존 저장 레코드 3건 직렬화(`allow_nan=False`) 검증, 격리 브라우저(7개 전략, 모의 AI, 유료 호출 0회) 7개 탭·상호작용·새로고침 복원·모바일(390px)·콘솔 오류 0건 확인. 실제 OHLCV 수집 및 유료 AI 신규 호출은 미검증.

## 현재 서비스와 검증 범위 (1.51 · 2026-12-13)

Finvestige는 사용자가 글로 설명한 투자 전략을 전통적인 매매 규칙 및 AI의 독립적인 판단과 같은 조건에서 비교하는 로컬 웹 앱이다. 과거 시세로 모의 거래를 계산하며 실제 주문은 전송하지 않는다.

| 화면 | 사용자가 할 수 있는 일 | 이번 검증 결과 |
| --- | --- | --- |
| 투자 전략 비교 | 자연어 규칙을 확인하고 주간 목표 비중과 실제 체결을 모델별로 비교 | 3개 모델의 39회 판단과 7개 전략 결과 저장 완료 |
| AI 성능 실험실 | 주가에 뉴스·재무를 추가하거나 입력 길이와 모델을 바꿔 비교 | 8개 조건 완료. 판단 시점과 입력 근거 770개의 시각 대조 |
| AI 종목 분석 | 재무·기술·뉴스·위험별 근거와 종합 의견 확인 | 4개 역할과 종합 해설 성공. 삼성전자 사례의 베타는 산출 불가 |
| AI 포트폴리오 진단 | 종목을 검색해 수량과 현금을 입력하고 비중·위험·조정 의견 확인 | 전문 4개 직접 호출과 종합 분석 구현. 모의 응답 검증 완료 |
| 백테스트·결과 조회 | 평가액과 손익, 매매 기록을 확인하고 저장한 결과 다시 열기 | 여러 기능의 결과 34개 검산. 체결 137건 모두 신호 후 발생 |

예시 입력 버튼은 조건을 채운다. 가격과 뉴스·재무는 실제 제공처에서 수집한다. AI 성능 실험실은 사용자가 파일을 준비할 필요 없이 선택한 자료를 수집한다.

### 통합 검증 재현 조건

| 대상 | 입력 및 실행 경로 | 확인 방법 |
| --- | --- | --- |
| 주간 비교 | 삼성전자·애플, 2025-01-01~04-01, 1,000만 원, 추가 납입 없음. weekly_hub.interpret 이후 server.start_research 실행 | 모델별 13회 판단과 재사용 여부, 실제 주문, 해설, 저장 결과 재조회 대조 |
| 실험실 | 2025-01-01~01-29, 월별 판단 1회. 기준은 mini·주가·중간 길이 | 자료 유형 3개, 모델 2개, 길이 2개를 각각 기준에서 변경해 기준 포함 8개 조건 구성 |
| 공개 시점 | 삼성전자 뉴스 102건, 애플 뉴스 100건, 재무·공시 각 2건 수집 | 실제 입력의 observedAt 또는 publishedAt이 asOf 이내인지 확인. 조건별 중복을 포함한 입력 수와 수집 건수는 별개 |
| 종목·포트폴리오 | 삼성전자 2025-01-15 기준 분석. 별도 진단은 삼성전자 15주, 애플 5주, 현금 100만 원 및 300달러의 시험용 보유 조건 | 종목 분석의 성공 여부와 TradingAgents의 전문 역할 실행 여부를 분리해 확인 |
| 계산 검산 | 각 결과의 최종 평가액을 마지막 자산 가치와 대조 | 손익은 평가액에서 누적 납입액을 차감하고 단순수익률은 손익을 누적 납입액으로 나눠 검산. signalAt이 체결 시각보다 앞서는지 검사 |

입력 길이별 주가 근거는 짧은 입력 1,995토큰, 중간 입력 5,948토큰, 긴 입력 11,956토큰이었다. 이 수치는 당시 입력 자료의 크기이며 전체 요청·응답 사용량과 다르다. 재실행 시 제공처 자료와 모델 응답은 달라질 수 있다.

### 다음 작업 순서

1. tradingagents_adapter.py의 parse_events와 run_review에서 종합 응답과 전문 역할별 상태를 구분한다. 이번 실행의 전문 역할은 모두 omitted였으며 실행 기록도 비어 있었다. 역할별 실행 기록을 확인한 뒤 협업 성공 여부를 판정한다.
2. four_strategies.py에서 조회 전 선정 목록을 추적하고 data_service.py의 가격 오류에 종목·날짜를 기록한다. KODEX 200의 2024-10-30 수정종가 누락을 재현하고 삼성전자 분석의 베타 계산도 확인한다. 결측 가격을 임의로 채우지 않는다.
3. openai_ai.py의 직접 연결과 TradingAgents 하위 프로세스의 환경 설정을 점검한다. 기본 환경과 지정 프록시 환경에서 모델 조회와 실제 응답을 각각 확인한다.
4. weekly_hub.py의 report_input이 전달하는 endExclusive는 계산에서 제외되는 다음 날이다. 4월 1일 종료 사례에서 해설도 4월 1일로 표시되는지 검증한다. 계산 기간은 유지한다.

### 검증 범위를 읽는 법

자동 테스트는 Python 228개와 JavaScript 17개가 통과했다. 실제 AI 호출은 격리된 서버 작업으로 검증했다. 아래 버전별 기록의 미검증 표시는 각 작업 당시의 상태다. 이번 문서 정리에서는 앱 동작을 바꾸거나 유료 호출을 반복하지 않았다.

## 실제 AI 호출 통합 검증 (1.50 · 2026-12-13)

- 계정과 분리한 임시 DB에서 실제 제공처 데이터와 OpenAI 응답으로 서버 작업 생성, 분석, 결과 저장 및 재조회를 확인했다. 이 환경은 직접 DNS 조회가 실패해 테스트 프로세스에서만 지정 HTTPS 프록시를 사용했다. 앱 기본 연결 설정은 유지했다. 브라우저·Google 로그인·운영 서버 검증은 제외했다.
- 삼성전자·애플의 2025년 1월 1일~4월 1일 전략 비교에서 GPT-5.4 자연어 해석, 매주 3개 모델의 판단 39회(각 13회, 재사용 없음), 종합 해설과 전략 7개 저장에 성공했다. GPT-5.4는 1건, mini는 3건 체결됐다. nano는 13회 모두 HOLD로 현금을 유지했다. 해설에 종료일 다음 날인 4월 2일이 표시돼 종료 경계 표기를 확인해야 한다.
- 실험실은 2025년 1월 1~29일 삼성전자·애플의 8개 조건을 각각 한 번 판단했다. 입력 자료 4종, 길이 3단계, 모델 3종의 기준 조건을 공유한 비교다. 뉴스 202건과 재무·공시 4건을 수집했다. 실제 입력 770개(조건 간 중복 포함)의 시각이 판단 시점 이내였고 조건별 자료 유형도 일치했다. 장기 성과나 모델 우열을 검증한 실험은 아니다.
- 삼성전자 종목 분석은 근거 15개로 4개 역할과 종합 해설이 성공했다. 별도 전략 후보 선정, 분석회의, 수동 종목 4개 전략 비교와 3단계 결과 해설, 연구용 후보 선정·요약도 성공했다.
- 자동 선정 후 2025년 1분기 비교에서 가격 검증 오류로 중단됐다. 후보 12종의 동일 기간 시세를 대조하니 KODEX 200의 2024년 10월 30일 수정종가가 누락됐다. 최초 선택 목록이 저장되지 않아 직접 원인은 확정하지 않았다. 이 ETF를 기준으로 삼는 삼성전자 분석에서도 베타를 산출하지 못했다. 2026년 1~4월 별도 자동 선정은 해당 ETF 포함 4종목으로 4개 전략 모두 완료했다.
- TradingAgents는 구조화된 종합 진단을 반환했지만 기업·정량·거시·위험 역할은 모두 생략됐다. 실행 기록에도 전문 역할 실행이 없어 다중 에이전트 검증은 부분 성공으로 분류했다.
- 전략 결과 34개의 최종 평가액·손익·단순수익률을 검산하고 체결 137건이 해당 신호 이후에 발생했는지 확인했다. 제품 코드는 변경하지 않았다.

## 주요 기능 점검 및 작업 복구 개선 (1.49 · 2026-12-13)

- 서버 재시작으로 작업 조회가 404를 반환하면 해당 작업의 식별자만 지운다. 일시적 통신 장애에는 유지하며 사용자가 재시도할 수 있도록 입력을 복구한다. 포트폴리오 진단도 복원 실패 시 버튼을 다시 활성화한다.
- 종목 검색 중 선택 목록이 같으면 변경 이벤트를 보내지 않는다. 포트폴리오 전략 비교에서는 가장 최근 조건 검증 결과만 반영하며 AI 제안 준비와 실행 중 입력 변경을 막는다.
- 주간 실행 한도를 소진한 비교에서는 조건 수정으로 안내한다. 실험실은 재개 시 이전 일시정지 메시지를 제거하며 여러 모델의 이름을 함께 표시한다.
- 자동 테스트 Python 228개, JavaScript 17개 통과. 실제 삼성전자·애플 2025년 시세와 환율로 규칙 4종 실행 및 저장·복원을 검증했다. 실제 Google 로그인, 유료 모델 응답 및 모바일 실기기 검증은 포함하지 않았다.

## AI 모델별 주간 투자 비교 (1.48 · 2026-12-13)

- 투자 전략 비교의 AI 자율 투자에서 GPT-5.4, mini, nano를 복수 선택한다. 기본값은 mini 한 개다. 규칙만 비교할 때는 모델을 호출하지 않는다.
- 시세·기간·자금·수수료를 동일하게 적용하고 모델별 보유 계좌와 판단 기록을 분리한다. 날짜별 목표 비중, 체결 금액과 판단 근거를 비교하고 성과표에 모델별 결과를 표시한다.
- 기존 단일 모델 기록은 mini로 복원한다. 중단되면 완료된 전략은 유지하고 남은 판단부터 재개한다. 실행 한도는 모델 전체가 공유한다.
- Python 228개, JavaScript 13개 통과. 모의 응답으로 모델별 매수 종목 분리, 중단 후 재개, 선택 순서 변경 시 판단 재사용, 날짜별 표시를 확인했다. 실제 유료 호출은 미검증이다.

## 과거 뉴스와 공개 재무 공시 수집 (1.47 · 2026-12-12)

- 실험실은 Finnhub·OpenDART 키가 없거나 조회 결과가 비면 Google News 기간 검색, DART 정기보고서 요약재무정보, SEC EDGAR XBRL로 보완한다. 미국 기업 식별에는 Yahoo Finance 공시 링크를 사용한다. 공시일만 있으면 현지 다음 날부터 허용하며 판단 이후 자료는 제외한다.
- 종목 분석과 포트폴리오 진단은 현재 재무 지표나 뉴스가 없을 때 같은 공개 경로를 사용한다. 과거 종목 분석은 최근 180일 공시와 최근 30일 뉴스만 조회한다. 공시 수치는 원래 기간과 단위를 유지한다. 포트폴리오에서 종목별 출처·뉴스 건수를 확인할 수 있다.
- 삼성전자·애플 2025년 1분기 실험은 준비 기간 포함 뉴스 101건·123건과 공시 각 3건으로 월별 4조건 총 12개 입력 준비를 검증했다. 과거 종목 분석과 현재 포트폴리오 진단의 자료 수집도 실연동했다. 유료 AI 생성은 검증 대상에서 제외했다.
- 기사 제목은 시간대별 표본이며 제공처 제한으로 수집량은 달라진다. ETF, 공시 양식 차이, 식별자 누락으로 자료가 없을 수 있다. 기존 실험은 재현용 원본을 유지하므로 재수집하려면 새 실험을 시작한다.

## AI 자율 투자 응답 한도 및 재개 개선 (1.46 · 2026-12-12)

- 주간 판단의 추론 포함 출력 상한을 512에서 4,096토큰으로, 종합 해설은 2,048에서 4,096토큰으로 조정했다. 모델과 주간 판단 주기는 유지한다. 실제 사용량으로 정산하며 실행별·일별 한도를 유지한다.
- 이전 두 응답 형식에서 저장한 판단은 동일 계정의 원본 시세 및 계좌 상태 검증을 거쳐 재개한다. 구버전 판단이 섞인 결과는 새 실험의 공용 판단 경로로 사용하지 않는다. 응답이 잘리면 임의 매매나 자동 재호출 없이 일시정지한다.
- 서버가 새 한도를 지원하는지 실행 전에 확인한다. 서버 재시작 후 기존 결과에서 ‘이어서 비교하기’를 누른다. 중단 기록 두 건의 복사본과 모의 응답으로 재개를 검증했다. 실제 유료 호출은 미검증이다.

## AI 성능 실험실 예시 입력 (1.45 · 2026-12-12)

- ‘예시 데이터 넣기’는 삼성전자·애플, 2025년 1분기, 초기 1천만 원, 월 1회 판단, 조건별 1회로 설정한다. 기존 입력 교체는 확인 후 진행한다.
- 선택한 비교 목적을 유지한다. 데이터 비교는 4종, 입력 길이 비교는 주가 3단계, 모델 비교는 mini·nano 2종, 고급 실험은 두 모델과 주가·뉴스 포함 여부, 짧음·중간 길이의 8개 조합을 채운다.
- 버튼은 입력만 변경한다. 실제 자료 수집과 AI 판단은 실험 시작 후 진행한다. 입력 동작 검증과 외부 서비스 실연동 검증은 구분한다.

## 전략 비교·포트폴리오 진단 예시 입력 (1.44 · 2026-12-12)

- 투자 전략 비교에서 ‘예시 데이터 넣기’를 누르면 2025년 삼성전자·애플 투자 조건과 주간 분할 매수·익절 규칙, 포트폴리오 비교용 60/40 비중을 채운다. 선택한 탭은 유지한다.
- 포트폴리오 진단에서 한국·미국 혼합형, 미국 기술주 집중형, 국내 대형주·ETF 분산형 중 하나를 선택해 보유 내역과 현금을 입력한다.
- 기존 입력 교체 시 확인하며 취소하면 유지한다. 예시는 수정 가능하고 자동 실행·저장하지 않는다. 당시 필수였던 주간 비교 전 확인 체크는 1.61에서 제거했다. 시세나 결과를 생성하지 않으며 이번 변경의 검증 범위는 입력 동작까지다.

## AI 성능 실험실 자동 수집 (1.43 · 2026-12-12)

`/experiment-lab`에서 종목과 기간, 입력 조건을 정하고 **실험 시작**을 누르면 서버가 필요한 자료를 한 번 수집하고 AI 판단과 백테스트를 이어서 진행한다. 기본 비교는 주가와 주가 + 뉴스다. 주가 + 재무, 주가 + 뉴스 + 재무도 선택할 수 있다. 모델·입력 길이·고급 비교에도 동일하게 적용한다. 별도의 수집 버튼, 조건 확인 단계, 근거 파일 업로드 및 JSON 입력은 화면에서 제거했다.

- 로그인과 쓰기 권한을 검증하는 `POST /api/experiment/start`는 사용자 문서 대신 선택한 조합의 자료 유형을 합쳐 사용한다. 주가만 선택하면 뉴스나 재무를 조회하지 않는다. 진행 화면과 저장 결과에 종목별 출처·건수·자료 부족 여부를 표시한다. 동일 공시의 여러 회계 항목은 공시 링크 기준 한 건으로 센다.
- 한국 뉴스는 Google News 한국어 RSS를 종목명과 날짜 구간으로 검색한다. 제목에 종목명이 있고 언론사, 시간대 포함 게시 시각, HTTPS 출처가 확인된 제목만 사용한다. 조회 범위는 시작 전 180일부터 종료일 한국 시간 오전 9시까지다. 최대 12개 구간에서 중복을 제거하고 시간대별로 표본을 뽑는다. 과거 검색에 실패하거나 결과가 없으면 최근 Yahoo Finance 자료를 같은 날짜 기준으로 점검한다. 기사 전문이나 전체 보도 이력은 보장하지 않는다.
- 한국 재무는 OpenDART(`DART_API_KEY`), 미국 재무와 과거 뉴스는 Finnhub(`FINNHUB_API_KEY`)를 사용한다. 미국 키가 없으면 최근 Yahoo Finance 뉴스만 확인한다. 키 설정은 서버 관리자가 담당한다.
- 판단일 오전 9시까지 공개된 최근 180일 자료만 전달한다. 필수 자료가 없는 판단일이 있으면 해당 조합 전체를 자료 부족으로 표시하며 대체 기사를 생성하지 않는다. 같은 조건에서는 모델별로 동일 자료를 사용한다. 저장 결과의 재열람과 이어가기는 기존 시세 및 문서를 사용한다.

검증 결과는 Python 220개, Node 8개 통과다. 실제 삼성전자 2025년 1분기 시세와 준비 기간을 포함한 한국 뉴스 제목 199건으로 월별 두 조건을 확인했다. AI 응답은 테스트 대역으로 대체했다. Finnhub·OpenDART 인증 수집 및 유료 AI 생성은 이번 검증에 포함하지 않았다.

## 투자 전략 비교 선택 종목 상한 10개 확장 (1.42 · 2026-12-12)

`strategy_hub.py`(`common`, `validate`), `static/strategy_hub.html`(`#candidate-picker[data-max="10"]`), `tests/test_strategy_hub.py`: 투자 전략 비교(`/strategy-hub`, 주간 비교 포함)의 공통 종목 상한을 5개에서 10개로 상향했다. Python 215개·Node 5개 테스트 및 `git diff --check` 통과.

## 자산 추가 모달 ‘선택 완료’ 버튼 상단 이동 (1.41 · 2026-12-12)

`static/investment.css`, `static/strategy_hub.html`, `static/portfolio.html`, `static/experiment.html`, `static/stock.html`, `static/four.html`, `static/rules.html`: `#candidate-dialog` 하단 `.candidate-footer`의 `#candidate-dialog-count`와 `#candidate-done`을 상단 `.candidate-heading-actions`로 이동했다. Python 214개·Node 5개 테스트 및 `git diff --check` 통과.

## 투자 분석 화면 정리 (1.40 · 2026-12-12)

홈의 예시 차트를 실제 비교 방식 선택 메뉴로 교체했다. 투자 전략 비교에서는 사용자가 종목을 검색해 추가하고 매매 규칙을 종목별로 펼쳐 확인한다. 포트폴리오 유형별 가상 구성은 선택 메뉴에서 불러올 수 있다.

투자 전략 비교, AI 성능 실험실, 포트폴리오 진단에서 서비스 이용 단가와 청구 예상액, 사용량 안내를 제거했다. 실험실의 입력 길이 조건, 거래 수수료와 환전 비용, 외부 전송 안내는 유지한다. 주간 비교의 기본 한도와 기존 기록의 재개 한도, 일일 그룹 한도, 사용량 정산은 내부에서 유지한다. 비용을 표시하지 않아도 외부 모델 이용료가 발생할 수 있다. 이 변경은 사용자 화면에 적용하며 서버의 원본 기록 및 API 응답에는 운영 정보가 포함될 수 있다.

과거 저장 건의 일시정지 문구에서 금액이 노출되지 않는지, 투자 관련 비용이 유지되는지 확인한다. Python 214개와 Node 7개 테스트, 변경 JS 구문 검사, Git 공백 검사를 통과했다. 이번 변경의 실브라우저 및 유료 API 호출은 미검증이다.

## AI 주간 판단 오류 수정 (1.39 · 2026-12-12)

AI 자율 투자 응답에서 무거래와 목표 비중의 구조를 분리했다. 종목과 현금 비중은 각 항목을 한 번씩 요구하고 합계 100%를 검증한다. 주간 근거와 종합 해설의 날짜·지표는 실제 입력에 포함된 값만 선택하도록 제한한다. 잘못된 응답은 사유별로 표시하며 임의 주문이나 자동 재시도를 하지 않는다.

일시정지된 계좌도 전체 전략 수에 포함하며 완료된 AI 판단을 표시한다. 기존 기록은 같은 계정의 저장된 시세와 계좌 입력 해시를 대조한 뒤 미완료 주차부터 재개한다. 구형과 신형 판단이 섞인 기록은 새 실험의 캐시로 등록하지 않는다. 서버를 재시작하고 화면을 새로고침해야 한다. Python 214개·Node 5개 테스트와 격리된 저장 기록 재개 검증을 통과했다. 실제 유료 응답은 미검증이다.

## 내 전략과 AI 비교 (1.38 · 2026-12-12)

서버를 다시 실행한 뒤 `/strategy-hub`에서 1~5개 종목과 초기 자금, 기간을 정한다. 자연어로 입력한 전략은 **AI로 규칙 해석**을 누르면 GPT-5.4가 구조화한다. 미지원 조건은 문장을 수정하거나 직접 설정으로 전환한다. 종목별 수치와 질문을 검토하고 주간 관찰에 동의하면 실행할 수 있다. 기존 전략 설정과 월 납입, 저장 결과는 유지한다.

- **규칙 전략만 먼저 보기**는 확정 규칙과 선택한 매수 후 보유, SMA60 추세, Wilder RSI14 역추세를 공통 엔진으로 계산한다. 미리보기 자체에는 AI 비용이 없다.
- **AI 포함 비교 실행**은 선택 종목 전체를 주 1회 GPT-5.4-mini에 보내고, 모든 전략이 완료되면 GPT-5.4가 종합 해설을 작성한다. 자율 투자 선택을 해제해도 종합 해설은 호출한다. 자율 판단에는 사용자 원문·규칙·다른 계좌를 보내지 않는다.
- 시작일 UTC 0시부터 7일마다 관찰하며 그 이후 거래 가능한 종가로 체결한다. 최초 61개 이상 종가가 필요하다. 전량 손절, 매도, 매수 순이며 추가 매수는 실제 매수가와 수량 가중 평단을 사용한다. 주간 판단은 장중 손절을 보장하지 않는다.
- 결과에는 성과표, 누적수익률과 낙폭, 날짜별 판단·체결, 평균 현금 비중, 비용을 표시한다. 해설과 판단은 과거 학습 가능성이 있는 단일 실험이다. 실제 주문은 발생하지 않는다.
- 기본 예산은 $0.50이다. 52주 신규 해석·운용·해설은 설계치 기준 총 54회, 약 99,100토큰과 $0.1612다. 실제 시세와 기간에 따라 횟수가 달라진다. 사용량 미확인 요청은 예약액을 보류한다. 중단 시 완료 시점부터 재개하며 해설 실패 시 해설만 다시 요청할 수 있다. 동일 계정의 조건·시세·모델·입력이 일치하는 완료 판단은 재사용한다.

### 구현과 검수

`weekly_hub.py`는 `POST /api/hub/interpret`, `/api/hub/check`, `/api/hub/weekly`, `/api/hub/stop`을 통해 로그인·쓰기 권한을 확인한 뒤 실행한다. 공통 엔진의 정책 함수가 관찰 시점의 계좌와 이전 체결을 받아 무거래 또는 목표 비중을 반환한다. 허용 연산자와 수치 범위, 현금 포함 합계 100%, 근거 키와 해설 참조를 검증한다. 해석·판단·해설의 출력 상한은 각각 1,024·512·2,048토큰이다. 입력 추정과 최대 출력에 15%를 더해 예약하고 실험실 일일 사용량 테이블에서 계정 합계를 확인한다. 외부 앱 등 미기록 호출을 포함한 제공처 잔여량은 알 수 없다.

검수 기준은 미리보기 추가 호출 0회, 5종목 52주 판단 최대 52회, 사용자 전략과 미래 데이터의 이전 판단 입력 격리, 계정별 재사용, 중단·예산·해설 재개다. 자동 테스트와 격리 화면에서 검증했다. 신규 경로의 실시간 제공처 연동 및 유료 응답 품질·토큰 실측은 미검증이다.

## 0.1L AI 포트폴리오 진단 · 투자 조건 입력창 제거 (1.37 · 2026-12-12)

- `static/portfolio.html`, `static/portfolio.js`: ‘투자 조건 (선택)’ 섹션 및 프리셋·전송 페이로드의 조건 필드를 제거해 보유 종목·현금 중심의 단순 입력으로 정리했다. 백엔드 API(`portfolio_diagnosis.validate`) 호환성은 그대로 유지된다. Python 202개·Node 5개·JS 구문 검사·`git diff --check` 통과.

## 0.1K AI 포트폴리오 진단 · 가상 포트폴리오 프리셋 추가 (1.36 · 2026-12-12)

- `static/portfolio.html`, `static/portfolio.js`, `static/portfolio.css`: `#pf-preset-select`(3종: `balanced_kr_us`, `us_tech_focus`, `kr_core_etf`), `#pf-load-preset`, `#pf-clear-form` 추가. 프리셋 적용 시 보유 종목·현금·투자 조건 폼을 채우고 안내 문구(`#pf-dup-note`)를 표시하며, 백엔드 계산 경로(실제 비수정 현재가·환율·상관관계)는 변경하지 않는다.
- `tests/test_portfolio_diagnosis.py`: 프리셋 컨트롤 ID 존재 확인 추가. Python 202개·Node 5개·JS 구문 검사·`git diff --check` 통과, 격리 브라우저 E2E(프리셋 입력 → 무료 정량 진단 → 초기화, 콘솔 오류 0건) 확인.

## 0.1J UI 문구·시각 요소 및 테스트 페이지 느낌 요소 정리 (1.35 · 2026-12-12)

- **공통 스타일 (`static/theme.css`, `static/investment.css`)**: 모서리 반경(`10px`/`8px`)·그림자·호버 모션을 정제하고, 한국 금융 표 관례에 맞춘 숫자 강조 유틸리티(`.num-up`, `.num-down`, `tabular-nums`)를 추가했다.
- **랜딩·계정 (`static/home.html`, `static/home.css`, `static/home.js`, `static/account.js`)**: 히어로의 궤도·반짝이(`✧`)·추상 구체를 정적 UI 구조 미리보기 카드(`.hero-preview`, 예시 고지 포함)로 교체하고, 영어 대문자 eyebrow·유니코드 기호를 제거해 문체를 `~합니다`로 통일했다. `build_standalone.py`로 `FolioLab.html`을 재빌드했다.
- **투자 도구 4개 화면 (`static/strategy_hub.*`, `static/portfolio.*`, `static/experiment.*`, `static/stock.*`)**: 영어 eyebrow·섹션 번호·반복 `완료` 배지를 정리하고, `#ta-status-banner`는 연동 이상(`!st.ready`) 시에만 표시하도록 변경했다. 영문 우선순위(`high`/`medium`/`low`)를 한국어로 변환하고, 원시 JSON `<pre>` 노출을 목록 또는 접이식 메타데이터로 축소했다. 기존 DOM ID·라우트·API 계약은 그대로 보존했다.
- **검증**: Python 202개·Node 5개·JS 구문 검사·`git diff --check` 통과, 격리 브라우저(유료 AI 미호출)에서 4개 주요 화면 시각·동작·콘솔 오류 0건 확인.

## 0.1I TradingAgents v1.0.2 실연동 검증 및 수정 (1.34 · 2026-12-12)

- `tradingagents_adapter.py`: 계정별 `config.json`에 `providers.openai.contextWindow=200000`을 명시해 `openai/gpt-5.4`가 기본 32,768토큰으로 제한되던 문제를 수정하고, 보충 뉴스 요약을 경량화했다.
- `portfolio_diagnosis.py`: `compute_historical_risk()`에서 한국 종목(`005930.KS`)의 raw yfinance `Adj Close`에 간헐적 `NaN` 행이 섞일 때 비-NaN 행을 읽어 1년 변동성·MDD·상관계수를 산출하도록 보완했다.
- 실연동 검증: 실제 yfinance 시세(`005930.KS`·`AAPL`·`KRW=X`, 상관계수 `-0.235`) + 실제 유료 `@tauric/tradingagents@1.0.2` CLI(`openai/gpt-5.4`) 실행 성공(`exitCode=0`, `52.3초`, 입력 `11,435`/출력 `3,472`토큰, 구조화 JSON·3개 시나리오·제안 비중 합계 100% 검증 통과, 임시 DB 저장·복원 일치). `TAURIC_API_KEY` 미설정 시 하위 에이전트 4개 `omitted` 투명 기록 확인. Python 202개·Node 5개 테스트 통과.

## 0.1H AI 포트폴리오 진단 · TradingAgents v1.0.2 연동 (1.33 · 2026-12-12)

- **외부 패키지·라이선스 고정**: `package.json`에 `@tauric/tradingagents@1.0.2` 고정(업스트림 `TauricResearch/TradingAgents`, 커밋 `647ae8b7dde9571767a466cae08fe4290ef58f22`, Apache-2.0 라이선스, Node.js `>=22` 필요). `node_modules/`는 `.gitignore`로 제외.
- **신규 모듈·화면**: `tradingagents_adapter.py`, `portfolio_diagnosis.py`, `static/portfolio.html`, `static/portfolio.js`, `static/portfolio.css`, `tests/test_portfolio_diagnosis.py`.
- **라우팅·API (`server.py`)**: `GET /portfolio-diagnosis`, `GET /api/portfolio/status`(바이너리·고정 버전·키 준비 상태 조회, 무료), `POST /api/recommend`(`kind='portfolio'`, 로그인·CSRF·소유권·`research_runs` 저장 재사용). 마이페이지(`account.js`)에 `/portfolio-diagnosis?saved=<id>` 연결.
- **어댑터·격리 계약**: 공식 비대화형 CLI(`tradingagents -p ... --json --model openai/gpt-5.4 --reasoning low --limit question.time=3m --limit question.tokens=250000`)를 계정별 `TRADINGAGENTS_HOME=data/ta_homes/<sha256[:16]>`에서 실행. `parse_events()`가 공식 JSONL(`v:1`)의 `agent.started`/`completed`/`failed`/`capped`를 추적해 `equity`·`quant`·`macro`·`risk`별 실행·생략·실패를 기록하며 `model.reasoning.delta`는 노출하지 않음. `parse_and_validate_advice()`가 제안 비중(허용 종목·범위·합계 100%, 가격 누락 시 차단)을 검증.
- **현황 계산 계약**: 현재 보유 평가금액은 비수정 최근 종가(`Close`, `auto_adjust=False`) + `KRW=X`, 최근 1년 변동성·MDD·상관관계는 수정종가(`Adj Close`)로 분리 계산. 평균 매수가 미입력 시 손익 미표시, 누락 가격 0원 처리 금지 및 목표 비중 제안 제한, 자산군·업종 미확인 시 ‘미분류’, ETF 상장 시장·투자 지역 구분.
- **검증**: Python 자동 테스트 **202개**(신규 6개)·Node 테스트 5개·JS 구문 검사·`build_standalone.py` 통과 및 `node_modules/.bin/tradingagents --version` (`1.0.2`) 확인. 격리 브라우저(테스트 대역) 7단계 E2E·콘솔 오류 0건 통과. 실제 유료 TradingAgents CLI LLM 호출은 미검증.

## 0.1G AI 성능 실험실 · 모델별 투자 전략 차이 비교 (1.32 · 2026-12-11)

- `openai_ai.py`: `EXPERIMENT_MODELS`(`gpt-5.4`, `gpt-5.4-mini`, `gpt-5.4-nano`) 및 `check_models()` 추가. 기본 경로(`allow_experiment=False`)는 기존 `gpt-5.4` 단일 모델 계약을 유지한다.
- `experiment_lab.py` (`VERSION='experiment-2.0'`, `experiment-1.0` 호환): 4가지 `compareMode`(`model`, `data`, `length`, `advanced`), 모델별 동일 `evidence()` 캐시 및 설정 기록, 투자 행동 지표(`cell_behavior`: 평균 현금 비중·종목별 비중·거래 수·회전율), 모델 간 날짜별 판단 차이(`build_model_comparison`: 최대 비중 차이·현금 차이·직전 대비 방향 불일치·동일 입력 해시 검증), SQLite `experiment_daily_usage` 기반 그룹별 일일 토큰 예산 가드(UTC 일자 = KST 09:00 초기화, 안전 여유, 요청 직전 차단·`pauseReason='daily_budget'` 저장·재개) 구현.
- `server.py`: `GET /api/experiment/budget`(로그인), `POST /api/experiment/check-models`(로그인·CSRF·메타데이터 조회만), `POST /api/experiment/estimate`(그룹별 호출 수·예상 최대 토큰·앱 기록 사용량·경고 반환).
- UI (`static/experiment.html`, `static/experiment.js`, `static/experiment.css`): 비교 모드 선택, 모델 체크·계정 접근 확인, 그룹별 일일 예산·안전 여유 설정, 성과·행동·효율 통합 표, 날짜 클릭 모델 간 비교 패널(`#date-compare`) 추가.
- 검증: Python 자동 테스트 **196개**(신규 4개)·Node 테스트 5개·JS 구문 검사 통과. 격리 브라우저(테스트 대역)에서 모델 접근 확인 → 그룹별 추정 → 3모델 실행 → 성과·행동·날짜별 방향 불일치·동일 해시 → 차트 → 새로고침 복원 및 콘솔 오류 0건 확인. 실제 `gpt-5.4-mini`/`gpt-5.4-nano` 유료 호출은 미검증.

## 0.1F 통합 비교 실연동 검증 및 환율 검증 버그 수정 (1.31 · 2026-12-11)

- `strategy_hub._build_ai_candidates()`에서 미국 종목(`USD`) 포함 시 `KRW=X` 선택 구간을 `data.validate_series()`로 검증할 때 `version`·`fetchedAt` 키 누락으로 `KeyError`가 발생하던 오류를 수정하고, 실제 `validate_series`를 호출하는 회귀 테스트(`test_usd_training_validation_uses_real_validator`)를 추가했다.
- 실연동 검증: 실제 yfinance 시세(`005930.KS`, `AAPL`, `KRW=X`, `stale=false`)와 실제 OpenAI API(`gpt-5.4-2026-03-05`)로 `check_connection` → `prepare_ai`(1회 유료 호출, 입력 1,382 / 출력 172 · 추론 151토큰) → `run`(추가 호출 0회, 5전략 `completed`) → 임시 DB 저장·복원 일치 확인. Python 자동 테스트 **192개**·Node 테스트 5개 통과.
- 미검증: 로컬 `.env`에 `FINNHUB_API_KEY`·`DART_API_KEY`가 없어 Finnhub/OpenDART 인증 수집은 미검증 유지.

## 0.1E 투자 전략 비교 통합 화면 (1.30 · 2026-12-11)

- 신규 모듈·화면: `strategy_hub.py`, `static/strategy_hub.html`, `static/strategy_hub.js`, `static/strategy_hub.css`, `tests/test_strategy_hub.py`. 공통 `theme.css`·`investment.css`·`candidate-picker.js` 재사용.
- 라우팅·API (`server.py`): `GET /strategy-hub`, `POST /api/hub/estimate`(로그인·CSRF·유료 호출 없음), `POST /api/hub/prepare-ai`(로그인·CSRF·평가 전 1년 선택 구간 AI 제안 사전 확인), `POST /api/recommend`(`kind='hub'`, 기존 비동기 작업·소유권·`research_runs` 저장 재사용).
- 계산·격리 계약: 모든 전략은 `backtest_engine.simulate`(`unified-1.1`)만 호출하며 중복 백테스트 엔진을 두지 않는다. 직접 설정(일시금/분할매수 × 보유/분기/밴드, 최대 2개)·룰베이스 4종(초기 목돈 기준)·AI 제안(평가 전 1년 선택 구간, 단일/분산 × 일시금/적립식)을 동시 비교한다. AI 실패(`AIError`) 시 자동 재호출·룰베이스 대체를 금지하고 해당 전략만 `status='failed'`로 표시하며, 준비 데이터 부족 시 해당 전략만 `status='insufficient'`로 기록한다. 납입 조건이 혼재된 비교는 `fairness.mixedCashflow=true`와 함께 `twr`을 기본 지표로 표시한다.
- 호환성: 전체 HTML 상단 메뉴를 `투자 전략 비교`·`AI 종목 분석`·`AI 성능 실험실` 3개로 정리하고 `account.js` 마이페이지에 `kind='hub'` → `/strategy-hub?saved=<id>` 링크를 추가했다. 기존 경로(`/ai-strategy`, `/strategy-compare`, `/strategy-result`, `/rule-strategies`, `/backtest`, `/research`)와 기존 저장 결과 화면은 유지한다.
- 검증: Python 자동 테스트 **191개**(신규 6개 포함)·Node 테스트 5개·JS 구문 검사·`build_standalone.py` 통과. 격리 테스트 서버(테스트 가격·모의 AI)에서 브라우저 E2E(홈→로그인→공통 입력→호출량 확인→AI 사전 확인→통합 실행→차트/표/거래내역→새로고침 복원→마이페이지 링크, 콘솔 오류 0건) 및 모바일 CSS 보완 확인. 실제 외부 시세·인증 수집·유료 AI 호출은 미검증.

## 0.1D 뉴스·재무 수집 TLS 보완 및 1차 실연동 점검 (1.29 · 2026-12-11)

- `evidence_collection.py`의 `Client.get()`이 기본 `urllib.request.build_opener(NoRedirect())`만 사용해 macOS Python 가상환경에서 Finnhub·OpenDART HTTPS 인증서 검증에 실패하던 오류를 수정했다. `urllib.request.HTTPSHandler(context=openai_ai.tls_context())`를 추가해 시스템 CA와 `certifi`를 함께 읽고 인증서·호스트 검증을 유지한다.
- 오류 분류를 보완했다: HTTP 401/403은 인증·요금제·권한 안내, HTTP 429는 조회 한도 초과, `ssl.SSLCertVerificationError`는 인증서 검증 안내, `TimeoutError`는 시간 초과, OpenDART `010`/`011`은 인증키 오류, `020`은 일일 요청 한도 초과로 구분하며 URL·키·원본 응답 본문은 노출하지 않는다. `HTTPError` 응답 스트림을 명시적으로 닫는다.
- 검증: 실제 네트워크에서 Yahoo 최근 뉴스 폴백(`005930.KS` 80건·`AAPL` 62~63건, 비-HTTPS 1건 제외, 판단일 커버리지 계산) 및 Finnhub/OpenDART TLS 연결 통과·미인증 오류 분류를 확인했다. Python 자동 테스트 **185개**(신규 TLS·오류 분류 1개 포함), Node 계정 클라이언트 테스트 5개, `node --check static/experiment.js`, `git diff --check` 통과.
- 미검증: 로컬 `.env`에 `FINNHUB_API_KEY`·`DART_API_KEY`가 없어 Finnhub/OpenDART 실제 인증 수집과 유료 AI 호출은 미검증이다.

## 0.1C 개발 인계 (1.28 · 2026-12-11)

- 저장소 루트 `HANDOFF.md`에 구현 상태, 실행·설정 방법, 코드 위치, 검증 결과, 미검증 사항과 다음 작업을 정리했다. 같은 컴퓨터·같은 폴더에서 AI 도구를 순차적으로 사용하며 별도 브랜치/worktree를 만들지 않는다.
- 현재 구현을 로컬 Git 기준 상태로 기록한다. 비밀값·로컬 저장 데이터·가상환경은 제외하며 원격 push/배포는 이번 범위에 포함하지 않는다.
- 제품 기능·수용 기준에는 변경이 없다. Python 테스트 184개, Node 계정 클라이언트 테스트 5개 통과. 실제 제공처 인증 수집 및 유료 AI 미검증 상태를 유지한다.

## 0.1B 요청 시 뉴스·재무 수집 (1.27 · 2026-12-11)

- 실험실의 ‘선택한 자료 수집’ 버튼으로만 수집한다. 뉴스/재무 유형과 종목·평가 기간을 사용하며 페이지 열기·실험 실행 시 자동 수집하지 않는다. 수집 자체는 AI를 호출하지 않는다.
- 미국 뉴스 및 as-reported 재무는 Finnhub(`FINNHUB_API_KEY`), 한국 기업 재무는 OpenDART(`DART_API_KEY`)를 사용한다. 키는 서버 환경변수 또는 `.env`에서 읽고 브라우저로 보내지 않는다. 미국 뉴스 키가 없거나 한국 뉴스인 경우 Yahoo 최근 기사만 조회하며 과거 전체 뉴스는 지원하지 않는다. 기업 재무가 없는 ETF 및 제공처 미지원 종목은 자료 부족일 수 있다.
- 조회 범위는 평가 시작 180일 전부터 종료일 UTC 00:00까지다. 뉴스 제목·요약과 재무 공시 계정값을 수집한다. 미국 시간대 없는 공시 날짜/시각은 뉴욕 다음날, DART 접수일은 한국 다음날부터 사용한다. 회계 기간 말일을 공개일로 사용하지 않는다. DART 재무 응답의 접수번호를 공시 목록과 대조하며 정정 재무를 원공시 날짜로 소급하지 않는다.
- 제공처/요금제별 과거 보유 범위와 수정된 원문 때문에 완전한 시점별 원본 보관을 보장하지 않는다. 제공처 유료 권한·한도는 별도이며 실제 연동은 키 설정 후 확인해야 한다. 원문 웹 페이지 전체를 가져오거나 임의 AI 요약을 생성하지 않는다.
- 90회 HTTP 요청 상한·20초 요청 시간 제한·1.05초 요청 간격·응답 크기 제한·리디렉션 차단을 적용한다. 자료 최대 1,000건/본문 2MB를 종목·유형 수에 따라 나눠 배정한다. 미국 뉴스는 31일 구간별 할당량을 초과하면 시간 순서에서 균등 간격으로 선택하고 안내한다. 상한·부분 실패 시 이미 확보한 자료를 반환하며 부족 상태를 숨기지 않는다.
- 종목·유형별 건수 및 180일 내 수집 자료가 없는 판단일을 표시한다. 이 표는 수동 자료를 포함하지 않으며 전체 기사·공시의 완전성 검사가 아니다. 기존 JSON 자료와 중복 제거하여 합치고 호출량 확인을 무효화한다. 종목/기간이 바뀌었거나 합친 자료가 상한을 넘으면 기존 입력을 유지하고 수집 자료를 다운로드할 수 있게 한다.
- 실행은 기존 인증·CSRF·계정별 작업 조회를 재사용하는 `POST /api/recommend`의 `kind=evidence`다. 수집 작업 핸들은 세션에 보관하지만 서버 재시작 시 작업은 소멸한다. 수집 결과는 실험 실행 때 실험과 함께 저장되며 그전에는 JSON 다운로드로 보관할 수 있다.
- 검수: 가상환경 자동 테스트 **184개 통과**(신규 13개). 공개일 경계·미래 정보 제외·정정 공시·키 누락·응답 제한·부분 실패·유형별 자료 할당·소유자 전달·비밀값 오류 노출 방지를 제공처 대역으로 확인했다. 격리 브라우저에서 버튼 수집, 기존 수동 자료 보존, 반복 수집 중복 제거 및 콘솔 오류 없음을 확인했다. 실제 Finnhub/OpenDART 인증 수집·유료 AI 호출은 미검증이다.
- 수용 기준: 요청 없는 수집 없음, 실제 공개 시각에 따른 실험 필터 유지, 자료 부족/상한 명시, 수동 JSON과 병행, 키 서버 보관. 기존 공통 백테스트 계산 계약에는 영향이 없다. 아래 1.26절의 수동 등록 전용 설명을 이 절이 대체한다.
- 제공처 문서: https://finnhub.io/docs/api/company-news · https://finnhub.io/docs/api/financials-reported · https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS003&apiId=2019020

## 0.1A AI 투자 성능 비교 실험실 (1.26 · 2026-12-11)

### 구현된 사용자 기능

- `/experiment-lab`에서 데이터 구성과 자료 입력 길이를 하나의 실험으로 비교한다. 공통 메뉴·마이페이지의 저장 이력에서 접근한다. 기존 로그인·세션 CSRF·계정 소유권 검사를 사용한다.
- 데이터 구성: 가격·기술적 지표 / 가격+뉴스 / 가격+재무·공시 / 가격+뉴스+재무. 길이: 짧음 2,000 / 중간 6,000 / 김 12,000 자료 토큰. 12개 조합 중 원하는 셀을 선택한다.
- 공통 조건: 실제 종목 1~5개, 초기자금 1만~100억원, 완료된 과거 28일~3년, 시작일부터 주 1회 또는 월 1회 판단, 조건별 1~3회 반복. 월별 날짜는 시작일을 따르되 짧은 달은 말일로 조정한다. 추가 납입·공매도·레버리지는 사용하지 않는다.
- 실행 전 호출량을 확인하며 최대 240개 판단 요청까지 허용한다. 조건 변경 시 호출량을 다시 확인해야 한다. 모델은 기존 `gpt-5.4`, 판단당 단일 에이전트 1회, reasoning low, 출력 상한 4,096으로 고정한다. 다중 에이전트 토론 비교는 이번 버전의 범위가 아니다.
- 결과: 데이터×길이 히트맵(수익률·MDD·샤프·완료 반복 API 비용 합계·AI 처리 시간 평균), 최대 3개 조합의 반복별 누적수익률, 상태·비용·자료 토큰 범위 표, 실제 입력·출처·입력 해시·판단 근거·거래·조정 생략 기록, 전체 JSON 다운로드. 자료 상세는 펼칠 때 렌더링한다.
- 기준선: 매수 후 보유, 동일 판단일의 동일 비중 조정, SMA60(별도 매 종가 판단). 모든 계산은 공통 엔진이며 SMA의 판단 주기가 다름을 명시한다. 완료 반복만 평균·표본표준편차에 포함하고 1회이면 표준편차를 표시하지 않는다. 미완료·실패·자료 부족 수를 함께 보여 준다.

### 입력 자료·길이 통제

- 가격은 기존 실제 시세/실제 CSV 제공 경로를 재사용한다. 현재 공통 가격 스키마는 수정종가이므로 이번 실험에 거래량은 포함하지 않는다. 판단 전 180일 범위에서 최소 60개 종가를 확보하고 최신 가격·SMA20/60·60관측 수익률·일 변동성 및 추가 가격 기록을 구성한다.
- 뉴스·재무는 0.1B절의 요청형 수집 또는 실제 근거 JSON 파일/텍스트 등록을 사용한다. 필수 필드: `symbol`, `type` (`news`/`fundamentals`), `publishedAt` (시간대 있는 실제 공개 시각), `url` (HTTPS), `text` (발췌문). 회계 기간 말일을 공개 시각으로 대신하지 않는다. 출처 URL은 표시용이며 서버가 열거나 진위를 검증하지 않는다.
- 자료는 최대 1,000개, 항목당 30,000자, 본문 합계 2MB, 브라우저 파일 3MB로 제한한다. 동일 자료를 중복 제거한다. 각 판단일 UTC 00:00까지 공개된 최근 180일 자료만 전달한다. 선택 데이터 유형별로 모든 종목의 필수 자료가 필요하며 한 판단일이라도 부족하면 해당 조합을 호출 전에 자료 부족으로 기록한다. 현재 재무를 과거 데이터로 대체하지 않는다.
- 동일 데이터 조건에서 짧은 입력은 긴 입력의 앞부분이다. 핵심 자료를 먼저 고정하고 정해진 순서로 추가 원문 조각/가격 기록을 붙인다. 별도 AI 요약·임의 채움·길이에 따른 날짜 범위 변경을 하지 않는다. 필수 자료가 예산을 초과해도 자료 부족으로 기록한다.
- `tiktoken`의 `o200k_base`로 실제 제공처에 전달하는 자료 JSON 직렬화의 토큰 수를 계산한다. 고정 지시문과 구조화 응답 스키마는 자료 예산에서 제외되며 전체 제공처 입력 토큰은 별도로 기록한다. 입력 길이가 바뀌어도 응답 스키마를 늘리지 않는다. 자료가 적으면 실제 길이가 예산보다 작고 여러 길이 조건의 입력이 같을 수 있다. 동일 상한이 동일한 실측 입력량을 보장하지 않는다.
- 에이전트는 매번 해당 시점 자료로 정수 백분율 목표 배분과 `__CASH__`, 근거 ID, 한국어 설명을 반환한다. 허용 종목·정수 범위·합계 100·실제 전달한 근거 ID를 서버에서도 검증한다. 이전 대화·다른 조합 결과·현재 보유 계좌 상태를 전달하지 않는 독립 판단이다.

### 공통 엔진·저장·중단 계약

- `backtest_engine.py` 버전 `unified-1.1`에 `decisions` 전략을 추가했다. 판단일별 비중 합계 0~1을 허용하고 나머지는 현금으로 둔다. 신호 이후 종가, 매도 후 후속 매수, 진행 중 주문이 있거나 남은 체결 기회가 부족한 경우 조정 생략을 기록한다. USD 매도대금은 기존처럼 달러 현금으로 유지하므로 환위험이 남는다. 기존 전략 계산은 유지한다.
- 실험 ID·모델·프롬프트 버전·엔진 버전·토크나이저·생성 설정·원본 데이터 해시·입력 자료·사용량을 저장한다. 최초 시세/환율 스냅샷은 소유자별 `experiment_snapshots`에 별도로 저장하고 이어가기에서 새 시세로 교체하지 않는다. 기존 `research_runs`에 판단 직전/직후와 조합 완료 시 결과를 체크포인트로 저장한다.
- `POST /api/recommend`의 `kind=experiment`로 실행하고 기존 작업 폴링/소유자별 저장 조회를 사용한다. `POST /api/experiment/estimate`는 유료 호출 없이 호출량을 계산한다. `POST /api/experiment/stop`은 소유자를 검증해 중단 요청을 남기며 진행 중인 요청 완료 후 중단한다.
- 이어가기는 `kind=experiment`, `resumeId`로 명시적으로 실행한다. 완료된 판단은 재사용하고 실패한 조합은 다시 호출하지 않는다. 서버 중단 등으로 `in_flight` 상태가 남았으면 응답 확인 불가로 제외하여 중복 과금을 피한다. 모델/프롬프트/엔진/실험 버전이 다르면 이어가기를 거절한다. 유효하지 않은 AI 결과를 규칙 기반 성과로 대체하지 않는다.
- 반복마다 조건 실행 순서를 순환하되 이는 통계적 무작위 배정이 아니다. 원천 데이터 스냅샷은 공통이고 각 판단 호출의 대화·상태는 독립이다.
- API 비용은 사용자가 선택 입력한 백만 토큰당 입력/캐시/출력 USD 단가와 제공처 사용량으로 계산한다. 추론 토큰은 출력 토큰에 포함되어 중복 합산하지 않는다. 단가나 사용량이 없으면 미산정이며 실패·응답 미수신 사용량이 불확실하면 전체 비용을 확정하지 않는다. 거래·환전 비용과 별도로 표시한다. 공식 최신 가격을 자동 조회하거나 비용 상한을 보장하지 않는다.

### 검증·범위 제한

- 프로젝트 가상환경에서 총 171개 자동 테스트 통과. 신규 19개는 조합·호출 한도, 공개 시각·자료 형식, 실제 직렬화 토큰 예산, 길이별 입력 포함관계, 유형별 자료 분리, 미래 정보 차단, 전체 실행·저장·소유권, 실패/중단/응답 미확인 재개, 스냅샷 고정, 반복 통계, 비용, 엔진 체결, 인증 및 화면 자원을 검증한다.
- 격리 테스트 서버에서 브라우저 종목 선택→호출량 확인→실험 실행→히트맵/차트/자료 부족 표시→지표 변경→새로고침 저장 복원 흐름을 확인했다. 브라우저 콘솔 오류 없음. 가격·AI·계정은 테스트 대역이며 운영 경로의 실제 외부 시세·유료 AI 생성 성공을 검증한 것은 아니다. 운영 코드에 샘플 모드를 추가하지 않았다.
- Python/JavaScript 구문·문서/소스 변경 검사 및 독립 HTML 미리보기 재생성 완료. `requirements.txt`에 `tiktoken>=0.7,<1`을 추가했고 현재 가상환경에 설치했다. 새 설치 환경은 최초 토크나이저 다운로드 연결이 필요하다.
- 이 결과는 과거 조건별 비교이며 통계적 유의성 검정·별도 최종 홀드아웃·앞으로의 모의투자는 미구현이다. LLM 학습 지식의 과거 사건 노출, 현재 상장 종목 선택, 사용자 사후 기간 선택 편향은 남는다. 포트폴리오 AI 진단은 별도 후속 기능이다.

## 0.1 백테스팅 프레임워크 통합 (1.25 · 2026-12-11)

### 구현 범위

`/backtest`, `/research`, `/strategy-compare`, `/rule-strategies`의 신규 계산은 모두 `backtest_engine.py`의 동일 이벤트 기반 엔진을 사용한다. 자유 A/B의 `engine.py`는 입력 검증·전략/일정 변환 어댑터이며, `research_engine.py`는 기존 import 호환용 재노출만 남긴다. 네 투자방식 비교의 자산·납입 회차별 부분 시뮬레이션과 별도 지표 계산은 제거하고, 방식별 단일 계좌로 계산한다. AI 후보 선택·추천·룰베이스의 선택/평가 구간 분리는 유지한다.

### 공통 계산 계약

- 원화 평가, KRW/USD 현금, 수정종가 기반 가상 소수단위, UTC 자정 평가, 달력일 365 연환산을 공통으로 사용한다. 배당은 수정가격에 포함되어 별도로 더하지 않는다.
- 매수·매도는 신호 시각보다 엄격히 늦은 실제 종가에서만 체결한다. 리밸런싱 매수는 모든 관련 매도가 완료된 시각보다 늦은 종가를 사용한다. 미래 자료로 신호를 생성하지 않는다.
- 명시적 `schedule`의 `date`, `deposit`, `initialPurchase`로 외부 납입과 초기 목돈 집행을 분리한다. 초기 납입은 이미 시작 자금에 포함되므로 중복 가산하지 않는다. 추가 납입은 해당 자정 평가 직전에 반영하고, 매수는 이후 체결한다. 미집행 목돈은 원화 현금으로 유지하고 주문 예산·리밸런싱에서 보호한다.
- `profit=final−contributed`, `simpleReturn=profit/contributed`; `r_t=(V_t−C_t)/V_(t−1)−1`, `nav=∏(1+r_t)`. `return`/`twr`, CAGR, MDD, 변동성, 샤프, 월별 수익률은 이 공통 NAV에서 계산한다. 납입금은 수익 또는 낙폭 회복으로 처리하지 않는다. 추가 납입이 없으면 기존 총수익률과 동일하다.
- `tradeCost`, `fxCost`, 합산 `cost`, 거래 내역, 최종 보유량, 현금, `contributed`, `flow`, `reserved`를 동일 결과 형식에 기록한다. 샤프는 일별 무위험 수익률을 차감하며 변동성 0이면 null이다.
- 거래비용 설정은 각 화면의 기존 값을 유지한다. 화면별 날짜·비용·자산·규칙까지 동일할 때만 결과가 같다는 뜻이며, 엔진 통합 자체가 서로 다른 전략의 조건을 같게 바꾸지는 않는다.
- 슬리피지·세금·현금 이자·결제 지연은 이번 단계에서 추가하지 않았다. 가격/환율의 양수·유한 값·중복 시각과 비중·일정의 유효성을 검사하며 입력 데이터를 정렬하되 원본은 수정하지 않는다.

### 기존 기능 호환·변경점

- 자유 A/B 분할매수: 시작일 및 다음 달부터 매월 1일, 사용자가 정한 회차 수. 분기 조정은 1·4·7·10월에 진행하며 미완료 매수가 있으면 보류한다. 마지막 분할매수 체결 기회가 없으면 기존처럼 오류로 안내한다.
- 네 투자방식 비교: 시작일과 같은 월중 날짜, 짧은 달은 말일. 추가 납입은 다음 달부터 시작한다. 종료 전 체결 기회가 없는 마지막 배정금은 현금으로 남긴다.
- 기존 자유 A/B의 분할매수·분기 조정에서 매수 대기액을 원화 가용액 계산에 중복 제한해 일부 자금이 남을 수 있었던 경로를 공통 예산 계산으로 수정했다. 해당 조합을 재실행하면 이전 버전과 수치가 달라질 수 있다.
- 저장 결과를 소급 재계산하거나 DB를 마이그레이션하지 않는다. 새 전략 결과마다 `engine.version=unified-1.0`, 기간·비중·전략 파라미터·비용·평가/체결 규칙·데이터 버전을 기록한다. 메타데이터 없는 기존 저장 분석은 기존 표시 방식으로 계속 읽는다.
- 현재 HTML 미리보기에서는 이미 로컬 서버 실행이 필요하다. 중복 계산을 방지하기 위해 사용되지 않던 `static/offline.js` 브라우저 계산기도 제거하고 로컬 서버 접속 안내만 남긴다. `/backtest`의 실제 CSV 업로드·서버 계산은 유지한다.
- 입력 데이터 종류·컨텍스트 길이 실험과 포트폴리오 AI 진단은 아직 구현하지 않았다. 이번 범위는 공통 계산 기반 통합이다.

### 인수 기준·검증 결과

- 동일 종목·기간·자금·비용·매수 일정의 자유 A/B, 연구실, 네 투자방식 비교는 거래와 핵심 지표가 일치한다.
- 추가 납입의 TWR/MDD 보정, 월말·월중 일정, 미체결 현금, KRW/USD 비용·자산 보존, 분기 조정의 예약금 보호, 같은 시각 매도대금 재사용 금지, 미래 가격 변경 시 과거 결과 불변을 자동 검증했다.
- 프로젝트 `.venv`에서 총 152개 자동 테스트 모두 통과(기존 136개 및 신규 통합 회귀 16개). 테스트 가격·모의 AI·격리 DB를 사용했다. 기존 별도 브라우저 엔진 동등성 검사는 중복 엔진 실행 차단 검사로 대체하고, 계산 동등성은 서버의 실제 진입 경로 간 검사로 이전했다.
- 변경 JavaScript 구문 검사 통과. 실제 외부 시세·유료 AI·브라우저 렌더링은 이번 변경에서 재검증하지 않았다. 새 코드를 실행하려면 로컬 서버를 재시작해야 한다.
- 이 절이 아래 과거 버전의 별도 엔진·브라우저 계산 설명을 대체한다. 과거 변경 이력은 유지한다.

## 0. 서비스 진입·계정 (1.24)

홈에서는 AI 투자전략·룰베이스 전략·백테스트·AI 종목 분석으로 이동한다. 투자성향 설문, 점수, 결과, 재검사, 검사 이력과 가져오기 기능은 삭제했다. `/risk-test`, `/risk-result`, `/risk-model.js`, `/api/account/risk`는 404를 반환한다.

AI 전략과 룰베이스 전략은 로그인만으로 이용할 수 있으며 검사 이력을 조회하거나 요구하지 않는다. 마이페이지는 계정 정보·로그아웃·저장된 분석을 제공한다. 구글 로그인, 세션 인증, CSRF 및 계정별 분석 소유권 검사는 유지한다. 로그인 성공 시 홈으로 이동한다.

AI 후보는 투자 목적·투자금·기간·자산 조건과 과거 지표를 사용해 선택한다. 기본 후보 순위 가중치는 수익 35%·낙폭 30%·변동성 25%·비용 10%이며 투자 목적에 따라 조정한다. 검사 점수와 계정별 낙폭 필터, 성향 초과 경고는 사용하지 않는다. 연구실에서 사용자가 직접 지정하는 과거 낙폭 필터는 별개의 비교 조건으로 유지한다.

기존 저장 분석은 다시 열 수 있다. 기존 DB의 과거 검사 행과 분석 원문은 이번 UI·기능 삭제 과정에서 소급 파기하지 않으며 조회·저장·추천 입력으로 사용하지 않는다. 새 계정 DB는 검사 테이블을 생성하지 않는다. 기존 분석 원문에 포함된 과거 AI 설명은 다시 생성하지 않는다.

### 인수 기준·검증

- 검사 이력이 없는 로그인 계정에서 AI·룰베이스 전략 분석이 실행된다.
- 홈·모든 상단 메뉴·마이페이지·전략 입력/결과에 검사 링크, 성향 점수, 검사 필수 안내가 없다.
- 신규 분석 결과는 성향 점수나 검사 ID를 저장하지 않는다. 이전 클라이언트의 검사 ID 입력은 분석에 사용하지 않는다.
- 자동 테스트 136개 통과. 브라우저에서 검사 이력 없는 계정의 AI 전략 입력→로딩→별도 결과→마이페이지 저장 이력→홈 흐름과 오류 없음 확인. 가격·AI는 테스트 대역을 사용했으며 실제 제공처 호출은 이번 변경의 검증 범위가 아니다.
- 이 절이 아래 이전 버전 설명 중 검사·성향 관련 계약을 대체한다. 변경 이력은 과거 사실로 보존한다.

## 0.2 Finvestige 브랜드·공통 디자인 (2026-12-07)

- 서비스 표시명을 **Finvestige**로 변경했다. Fintech와 Investment의 조합으로, 최신 핀테크 기술을 활용한 믿을 수 있는 투자 서비스를 지향한다. 랜딩 소개·헤더·푸터·페이지 제목·마이페이지에 적용한다.
- 구글 로그인 성공 후 `/` 랜딩페이지로 이동한다. 마이페이지는 상단 메뉴로 접근한다. 로그인·검사 저장·분석 소유권과 금융 계산 규칙은 유지한다.
- `/research` 투자 전략과 `/backtest` 백테스트를 랜딩페이지의 흰색·파란색, 같은 로고·상단 탐색, 글꼴·버튼·카드·입력 스타일로 통일했다. 고정 사이드바 대신 페이지 상단의 도구 모음을 사용하며 기존 조작 ID·기능을 유지한다.
- `static/theme.css`는 랜딩에서 추출한 공통 색상·타이포그래피·헤더·버튼을 제공한다. `static/investment.css`는 투자 도구의 카드·폼·결과·모바일 배치를 제공한다. 향후 페이지는 이를 재사용하도록 `AGENTS.md`에 명시했다.
- 기존 사용자 기록을 유지하기 위해 DB·localStorage·JS 인터페이스와 기존 문서/미리보기 파일명은 변경하지 않는다. 문서 파일명에 남은 FolioLab은 호환성 목적이다.
- **확인:** 기존 자동 테스트 96개 통과, JS 구문·공유 CSS/로고 연결·중복 HTML ID 검사. 실제 브라우저의 시각적 렌더링과 실제 Google 로그인 이후 이동은 이번 변경에서 확인하지 않았다. 1.5의 클라이언트 ID 미설정 설명은 당시 기록이며 이후 설정값·패키지 인식은 확인했다.

## 0.3 투자 목적 기반 네 가지 투자방식 비교 (2026-12-08)

기존 0~0.2절의 ‘4전략 미구현’은 당시 상태다. 이번 버전에서 `/strategy-compare`에 단일·분산 × 일시금·적립식 비교를 구현했다. `/ai-strategy`는 성향 확인 후 이 페이지로 연결한다. 기존 `/research`의 세 전략 분석은 별도로 유지한다.

- **입력:** 로그인 계정의 저장된 성향, 초기자금, 월 추가 납입액, 투자 목적(성장/균형/손실 관리), 과거 평가 시작·종료일, 후보 자산 2~5개, AI/규칙 기반 실행. 비회원은 로그인, 검사 없는 계정은 검사·비회원 기록 가져오기 안내. 필수 지출 부족 응답은 서버에서도 차단한다.
- **기간·후보:** 완료된 과거 구간 90일~3년. 평가 시작 직전 1년으로 후보를 선택한다. 사용자 입력 종목 안에서 단일 후보, 전체 동일 비중 및 한 자산 60%·나머지 균등 분산 후보를 생성한다. 모든 시장 종목을 자동 탐색하는 추천은 아니다.
- **선택:** 성향의 손실 응답을 선택 구간 MDD 필터로 사용한다. 기존 성향별 CAGR/MDD/변동성/비용 순위 가중치를 적용하고 성장 목적은 CAGR, 손실 관리 목적은 MDD에 0.15 가중치를 추가 후 정규화한다. 필터를 만족하는 단일·분산 후보가 모두 있어야 실행한다. 미래 손실 한도를 보장하지 않는다.
- **AI:** 사용자가 유료 AI 실행을 선택하면 기존 GPT-5.4 구조화 출력 연결로 단일/분산 후보 ID를 각 1개 선택한다. 수익률·비중·종목을 자유 생성하지 않는다. 선택 구간 데이터만 전달하고 평가 구간은 물리적으로 잘라낸다. 자동 재호출 없이 실패하면 규칙 기반 결과라고 명시한다. 규칙 기반 모드는 AI를 호출하지 않는다.
- **동일 조건:** 네 방식 모두 같은 초기자금·추가 납입 일정이다. 일시금은 초기자금을 첫 거래 가능 종가에 매수한다. 적립식은 초기자금을 평가 기간의 월별 날짜 수로 균등 배분하고 남은 목돈은 무이자 현금으로 보유한다. 월 추가 납입은 시작 다음 달부터 네 방식 모두 즉시 투자한다. 따라서 추가 납입을 포함한 ‘일시금’은 초기 목돈의 집행 방식 명칭이다. 단일/분산 구성은 두 투자방식에서 동일하게 유지한다.
- **체결:** 시작일과 같은 월중 날짜를 기준으로 매월 배정하며 짧은 달은 말일을 쓴다. 해당일 평가 시점 이후 각 자산의 다음 실제 종가에서 매수한다. 기간 종료 전 체결 기회가 없으면 현금으로 남긴다. 가상 소수단위, 수정종가, 미국 자산 원화 환산, 리밸런싱·매도 없음. 매수 수수료 국내 0.015%·미국 0.05%, 원화→달러 환전비용 0.1%. 세금·슬리피지·현금 이자 제외.
- **표시:** 원금·최종자산·손익·원금 대비 손익률·시간가중수익률(TWR)·연환산 TWR·MDD·변동성·샤프·비용, 원화 총자산 추이, 구성 비중·선택 구간 점수/지표·월 납입/초기자금 매수 계획·데이터 출처. 미래 기대수익률로 표현하지 않는다. 총자산 차트에는 추가 납입 효과가 포함된다고 안내한다.
- **계산식:** 손익 = 최종자산 − 누적 납입. 일별 `r_t=(V_t−C_t)/V_(t−1)−1`로 평가 시점 납입을 차감한다. `TWR=∏(1+r_t)−1`. 낙폭은 이 누적지수의 고점 대비 하락률이다. 변동성은 일별 표본표준편차×√365, 샤프는 무위험 0% 기준 일평균/표준편차×√365이며 분산 0이면 계산 불가다. 연환산 TWR은 `(1+TWR)^(365/일수)−1`이다.
- **저장:** 기존 인증된 `/api/recommend`의 `kind=four` 요청을 `four_strategies.py`로 분기한다. 서버가 계정별 성향 원본을 조회해 재계산하며 브라우저가 제출한 risk 점수는 사용하지 않는다. 작업·분석 소유권은 기존 검사를 사용한다. `research_runs.owner_id`에 결과를 저장하고 마이페이지에서는 전용 결과 경로로 연다. 진행 작업 ID는 계정별 sessionStorage에 저장해 새로고침 후 조회한다. 포트폴리오 1개를 대표 선택하는 기능은 후속이다.
- **UI:** `four.html`, `four.js`와 기존 `theme.css`·`investment.css`를 사용한다. 파일 미리보기에서는 실제 분석을 실행하지 않는다. 기존 투자성향→AI 연결 테스트의 목적지를 새 경로로 갱신했다.
- **검증:** 105개 자동 테스트 통과. 월말 일정, 납입 원금 보존, 납입을 수익으로 오인하지 않는 TWR, 상승 경로의 방식 차이, 수수료·환전비용, 마지막 미체결 현금, AI 허용 후보 검증·명시적 실패 상태, 계정 소유권, 평가 가격 변경 시 선택 결과 불변을 검증했다. 실제 외부 가격 조회·유료 OpenAI 호출·브라우저 렌더링은 이번 작업에서 확인하지 않았다.

## 0.4 로그인 실행 환경 수정 (2026-12-08)

프로젝트 `.venv`에는 구글 로그인 패키지가 있지만 기본 Python에는 없어 직접 `python3 server.py`로 실행할 때 로그인 불가 안내가 반복되는 환경 차이를 확인했다. 이제 서버 직접 실행도 프로젝트 `.venv/bin/python`이 존재하면 그 환경으로 자동 전환하며 인수를 보존한다. 서버 모듈을 테스트에서 import할 때는 전환하지 않는다. 로그인 준비 상태는 패키지 경로 존재 여부 대신 실제 Google 토큰 검증 모듈과 requests 전송 모듈 import로 검사한다. 실행 환경에 패키지가 없으면 서버 시작 단계에서 설치 안내를 출력하고 종료한다.

`python3 server.py --help`로 자동 전환·인수 전달을 확인했고 기존 105개 테스트를 실행했다. 실제 구글 로그인은 이번 수정에서 재확인하지 않았다. 이미 실행 중인 이전 서버는 종료 후 다시 시작해야 한다. 투자 계산·저장 데이터 계약은 변경하지 않았다.

## 0.5 룰베이스 매매·배분 전략 4개 추가 (2026-12-08)

기존 단일·분산 × 일시금·적립식과 별도로 `/rule-strategies`에서 다음 고정 규칙을 비교한다. AI 진입 안내·네 방식 비교·기존 연구실에서 링크로 접근한다. 같은 자산 2~5개·초기 목돈·과거 90일~3년·비용을 적용한다. 월 추가 납입은 이 화면에서 지원하지 않으며 서버도 0 이외 요청을 거절한다. 기존 네 투자방식과 세 전략 연구실은 유지한다.

| 규칙 | 관측·판단 | 실행 |
| --- | --- | --- |
| 정기 리밸런싱 | 시작 및 매월 1일 UTC 00:00에 목표 1/N | 초과 비중 매도 후 부족 비중 매수 |
| 이동평균 추세 | 현지 통화 60개 종가 평균과 최신 종가 비교 | 높으면 자산별 초기 배정금·매도대금으로 매수, 낮으면 매도, 같으면 유지 |
| 모멘텀 | 시작 및 매월 1일, `P_t/P_(t−63)−1` | 가장 높은 자산 1개, 최고값이 0 이하이면 현금; 동률은 코드순 |
| 변동성 역수 배분 | 시작 및 매월 1일, 최근 60개 현지 통화 단순 수익률의 표본표준편차 σ | `w_i=(1/max(σ_i,0.0001))/Σ(1/max(σ_j,0.0001))`; 월별 조정 |

- 표본 변동성의 0 나눗셈 방지를 위해 일 0.01% 하한을 적용한다. 상관계수를 고려한 리스크 패리티 최적화가 아니다. 초기 준비 종가는 SMA 60개, 모멘텀 64개, 역변동성 61개가 필요하며 부족하면 중단한다. 최대 420일 전부터 실제 데이터를 요청한다.
- 신호는 이미 관측된 가격만 사용한다. 신호 이후 다음 실제 종가에서 체결하며, 조정 매수는 매도 완료 시각보다 늦은 종가를 사용한다. 진행 중 조정이 있으면 새 월별 신호를 중복 생성하지 않는다. 종료 전 매도·매수 기회가 부족하면 조정을 생략하고 근거 기록을 남긴다.
- 각 시장 거래일이 달라 관측 종가 날짜와 실제 체결일은 다를 수 있다. 종목별 현지 통화로 신호를 계산하고 결과는 원화 평가한다. 미국 자산 매도대금은 달러 현금으로 보유해 환율에 노출된다. 현금은 원금보장 또는 환위험 제거를 뜻하지 않는다.
- 비용은 국내 매매 0.015%, 미국 매매 0.05%, 실제 환전 시 0.1%. 수정종가·가상 소수단위·현금 이자 0. 세금·슬리피지·결제 지연 제외. 수익률·CAGR·MDD·달력일 변동성·무위험 0% 샤프는 기존 엔진과 동일 계산식이다.
- 투자성향은 계정 원본에서 확인한다. 필수 지출 부족 응답은 실행을 차단하며 낙폭 응답 기준은 결과별 경고에 사용한다. 이 화면은 네 전략을 성향에 맞는 추천으로 단정하지 않으며 고정 규칙을 모두 비교한다. 파라미터 최적화·AI 호출·평가 구간을 이용한 최적 전략 선정은 없다.
- 결과는 공통 디자인의 차트·지표 비교표·전략별 규칙·최종 자산과 현금 비중·판단 시각/지표/목표 비중·거래 내역을 제공한다. 신호와 거래는 처음 200개 표시하고 전체 JSON 다운로드를 제공한다. 원천 데이터 출처·계산 한계도 표시한다.
- `rule_strategies.py`가 `research_engine.py`의 기존 SMA와 신규 monthly/momentum/inverse_vol 규칙을 사용한다. `/api/recommend`의 `kind=rules` 분기로 실행하며 기존 세션·CSRF·작업 소유권 검사를 재사용한다. 결과는 계정 소유자와 함께 기존 연구 DB에 저장하고 마이페이지에서 전용 경로로 재열람한다. 기존 분석 목록은 다른 결과 스키마를 혼합 렌더링하지 않는다.
- `static/rules.html`, `static/rules.js`는 `theme.css`와 `investment.css`를 재사용한다. 비회원·미검사 계정은 로그인/검사 안내를 받는다. 실행 작업 ID는 계정별 sessionStorage에 보관한다.
- **검증:** 자동 테스트 114개 통과. 월별 시점, 신호 이후 체결, 매도 뒤 매수, 비용 보존, 현금 음수 방지, 음수 모멘텀 현금 유지·동률, 역변동성 배분·하한, 준비 데이터 부족, 미래 가격 변경 시 과거 신호·거래 불변, 계정별 저장·소유권, AI 미호출을 검증했다. 실제 외부 시세와 브라우저 시각 검증은 이번 작업에서 하지 않았다.

화면 개선(1.15): 실행 옵션의 유료 API 표현을 제거하고 홈·투자방식 비교·연구실의 룰베이스 진입 버튼을 강조했다. API 실행 동작과 계산 규칙은 변경하지 않았다.

## 0.6 AI 투자전략 분석회의·백테스트 해설 검증 (2026-12-09)

이 절은 현재 추가 구현의 계약이다. 이전 절의 AI 호출 횟수·설명 범위는 해당 기능의 기존 기록이며 아래 선택 기능을 켜면 추가 호출이 발생한다. TradingAgents 패키지를 설치한 것이 아니라 기존 OpenAI 연결 위에 역할별 독립 호출·결과 전달 구조를 구현했다.

- **분석회의 진입:** `/strategy-compare`의 실행 방식에서 `AI 투자전략 분석회의`를 선택한다. 기존 규칙 기반·단일 AI 후보 선택은 유지한다. 로그인·저장 성향과 기존 적격 후보 조건을 그대로 적용한다.
- **역할·흐름:** 기업·뉴스 → 시장·정량 → 전략 설계 → 위험 검토 → 최종 설명. 각 호출은 별도 역할과 구조화 출력 계약을 갖고 앞선 보고서를 받는다. 전략 설계가 단일·분산 후보를 제안하고 위험 검토가 적격 후보 내에서 유지 또는 수정한다. 최종 단계는 네 방식(단일/분산 × 일시금/적립식)의 장점·주의점·적합한 조건을 각각 작성한다. 중복·누락된 방식은 거절한다.
- **기업·뉴스 자료:** 사용자가 종목·제목·HTTPS 원문 URL·발행일·발췌문을 최대 5개 입력한다. 발행일은 평가 시작일보다 앞서야 한다. 자료가 없으면 기업·뉴스 역할은 `자료 부족`으로 표시하고 API를 호출하지 않는다. 자동 뉴스·공시 수집, URL 내용 확인, 발행일의 진위 검증은 미구현이다. 사용자 자료의 사실성을 검증한 것처럼 표시하지 않는다.
- **정량 근거:** 선택 구간의 후보 수익·낙폭·변동성·비용과 현지 통화 종가 수익률의 공통 거래일 상관관계를 사용한다. 공통 표본 20개 미만 또는 분산 0인 상관계수는 null이다. 서로 다른 시장의 마감시각·통화 효과로 원화 포트폴리오 위험과 동일하지 않음을 표시한다.
- **시간 분리:** 선택 구간 가격만 전달하고 평가 결과는 회의에 전달하지 않는다. 위험 검토 후 후보를 고정하고 선택 해시를 저장한 뒤 평가한다. 날짜 제한으로 현재 뉴스가 과거 선택에 직접 들어오는 경로를 차단하지만 LLM 학습 지식의 시간 누출과 사용자 사후 선택 편향까지 제거한 것은 아니다.
- **기본 백테스트 해설·검증:** `/strategy-compare`, `/rule-strategies`, `/research`, `/backtest`의 새 계산 결과에 같은 검증 패널을 제공한다. 평가 날짜, 납입원금, 손익·차트 대조, 거래내역 비용 합계, 선택·평가 기간을 점검한다. 4방식은 외부 납입 일정과 일시금·적립식의 구성 일치도 확인한다. 검증 불일치 시 우열 강조·유료 해설을 보류한다. 검증 통과는 데이터 완전성·미래 수익 보장이 아니다.
- **선택형 AI 교차 검토:** 로그인 분석 화면 3곳에서 `AI 백테스트 해설·검증 추가`를 체크하면 성과 분석 → 비교 조건 검토 → 설명 수정의 3개 역할이 계산 결과와 검증 항목을 교차 검토한다. 비회원 자유 A/B 화면은 계산 기반 해설만 제공하며 유료 검토 화면으로 연결한다. 모든 금액·수익률·차트는 기존 계산 엔진의 값이다.
- **근거·한계 표시:** 에이전트의 근거 ID·후보·출력 구조는 서버에서 검증하며 설명은 일반 텍스트로 이스케이프한다. 기업·뉴스 소견은 제공한 자료 ID만 인용한다. 계산 항목과 원문을 펼쳐 볼 수 있다. 근거 ID가 유효하다는 사실만으로 자연어 문장이 참이라고 보장하지 않는다. 성과 차이의 요인별 분해·시작일 민감도 재실험은 이번 범위에 없다.
- **호출·장애:** 회의 최대 5회(자료 없으면 4회), 교차 검토 최대 3회. 회의와 교차 검토를 모두 켜면 최대 8회다. 각 단계는 최대 90초·출력/추론 합계 4,096토큰이고 자동 재시도하지 않는다. 회의 실패 시 전체 선택을 규칙 기반 후보로 되돌리고 미실행 역할을 표시한다. 앞선 AI 실패 후 추가 유료 검토는 건너뛴다. 교차 검토만 실패하면 계산 결과와 기본 검증을 보존한다.
- **전송·저장:** 성향, 목적, 후보 구성·선택 지표, 입력 자료, 평가 요약과 검증 항목을 선택한 기능에 따라 OpenAI에 전송한다. 전체 가격 시계열·로그인 토큰·API 키는 전송 payload에 넣지 않는다. 완료된 회의·수정 전후 선택·근거·해설·사용량은 기존 계정별 분석 기록에 함께 저장한다. 재열람은 새 AI 호출 없이 저장 결과를 표시한다. 이전 결과에 보고서가 없으면 재분석 안내를 표시한다. 자유 A/B는 기존처럼 구성을 저장하며 서버에 계정별 분석을 저장하지 않는다.
- **검증 상태:** 전체 자동 테스트 133개와 변경 JavaScript 구문 검사를 통과했다. 모의 AI·격리 DB·테스트 가격으로 협업, 후보/근거 거절, 시간 분리, 실패 처리, 계정별 저장을 자동 검증했다. 격리 브라우저에서 회의 실행·자료 부족/입력 자료 분기·위험 검토 변경·교차 검토·새로고침 복원·네 방식 장단점·자유 A/B 검증 패널을 확인했다. 실제 외부 시세와 유료 OpenAI 생성 성공은 이번 작업에서 검증하지 않았다. 테스트 자료는 제품 가격 캐시나 사용자 분석 DB에 저장하지 않았다.

### 추가 파일·API 계약

| 항목 | 계약 |
| --- | --- |
| `investment_agents.py` | 5개 역할, 입력 자료 검증, 상관관계 계산, 후보/근거/형식 검증, 선택 고정 |
| `backtest_review.py` | 계산 기반 조건 감사와 선택형 3단계 AI 교차 검토 |
| `static/analysis-reports.js`, `.css` | 공통 보고서·상태·근거·4방식 설명·출처 입력 폼; theme.css/investment.css와 함께 사용 |
| `POST /api/recommend` | 기존 인증·CSRF·작업 소유권 유지. kind=four에서 execution=meeting 추가. 로그인 분석에 reviewAI(boolean, 기본 false) 추가 |
| `researchEvidence` | 배열 최대 5개. symbol, title(200자), url(1500자·HTTPS), publishedAt(ISO 날짜), excerpt(3000자). 외부 URL에 서버 요청하지 않음 |
| 결과 `meeting` | asOf, agents, evidence, proposal, selected, selectionHash, status, message. four 이외/미선택 시 없음 또는 null |
| 결과 `review` | status, checks, facts, highlights, comparisons, ai(agents/status/message). 일반 검사 불일치 status=attention |
| `openai_ai.chat(..., research_report=True)` | 기존 selector와 분리된 근거 보고서 프롬프트, strict JSON schema. 해당 호출에만 최대 출력 4096; 기존 selector는 2048 유지 |

원천 가격→후보 선택→평가 계산의 기존 수식·수수료를 바꾸지 않는다. `review`는 계산값을 읽는 함수이며 결과를 변경하지 않는다. jobs의 agents 단계는 현재 역할을 표시하고 완료 결과를 기존 SQLite owner_id로 저장한다. 페이지 진입·체크박스 선택만으로 호출하지 않고 실행 버튼에서만 유료 작업을 시작한다.

## 1. 시스템 구성

### 1.1 실행 환경

- Python 3.11 이상, HTML·CSS·Vanilla JavaScript.
- Python 표준 라이브러리 HTTP 서버와 SQLite 사용.
- 접속 주소: `http://localhost:8765`. 서버 바인딩은 127.0.0.1을 유지한다.
- 실제 가격 조회 의존성: `yfinance`, `finance-datareader`, `pandas`, `certifi`.
- 사용자용 가상 시세·샘플 체험 없음. `FolioLab.html`은 계산 결과가 없는 화면 미리보기다.
- 현재 주 실행 경로는 로컬 백테스트와 OpenAI API이며, 로컬 LLM 구동은 필수 기능이 아니다.

### 1.2 구성도

```mermaid
flowchart TD
    UI["브라우저 · 설문과 결과"] --> API["Python HTTP API"]
    API --> DATA["가격·환율 데이터 계층"]
    DATA --> SOURCE["외부 제공처 · 실제 CSV"]
    API --> PIPE["후보 생성·선택·평가"]
    PIPE --> ENGINE["백테스트 계산 엔진"]
    PIPE --> AI["OpenAI · 후보와 설명 지표 선택"]
    DATA --> DB["SQLite"]
    PIPE --> DB
```

### 1.3 주요 파일

| 파일 | 책임 |
| --- | --- |
| `server.py` | HTTP 라우팅, 요청 토큰, 비동기 작업, 정적 파일 |
| `recommendations.py` | 입력 검증, 후보 생성·점수, 선택/평가 구간 분리, 결과 저장 |
| `research_engine.py` | 분산·SMA·밴드·기준선의 거래 및 지표 계산 |
| `data_service.py` | 종목 목록 저장·상태, 가격·환율, 캐시, CSV 검증 |
| `catalog_sources.py` | 인증서 검증 HTTPS, 실제 종목 목록 파싱·대체 경로·안전한 오류 분류 |
| `openai_ai.py` | 키 로딩, HTTPS, Responses API, 구조화 응답 검증 |
| `static/index.html`, `research.css`, `app.js` | 주 화면의 입력·진행 상태·결과 |
| `engine.py`, `static/legacy.html`, `legacy.js` | 기존 수동 A/B 비교 |
| `static/offline.js` | 과거 독립 계산 진입에 대한 로컬 서버 안내. 계산 로직 없음 |
| `build_standalone.py` | 계산 결과 없이 UI 미리보기 HTML 생성 |
| `data/market.sqlite3` | 종목·가격 캐시·업로드·분석 결과 |

## 2. 화면 명세

| 화면 ID | 화면 | 주요 요소 | 동작·예외 |
| --- | --- | --- | --- |
| UI-01 | 투자 조건 | 예산, 성향, 계획기간, 우선순위, 낙폭 필터 | 입력 범위 검증 후 다음 단계 |
| UI-02 | 관심 자산 | 필수 자산, 추가 허용, 종목 검색 | 필수/추가 중복 차단, 최종 구성 최대 5개 |
| UI-03 | 분석 설정 | 선택/평가 날짜, 비용, 무위험수익률, 실행 방식 | 미래 날짜·구간 중첩·기간 불일치 거절 |
| UI-04 | 분석 진행 | 데이터→후보→선택→평가→요약 단계 | 실행 중 폼 비활성화, 작업 ID 조회 |
| UI-05 | 결과 | 전략 3개, 기준선, 지표, 차트, 월별 수익률, 거래 | AI 상태·위험 초과·출처·한계 표시 |
| UI-06 | 데이터 관리 | 목록 동기화, CSV 양식·업로드 | 부분 동기화 오류 표시, 교체 확인 필요 |
| UI-07 | OpenAI 설정 | 설정 상태, 연결 확인 | 키는 서버 파일/환경변수에서 읽음 |
| UI-08 | 저장한 분석 | 최근 실제 분석 목록, 다시 열기 | 가상 분석 기록 제외, 재호출 없이 재열람 |
| UI-09 | 후보 감사 | 후보 ID, 유형, 점수, 적격 여부 | 상대 순위 점수이며 성공 확률이 아님 |

UI-05의 수익률은 실제 계좌 실적이 아니라 실제 가격을 이용한 시뮬레이션이다. 수정가격의 소수 단위를 사용하는 계산 가정은 샘플 가격 사용과 구별한다.

## 3. 입력 데이터 계약

`POST /api/recommend`의 입력이다. 브라우저는 숫자 입력 일부를 문자열로 전송할 수 있으며 서버가 수치로 검증한다.

| 필드 | 형식 | 범위·기본값 |
| --- | --- | --- |
| `mode` | 문자열 | `live`만 허용, 생략하면 `live` |
| `execution` | 문자열 | `ai` 또는 `rules`, 기본 `ai` |
| `model` | 문자열 | 저장·실행 모델은 `gpt-5.4`로 고정 |
| `capital` | 수치 | 10,000~1,000,000,000,000원 |
| `risk` | 정수 | 1~5, 기본 3 |
| `horizon` | 수치 | 6·12·36·60개월, 기본 36 |
| `priority` | 문자열 | `balance`, `growth`, `risk`; 기본 `balance` |
| `required` | 문자열 배열 | 필수 종목 1~5개 |
| `optional` | 문자열 배열 | 추가 후보 0~5개 |
| `allowAdditional` | 불리언 | 추가 후보 사용 시 반드시 `true` |
| `trainStart`, `trainEnd` | 날짜 | 전략 선택 구간, `YYYY-MM-DD` |
| `start`, `end` | 날짜 | 별도 평가 구간, `YYYY-MM-DD` |
| `feeKR` | 수치 | 한국 매매비용 %, 기본 0.015, 범위 0~5 |
| `feeUS` | 수치 | 미국 매매비용 %, 기본 0.05, 범위 0~5 |
| `feeFX` | 수치 | 환전비용 %, 기본 0.1, 범위 0~5 |
| `riskFree` | 수치 | 연 무위험수익률 %, 기본 0, 범위 0~5 |
| `maxDrawdown` | 수치/빈 값 | 미지정은 제한 없음. API 범위 1~100%, UI는 5·10·20·30% 선택 |

비용 기본값은 시뮬레이션 가정이며 실제 증권사의 요율이 아니다. 입력의 퍼센트 값은 계산 전에 100으로 나눈다.

### 3.1 공통 검증

- `trainStart < trainEnd < start < end ≤ 서버의 오늘 날짜`.
- 선택 구간 길이 최소 90일. `end - trainStart ≤ 365×20일`.
- 계획기간을 시작일에 더한 뒤 하루를 뺀 날짜와 평가 종료일의 차이가 최대 3일.
- 필수·추가 목록 내부 및 두 목록 사이 종목 중복 금지.
- 필수와 추가 후보의 고유 종목 수 최소 2개.
- 정규화 시 대문자화·앞뒤 공백 제거. 숫자 6자리는 기본 `.KS`를 붙인다.
- 코스닥은 `.KQ`로 명시하거나 검색 결과에서 해당 시장을 선택한다.
- `DEMO-`로 시작하는 코드는 대소문자 정규화 후 거절한다.

직접 입력 코드의 거래소·자산유형을 모두 권위 있는 종목 마스터와 대조하는 기능은 아직 없다. 현재 `.KS/.KQ` 이외 직접 입력은 미국 시장으로 추정하므로, 지원 대상 밖의 거래소 코드를 미국 자산으로 오인하지 않도록 보완해야 한다.

### 3.2 요청 예시

```json
{
  "mode": "live",
  "execution": "rules",
  "capital": 10000000,
  "risk": 3,
  "horizon": 36,
  "priority": "balance",
  "required": ["005930.KS", "AAPL", "BND", "GLD"],
  "optional": [],
  "allowAdditional": false,
  "trainStart": "2018-01-01",
  "trainEnd": "2022-12-31",
  "start": "2023-01-01",
  "end": "2025-12-31",
  "feeKR": 0.015,
  "feeUS": 0.05,
  "feeFX": 0.1,
  "riskFree": 0,
  "maxDrawdown": ""
}
```

위 요청은 인터페이스 예시다. 해당 종목의 원천 데이터 확보·조정 방식·가용 기간 검증을 통과해야 계산할 수 있다.

## 4. 시장 데이터 명세

### 4.1 데이터 원천과 선택 순서

| 용도 | 현재 코드의 연결 대상 |
| --- | --- |
| 한국 주식 목록 | FinanceDataReader 프로젝트의 공개 KRX 일별 CSV 직접 조회 (`KRX`) |
| 한국 ETF 목록 | 네이버 금융 ETF 목록 직접 조회 (`ETF/KR`, 기존 FDR과 동일 원천) |
| 미국 주식·ETF 목록 | NasdaqTrader의 상장·기타 거래소 심볼 파일 |
| 한국·미국 가격 | yfinance의 일별 `Adj Close` |
| 환율 | yfinance의 `KRW=X`, 일별 `Close` |
| 사용자 제공 가격 | 검증한 실제 데이터 CSV |

가격 선택 순서는 **종목별 업로드 → 유효 캐시 → 외부 조회**다. 외부 조회 중 일반 오류가 발생하고 동일 요청 키의 이전 캐시가 있으면 `stale=true`로 사용한다. 명시적 가격 검증 오류는 이전 캐시로 무조건 대체하지 않는다.

- 캐시 유효기간: 86,400초.
- 캐시 키: `symbol:start:end:total-return-v1`.
- 업로드 키: `upload:{symbol}`. 업로드 데이터는 외부 조회보다 우선한다.
- 데이터 버전: 정렬된 가격 배열의 JSON을 SHA-256으로 해시한 앞 12자리.
- 가격 필드: `ts`(UTC 초), `date`(원천 날짜), `price`(양수).
- 메타데이터: 종목·이름·시장·통화·유형·출처·조정 방식·버전·조회 시각.

과거 캐시에는 유효기간이 있지만 영구 보존·모든 버전의 원천 시계열 재현을 보장하지 않는다. 완료 결과는 별도 저장하므로 이전 계산 결과 자체는 재열람할 수 있다.

### 4.2 목록 검색

- 초기 빠른 선택 목록은 23개다. 전체 지원 목록이라는 뜻은 아니다.
- 부분 이름·코드 검색 결과는 최대 40행이며, 직접 코드 후보가 추가될 수 있다.
- 목록 동기화는 성공한 출처만 갱신하고 실패한 출처의 목록은 유지한다.
- 동기화 응답: `updated`(시도 완료 UTC), `loaded`, `sources`, `errors`, `warnings`, `details`, `status`, `complete=false`, `coverageNote`.
- `status`는 모든 설정 출처 수집 시 `success`, 일부 성공 시 `partial`, 전부 실패 시 `failed`. `complete=false`는 전체 시장 범위 완전성이 검증되지 않았다는 별도 의미다.
- `details[source]`에는 `provider`, `url`, `count`, `warnings`와 한국 주식의 `asOf`를 기록한다. 화면은 최근 시도를 한국 시간으로, 한국 주식 게시 기준일을 별도로 표시한다.
- 미국 출처별 경로: `www.nasdaqtrader.com/dynamic/SymDir/{nasdaqlisted.txt|otherlisted.txt}` → 동일 경로의 `nasdaqtrader.com` → `www.nasdaqtrader.com/dynamic/SymDir/nasdaqtraded.txt`. 통합 파일은 `Listing Exchange=Q`를 NASDAQ, 그 외를 US_OTHER로 나눈다.
- 미국 파일의 필수 열과 `File Creation Time` 끝 표시를 확인한다. 테스트 증권·워런트·유닛·권리를 제외하고, 변환 불가능한 코드는 제외 수를 안내한다. 이름·필수 값이 불완전하면 해당 출처를 갱신하지 않는다.
- 한국 주식은 `https://raw.githubusercontent.com/FinanceData/fdr_krx_data_cache/refs/heads/master/data/listing/krx/YYYY-MM-DD.csv`를 사용한다. 서울 날짜 기준 최근 14일 중 평일을 최신순으로 확인하고 404만 이전 날짜로 진행한다. DNS·SSL·다른 HTTP 오류나 형식 오류는 즉시 해당 출처 실패로 반환한다. 오래된 파일로 무제한 후퇴하지 않는다.
- 한국 ETF는 `https://finance.naver.com/api/sise/etfItemList.nhn`의 `result.etfItemList`를 읽는다. FinanceDataReader 라이브러리의 내부 날짜 조회·무제한 네트워크 대기에 의존하지 않는다.
- 모든 목록 요청은 시스템 CA에 certifi를 추가한 검증 컨텍스트, 요청당 12초, 응답 15MB 제한을 사용한다. UTF-8 및 한국어 CP949 응답을 처리한다. 출처 4개는 병렬 조회하며 무한 재시도하지 않는다.
- 한국 코드는 숫자로 시작하는 영숫자 6자리를 허용한다. KOSPI/STK는 `.KS`, KOSDAQ/KOSDAQ GLOBAL/KSQ는 `.KQ`, ETF는 `.KS`로 매핑한다. KONEX/KNX는 제외 수를 안내하고 알 수 없는 시장은 오류로 처리한다.
- 출처별 검증 완료 목록만 SQLite 트랜잭션에 반영한다. 실패한 출처·가격 캐시·업로드를 보존하며 기존 빠른 선택 종목의 알려진 채권·레버리지 ETF 유형을 유지한다.
- SSL·DNS·HTTP 상태·시간 초과·응답 형식 오류를 안전한 안내로 분류한다. 원본 응답 본문이나 인증정보를 오류 화면에 노출하지 않는다.
- 화면은 미시도·부분 성공·실패·설정 출처 수집 완료를 구분한다. 이전 형식의 동기화 기록도 `errors`와 `sources`로 상태를 추정한다.
- 금 ETF도 공통 코드 조회 경로를 이용한다. 초기 목록에 금 ETF가 없고 직접 코드 조회는 유형 미확인일 수 있다.
- 일반 ETF 목록을 채권·금·레버리지 등으로 완전히 분류하는 기능은 보완 필요다.

### 4.3 가격 조정과 기간 검증

- yfinance 호출은 `interval='1d'`, `auto_adjust=False`, `actions=True`로 구성하고 `Adj Close`를 직접 사용한다.
- 배당·분할 조정가격으로 총수익을 근사하며 배당 현금을 다시 더하지 않는다.
- 서버는 `Adj Close` 필드 존재를 검사하지만 공급처가 실제로 모든 기업행동을 정확히 반영했는지까지 인증하지 않는다.
- 전체 추천 경로는 선택 시작 420일 전부터 가격을 요청하고, 어댑터에서 시작 14일 전·종료 2일 후의 조회 여유를 둔다.
- 선택 시작 이전 200개 이상 관측치를 요구한다. 현재 목록·데이터 검증만으로 거래일 200일의 완전성을 확정하는 것은 아니다.
- 시작 이전·기간 내 가격이 있어야 하며 시작·종료 경계에서 약 7일 이내 가격을 요구한다.
- 기간 내부 관측 시각 간격이 8일을 초과하면 중단한다. 휴장·거래정지·누락을 자동 구별하지 못한다.
- 요청 기간을 임의로 줄여서 정상 분석처럼 반환하지 않는다.

### 4.4 시각과 통화

| 항목 | 계산상 기준 |
| --- | --- |
| 한국 가격 이용 가능 시각 | 현지 정규장 15:30 + 1분 |
| 미국 가격 이용 가능 시각 | 뉴욕 현지 정규장 16:00 + 1분, 시간대 변환 |
| 환율 이용 가능 시각 | 원천 날짜의 다음 UTC 자정 |
| 일별 자산 평가 | UTC 자정 = 한국시간 09:00 |
| 시작 상태 | 평가 시작일 09:00 KST에 초기 현금 보유 |
| 마지막 평가 | 종료일 다음 날 09:00 KST |
| 총자산 기준 | 원화 |

가격과 환율의 시각은 선행정보 사용을 줄이기 위한 일별 모델의 규약이다. 실제 장중 호가·실시간 환전 체결을 재현하지 않으며 조기폐장과 시장별 정확한 거래소 달력은 미구현이다.

### 4.5 CSV

필수 헤더:

```csv
date,symbol,name,market,currency,adjusted_close
```

- 시장/통화: 한국 `KR/KRW`, 미국 `US/USD`, 환율 `KRW=X/FX/KRW`.
- 종목별 최소 2행, 파일 전체 최대 100,000행.
- UI 파일 크기 제한 8,000,000바이트. 서버는 텍스트 길이 8,000,000자와 HTTP 본문 10,000,000바이트 제한을 사용하므로 다중바이트 한글이 많은 파일의 경계는 완전히 동일하지 않다.
- 날짜·가격 파싱, 양수·유한값, 미래 날짜, 종목·날짜 중복, 통화 일관성을 검증한다.
- 모든 행 검증을 통과한 뒤 트랜잭션으로 저장한다.
- 동일 종목 업로드 전체를 교체한다. 사용자가 조정가격과 교체 여부를 확인해야 한다.
- CSV의 조정가격이라는 사실 자체는 사용자 확인에 의존한다. 일반 종가를 조정가격으로 바꾸어 주는 기능은 없다.

## 5. 후보 생성·점수 명세

### 5.1 구성 후보

1. 필수 종목 집합을 기본으로 만든다.
2. 허용된 추가 후보를 붙여 최종 5개 이하의 종목 집합을 최대 5개 만든다.
3. 각 집합에서 동일 비중과 ‘한 종목 60%, 나머지 합계 40% 균등’ 후보를 만든다.
4. 중복 구성을 제거하고 입력 순서를 반영한 앞 6개 구성만 사용한다.
5. 구성마다 분산 1개, SMA 3개, 밴드 3개를 생성한다. 최대 `6×7=42개`다.

ID 규칙은 `A1`, `T1-60`, `B1-3` 형태다. 전역 최적화나 모든 비중 조합 탐색이 아니며, 입력 순서와 후보 수 제한으로 일부 추가 자산 조합이 평가되지 않을 수 있다.

### 5.2 적격성과 점수

선택 구간의 `abs(MDD)`가 입력 낙폭 필터 이내인 후보만 적격이다. 미지정이면 해당 필터를 사용하지 않는다. 유형 하나라도 적격 후보가 없으면 전체 추천을 중단한다.

| 성향 | CAGR | MDD | 변동성 | 총 거래·환전비용 |
| --- | ---: | ---: | ---: | ---: |
| 1 매우 안정적 | 0.10 | 0.45 | 0.35 | 0.10 |
| 2 안정적 | 0.20 | 0.35 | 0.35 | 0.10 |
| 3 보통 | 0.35 | 0.30 | 0.25 | 0.10 |
| 4 공격적 | 0.50 | 0.25 | 0.15 | 0.10 |
| 5 매우 공격적 | 0.65 | 0.20 | 0.10 | 0.05 |

수익 우선은 CAGR 가중치에 0.15를 더한다. 위험 우선은 MDD에 0.10, 변동성에 0.05를 더한다. 이후 합이 1이 되도록 정규화한다.

각 유형의 적격 후보 안에서 CAGR·MDD는 큰 값, 변동성·비용은 작은 값이 높은 순위다. 동률은 같은 중간 순위를 사용하며 가중 순위 합에 100을 곱한다. 이는 후보 간 상대 점수로 성공 확률이나 공인 위험등급이 아니다.

유형별 점수 상위 3개, 총 최대 9개를 AI에 전달한다. 점수 동률 정렬은 후보 ID를 사용한다. 규칙 기반 분석은 각 유형의 최고 점수 후보를 선택한다.

## 6. 백테스트 전략 규칙

### 6.1 공통

- 원화 초기 예산으로 시작하고, 전략별 평가 계좌는 독립적이다.
- 추가 납입·인출 없음. 종료 시 강제 전량 매도 없이 평가한다.
- 수정가격에 대한 소수 단위 매매를 허용한다.
- 미투자 원화·달러 현금을 총자산에 포함하며 현금 이자는 0이다.
- 매수·매도에 시장별 비용을 적용하고, 실제 통화 전환이 발생할 때만 환전비용을 적용한다.
- 실제 결제 지연·슬리피지·세금·최소 주문 단위는 제외한다.
- 신호 발생 시각보다 엄격히 이후인 해당 자산의 다음 관측 종가에서 체결한다.

### 6.2 분산 중심 및 기준선

분산 중심은 선택된 목표 비중대로 일시금 주문 후 보유한다. 중간 리밸런싱은 없다. 기준선 `BASE`는 필수 종목만 동일 비중으로 매수·보유한다. 최초 주문도 시작 시각 이후 거래 가능한 종가에서 체결한다.

### 6.3 SMA 타이밍

자산별 현지 통화 수정가격과 최근 N개 관측가격 평균을 비교한다.

$$SMA_{i,t}^{(N)}=\frac{1}{N}\sum_{k=0}^{N-1}P_{i,t-k},\qquad N\in\{60,120,200\}$$

- 가격 > SMA이고 미보유: 해당 자산에 배정된 현금으로 매수 신호.
- 가격 < SMA이고 보유: 전량 매도 신호.
- 가격 = SMA: 상태 유지.
- 초기 상태도 시작 이전까지 확보된 가격·SMA로 판단한다.
- 자산마다 초기 배정 예산과 매도대금을 별도 현금 계정으로 관리한다.
- 다른 종목의 현금을 끌어오지 않으며 매도 후 달러는 달러 현금으로 남을 수 있다.

매매 조건은 ‘교차 순간만’이 아니라 현재 가격과 SMA의 위치 및 보유 상태를 함께 판단한다.

### 6.4 밴드 리밸런싱

매일 09:00 KST 평가 시 실제 자산 비중을 목표 비중과 비교한다.

$$w_{i,t}=\frac{V_{i,t}}{V_t},\qquad |w_{i,t}-w_i^*|>b,\quad b\in\{0.03,0.05,0.10\}$$

목표 40%, 밴드 5%p이면 35% 미만 또는 45% 초과에서 발동한다. 경계에 정확히 닿으면 발동하지 않는다. 구현에는 부동소수점 오차 허용치가 포함된다.

- 진행 중인 주문·조정이 없을 때만 새 조정을 만든다.
- 초과 자산의 매도를 예약하고 매도가 끝난 후 부족 자산의 매수를 예약한다.
- 매수는 매도 완료보다 늦은 해당 자산의 종가에 체결한다.
- 종료 전 매도와 후속 매수 시점이 확보되지 않으면 새 조정을 시작하지 않는다.
- 목표 현금 비중은 0이지만 비용·시차·환율로 잔여 현금이 발생할 수 있다.
- 조정 횟수는 조정 예약 횟수이며 매매 건수와 다르다.

## 7. 계산 지표

`V_0`는 초기 원화 예산, `V_t`는 일별 평가 자산, `T`는 일별 수익률 관측 개수다. 평가에는 달력일이 포함된다.

| 지표 | 정의 |
| --- | --- |
| 최종 자산 | 마지막 평가 시각의 원화 환산 총자산 |
| 손익 | 최종 자산 − 초기 예산 |
| 총수익률 | `V_T / V_0 − 1` |
| CAGR | `(V_T / V_0)^(365/T) − 1` |
| 일별 수익률 | `r_t = V_t / V_(t−1) − 1` |
| 낙폭 | `DD_t = V_t / max(V_0,…,V_t) − 1` |
| MDD | 일별 낙폭의 최솟값. 음수 또는 0 |
| 연환산 변동성 | 일별 수익률의 표본 표준편차 × √365 |
| 일별 무위험수익률 | `(1 + 연 무위험수익률)^(1/365) − 1` |
| 샤프비율 | `(일별 수익률 평균 − 일별 무위험수익률) / 표본 표준편차 × √365` |
| 총비용 | 거래비용 합계 + 환전비용 합계 |

표준편차가 0에 가까우면 샤프비율은 `null`로 반환한다. 무위험수익률은 샤프 계산에만 사용하며 현금에 이자를 적립하지 않는다. 월별 수익률은 월말에 대응하는 평가값을 이전 월말 값으로 나누어 계산하며, 최초·마지막 월은 부분 기간일 수 있다.

원화 총자산은 다음과 같다.

$$V_t=C_t^{KRW}+FX_tC_t^{USD}+\sum_{i\in KR}q_{i,t}P_{i,t}+FX_t\sum_{i\in US}q_{i,t}P_{i,t}$$

여기서 `q`는 실제 주식 수량과 동일하다고 보장되지 않는 수정가격 기준 소수 단위다. 달력일 연환산을 사용하므로 거래일 252일 기준 도구와 지표가 다를 수 있다.

## 8. 선택·평가 분리와 AI 계약

### 8.1 실행 순서

```mermaid
flowchart TD
    A["입력·실제 데이터 검증"] --> B["선택 구간 후보 계산"]
    B --> C{"유형별 적격 후보 존재?"}
    C -->|아니오| D["조건 부족 오류"]
    C -->|예| E{"AI 사용?"}
    E -->|예| F["AI 후보 선택·검증"]
    E -->|아니오| G["규칙 기반 선택"]
    F -->|실패| G
    F -->|성공| H["선택 고정"]
    G --> H
    H --> I["별도 평가·근거 요약·저장"]
```

- 후보 계산 전에 선택 구간 종료 이후 가격·환율을 배열에서 제외한다.
- 선택 기록을 해시한 `selectionHash`는 SHA-256 앞 16자리다.
- AI·규칙 기반 후보를 고정한 후 평가 구간 계산을 시작한다.
- 평가 구간 성과를 같은 실행의 선택 단계로 되돌리지 않는다.
- 사용자가 결과를 보고 종목·날짜를 바꾸는 사후 선택 편향까지 없애는 설계는 아니다.

### 8.2 OpenAI 설정

| 항목 | 현재 설정 |
| --- | --- |
| 모델 | `gpt-5.4` |
| 프롬프트 버전 | `folio-research-2.1-openai` |
| 생성 API | `POST https://api.openai.com/v1/responses` |
| 연결 확인 | `GET /v1/models/gpt-5.4`, 제한 15초 |
| 출력 형식 | 엄격한 JSON Schema |
| 추론·토큰 | `reasoning.effort=low`, `max_output_tokens=2048` |
| 생성 요청 제한 | 각 90초 |
| 응답 옵션 | `store=false`, `stream=false` |
| 정상 생성 횟수 | 후보 선택 1회 + 설명 지표 선택 1회 |
| 추가 시도 | 후보 선택의 의미 검증 실패에 한하여 1회, 전체 최대 3회 |

인증·네트워크·시간 초과·거절·불완전 응답은 자동 재호출하지 않는다. 연결 확인은 모델 정보 접근 확인이며 생성 잔액과 실제 생성 성공을 보장하지 않는다. 설정값은 현재 코드의 계약이며 향후 외부 API 변경을 자동 추종하지 않는다.

### 8.3 입력·출력 제한

후보 선택 입력은 성향·우선순위·계획기간과 상위 후보의 종목·비중·규칙·선택 구간 지표다. 출력은 유형별 `family`, `candidate_id`, `focus` 3개다. 허용 focus는 `return`, `mdd`, `volatility`, `cost`다.

평가 후 입력은 전략과 기준선의 ID·평가 지표다. 출력은 최대 3개 `candidate_id`·`metric` 조합이다. 서버가 존재하는 ID·유형·지표·중복 여부를 확인하고 화면은 원본 지표로 설명 문장을 만든다.

전체 원천 시계열과 API 키는 AI 입력에 포함하지 않는다. 최종 자산·손익 등 금액 지표는 외부로 전달되므로 투자 예산을 추정할 수 있다. `store=false`는 모든 제공처 보관을 없앤다는 뜻으로 해석하지 않는다.

### 8.4 실패 상태

| 상황 | 결과 |
| --- | --- |
| 규칙 기반 선택 | `ai.status=disabled`, `summarySource=rules` |
| AI 후보 선택 실패 | `ai.status=failed`, 규칙 기반 상위 후보 및 실패 이유 |
| AI 선택 성공 | `ai.status=success` |
| 선택 성공·요약 실패 | 선택 유지, `summaryError`, `summarySource=rules` |
| 실제 가격 부족 | 분석 오류. AI나 가상 가격으로 대체하지 않음 |

응답별 모델·응답 ID·입력·출력·추론·캐시 토큰을 기록한다. 추론 토큰은 출력 토큰에 포함되므로 합산해서 이중 계산하지 않는다. 기록된 응답 수·사용량은 실제 청구 전부를 보장하지 않는다.

## 9. HTTP API 명세

모든 POST 요청은 `/api/health`에서 받은 토큰을 `X-Folio-Token` 헤더로 전달한다. `Origin`이 있으면 요청 `Host`와 일치해야 한다. JSON 본문은 객체여야 하며 크기는 10,000,000바이트 이하다. 이 토큰은 로컬 요청 보호용이며 사용자 로그인·계정 인증이 아니다.

| 메서드·경로 | 입력 | 정상 응답 |
| --- | --- | --- |
| `GET /api/health` | 없음 | 200, `ok`, `token`, `version`, `catalog` |
| `GET /api/search` | `q`, `market`, `mode=live` | 200, `items`, `notice` |
| `GET /api/catalog` | 없음 | 200, 출처별 개수·동기화 상태 |
| `POST /api/catalog/sync` | 빈 객체 | 200, `loaded`, `sources`, `errors`, `complete` 등 |
| `GET /api/csv-template` | 없음 | 200, CSV 필수 헤더 |
| `POST /api/import` | `text`, `confirmAdjusted=true` | 200, `symbols`, `rows` |
| `GET /api/ai/status` | 없음 | 200, 키 설정 상태. 외부 API 호출 없음 |
| `POST /api/ai/check` | 빈 객체 | 200, 모델 연결 상태 |
| `POST /api/recommend` | 3절 입력 | 202, `{ "job": "작업 ID" }` |
| `GET /api/jobs/{id}` | 경로 ID | 200, `id`, `status`, `stage`, `message` 및 결과/오류 |
| `GET /api/research/saved` | 없음 | 200, 실제 분석 최대 30개 요약 |
| `GET /api/research/saved/{id}` | 경로 ID | 200, 저장된 전체 결과 |
| `POST /api/backtest` | 기존 A/B 계약 | 200, 수동 투자방식 비교 결과 |

### 9.1 오류

| 상태 | 현재 사용 |
| --- | --- |
| 400 | 입력 오류, 지원하지 않는 모드, 직접 열 수 없는 저장 결과, AI 연결 확인 오류 |
| 403 | 토큰 또는 Origin 불일치 |
| 404 | 존재하지 않는 작업·페이지, 알 수 없는 POST 경로 |
| 422 | 기존 `/api/backtest`의 일부 종목 데이터 실패 |
| 500 | 예상하지 못한 서버 오류 |

새 분석은 접수 후 작업 스레드에서 실행되므로, 데이터 수집 실패는 폴링 응답 HTTP 200의 `status=error`, `error`, `details`로 전달될 수 있다. 접수 시 입력 오류와 작업 중 실패를 구분해야 한다. 없는 저장 결과는 현재 400이며 REST식 404로 통일되지 않았다.

### 9.2 작업 수명

- 동시 분석은 서버 전체에서 1개만 허용한다.
- `running`, `done`, `error` 상태를 사용한다.
- 진행 단계: `data`, `candidates`, `ai`, `evaluation`, `summary`, `save`, `done`.
- 단계 진행률은 예상 시간 비율이 아니라 단계 기반 표시다.
- UI는 약 800ms마다 폴링하며 조회 오류 시 약 1,200ms 간격으로 재시도한다. 연속 3회 조회 실패 시 중단한다.
- 작업 핸들은 메모리에 최근 최대 10개 유지한다. 완료 결과는 SQLite에 저장한다.
- 서버 재시작 시 진행 작업 복구·자동 재개·작업 취소 API는 없다.

## 10. 분석 결과 데이터

| 상위 필드 | 내용 |
| --- | --- |
| `id`, `version`, `createdAt` | 결과 ID, 제품 버전, 생성 시각 |
| `config` | 검증 대상으로 사용한 입력, `mode=live`, 고정 모델 |
| `results` | 분산·타이밍·밴드·기준선 4개 |
| `candidates` | 선택 구간 후보 ID·유형·구성·성과·점수·적격 여부 |
| `scoreWeights` | 실제 적용한 성향 가중치 |
| `selectionHash` | 고정된 선택 기록 해시 |
| `ai` | 상태·선택·모델·생성 설정·사용량·오류 |
| `insights`, `summarySource` | 설명할 지표 조합과 출처 |
| `data` | 종목별 출처·가용 기간·버전·이전 캐시 여부 |
| `model`, `limitations` | 계산 모형·해석 한계 |

각 `results`에는 `metrics`, `points`, `monthly`, `trades`, `signals`, `holdings`, `allocation`, `riskExceeded` 등이 포함된다. 목표 비중 `weights`는 0~1, 화면용 `allocation[].weight`와 `points[].weights`는 0~100 단위다.

거래 행은 `signalAt`, `date`, `symbol`, `side`, `units`, `price`, `amountKRW`, `feeKRW`, `fxFeeKRW`, `fx`, `cashKRW`, `cashUSD`를 포함한다. 타이밍 전략 거래 행의 현금 잔액은 해당 자산의 독립 현금 계정이며, 일별 평가점 현금은 전체 계정 합계다.

## 11. 저장 구조

| 테이블 | 열 | 용도 |
| --- | --- | --- |
| `instruments` | `symbol` PK, `name`, `market`, `currency`, `type`, `source`, `updated` | 목록·업로드 종목 메타데이터 |
| `datasets` | `key` PK, `symbol`, `payload`, `updated` | 요청별 캐시·종목별 업로드 JSON |
| `meta` | `key` PK, `payload` | 목록 동기화 기록 |
| `research_runs` | `id` PK, `created`, `payload`, `owner_id` | 소유자별 전체 분석 결과 JSON |

시장 DB는 WAL 모드를 사용한다. 연구실은 사용자 ID가 붙은 sessionStorage에 초안·진행 작업을 저장하며 공통 모델 선택은 브라우저 설정으로 관리한다. 과거 공유 localStorage의 개인 분석 초안·작업은 재개하지 않는다. 계정 DB 계약은 0.1절을 따른다.

결과 ID는 저장 전 결과 JSON의 SHA-256 앞 20자리다. 선택 해시·데이터 버전과 목적이 다르다. 저장된 분석은 결과 재열람을 지원하지만, 이전 캐시가 덮어써진 후 같은 원천 데이터 전체를 다시 계산하는 완전한 스냅샷 보존 기능은 아니다.

## 12. 샘플 제거·이전 상태 전환

- 기본 모드와 요청값은 `live`다. 기본 선택 자산은 삼성전자·애플·BND다.
- 주 화면의 모드 전환 버튼과 가상 자산 배열을 제거했다.
- 초안 복원 시 `DEMO-` 종목을 걸러내고, 이전 샘플 초안의 필수 자산이 없어지면 실제 기본 자산을 사용한다.
- 기존 실제 자산 초안은 유지하며, 필수·추가 중복을 제거한다.
- 가상 가격 생성기를 제거하고 API 검색·추천·수동 비교에서도 샘플 요청을 차단한다.
- 이전 샘플 저장 결과는 DB에서 지우지 않지만 목록과 직접 읽기에서 제외한다.
- `FolioLab.html`은 빈 결과 상태로 시작한다. 예전 `FolioLab-v1-demo.html`은 서버 실행 안내만 제공한다.
- 자동 테스트의 통제된 가격 배열은 제품용 샘플 모드와 별개로 유지한다.

### 12.1 종목 목록 장애 수정 검증 (2026-12-07)

- `tests/test_catalog.py` 14개를 추가하여 인증서 검증 유지, 미국 대체 경로·파싱, KRX 날짜 API 없이 이전 게시 파일 선택, 404 탐색 한도, 영숫자 코드, 실패 출처·가격 보존, 안전한 오류 표시와 구형 상태 화면을 검증했다.
- `.venv/bin/python -m unittest discover -s tests -v`: 총 59개 통과. 테스트는 임시 DB와 통제된 응답을 사용하며 사용자 목록·가격 데이터와 분리한다.
- 별도 임시 DB로 실제 목록 요청도 시도했으나 실행 환경에서 모든 제공처 DNS 조회가 실패했다. 실제 전체 수집·가격 조회 성공 검증은 미완료다. 사용자가 기존에 수집한 ETF 목록을 지우지 않았다.

## 13. 보안·실행·운영

- 키는 서버 환경변수 또는 `.env`에서 읽으며 환경변수가 우선한다.
- `.env`를 셸 코드로 실행하지 않는다. 브라우저·결과 JSON·소스 ZIP에 키를 저장하지 않는다.
- HTTPS 인증서·호스트 검증을 유지하고 설치된 certifi 신뢰 인증서를 보조로 읽는다.
- OpenAI 요청은 고정 호스트·허용 경로만 사용하고 리디렉션을 차단한다.
- 정적 파일 접근은 `static` 경로 내부로 제한한다. 응답에 CSP·no-store 등 헤더를 설정한다.
- 사용자 인증·소유권 검사는 구현했다. 서버 외부 공개와 운영용 배포 구조는 현재 범위에 없다.

최초 실행(새 폴더에 클론할 때):

```bash
git clone https://github.com/cbhyaunng/p-project.git
cd p-project
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python server.py --port 8765
```

이미 로컬 `folio-lab` 폴더를 사용 중이면 다시 클론할 필요 없이 그 폴더에서 실행한다. 이후 `start.command`를 사용할 수 있다. 이 파일은 환경이 준비되어 있으면 서버를 시작하지만, 필요한 패키지를 자동으로 설치하는 설치 프로그램은 아니다. AI를 사용할 때는 서버 측 키를 설정하고 연결 확인 후 실제 분석을 수행한다.

## 14. 검증 현황·보완 항목

앞선 실제 데이터 전용 수정에서 자동 테스트 45개가 통과했다. 별도로 샘플 API 차단, 실제 기본값, 이전 샘플 초안 전환, 실제 선택 유지, 저장 기록 비노출, 기존 기록 보존을 확인했다. 이 기록은 외부 제공처 전체 연결 검증이나 실제 계정의 유료 AI 생성 성공을 의미하지 않는다.

| 항목 | 현재 한계 | 필요한 검증·보완 |
| --- | --- | --- |
| 외부 시세 | 코드·모의 응답 검증 중심 | 실제 한국·미국 주식, 채권·금 ETF, 환율 통합 실행 |
| 금·채권 분류 | 직접 코드와 일반 ETF 유형 혼재 | 자산유형·통화 표시 일관성 |
| 목록 범위 | 전체 상장 완전성 미보장 | 누락·상장폐지·시장 분류 정책 |
| 거래 달력 | 고정 정규장 시각·일수 기반 누락 검사 | 휴장·조기폐장·거래정지 구분 |
| 수정가격 | 공급처 필드와 사용자 확인에 의존 | 배당·분할 대표 사례 대조 |
| 원천 재현 | 결과 저장과 가변 캐시 | 실행별 원천 스냅샷 정책 검토 |
| 사용성 | UI 로직 확인, 완전한 실브라우저 시연 미확인 | 설치부터 결과 내보내기까지 시연 |
| CSV 크기 | UI 바이트·서버 문자 경계 차이 | 바이트 기준 일원화 검토 |
| 오류 계약 | 400·404·422와 작업 오류 혼재 | 후속 버전에서 일관된 오류 코드 체계 검토 |

수치 검증 시 최소한 비용 0·고정 가격의 자산 보존, 환율 변화, SMA 다음 종가 체결, 밴드 경계, 선택/평가 누출 방지, 저장 결과 재열람을 포함한다. 테스트 명령은 다음과 같다.

```bash
python3 -m unittest discover -s tests -v
node --check static/app.js
node --check static/legacy.js
python3 build_standalone.py
```

## 15. 근거 소스와 문서 관리

본 명세는 `server.py`, `data_service.py`, `recommendations.py`, `research_engine.py`, `openai_ai.py`, `static/app.js`, `static/index.html`, `README.md`를 직접 확인해 작성했다. 이전 기획안과 충돌하는 구현 상세는 현재 코드 기준으로 적었으며, 최신 사용자 요구인 샘플 제거와 채권·금 ETF 사용을 우선한다.

코드를 수정할 때는 관련 PRD 요구사항 ID, API·계산 규칙·검수 항목을 함께 갱신한다. 문서 버전과 제품 버전은 별도로 관리한다.

## 저장소와 문서 동기화 정책

- 대상 저장소: [cbhyaunng/p-project](https://github.com/cbhyaunng/p-project). 기본 브랜치는 `main`이다.
- 원격 초기 커밋의 MIT 라이선스와 이력을 보존하여 로컬 프로젝트와 병합한다. 원격 전송 완료 여부는 별도 확인하며, 투자 계산 기능은 변경하지 않는다.
- 프로젝트 소스와 이 문서 3개를 같은 Git 저장소에서 관리한다. 저장소 내 문서 경로는 `docs/`다.
- 변경사항이 생길 때마다 기획서·기능기술명세서·PRD를 모두 검토하고 함께 업데이트한다. 버전·수정일·변경 이력과 구현 상태·검수 기준을 일치시킨다.
- 기능이 바뀌지 않은 문서도 이번 변경의 영향과 확인 결과를 변경 이력에 기록한다.
- `.env` 및 비밀키, `data/`의 가격 캐시·개인 분석 기록, 가상환경, 로그·임시 산출물은 Git 업로드에서 제외한다. `.env.example`에는 빈 설정 항목만 둔다.
- 저장소로 소스를 전송하는 것은 웹사이트를 외부에 배포하는 것과 다르다. 앱의 실행 범위는 기존 로컬 서버로 유지한다.
- 저장소 정리·문서 갱신 자체를 원격 업로드 성공으로 기록하지 않는다. 업로드 완료 여부는 원격 저장소와 커밋 확인 결과로 판단한다.

## AI 투자전략 실행 흐름 (1.23)

- 실행 방식은 `AI 후보 선택`이 기본값이며 `규칙 기반 비교`를 선택할 수 있다. 신규 입력 화면에서 `AI 투자전략 분석회의` 옵션은 제거했다. 기존 저장 결과의 분석회의 표시는 호환성을 유지한다.
- 실행 버튼은 `AI 투자전략 찾기`다. 실행 중 로딩창에 데이터 확인·전략 선택·성과 계산·결과 정리 단계와 진행 문구를 표시한다. 실패하면 로딩창을 닫고 오류를 표시하여 다시 실행할 수 있게 한다.
- 완료 시 `/strategy-result?saved=<id>`로 이동한다. 입력 페이지 하단에는 결과를 붙이지 않는다. 결과 페이지는 계정 소유권을 확인하여 저장 결과를 읽으며 새로고침해도 복원된다.
- 마이페이지의 저장 전략 링크와 기존 `/strategy-compare?saved=<id>` 주소도 결과 페이지로 연결한다. 결과의 `새 전략 찾기` 링크는 입력 페이지로 돌아간다.
- 검수: 기존 Python 테스트 143개 통과. 격리된 테스트 서버에서 AI 기본값·선택 옵션·로딩창·결과 페이지 이동·새로고침 복원을 확인했고 브라우저 오류는 없었다. 테스트는 가격/AI 응답 대역을 사용했으며 이번 변경에서 외부 제공처의 실제 응답은 검증하지 않았다. 운영 데이터 경로는 실제 데이터만 사용한다.

## 변경 이력

| 문서 버전 | 수정일 | 변경 내용 |
| --- | --- | --- |
| 1.66 | 2026-12-13 | AI 종목 분석에 차트, 분석 의견 시각화와 지표별 설명을 추가했다. |
| 1.65 | 2026-12-13 | 내 투자 전략 vs AI는 단일 모델로 제한하고 AI 투자 실험실에 조건별 수익률·비용 비교를 배치했다. |
| 1.64 | 2026-12-13 | AI 성능 실험실의 비교 요약, 성과 추이와 탭별 시각화 추가. |
| 1.61 | 2026-12-13 | 주간 규칙 확인 체크박스와 포트폴리오 비교 입력 화면 제거, 국내 주식 및 미국 ETF 예시 2종 추가. |
| 1.60 | 2026-12-13 | 추가 AI 호출 없이 실험 결과를 6개 탭으로 구분하고 국면·입력 정보·비용·판단 지표를 표시한다. |
| 1.59 | 2026-12-13 | 전문 분석 4개 병렬 호출과 종합 의견, 부분 실패·재시도, 입력 크기 관리 및 구버전 열람 반영. |
| 1.58 | 2026-12-13 | 체결·비용·기간·월별 검산 강화, 순위와 해설 제외 기준 통일, 원본 변경 시 재개 차단. |
| 1.57 | 2026-12-13 | 독립 검증기와 결과 화면, 원장 다운로드 구현. |
| 1.56 | 2026-12-13 | 백테스트 정확성·재현성 검증 설계 및 현행 동작 재현. 제품 동작 변경 없음. |
| 1.55 | 2026-12-13 | 주요 분석 화면 인쇄 기능 제거 및 진행률 표시 변경. |
| 1.54 | 2026-12-13 | 사이트 공통 스타일·용어 도움말·그래프 상세 수치·진행 및 오류 안내 개선. |
| 1.53 | 2026-12-13 | 포트폴리오 구성·위험·비중 조정 시각화 및 누락 자료 표시 개선. |
| 1.52 | 2026-12-13 | 투자 전략 비교 결과 화면 7개 분석 탭 추가. |
| 1.51 | 2026-12-13 | 통합 검증 재현 조건과 오류 점검 순서 정리. 제품 동작 변경 없음. |
| 1.50 | 2026-12-13 | 실제 AI 응답과 시세를 이용한 통합 테스트 결과 및 한계 기록. 제품 동작 변경 없음. |
| 1.49 | 2026-12-13 | 만료 작업 복구, 비교 조건 갱신, 실험 재개 안내 수정 및 주요 기능 검증. |
| 1.48 | 2026-12-13 | 주간 자율 투자 모델 선택 및 모델별 판단·체결 비교 추가. |
| 1.47 | 2026-12-12 | 한·미 과거 뉴스 기간 검색과 DART·SEC 공개 공시 수집, 종목 분석·진단 연동 개선. |
| 1.46 | 2026-12-12 | 주간 AI 판단과 해설 출력 한도 확대, 기존 중단 지점 재개 및 응답 잘림 안내 개선. |
| 1.45 | 2026-12-12 | AI 성능 실험실의 네 가지 비교 목적별 예시 입력과 교체 확인 추가. |
| 1.44 | 2026-12-12 | 전략 비교와 포트폴리오 진단에 예시 입력 버튼과 교체 확인 추가. |
| 1.43 | 2026-12-12 | 실험 시작 시 뉴스·재무 자동 수집 및 한국 뉴스 기간 검색. 근거 파일 입력 제거, 수집 현황·출처 표시, 공개 시점 검증. |
| 1.40 | 2026-12-12 | 예시 차트 대신 비교 메뉴 제공. 운영비와 사용량 표시 제거, 매매·환전 비용 및 내부 한도 유지. |
| 1.39 | 2026-12-12 | 주간 AI 주문·인용 형식 제한, 검증 오류 구분, 기존 저장 기록 재개 및 완료 수 수정. |
| 1.38 | 2026-12-12 | 자연어 규칙 편집, 주간 독립 AI 투자, 고전 전략 비교, 해설·예산·복원 구현. Python 212개 및 Node 5개 통과. 유료 호출 미검증. |
| 1.34 | 2026-12-12 | `tradingagents_adapter.py`의 `providers.openai.contextWindow=200000` 설정·프롬프트 경량화 및 `portfolio_diagnosis.py` 한국 종목 NaN 행 폴백 수정 후 실제 시세 + 유료 TradingAgents v1.0.2 CLI 실연동 검증 완료. Python 202개·Node 5개 테스트 통과. |
| 1.33 | 2026-12-12 | `tradingagents_adapter.py`·`portfolio_diagnosis.py`·`static/portfolio.*`·`package.json`(`@tauric/tradingagents@1.0.2`, Apache-2.0) 구현. 비수정 현재가·환율·누락 가격 제한·JSONL 이벤트 파싱·사용자별 `TRADINGAGENTS_HOME` 격리·비중 검증 반영. Python 202개·Node 5개 테스트 및 격리 브라우저 검증 통과; 실제 유료 CLI 호출 미검증. |
| 1.32 | 2026-12-11 | `openai_ai.py`·`experiment_lab.py`·`server.py`·`static/experiment.*`에 3모델(`gpt-5.4`·`mini`·`nano`) 비교, 4개 비교 모드, 모델 접근 확인, 행동 지표·날짜별 판단 차이, SQLite 그룹별 일일 예산 가드(KST 09:00 초기화)·일시정지/재개 구현. Python 196개·Node 5개 테스트 및 격리 브라우저 검증 통과; mini/nano 실제 유료 호출 미검증. |
| 1.31 | 2026-12-11 | `strategy_hub._build_ai_candidates()`의 USD 환율 선택 구간 검증 `KeyError` 수정 및 회귀 테스트 추가. 실제 yfinance 시세(`005930.KS`·`AAPL`·`KRW=X`) 및 실제 유료 OpenAI(`gpt-5.4`, 1회) 통합 비교 실연동 검증 완료(Python 192개·Node 5개 통과). `.env` 미설정으로 Finnhub/OpenDART 인증 수집 미검증 유지. |
| 1.30 | 2026-12-11 | `strategy_hub.py`, `/strategy-hub`, `/api/hub/estimate`, `/api/hub/prepare-ai`, `kind=hub` 구현으로 AI·룰베이스·직접 백테스트 통합 비교. 공통 엔진·부분 실패 격리·공정 비교(TWR)·계정 저장/복원·기존 URL 호환 반영. Python 191개·Node 5개 테스트 및 격리 브라우저 검증 통과; 실제 시세·인증 수집·유료 AI 미검증. |
| 1.29 | 2026-12-11 | `evidence_collection.py`에 `certifi` TLS 핸들러 적용 및 HTTP(401/403/429)·SSL·타임아웃·OpenDART(`010`/`011`/`020`) 오류 분류 보완. 실제 Yahoo 최근 뉴스 수집·Finnhub/OpenDART TLS 연결 통과 확인, Python 185개·Node 5개 테스트 통과. `.env` 키 미설정으로 Finnhub/OpenDART 인증 수집 및 유료 AI 미검증. |
| 1.28 | 2026-12-11 | HANDOFF.md 추가 및 같은 폴더에서 AI 도구를 순차 사용하기 위한 인계 정리. 제품 기능 영향 없음. Python 184개·Node 5개 테스트 통과, 비밀값/로컬 데이터 제외한 로컬 Git 기준 상태 기록. |
| 1.27 | 2026-12-11 | 요청형 뉴스·재무 수집, Finnhub/OpenDART 연결, 공개일 필터·자료 상한·부족 판단일 표시·수동 자료 병합·다운로드 구현. 184개 테스트 및 격리 브라우저 검증; 실제 제공처 인증 수집 미검증. |
| 1.26 | 2026-12-11 | 데이터 종류×컨텍스트 길이 통합 실험실, 날짜 제한 근거·토큰 예산, AI 목표 배분, 공통 엔진 평가, 히트맵·비용·반복 통계, 계정 저장·중단·미실행 재개 구현. 171개 자동 테스트 및 격리 브라우저 흐름 확인; 실제 제공처/유료 AI 미검증. |
| 1.25 | 2026-12-11 | 네 계산 경로를 공통 이벤트 엔진·현금흐름 보정 지표로 통합. 기존 일정·저장 호환, 예약 현금 계산 수정, 중복 브라우저 계산 제거, 엔진 버전 기록. 가상환경 자동 테스트 152개 통과; 외부 시세·AI·브라우저 재검증 제외. |
| 1.24 | 2026-12-10 | 투자성향 테스트·점수·결과·계정 이력·API와 분석 필수 조건 삭제. 목적 기반 후보 선택, 신규 DB에서 검사 테이블 미생성. 인증·소유권 유지 및 136개 테스트/브라우저 흐름 검증. |
| 1.23 | 2026-12-10 | AI 후보 선택 기본값, 분석회의 입력 옵션 제거, 실행 버튼 명칭 변경, 진행 로딩창 및 별도 저장 결과 페이지 구현·검수. |
| 1.22 | 2026-12-10 | AI 전략 화면의 룰베이스 안내 영역 삭제. 후보 기본 선택을 삼성전자(005930.KS)·Apple(AAPL)로 설정. 모두 제거 시 AI 자동 선정 유지. 다른 페이지 기본값은 유지. |
| 1.21 | 2026-12-10 | 상단 룰베이스 전략 탭 추가, AI 진입 화면 중복 버튼 제거 및 AI 투자전략 찾기로 변경, 상단 백테스트 화살표 제거. 계산 기능 변경 없음. |
| 1.20 | 2026-12-09 | 독립 병렬 전문 분석 4개와 종합 분석 기반 AI 종목 분석 페이지 추가. 실제 자료 어댑터·직접 지표 계산·점수 규칙·계정별 저장·인쇄 연동. |
| 1.19 | 2026-12-09 | 진입 버튼 이름을 룰베이스 전략 비교로 통일. 기능·계산 변경 없음. |
| 1.18 | 2026-12-09 | 검증 체크 목록의 화면 출력 제거. AI 교차 검토는 최종 설명의 앞 두 문장(최대 240자)을 먼저 표시하고 전체 세 역할 보고서는 자세히 보기로 제공. 검증·저장 유지. |
| 1.17 | 2026-12-09 | AI 투자방식에서 빈 후보 목록 자동 선정 추가. 등록된 12개 자산 중 성향·목적 기반 AI 선정 후 실제 가격 백테스트. 선정 이유·범위 저장. |
| 1.16 | 2026-12-09 | AI 전략 진입 화면의 성향 점수·낙폭 필터 안내 문구 삭제. 성향 적용과 계산 기능 변경 없음. |
| 1.15 | 2026-12-09 | 안내문을 접이식 상세로 정리, 반복 말투 간결화, 후보 ID와 AI 처리 기록의 기본 노출 축소. 계산·저장 계약 변경 없음. |
| 1.14 | 2026-12-09 | 필수자금 확인 문구·체크박스·분석 진입 차단 제거. 투자성향 설문과 점수 산식은 유지. |
| 1.13 | 2026-12-09 | AI·룰베이스 후보 선택을 자산 추가 모달로 통일. 전체·한국·미국 필터와 종목별 추가 버튼 제공. 계산 규칙 변경 없음. |
| 1.12 | 2026-12-09 | AI 투자방식 후보 입력을 종목명·티커 검색 선택으로 변경. 2~5개 제한·중복 방지·삭제·검색 오류 표시. 계산 규칙 변경 없음. |
| 1.11 | 2026-12-09 | 화면의 유료 API 표현 제거, 홈·전략 화면의 룰베이스 이동 버튼 강조. 계산·호출 정책 변경 없음. |
| 1.10 | 2026-12-09 | 5역할 AI 분석회의, 자료·근거·후보 검증, 위험 검토 수정 및 4방식 설명, 기본 백테스트 감사와 선택형 3역할 해설, 계정별 저장 추가. 모의 응답 자동 검증·격리 브라우저 확인; 실제 시세·유료 생성 미검증. |
| 1.9 | 2026-12-08 | 정기 리밸런싱·SMA 추세·63구간 모멘텀·60구간 역변동성 배분 비교 화면·엔진·근거·거래 다운로드·계정 저장 추가. 114개 테스트 통과, 실제 브라우저·시세 확인 미완료. 기존 4방식·3전략 계약 유지. |
| 1.8 | 2026-12-08 | 기본 Python으로 직접 실행해도 프로젝트 가상환경으로 전환. Google 모듈 실제 import·시작 단계 검사 추가. 실행 환경 전환과 105개 테스트 확인; 계산·데이터 계약 변경 없음. |
| 1.7 | 2026-12-08 | 네 가지 방식 입력·성향/목적 후보 선택·AI ID 선택·실제 데이터 백테스트·현금흐름 보정 지표·차트·계정 저장 구현. 기존 3전략 유지. 105개 테스트 통과; 실제 제공처/브라우저 검증 미완료. |
| 1.6 | 2026-12-07 | Finvestige 명칭·브랜드 의미 적용, 로그인 성공 후 랜딩 이동, 투자 전략·백테스트 디자인 통일 및 향후 페이지 공통 스타일 지침 추가. 96개 자동 테스트 통과. 금융 계산·계정 데이터 계약 변경 없음. 실제 브라우저 시각 확인 미완료. |
| 1.5 | 2026-12-07 | 구글 로그인·세션·계정별 검사 저장·기본 마이페이지·비회원 가져오기·분석 소유권 구현. 96개 Python 테스트(내부 JS 28개) 통과. 클라이언트 ID 발급·설정 안내 추가; 실제 Google 로그인·브라우저 렌더링 미검증. 투자 계산 규칙 변경 없음. |
| 1.4 | 2026-12-07 | 랜딩·10문항 검사·5유형 결과·브라우저 저장·재검사·이력·기존 연구실 전달 구현. Python 66개 및 내부 실행 JS 21개 검증 통과. 실제 브라우저 렌더링은 권한 제한으로 미검증; 계정 로그인·4전략 개편은 미구현. |
| 1.3 | 2026-12-07 | 종목 목록 HTTPS 인증서·대체 경로 개선, KRX 날짜 조회 의존 제거, 영숫자 코드 지원, 부분 성공·상세 오류 표시. 59개 자동 테스트 통과; 실행 환경의 외부 DNS 제한으로 실제 전체 수집 성공은 미검증. 투자 계산 규칙 변경 없음 |
| 1.2 | 2026-12-06 | p-project 원격 초기 커밋과 로컬 프로젝트 병합, MIT 라이선스 보존, 저장소 주소·클론 경로 안내 반영. 계산 기능 변경 없음 |
| 1.1 | 2026-12-06 | GitHub 업로드용 저장소 구성, 비밀키·사용자 데이터 제외, 문서 3종 동시 갱신 규칙 반영. 투자 계산 기능 변경 없음 |
| 1.0 | 2026-12-05 | 실제 데이터 전용 버전 기준 최초 작성 |


## 1.17 추가 계약 — AI 종목 자동 선정

- `/strategy-compare`에서 종목을 선택하지 않으면 AI가 등록된 12개 주식·ETF 중 2~5개를 고른다. 직접 선택은 기존 2~5개이며 1개는 거절한다. 룰베이스 페이지는 직접 선택을 유지한다.
- 빈 목록에서는 실행 방식이 규칙 기반이어도 AI 후보 선택으로 전환한다. 분석회의를 선택했으면 자동 종목 선정 후 분석회의를 진행한다. 종목 자동 선정은 AI 요청 1회를 추가한다. 화면에서 빈 목록의 AI 사용을 명시한다.
- 범위: KODEX 200, 삼성전자, Apple, Microsoft, SPY, QQQ, VTI, VEA, BND, SHY, IEF, GLD. 전체 시장 탐색은 아니다. 자산 유형·저장 성향·투자 목적·투자금·납입액·비교 날짜를 기준으로 선정하고 평가 가격·성과를 전달하지 않는다. 최신 뉴스·재무 기반 자동 종목 발굴은 미구현이다.
- 응답의 허용 종목·중복·개수·설명 구조를 검증한다. 실패 시 분석을 중단하며 임의 종목이나 가상 가격으로 대체하지 않는다. 가격 데이터 검증과 과거 낙폭 조건을 통과하지 못해도 기존처럼 중단한다. 날짜만으로 AI 학습 지식의 과거 정보 누출을 완전히 방지하지 못한다.
- 선택 이후 기존 엔진이 단일·분산 × 일시금·적립식의 실제 과거 성과를 계산한다. 미래 투자기간의 예상 수익을 제공하는 기능이 아니다.
- 저장 결과 `assetDiscovery`에 선정 종목·이름·사유·요약·선정 범위·버전을 보존하며, `config.symbols`에 실제 선정 종목과 `assetSelection=auto/manual`을 저장한다. 결과 재열람은 추가 호출 없이 선정 사유를 표시한다.
- 검증: 137개 테스트 중 130개 통과·7개 건너뜀. 자동 선정·저장·오류 중단·중복/허용 목록 검증을 모의 AI와 격리 DB로 확인했다. 실제 OpenAI 생성·외부 가격 연동과 브라우저 동작은 이번 변경에서 확인하지 않았다.


## 1.20 AI 종목 분석

- 진입: `/stock-analysis`, 공통 메뉴와 홈의 ‘AI 종목 분석’. 로그인은 필요하지만 투자성향 검사 완료는 필수 조건이 아니다. 국내·미국 종목 검색에서 1개를 선택하고 분석 기준일을 지정한다. 공유 설계 https://chatgpt.com/s/t_6b1921b079808191bfd2c72e540141cc 를 바탕으로 기존 디자인과 자료 수집·인증·저장 구조에 연결했다.
- 실제 가격: 기존 yfinance/업로드 가격 체계에서 기준일까지 최근 1년의 수정종가를 가져온다. 기준일 이후 자료는 제외한다. 최소 60개 유효 관측치, 마지막 가격의 7일 이내 근접성 및 10일 초과 내부 공백을 검사한다. 가격이 부족하면 실행을 중단한다.
- 직접 계산: SMA20·SMA60, Wilder RSI14, EMA12−EMA26 MACD 및 EMA9 신호선, 관측 기간 수익률, 연환산 변동성(252일), MDD, 동일 기간 수익률 기반 베타, 역사적 일별 VaR·CVaR 95%. 베타는 한국 KODEX200·미국 SPY 기준이며 동일한 시작·종료일 수익률 30쌍 미만 또는 시장 분산 0이면 산출하지 않는다. VaR는 하위 5% nearest-rank 수익률, CVaR는 해당 임계 이하 평균에 음수를 취하고 0을 하한으로 한다.
- 재무: 오늘(UTC) 기준 분석에서 yfinance `get_info`의 매출·영업이익률·매출성장률·PER·PBR·ROE·부채/자기자본과 거래량 스냅샷을 수집한다. 공시 원문 검증·영업이익 시계열·DCF는 미구현이다. 과거 기준일에 현재 재무값을 사용하지 않는다.
- 뉴스: yfinance `get_news`의 최대 12개 중 기준일 이전 30일에 해당하는 HTTPS 출처·발행시각·제목·요약을 사용한다. 전문 기사 수집·전체 뉴스 망라·과거 뉴스 완전성은 보장하지 않는다. 자료가 없으면 뉴스 분석은 자료 부족이다.
- 멀티 에이전트: 재무·기술적·뉴스·위험 역할을 독립적으로 병렬 실행하고, 종합 역할이 전체 보고서와 근거를 받아 상충 의견과 추가 확인 사항을 작성한다. 최대 5개 AI 요청이며 자동 재시도하지 않는다. 자료 없는 역할은 호출하지 않는다. 역할별 실패는 보존하고 가능한 분석을 종합한다. 근거 ID와 응답 구조를 검증하고 모든 출력은 이스케이프한다. 별도 다회 왕복 토론 기능은 없으며 종합 역할의 의견 비교로 구현했다.
- 의견 지수: 긍정 80·중립 50·주의 20의 명시적 규칙으로 개별 의견을 수치화한다. 재무 35%·기술 25%·뉴스 15%·위험 25% 가중합이며 위험은 낮게 평가할수록 높은 점수다. 자료 부족/실패가 하나라도 있으면 총점을 표시하지 않는다. 검증된 투자등급이나 예측 확률이 아니다.
- 화면: 종합 요약, 접이식 의견 비교, 네 전문 역할의 짧은 설명과 상세 근거, 가격 차트·정량 지표·재무 지표·원문 출처·계산 한계. 인쇄/PDF 버튼은 브라우저 인쇄 기능을 호출하며 출력 시 보고서 상세를 펼친다. 서버에서 PDF 파일을 생성하는 기능은 아니다.
- API/저장: 기존 `/api/recommend`의 `kind=stock`, `symbol`, `asOf`로 실행한다. 기존 소유자별 작업 조회와 `research_runs`에 결과·데이터·의견·사용량을 저장한다. 마이페이지 링크와 재열람은 `/stock-analysis?saved=...`로 연결한다. 다른 계정의 저장 결과 접근은 차단한다.
- 구현 파일: `stock_analysis.py`, `static/stock.html`, `static/stock.js`, `static/stock.css`, `tests/test_stock.py`. 공통 종목 선택기는 `data-max=1`을 지원하며 기존 전략 페이지는 5개 제한을 유지한다.
- 검증: 프로젝트 가상환경에서 143개 자동 테스트 모두 통과. 지표의 평탄 경로/베타, 자료 부족, 5역할 정상 실행, 부분 실패, 근거 ID 검증, 과거 재무 미사용, 저장 소유권 검증. 격리 DB·모의 가격·AI 응답으로 브라우저 검색·단일 선택·실행·보고서 표시·상세 펼침·새로고침 복원과 콘솔 오류 없음을 확인했다. 실제 외부 재무/뉴스/시세 수집과 실제 OpenAI 생성은 이번 작업에서 검증하지 않았다.
