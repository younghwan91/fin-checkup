# Changelog

버전은 코드 릴리스(`v*` 태그)입니다. 데이터 스냅샷(`data-*` 릴리스)은 매일 따로 올라가며 여기에 적지 않습니다.

## [Unreleased]

## [0.4.1] — 2026-12-25

> **English summary.** MCP response sentences are now in the formal register (합니다체); field names and shapes are unchanged. The company page's "why this colour" sentence, share cards and card news use the same register.

### 사이트

- **회사 페이지·공유 카드·카드뉴스도 합니다체 하나로** — 회사 페이지의 '왜 이 색' 문장, 공유 카드와 카드뉴스 글자를 해설 페이지와 같은 합니다체로 맞췄습니다. 어미만 바꿨고 뜻·숫자·계산식은 같습니다.

### 달라진 것

- MCP 응답 문장의 말투가 합니다체로 바뀌었습니다(필드 그대로).
- API `/checkup` 은 DART 쪽 실패를 500 대신 원인별로 알립니다. 일별 한도 초과는 503(`Retry-After`), DART 오류는 502, 응답 없음은 504 입니다.
- `duckdb` 1.2 이상이 필요합니다.

### 안정성

- 캐시를 갈아끼우다 끊겨도 앞 데이터가 남습니다. 회사 목록이 비어서 오면 갈아끼우지 않고 오류로 알립니다.
- 텔레그램 봇 토큰을 HTTP 로그에서 가립니다.
- 업종 정보를 받지 못해 일반 기준으로 잰 진단은 그 사실을 적습니다(API `sector_notice` 필드 추가). 은행의 부채비율이 설명 없이 🔴 로 나가던 경우입니다.
- 서버에 인증키나 회사 목록이 없을 때 "그런 회사가 없다" 고 답하지 않습니다.
- MCP 가 회사 목록을 받다 한 번 실패해도 다음 질문에서 다시 받습니다.
- `cli poll` 은 보내지 못한 알림이 있으면 1 로 끝납니다. CLI 의 네트워크·SEC 오류는 한 줄로 알립니다.

### 고친 것

