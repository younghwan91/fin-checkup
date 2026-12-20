# Changelog

버전은 코드 릴리스(`v*` 태그)입니다. 데이터 스냅샷(`data-*` 릴리스)은 매일 따로 올라가며 여기에 적지 않습니다.

## [Unreleased]

- **업종 위치를 한 가지 말로** — 정적 JSON `peer.summary`·MCP·Streamlit 의 "상위 N%" 를 회사 페이지 분포 그림과 같은
  "가운데 50% 위·안·아래" 로 바꿨다. 정적 JSON `peer` 에 `p10`·`q1`·`q3`·`p90`·`position` 을 더했다(필드를 지우지 않았고
  `percentile` 숫자도 그대로 — 판은 1 그대로).
- **MCP `diagnose_company` 결과를 정적 JSON 과 같은 스키마로** — `signal` 은 `{key, emoji, label}` 객체, `last_year` 는
  `delta`, `peer.scope` 는 `industry`/`market`. `signal_key`·`peer_median`·`site_summary_ko`·`site_agent_guidance` 를 뺐고,
  `why` 는 회사 페이지 카드와 같은 문장(업종·작년 괄호 없이), ⊘·⚫ 의 `note` 는 `why` 가 다시 말해 비운다.
  `compare_companies` 의 `signal` 도 같은 객체다.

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