- **`현대차` 가 현대차증권으로** — CLI·API·관심종목 등록이 MCP·사이트와 같은 별칭 표를 봅니다. `네이버`·`한전`·`에스케이씨` 같은 이름도 찾고, 상장폐지된 같은 이름의 회사 때문에 `삼성물산` 이 '여러 곳' 이라고 나오지 않습니다.
- **없는 사업연도** — `--year 2026` 처럼 아직 보고서가 없는 해를 물으면 이전 연도를 보여 준다는 안내가 붙습니다(API 는 `year_notice`).
- **DART 점검 중 CLI** — 회사 목록을 새로 받지 못해도 받아 둔 목록과 재무로 진단합니다.
- **API 관심종목 해제** — 등록할 때 쓴 종목코드로도 해제됩니다.
- **MCP 로컬 모드** — 지난 연도 답에 최신 연도 사이트 JSON 을 출처로 대지 않고, 접속해 보지 않은 사이트를 연결됐다고 하지 않습니다.
- **`poll` 콘솔 출력** — 텔레그램 태그 없이 보이고, 보내지 않은 것을 '발송' 으로 세지 않습니다. 빈 회사 이름·잘못된 설정값·캐시가 아닌 파일은 트레이스백 대신 한 줄로 알립니다.
- **거짓 자본잠식 표시** — 자본금 태그를 주식발행초과금까지 더한 '납입자본' 소계에 붙인 회사에서, 잠식이 아닌데 "자본잠식률 50% 이상" 이 나갔습니다(에스비비테크, 대창솔루션 등). 이제 보통주·우선주 자본금 줄을 씁니다. 자본금을 가를 수 없으면 계산하지 않습니다.
- **실제 지급한 이자** — 이름이 맞는 현금흐름표 줄이 여럿이면 처음 것이 아니라 가장 큰 것을 씁니다. 일진홀딩스는 2022년 0.6억원이 102억원으로, 2023년 437억원(금융비용으로 대신하던 값)이 140억원으로 바뀝니다.
- **FCF 의 설비투자** — 유형자산 취득 합계 줄이 0 이고 종류별 줄에만 금액이 있는 회사는 종류별 합을 씁니다(윈하이텍 2025, 진양화학 2023·2024).
- **급변과 작년 대비가 다른 말을 하던 것** — 전기 재무를 다시 적었거나 연결·개별이 바뀐 회사에서 급변은 "내려갔다", 작년 대비는 "좋아진 쪽" 이라고 했습니다. 둘 다 올해 보고서의 전기 열을 봅니다.
- **작년 신호** — 재작성된 회사의 머리 문장이 작년 값은 올해 보고서, 작년 신호는 작년 보고서에서 가져와 "-0.16% … 주의" 처럼 어긋났습니다. 이제 같은 값을 잰 신호를 씁니다(시알홀딩스 ROA).
- **방향이 없는 지표의 급변** — 경계값이 없는 회전율을 "나쁜 방향으로 움직였다" 고 적지 않습니다.
- **적자를 업종 탓으로 돌리던 문구** — 회사 마크다운의 ⊘ 칸과 비교 표가 실제 이유(적자 등)를 적습니다. 값 없이 판정된 지표는 요약에 "—" 대신 사유를 씁니다.
- **관심종목이 놓치던 공시** — 기준일을 방문한 날이 아니라 화면에 실린 공시의 마지막 날로 잡습니다. 자정 뒤 빌드 전에 다녀가면 전날 공시가 빠졌습니다.
- **비교 목록** — 연결이 끊겼다고 고른 회사를 지우지 않습니다.
- **회사 피드의 제출 기한** — 12월 결산이 아닌 회사는 공시에 적힌 사업연도 말에서 90일을 셉니다(3S 등).
- **"제출 전" 안내** — 직전 연도 숫자를 실은 회사는 JSON(`pending_notice`)과 MCP 도 그 사실을 알립니다. 회사 수는 기준 사업연도 회사만 셉니다.
- **영문이 섞인 종목코드** — CLI·API 에서 `0126Z0` 같은 새 종목코드를 찾습니다.
- **표본이 작은 업종** — 비교 회사가 10곳 미만이면 JSON·MCP·요약도 업종 안 자리를 말하지 않습니다(`peer.position` 이 `null`). 머리 문장은 이미 그랬습니다.
- **분기 표의 0** — 손익 0 을 흑자 전환·적자 전환이라고 적지 않습니다. 연간 판정과 같은 규칙입니다.
- **분모가 0 인 회전율** — 업종 탓이 아니라 실제 이유를 적습니다. 교환사채 알림은 지분이 희석된다고 적지 않습니다.
- **경계 바로 옆의 값** — 0.99917배를 "1.00배는 1배 미만" 으로 적던 문장이 "0.999배" 로 나옵니다. 신호는 그대로입니다.
- **미국 기업** — 매출은 총매출과 계약매출 중 큰 쪽을 씁니다(보험·임대·금융 수익이 빠지던 것). 결산월을 바꾼 해에도 모든 계정을 한 결산일에 맞춥니다.
- **Claude Desktop 확장** — 릴리스 파일 [`fin-checkup.mcpb`](https://github.com/younghwan91/fin-checkup/releases/download/v0.4.1/fin-checkup.mcpb) 를 두 번 눌러 설치. 공식 MCP Registry 항목 `io.github.younghwan91/fin-checkup` 도 0.4.1 로 올라간다.

본 결과는 공시 수치를 공개된 재무비율 공식으로 계산한 측정값입니다. 투자권유·자문이 아니며, 데이터 정확성과 이용에 따른 손익에 책임지지 않습니다.

## [0.4.0] — 2026-12-21

**회사 페이지를 질문 5개와 큰 신호 칸으로 다시 짰고, 첫 화면이 곧 도구가 됐습니다. 메뉴는 4개로 줄었고, 시장 페이지는 지표 하나씩 분포로 봅니다.**

> **English summary.** Site redesign. The company page is now five question panels (돈을 버나 · 빚을 감당하나 · 크고 있나 · 현금이 도나 · 얼마나 빨리 돌리나) of large signal tiles. Each tile opens a detail with a signal ruler, last year's dumbbell, a five-year zone line, a headline sentence, the formula, the thresholds and their basis. The home page is the search plus the annotated board of a fixed example company. The menu has four items (회사 찾기 · 읽는 법 · 시장 · AI·API) and deep pages have breadcrumbs. `/market/` shows one metric at a time as a histogram over its threshold zones, with shares of judged companies only. `api/market/<metric>.json` is new. Metric explainer and learn pages are written in one register. **Additive MCP fields:** `diagnose_company` returns `groups` (the five panels in engine `Category` order: `key`, `question`, `metrics`; no verdict, count, colour or score) and `headline` (`template`, `lead`) on every metric. `lead` is the company page's bold line from the same generator. The static JSON metric gains `previous_signal`. No field was renamed or removed. **Market aggregate method:** no-data values and companies without a base-year filing no longer count in the market aggregate. The 2026-12-21 build showed no change in `api/market/history.json`; when such companies appear (typically around the April fiscal-year rollover), `/s/` and `/market/` counts and the history medians can step once. That is a method change, not a market move.

### 사이트

- **회사 페이지 = 질문 5개 패널 + 큰 신호 칸** — 지표를 엔진 분류 순서대로 다섯 질문(돈을 버나·빚을 감당하나·크고 있나·현금이 도나·얼마나 빨리 돌리나)에 나눠 담습니다. 패널 제목에는 "<분류> · 지표 N개" 만 적고 판정·점수를 달지 않습니다. 칸마다 신호 모양·값·경계값 숫자·이름을 크게 보여 주고, 누르면 아래에 자세히가 펼쳐집니다. 경계 구간 위의 신호 자, 작년→올해 막대, 5개년 구간 선, 머리 문장, 계산식·경계값과 "이 선은 어디서" 근거가 들어 있습니다. ⊘ 는 패널마다 2개 이상이면 "판정하지 않음 N개 — 왜?" 한 칸으로 묶고 분포에 올리지 않습니다. ⚫ 는 "값 없음 · 0이 아님" 으로만 적습니다. 머리에는 신호 개수 한 줄과 심각한 위험 공시 띠가 붙습니다. 전 화면의 한눈 표·칩·카드는 빼고, 옛 앵커(`#m-<지표>` 등)는 그대로 둡니다. (#239, #241, #242)
- **첫 화면 = 도구** — 회사 검색과 고정 예시 회사(삼성전자)의 실제 신호판을 둡니다. 영업이익률 칸에 ①~⑤ 읽는 법을 달았고, "같은 칸, 두 해" 비교, 처음 읽기·시장·AI·API 로 가는 문, 이번 주 공시 목록이 있습니다. 예시 회사 데이터가 없으면 빌드가 멈춥니다. (#244)
- **메뉴 4개** — 회사 찾기·읽는 법·시장·AI·API. 지금 있는 곳을 표시하고, 깊은 페이지에는 경로(`읽는 법 › 지표 › 영업이익률`)가 붙습니다. 나란히 보기·관심종목·지표 해설·업종은 바닥 줄로 옮겼습니다. 주소는 바뀌지 않았습니다. (#243)
- **시장 페이지** — 지표를 하나씩 골라 경계 구간 위의 히스토그램, 판정된 회사 몫 막대, 100칸 그림으로 봅니다. 비율은 "판정된 N곳 중" 입니다. ⊘ 는 글로만 세고 분포에 그리지 않으며, ⚫ 는 0 자리에 놓지 않습니다. `/m/<지표>/` 에도 같은 히스토그램이 붙고, 지표별 `api/market/<지표>.json` 을 새로 냅니다. 신호 자의 축은 경계값·업종 가운데 50%·회사 값을 늘 담습니다. (#245)
- **시장 집계 기준** — 값이 없는 ⚫ 와 기준 사업연도 사업보고서가 아직 없는 회사를 시장 집계에서 뺍니다. 2026-12-21 빌드에서는 `api/market/history.json` 이 바뀌지 않았습니다. 그런 회사가 생기면(보통 4월 사업연도 전환 무렵) `/s/`·`/market/` 의 회사 수와 이력 중앙값이 한 번 달라질 수 있습니다. 집계 기준이 바뀐 것이지 시장이 움직인 것이 아닙니다. `history.json` 은 신호별 개수를 그대로 쌓으므로 어느 분모로든 다시 셀 수 있습니다. (#245, #247)
- **공유 카드의 비율도 판정된 회사 기준** — `/market/`·`/m/<지표>/` 공유 카드와 시장 카드뉴스는 `/market/` 과 같은 분모(판정된 🟢🟡🔴 회사)를 쓰고 "판정된 N곳 중" 이라고 적습니다. ⚪·⊘·⚫ 는 곳 수만 적습니다. `/m/<지표>/` 의 수익성 경계값 근거는 회사 카드·MCP 와 같은 문장(`metrics/basis.py`)입니다. (#247)
- **지표 해설·읽는 법을 합니다체 하나로** — `/m/`·`/learn/`·`/agents/` 의 해설 문장에 해요체가 섞여 있던 것을 합니다체로 맞췄습니다. 어미만 바꿨고 뜻은 같습니다. 회사 카드의 '왜 이 색' 문장은 공유 카드·MCP 와 같은 해요체로 둡니다. (#249)

### 달라진 것

- **MCP 결과에 회사 페이지와 같은 구조(필드 추가만)** — `diagnose_company` 에 질문 묶음 `groups`(`key`·`question`·`metrics`, 판정·개수·색·점수 없음)와 지표마다 머리 문장 `headline`(`template`·`lead`)을 더했습니다. `lead` 는 회사 페이지와 같은 생성기가 만든 굵은 한 줄과 글자까지 같습니다. 페이지의 부제(작년·업종 문장)는 같은 칸의 `delta.summary`·`peer.summary` 가 이미 말하므로 다시 싣지 않습니다. `presentation_guidance`·`fin-checkup://policy` 에는 "질문 순서로, 묶음에는 판정을 달지 않고, `headline.lead` 는 그대로" 라고 적었습니다. 필드 이름을 바꾸거나 지운 것은 없습니다. 결과 크기 상한은 19,500 → 26,100 바이트입니다(2026-12-21 사이트 JSON 기준 최대 25,648 바이트). (#246, #248)
- **정적 JSON `previous_signal`** — 지표마다 작년 신호(회사 페이지 5년 선의 작년 칸)를 더했습니다. 스키마 판(1)은 그대로입니다. (#246)
- MCP `explain_metric` 이 돌려주는 해설 문장도 사이트와 같은 합니다체가 됐습니다. 필드는 같습니다. (#249)

### 설치

- **Claude Desktop 확장** — 릴리스 파일 [`fin-checkup.mcpb`](https://github.com/younghwan91/fin-checkup/releases/download/v0.4.0/fin-checkup.mcpb)를 두 번 눌러 설치합니다. 공식 MCP Registry 항목 `io.github.younghwan91/fin-checkup` 도 0.4.0 으로 올라갑니다.
- 키 없이 터미널에서(저장소를 받지 않고): `uvx --from "fin-checkup @ git+https://github.com/younghwan91/fin-checkup" fin-checkup checkup 삼성전자`

숫자가 원문과 다르면 [숫자가 이상해요](https://github.com/younghwan91/fin-checkup/issues/new?template=data.yml)로 알려 주세요.

본 결과는 공시 수치를 공개된 재무비율 공식으로 계산한 측정값입니다. 투자권유·자문이 아니며, 데이터 정확성과 이용에 따른 손익에 책임지지 않습니다.

## [0.3.1] — 2026-12-21

**업종 안 위치를 회사 페이지와 같은 말로 적고, 영문 이름·한글 조합 중에도 회사를 찾고, 시장 집계를 날마다 쌓아 둡니다.**

> **English summary.** Peer position now reads "above / within / below the middle 50%" everywhere (static JSON, MCP, Streamlit) instead of "top N%". The static JSON `peer` object gains `p10`, `q1`, `q3`, `p90` and `position` (additive; `schema_version` stays 1). **MCP schema change:** `diagnose_company` metrics now use the static JSON shape: `signal` is a `{key, emoji, label}` object, `last_year` becomes `delta`, `peer.scope` is `industry`/`market`, and `signal_key`, `peer_median`, `site_summary_ko` and `site_agent_guidance` are removed; `compare_companies` uses the same signal object. Site search keeps results while Hangul is being composed, knows a few aliases, and finds companies by their DART English name. The site now keeps an append-only market history at `api/market/history.json`, keeps last year's company page through the April fiscal-year rollover, and a Pages build that half fails no longer passes green.

### 달라진 것

- **업종 안 위치를 한 가지 말로** — 정적 JSON `peer.summary`·MCP·Streamlit 의 "상위 N%" 를 회사 페이지 분포 그림과 같은 "가운데 50% 위·안·아래" 로 바꿨습니다. "상위 N%" 는 순위처럼 읽혔고 페이지와도 어긋났습니다(KB금융의 ROA 는 중앙값 아래인데 "상위 69%"). 정적 JSON `peer` 에 `p10`·`q1`·`q3`·`p90`·`position` 을 더했습니다. 필드를 지우지 않았고 `percentile` 숫자와 스키마 판(1)도 그대로입니다. (#228)
- **MCP 결과 스키마 변경** — `diagnose_company` 의 지표 필드를 정적 JSON 과 같은 꼴로 맞췄습니다. `signal` 은 `{key, emoji, label}` 객체(`signal_key` 는 없어짐), `last_year` 는 `delta`, `peer.scope` 는 `industry`/`market` 입니다. `peer_median`·`site_summary_ko`·`site_agent_guidance` 를 뺐고, `why` 는 회사 페이지 카드와 같은 문장, ⊘·⚫ 의 `note` 는 `why` 가 이유를 말하므로 비웁니다. `compare_companies` 의 `signal` 도 같은 객체입니다. 옛 필드 이름을 읽던 쪽은 바꿔야 합니다. (#228)
- **빈칸마다 이유를** — 전년이 없는 첫해의 성장 지표는 "계정을 찾지 못했다" 대신 전년이 없다고 적습니다. 요약은 ⊘·⚫ 를 이유별로 묶어, 적자 해의 ⊘ 가 "업종에 맞지 않는다"로 읽히지 않습니다. 시장 분위수로 맞춘 것은 수익성 지표 4개의 🟢 경계뿐이라고 범위를 좁혀 적었습니다. "등급이 바뀌었다"를 하향과 같은 등급 안의 움직임으로 나눠 세고, % 지표의 변화는 %p 로 적습니다. 이모지 뒤 조사("주의과")와 낡은 숫자를 고쳤습니다. 경계값과 판정은 그대로입니다. (#227)

### 사이트

- **회사 페이지 첫 화면을 지표 17줄 표 하나로** — 신호만 보이던 칩 목록과 따로 있던 5개년 히트맵 대신, 지표마다 값·신호·계산식·경계값·업종 중앙값과 가운데 50% 기준 위치·작년 값·5개년 신호를 한 줄에 둡니다. 값 칸에 줄표(-)를 쓰지 않고 "데이터 없음"·"판정 안 함"·그 사유(적자 지속·흑자 전환·자본잠식·이자비용 0)를 적습니다. 정적 JSON `value_text` 도 같은 말입니다. 점수 계기처럼 읽히던 신호 비율 막대를 회사·업종·시장 분포 카드에서 뺐습니다. (#232)
- **카드의 되풀이를 덜고, 🔴 가 시장에서 얼마나 흔한지** — 바로 위 줄을 다시 그리던 작년 막대를 뺐고, 한 카드 안의 값 자릿수를 하나로 맞췄습니다. 🔴 카드에는 "이 지표가 위험인 곳: 상장사 N곳 중 M곳(P%)" 한 줄과 시장 분포 링크가 붙습니다(회사의 순위가 아니라 시장의 사실입니다). 비율 추이 차트에 경계값을 점선으로 그립니다. (#232)
- **검색** — 두벌식으로 치는 도중(조합 중)에도 목록이 사라지지 않고, 결과가 없거나 일부만 보일 때 그렇다고 적습니다("21곳 중 10곳만 보여요"). 근거를 단 작은 별칭 표(현대차·네이버·엘지전자 등)와 로마자 약어의 한글 읽기를 더했고, Enter 는 그대로 같은 것이 하나이거나 후보가 하나일 때만 이동합니다. MCP `search_companies` 도 같은 규칙이며 `matched_alias` 를 돌려줍니다. (#224)
- **DART 영문 회사명으로 찾기** — "Samsung" 이 0건이던 것을 고쳤습니다. `search-index.json`·MCP 개인 캐시 색인에 `eng` 가 붙습니다. 사이트에 영문명이 실리는 것은 다음 수집이 회사 목록을 다시 받은 뒤입니다. (#230)
- **시장 집계 이력** — `api/market/history.json` 에 지표별 신호 구성과 중앙값을 날마다 바뀐 날만 덧붙여 쌓습니다(지우지 않음). 빌드가 지금 이력을 못 읽으면 빈 파일로 덮지 않고 실패하며, 줄 수가 줄면 배포를 막습니다. (#235)
- **4월 사업연도 전환에도 회사 페이지 유지** — 새 사업보고서가 아직 없는 회사(늦게 내는 곳, 12월 결산이 아닌 곳)는 전해 기준 페이지를 두고 "2026 사업보고서 제출 전 — 2025 사업연도 기준" 이라고 적습니다. 시장·업종 분포에는 두 해를 섞지 않습니다. (#229)
- **반쪽 빌드를 초록으로 넘기지 않습니다** — 공시를 못 불러오면 첫 화면에 "공시가 없다는 뜻이 아닙니다" 라고 적고, 글꼴이 없으면 공유 카드 없이 배포하지 않고 멈춥니다. 회사 수가 지금 사이트의 98% 아래로 줄면 배포를 막습니다. 바닥에는 "마지막 확인" 날짜(수집이 성공한 날), `build.json` 에 `stages`·`checked_on`, MCP `data_status` 에 `build_age_days` 가 붙습니다. (#234)
- 첫 화면·`/agents/`·`/learn/`·업종 페이지에 공유 카드(og:image), 공유 카드의 ⊘ 를 읽히는 회색으로, 분포 그림 아래 사분위 표, sitemap `lastmod` 를 데이터 날짜로. (#233)

### 문서·기여

- README 첫 화면을 키 없는 MCP 와 저장소를 받지 않는 터미널 명령(`uvx --from …`)으로 시작하고, 회사 수와 빌드 날짜는 실제 `build.json` 을 읽는 배지로 바꿨습니다. 경계값을 모두 분위수로 맞췄다던 문장을 수익성 지표에 한정했습니다. (#225)
- `SECURITY.md`·`CODE_OF_CONDUCT.md`, 필수 칸 3개로 줄인 데이터 제보 양식, `develop` 기준의 기여 안내, 다시 쓴 `ROADMAP.md`. 회사 페이지의 "숫자가 이상한가요?" 는 종목코드·연도를 채운 제보 양식으로 연결됩니다. (#217)

### 안쪽

- 릴리스 열차 `scripts/release.py status`·`bump`·`cut` 과, 사용자에게 보이는 변경이 7일 넘게 밀리면 빨갛게 되는 `release-due.yml`. `release.yml` 은 초안 → 번들 올림 → Latest 로 공개합니다. (#221)

### 설치

- **Claude Desktop 확장** — 릴리스 파일 [`fin-checkup.mcpb`](https://github.com/younghwan91/fin-checkup/releases/download/v0.3.1/fin-checkup.mcpb)를 두 번 눌러 설치합니다. 공식 MCP Registry 항목 `io.github.younghwan91/fin-checkup` 도 0.3.1 로 올라갑니다.
- 키 없이 터미널에서(저장소를 받지 않고): `uvx --from "fin-checkup @ git+https://github.com/younghwan91/fin-checkup" fin-checkup checkup 삼성전자`

숫자가 원문과 다르면 [숫자가 이상해요](https://github.com/younghwan91/fin-checkup/issues/new?template=data.yml)로 알려 주세요.

본 결과는 공시 수치를 공개된 재무비율 공식으로 계산한 측정값입니다. 투자권유·자문이 아니며, 데이터 정확성과 이용에 따른 손익에 책임지지 않습니다.

## [0.3.0] — 2026-12-21

**DART 인증키 없이 터미널에서 바로 진단되고, 은행·증권의 현금흐름과 미국 회사를 업종에 맞게 봅니다.**

> **English summary.** `checkup` now works without a DART API key by reading the public site JSON, and prints each metric's formula and thresholds. Bank and brokerage cash-flow metrics are no longer rated as if they were a manufacturer's (⊘ instead of 🔴). US companies get sector rules from their SEC SIC code. Every site page now links to this repository, and the MCP server, plugin and extensions say plainly that no API key is needed. Companies in KSIC 64 are now compared with peers of their own kind (banks with banks, non-financial holdings with holdings), and the site is readable on phones.

### 달라진 것

- **키 없이 `checkup`** — 전에는 인증키가 없으면 "먼저 sync 를 실행했나요?"로 끝났고 `sync` 에도 키가 필요했습니다. 이제 키가 없으면 공개 사이트의 JSON 을 읽고, 화면 머리에 출처와 기준일을 적습니다. 사이트에 없는 연도는 없다고 알립니다. (#166)
- **터미널에도 계산식과 경계값** — `checkup`·`us` 출력의 지표마다 계산식과 판정 기준이 한 줄씩 붙습니다. 색과 값만 나오던 곳이었습니다. (#171)
- **은행·증권·금융지주의 현금흐름은 ⊘** — 대출금·예수금의 증감이 영업활동에 들어가 영업현금흐름의 부호가 대출·예금 규모를 따라갑니다. 48곳 가운데 2024 사업연도 28곳, 2025 사업연도 24곳에 🔴 가 붙고 있었습니다. 영업활동현금흐름·현금흐름/순이익·잉여현금흐름을 판정하지 않고 대신 볼 것을 적습니다. 리츠·항공·바이오처럼 값이 치우쳤을 뿐인 업종은 그대로 판정합니다. (#161)
- **미국 회사에 업종 규칙** — SEC SIC 코드로 업종을 정합니다. JPMorgan 의 부채비율 🔴 1,120.87% 는 국내 은행과 같이 ⊘ 가 됩니다. 10-K 에 부채총계 줄이 없는 회사는 회계 항등식으로 같은 값을 계산합니다. `us` 는 그 회사의 가장 최근 10-K 회계연도를 봅니다. 미국 회사의 음수 자기자본에는 국내 상장규정 용어("완전자본잠식")를 붙이지 않습니다. (#160, #159, #164, #203)
- **위험 신호의 규정 안내를 조문 번호와 함께** — 유가증권시장과 코스닥시장의 요건을 따로 적습니다. 두 시장이 아닌 회사(코넥스·미국)에는 안내를 붙이지 않습니다. 자본잠식은 거래소와 같이 비지배지분을 뺀 자기자본으로 판정합니다. (#157, #163)
- **KSIC 64 업종은 금융·비금융을 나눠 비교** — 금융지주·은행과 비금융 지주회사가 한 비교군(119곳, ROA 중앙값 2.14%)에 섞여 있었습니다. 이제 금융 쪽 24곳은 금융끼리, 비금융 쪽 96곳은 비금융끼리 비교합니다. 경계값과 업종 판정, 업종 페이지는 그대로입니다. (#223)
- **cp949 콘솔에서도 실행** — Windows 의 cp949 콘솔에서 첫 명령이 `UnicodeEncodeError` 로 멈추던 것을 고쳤습니다. 오류 안내의 설치 명령은 그 환경에서 실제로 돌아가는 꼴(`uvx --from …`)로 적습니다. (#219)
- **이름이 애매하면 후보를 보여 줍니다** — 전에는 "삼성"처럼 여러 회사에 맞는 이름을 넣으면 첫 결과로 진단했습니다. 이제 CLI·API·MCP 가 후보(이름·종목코드)를 보여 주고 멈춥니다. 맞은 곳이 모두 몇 곳이고 몇 곳을 보여 주는지도 적습니다("21곳 중 10곳"). (#205, #219)

### 사이트

- 모든 페이지의 머리와 바닥에 이 저장소 링크와 "MIT 오픈소스" 한 줄. 회사 페이지에는 별 요청을 넣지 않습니다. (#195, #212)
- 회사 페이지에 **5개년 신호 표**(5년 × 지표 17개, 값과 신호 모양)와 연간·최근 분기 전환. (#141, #149)
- 업종 목록에 업종별 위험 신호 비율, 시장·업종 페이지에 지표 17개의 신호 구성 막대. (#141, #146, #150)
- 밝은·어두운 테마 전환, 분수 꼴로 보이는 계산식. 바깥 스크립트 없이 그립니다. (#145)
- 외화로 보고한 회사의 차트에 그 통화를 적습니다(엔화가 "달러"로 보이던 것). 단위가 10³·10⁶ 배 뛴 해와 보고 통화가 바뀐 해는 "단위 확인 필요"로 표시하고 차트 축에서 뺍니다. 회계기간이 6개월인 해는 머리에 적습니다. 판정은 그대로입니다. (#198, #213)
- 산출 방법 문서 `docs/METHODOLOGY.md`. (#213)
- 휴대폰 화면: 업종·시장 차트 글자를 줄이지 않고 옆으로 밀어 보게 하고, 줄 링크의 누르는 높이를 24px 이상으로, 비교 표에 두 회사가 함께 보이게, 5개년 표는 최근 해부터 보이게 했습니다. 업종 히트맵은 판정한 회사만 분모로 세고, 판정한 회사가 10곳 미만인 칸은 비율 대신 빗금으로 둡니다. (#226)
- `/agents/` 를 개발자용 첫 화면으로(설치 명령과 복사 단추). 정적 JSON·회사 마크다운·`llms.txt`·MCP 안내에 저장소 주소를 적습니다. (#218)
- 지표 해설 페이지 제목에 "뜻·계산식·경계값". (#168)

### 해설·접근성·예제

- 용어집 60 → 78개. 상장규정 용어(투자주의환기종목, 상장적격성 실질심사 등)와 금융업에서 대신 볼 지표(BIS 자기자본비율, K-ICS, NIM, CIR, LCR). (#165, #167)
- 지표 짧은 설명에서 회사에 딱지를 붙이는 말을 사실 문장으로 바꿨습니다. (#154)
- 매출이 0 인 회사의 이익률, 총자산·유동부채가 0 인 회사의 비율은 "계정을 찾지 못했다"가 아니라 그 사실을 적습니다. (#170, #202)
- Streamlit 화면에서 색만으로 뜻을 전하던 세 곳에 글자·모양·선 무늬를 더했습니다. API 와 Streamlit 은 면책 문구 정본을 그대로 씁니다. (#162, #199)
- 옅은 신호(주의 ▲·해당 없음 ⊘)의 모양과 입력칸 테두리를 배경 대비 3:1 이상으로. (#215)
- 정적 JSON 을 읽는 JavaScript 예제(`examples/compare_signals.mjs`, Node 18+ 내장 `fetch` 만)와 영어 문서 두 개(`docs/embed.en.md`, `docs/api-static.en.md`). (#158, #155, #156)
- README 첫 화면을 다시 찍은 데모 GIF(밝은·어두운 두 벌)와 측정 결과 한 장으로. (#214)

### 안쪽

- 정적 감사 결과(`AUDIT_MASTER.md`)와 핵심 파일 리뷰(`docs/code_reviews/`)를 공개하고, 그 High 3건(데이터가 빠진 해를 건너뛰던 "N년 연속", 페이지 상한에서 잘리던 공시 조회, 조회마다 새로 맺던 연결)을 고쳤습니다. 알림 발송은 여전히 실제 메신저 API 로 검증된 적이 없습니다. (#174, #176, #177)
- DART 호출: 알림 워커의 호출도 일별 사용량에 기록하고, API `/checkup` 은 일별 한도를 넘거나 있을 수 없는 연도면 캐시만 봅니다. JSON 이 아닌 응답(점검 페이지)은 오류로 올리고 재시도하지 않습니다. `collect` 는 모든 단계에서 시간 제한을 봅니다. (#200, #201, #204, #206, #207)
- MCP Registry·Gemini 확장·Claude Code 플러그인·마켓플레이스 설명에 "키 없이"를 적었습니다. API 문서와 MCP User-Agent 의 버전은 `fin_checkup.__version__` 하나에서 읽습니다. (#211)
- 키 없는 MCP 도구는 DuckDB 를 불러오지 않습니다(첫 진단이 가벼워집니다). (#222)
- 배포본을 PyPI 에 올릴 수 있는 꼴로(라이선스·분류·`README.pypi.md`, `mcp<3`) 정리하고, 잠금 파일 없이 설치해 보는 `package` CI 잡과 매일 세 OS 에서 플러그인 설정 그대로 설치·진단해 보는 canary 를 더했습니다. PyPI 에는 아직 올리지 않습니다. (#231)
- CI 가 브라우저 테스트를 실제로 돌리고, 브라우저가 없으면 건너뛰지 않고 실패합니다. 이때 드러난 한글 글꼴 대체 문제를 고쳤습니다. (#220)
- 테스트 함수 1,271 → 1,500개 이상. 경계값·0·누락 입력을 보는 엣지 케이스가 들어갔습니다. (#178)
- 타입 힌트·독스트링, 린트와 타입 검사 잡 분리, pre-commit 설정, 사이트 빌드 속도. (#173, #175, #190, #191, #193, #208, #209, #210)
- 나머지 고침: 예제의 한 줄 오류 안내(#143), IndexNow 재시도(#138), 의존성 갱신(#151, #152), README 정리(#142, #194, #196).

### 설치

- **Claude Desktop 확장** — 릴리스 파일 [`fin-checkup.mcpb`](https://github.com/younghwan91/fin-checkup/releases/download/v0.3.0/fin-checkup.mcpb)를 두 번 눌러 설치합니다. 공식 MCP Registry 항목 `io.github.younghwan91/fin-checkup` 도 0.3.0 으로 올라갑니다.
- 키 없이 터미널에서(저장소를 받은 뒤): `uv sync --all-extras` → `uv run python -m fin_checkup.cli checkup 005930`

숫자가 원문과 다르면 [숫자가 이상해요](https://github.com/younghwan91/fin-checkup/issues/new?template=data.yml)로 알려 주세요.

본 결과는 공시 수치를 공개된 재무비율 공식으로 계산한 측정값입니다. 투자권유·자문이 아니며, 데이터 정확성과 이용에 따른 손익에 책임지지 않습니다.

## [0.2.0] — 2026-11-27

- **시장 전체 공유 카드** — `/market/` 과 지표 페이지 17개(`/m/<지표>/`)에 공유 이미지(`og/market.png`·`og/m/<지표>.png`)를 붙였다.
  상장사 전체의 신호 비율과 곳 수, 경계값, 계산식, 출처, 면책 문구를 싣는다. 회사 이름은 넣지 않는다.
  `site cards --market` 은 카테고리마다 한 장씩, 7장짜리 시장 카드뉴스 덱을 만든다.
- **카드뉴스 고침** — 설명을 문장 중간에서 자르지 않는다. 금융업 덱에도 요약에서 센 지표가 모두 나온다. ROA·ROE 에 작년 값을 붙이고, 문장을 해요체로 맞췄다.
- **Dataset 구조화 데이터** — `/agents/` 의 JSON-LD 가 정적 JSON(`api/index.json`·`api/c/<종목코드>.json`)을 schema.org
  `Dataset` 으로 알린다(Google 데이터세트 검색). 라이선스 칸은 원천 데이터의 OpenDART 이용약관 — 데이터에 MIT 를 붙이지 않는다.
- **IndexNow** — 사이트 배포가 끝나면 그 빌드에서 바뀐 페이지 주소를 IndexNow(Bing·네이버·Yandex·Seznam)에 알린다.
  검색 엔진 계정이 없어도 된다. 처음 한 번은 색인 페이지 전부.
- **검색어에 맞춘 제목** — 회사 페이지 `삼성전자 재무제표 신호등 — 부채비율·영업이익률·ROE 등 17개 지표 (2025)`,
  업종 페이지 `… 업종 재무비율 — 상장사 N곳 중앙값·사분위 (2025)`. og:·twitter: 제목도 같이 바뀐다.
- **최근 분기** — 회사 페이지·회사 JSON(`latest_quarter`)·마크다운·MCP `diagnose_company` 에 사업보고서 뒤에 나온 분기·반기보고서의
  매출·영업이익·순이익(그 분기 석 달, 1년 전 같은 분기와 나란히)과 자산·부채·자본·부채비율을 판정 없이 싣는다. 신호등은 그대로
  사업보고서로만 매긴다. 연간 부채비율이 ⊘ 인 업종은 분기 부채비율도 ⊘. DART 다중회사 주요계정으로 분기당 ~28회 호출.
- **Gemini CLI 확장** — `gemini extensions install https://github.com/younghwan91/fin-checkup` 으로 MCP 서버와 측정 규칙
  (`GEMINI.md`)을 함께 설치한다. DART 키 칸은 선택(키체인 저장). 저장소 루트 `gemini-extension.json` 버전은 릴리스 태그 확인에 들어간다.
- **Claude Desktop 확장** — 릴리스 파일 [`fin-checkup.mcpb`](https://github.com/younghwan91/fin-checkup/releases/download/v0.2.0/fin-checkup.mcpb)
  를 두 번 눌러 설치. 공식 MCP Registry 항목 `io.github.younghwan91/fin-checkup` 도 0.2.0 으로 올라간다.

본 결과는 공시 수치를 공개된 재무비율 공식으로 계산한 측정값입니다. 투자권유·자문이 아니며, 데이터 정확성과 이용에 따른 손익에 책임지지 않습니다.

## [0.1.1] — 2026-11-23

첫 버전 릴리스입니다. (`v0.1.0` 태그는 릴리스 워크플로가 번들을 만들기 전에 멈춰 릴리스·레지스트리 항목이 없습니다 —
내용은 같고, 테스트 의존성 `pyyaml` 을 `dev` extra 에 적었습니다.)

- **사이트** — [younghwan91.github.io/fin-checkup](https://younghwan91.github.io/fin-checkup/): 상장사 2,642곳(코스피·코스닥·코넥스)의
  재무 지표 17개를 신호(🟢정상 🟡주의 🔴위험 ⚪측정값 ⊘해당 없음 ⚫데이터 없음)로. 지표마다 계산식·경계값·작년 값·같은 업종
  분포를 함께 보여 주고, 최근 위험 공시는 사실과 DART 원문 링크만. 회사 비교, 지표·업종 해설, 정적 JSON·피드·배지.
- **에이전트가 읽는 길** — `llms.txt`·`llms-full.txt`, 회사별 마크다운, `openapi.json`. ChatGPT·Claude.ai 에 주소만 붙여 넣으면 된다.
- **MCP 서버** `fin-checkup-mcp` — 도구 8개(회사 찾기·진단·지표 해설·비교·위험 공시·데이터 상태·설치 상태·설치 안내).
  키 없이 공개 사이트를 읽고, 원하면 개인 OpenDART 키로 사이트에 없는 회사·연도를 받아 온다.
- **Claude Desktop 확장** — 릴리스 파일 [`fin-checkup.mcpb`](https://github.com/younghwan91/fin-checkup/releases/download/v0.1.1/fin-checkup.mcpb)
  를 두 번 눌러 설치(uv·git 불필요, DART 키 칸은 선택). 공식 MCP Registry 항목 `io.github.younghwan91/fin-checkup`.
- **Claude Code 플러그인** — `claude plugin marketplace add younghwan91/fin-checkup` → `claude plugin install fin-checkup@fin-checkup`
  (진단·비교·설치 스킬 + MCP). Codex·Cursor·Copilot 용 Agent Skills 사본(`.agents/skills/`).
- **설치 도우미** `fin-checkup setup` — 키 없이 되는 것부터 점검하고, OpenDART 키는 화면·로그에 남기지 않고 사용자 설정 파일에 넣는다.
- **자동 데이터** — 매일 DART 증분 수집 → `data-*` 스냅샷 릴리스 → 사이트 다시 만들기.

본 결과는 공시 수치를 공개된 재무비율 공식으로 계산한 측정값입니다. 투자권유·자문이 아니며, 데이터 정확성과 이용에 따른 손익에 책임지지 않습니다.
