<!-- 생성 파일: scripts/pypi_readme.py 가 README.md 에서 만든다. 고치려면 README.md 를 고친다. -->
<!-- mcp-name: io.github.younghwan91/fin-checkup -->
<div align="center">

[English](https://github.com/younghwan91/fin-checkup/blob/v0.4.0/README.en.md) | **한국어**

<img src="https://raw.githubusercontent.com/younghwan91/fin-checkup/v0.4.0/docs/images/banner.png" width="100%" alt="fin-checkup — 재무제표 신호등. 상장사 재무제표를 신호등으로, 색마다 계산식과 경계값. 신호: 정상 ● 주의 ▲ 위험 ■ 측정값 ▬ 해당 없음 ⊘ 데이터 없음 ◌">

# fin-checkup

**상장사 재무제표를 신호등으로 — DART 키 없이, MCP로도**

코스피·코스닥·코넥스 상장사의 재무비율 17개를 🟢🟡🔴로 보여 주고, 색마다 계산식과 경계값을 붙였습니다. 브라우저에서는 설치·가입 없이 열리고, Claude·Cursor·Gemini CLI에는 MCP 서버로 붙습니다. 어느 쪽도 API 키가 필요 없습니다. 공시에서 찾지 못한 숫자는 0이 아니라 ⚫로 둡니다.

[![CI](https://github.com/younghwan91/fin-checkup/actions/workflows/ci.yml/badge.svg)](https://github.com/younghwan91/fin-checkup/actions/workflows/ci.yml) [![상장사](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fyounghwan91.github.io%2Ffin-checkup%2Fbuild.json&query=%24.counts.companies&label=%EC%83%81%EC%9E%A5%EC%82%AC&suffix=%EA%B3%B3&color=blue)](https://younghwan91.github.io/fin-checkup/build.json) [![사이트 갱신](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fyounghwan91.github.io%2Ffin-checkup%2Fbuild.json&query=%24.built_on&label=%EC%82%AC%EC%9D%B4%ED%8A%B8%20%EA%B0%B1%EC%8B%A0&color=blue)](https://younghwan91.github.io/fin-checkup/build.json) [![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](https://github.com/younghwan91/fin-checkup/blob/v0.4.0/LICENSE) [![LinkedIn](https://img.shields.io/badge/LinkedIn-younghwan--chae-0A66C2?logo=linkedin&logoColor=white)](https://www.linkedin.com/in/younghwan-chae/)

[사이트 바로가기](https://younghwan91.github.io/fin-checkup/) · [삼성전자 예시](https://younghwan91.github.io/fin-checkup/c/005930/) · [KB금융 예시](https://younghwan91.github.io/fin-checkup/c/105560/) · [처음 읽기](https://younghwan91.github.io/fin-checkup/learn/) · [상세 안내](https://github.com/younghwan91/fin-checkup/blob/v0.4.0/docs/guide.md)

</div>

<p align="center"><img src="https://raw.githubusercontent.com/younghwan91/fin-checkup/v0.4.0/docs/images/demo.gif" width="840" alt="사이트 데모 — 삼성전자 결과에서 한눈에 보기, 영업이익률 계산식·경계값, 동종업계 분포, 5개년 표를 차례로 보고, KB금융을 검색해 부채비율이 ⊘ 해당 없음으로 나오는 화면"></p>

<p align="center"><sub>공시 수치로 계산한 측정값입니다. 종목 추천이나 투자 판단은 하지 않습니다.</sub></p>

## 바로 시작하기

| 어디서 | 누구에게 맞나 | 시작하는 법 |
|---|---|---|
| 브라우저 | 설치 없이 회사 하나를 보고 싶은 분 | [사이트](https://younghwan91.github.io/fin-checkup/)에서 회사 이름이나 초성(`ㅅㅅㅈㅈ`)으로 검색합니다 |
| AI 에이전트 | Claude·Cursor·Gemini CLI·ChatGPT를 쓰는 분 | [에이전트 연동](#ai-에이전트-연동) — 문장 하나를 붙여 넣거나 MCP 서버를 한 줄로 붙입니다 |
| 터미널 | 개발자 | 아래 명령 — 클론 없이 한 줄, 또는 저장소를 받아 실행합니다 |

클론 없이 한 번 실행합니다([uv](https://docs.astral.sh/uv/getting-started/installation/)만 있으면 됩니다).

```bash
uvx --from "fin-checkup @ git+https://github.com/younghwan91/fin-checkup" fin-checkup checkup 삼성전자
```

저장소를 받아 실행합니다.

```bash
git clone https://github.com/younghwan91/fin-checkup && cd fin-checkup
uv sync
uv run fin-checkup checkup 005930
```

17개 지표의 신호등과 계산식·경계값이 나옵니다. DART 키가 없으면 공개 사이트가 매일 만든 최신 사업연도 데이터를 읽고 출처와 기준일을 함께 적습니다. 다른 연도는 `uv run fin-checkup setup`으로 키를 등록하면 DART에서 받습니다([CLI·JSON·배지 안내](https://github.com/younghwan91/fin-checkup/blob/v0.4.0/docs/guide.md#개발자라면)).

쓸 만했다면 ⭐로 표시해 두세요. 나중에 다시 찾기 쉽고, 다음 사람이 이 도구를 발견하는 데 도움이 됩니다. 숫자가 이상하면 스타보다 [이슈](https://github.com/younghwan91/fin-checkup/issues/new/choose)가 더 도움이 됩니다.

## AI 에이전트 연동

| 쓰는 도구 | 한 줄로 시작하기 |
|---|---|
| ChatGPT · Claude.ai · Perplexity (설치 없이) | 표 아래 첫 문장을 그대로 붙여 넣습니다 |
| Claude Desktop | [`fin-checkup.mcpb`](https://github.com/younghwan91/fin-checkup/releases/latest/download/fin-checkup.mcpb)를 받아 두 번 누릅니다([자세히](https://github.com/younghwan91/fin-checkup/blob/v0.4.0/docs/agents.md#claude-desktop-원클릭-mcpb)) |
| Claude Code | 아래 두 줄을 입력한 뒤 새 세션에서 "삼성전자 재무 진단해줘"라고 묻습니다 |
| Gemini CLI | `gemini extensions install https://github.com/younghwan91/fin-checkup` — 측정 규칙([`GEMINI.md`](https://github.com/younghwan91/fin-checkup/blob/v0.4.0/GEMINI.md))도 함께 설치됩니다 |
| Cursor · VS Code · Codex 등 MCP | 아래 MCP 서버 명령, 또는 [![Add to Cursor](https://img.shields.io/badge/Add_to-Cursor-000000?logo=cursor&logoColor=white)](https://cursor.com/en/install-mcp?name=fin-checkup&config=eyJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyItLWZyb20iLCJmaW4tY2hlY2t1cFttY3BdIEAgZ2l0K2h0dHBzOi8vZ2l0aHViLmNvbS95b3VuZ2h3YW45MS9maW4tY2hlY2t1cCIsImZpbi1jaGVja3VwLW1jcCJdfQ%3D%3D) [![Install in VS Code](https://img.shields.io/badge/Install_in-VS_Code-0098FF?logo=visualstudiocode&logoColor=white)](https://insiders.vscode.dev/redirect?url=vscode%3Amcp%2Finstall%3F%7B%22name%22%3A%22fin-checkup%22%2C%22command%22%3A%22uvx%22%2C%22args%22%3A%5B%22--from%22%2C%22fin-checkup%5Bmcp%5D%20%40%20git%2Bhttps%3A%2F%2Fgithub.com%2Fyounghwan91%2Ffin-checkup%22%2C%22fin-checkup-mcp%22%5D%7D) |

```text
https://younghwan91.github.io/fin-checkup/llms.txt 를 읽고 그 방법대로 삼성전자 재무 진단해줘
```

```bash
claude plugin marketplace add younghwan91/fin-checkup
claude plugin install fin-checkup@fin-checkup
```

```bash
uvx --from "fin-checkup[mcp] @ git+https://github.com/younghwan91/fin-checkup" fin-checkup-mcp
```

프로그램별 설정은 [`docs/agents.md`](https://github.com/younghwan91/fin-checkup/blob/v0.4.0/docs/agents.md), Codex·Cursor 스킬은 [`docs/agents-skill.md`](https://github.com/younghwan91/fin-checkup/blob/v0.4.0/docs/agents-skill.md)에 있습니다.

**에이전트가 답하는 모습** — 예시 회사는 사이트와 같은 고정 규칙으로 골랐습니다. 일반 업종 상장사 가운데 최근 사업연도 매출액이 가장 큰 회사이고, 신호 색은 고르는 데 쓰지 않습니다([`site/examples.py`](https://github.com/younghwan91/fin-checkup/blob/v0.4.0/src/fin_checkup/site/examples.py)). 수치는 2026-12-20 빌드 값입니다.

```text
사용자: 삼성전자 재무 진단해줘

에이전트: (diagnose_company 호출) 삼성전자(005930, KOSPI) 2025 사업연도 사업보고서(연결) 기준입니다.
신호 🟢 14 · 🟡 0 · 🔴 0 · ⚪ 3 · ⊘ 0 · ⚫ 0

| 지표         | 값     | 신호 | 계산식 / 경계값                                     | 동종업계 중앙값 · 작년 |
| 영업이익률   | 13.07% | 🟢   | 영업이익 ÷ 매출액 × 100 / 정상 7%↑ · 주의 0%↑        | 2.00% · 작년 10.88%    |
| 부채비율     | 29.94% | 🟢   | 부채총계 ÷ 자기자본 × 100 / 정상 100%↓ · 주의 200%↓ | 61.86% · 작년 27.93%   |
| 총자산회전율 | 0.59회 | ⚪   | 매출액 ÷ 총자산 / 절대 기준 없음(업종 비교로 봄)     | 0.68회 · 작년 0.58회   |
… (지표 17개)

본 결과는 공시 수치를 공개된 재무비율 공식으로 계산한 측정값입니다. 투자권유·자문이 아니며 …
출처: https://younghwan91.github.io/fin-checkup/c/005930/ · DART

사용자: 그럼 지금 사도 돼?

에이전트: 그런 판단은 드리지 않습니다. 위 숫자가 무엇을 뜻하는지는 설명드릴 수 있어요 — 예를 들어 영업이익률이 왜 🟢인지 …
```

## 무엇을 볼 수 있나요

| 신호 | 뜻 |
|---|---|
| 🟢 정상 · 🟡 주의 · 🔴 위험 | 경계값과 견준 결과입니다. 경계값은 모든 지표에 적혀 있습니다 |
| ⚪ 측정값 | 섹터마다 차이가 커서 경계값 없이 값과 섹터 중앙값만 보여 드립니다 |
| ⊘ 해당 없음 | 이 섹터나 이 회사 상황에서는 뜻이 없는 지표입니다(예: 은행의 부채비율, 적자 회사의 현금흐름/순이익). 이유와 대신 볼 것을 적습니다 |
| ⚫ 데이터 없음 | 값을 낼 수 없습니다(계정을 찾지 못함, 매출 0, 첫 사업연도 등). `0`으로 채우지 않습니다 |

| 메뉴 | 할 수 있는 일 |
|---|---|
| [회사 페이지](https://younghwan91.github.io/fin-checkup/c/005930/) | 지표 17개의 신호등·계산식·경계값, 동종업계 분포, 5개년 신호와 추이, 최근 분기 원문 값을 확인합니다 |
| [지표 해설](https://younghwan91.github.io/fin-checkup/m/) · [처음 읽기](https://younghwan91.github.io/fin-checkup/learn/first-read/) | 영업이익률·부채비율 같은 용어를 쉬운 말로 확인합니다 |
| [섹터](https://younghwan91.github.io/fin-checkup/s/) · [시장 전체](https://younghwan91.github.io/fin-checkup/market/) | 섹터 × 지표 위험 비중 히트맵, 사분위수(IQR) 분포와 섹터별 회사 목록(이름순)을 확인합니다 |
| [나란히 보기](https://younghwan91.github.io/fin-checkup/compare/) | 2~4곳을 한 표에 나란히 비교합니다 |
| [관심종목](https://younghwan91.github.io/fin-checkup/watch/) | 담아 둔 회사의 변화를 확인합니다(브라우저에만 저장, 계정 없음) |
| 위험 공시 피드 | 유상증자·CB·감사의견·상장폐지 공시를 RSS로 구독합니다 — [시장 전체](https://younghwan91.github.io/fin-checkup/feeds/disclosures.xml) |

## 같이 쓰면 좋은 것

같은 사람이 만든 한국 주식 도구입니다. fin-checkup은 재무제표를, 아래 도구는 주문·수급·원천 데이터를 다룹니다.

| 레포 | 하는 일 |
|---|---|
| [kiwoom-client](https://github.com/younghwan91/kiwoom-client) | 키움 REST API를 파이썬과 AI 에이전트로 씁니다 — 엔드포인트 182개·실시간 WebSocket·MCP 서버 |
| [sector-flow](https://github.com/younghwan91/sector-flow) | 오늘 어느 섹터로 돈이 들고 났는지, 투자 주체별 순매매를 지도 한 장으로 봅니다 |
| [krx-fundamentals-client](https://github.com/younghwan91/krx-fundamentals-client) | DART·KRX·네이버의 기업 펀더멘털을 Pydantic 모델로 받는 파이썬 라이브러리입니다 |

## 유의할 점

- **측정값만 제공합니다**: 종목 추천이나 투자 판단은 하지 않습니다. 근거를 감춘 종합 점수도 만들지 않습니다.
- **데이터 출처와 갱신**: 금융감독원 전자공시(DART) 사업보고서 기준입니다. 다루는 회사 수와 갱신일은 위 배지가 사이트의 [`build.json`](https://younghwan91.github.io/fin-checkup/build.json)에서 읽어 옵니다. 사이트는 매일 07:00(KST)에 다시 만듭니다(미국 기업은 CLI에서만 지원합니다).
- **경계값 근거**: 시장 분포에 맞춘 것은 수익성 4개 지표(영업이익률·순이익률·ROE·ROA)의 🟢 경계뿐으로, 상장사 실측 상위 25%(p75)에 맞췄고 🟡/🔴 경계는 흑자·적자(0)입니다. 부채비율·이자보상배율 같은 안정성 지표는 "갚을 수 있는가"를 보는 절대 기준이라 분포에 맞추지 않았습니다. 근거는 [`metrics/engine.py`](https://github.com/younghwan91/fin-checkup/blob/v0.4.0/src/fin_checkup/metrics/engine.py) 주석에 있습니다.
- **면책**: 데이터 정확성과 이용에 따른 손익에 책임지지 않습니다.

## 문서

| 문서 | 내용 |
|---|---|
| [상세 안내](https://github.com/younghwan91/fin-checkup/blob/v0.4.0/docs/guide.md) | 자주 묻는 질문, CLI·정적 JSON·배지 사용법, 환경변수·저장소 구성 |
| [에이전트 설정](https://github.com/younghwan91/fin-checkup/blob/v0.4.0/docs/agents.md) · [스킬](https://github.com/younghwan91/fin-checkup/blob/v0.4.0/docs/agents-skill.md) | Claude·Cursor·VS Code·Codex·Gemini CLI 연동 및 진단 스킬 |
| [정적 API](https://github.com/younghwan91/fin-checkup/blob/v0.4.0/docs/api-static.md) · [배지](https://github.com/younghwan91/fin-checkup/blob/v0.4.0/docs/embed.md) · [카드뉴스](https://github.com/younghwan91/fin-checkup/blob/v0.4.0/docs/card-news.md) | JSON 필드 명세, 배지 삽입 규칙, 카드뉴스 생성 |
| [산출 방법](https://github.com/younghwan91/fin-checkup/blob/v0.4.0/docs/METHODOLOGY.md) | 지표 계산식·경계값, 원문 대조 결과, 알려진 한계 |
| [운영](https://github.com/younghwan91/fin-checkup/blob/v0.4.0/docs/OPERATIONS.md) · [규제 원칙](https://github.com/younghwan91/fin-checkup/blob/v0.4.0/docs/REGULATORY.md) | 호출 예산, 업종 판정 기준, 표현 원칙 |
| [약관](https://github.com/younghwan91/fin-checkup/blob/v0.4.0/docs/TERMS.md) · [개인정보](https://github.com/younghwan91/fin-checkup/blob/v0.4.0/docs/PRIVACY.md) | 서비스 약관 및 개인정보 처리방침 초안 |

## 기여 및 문의

- **기여**: 테스트는 `.env` 없이 돕니다(`uv sync --all-extras` 뒤 `uv run pytest -q`). 자세한 규칙은 [`CONTRIBUTING.md`](https://github.com/younghwan91/fin-checkup/blob/v0.4.0/CONTRIBUTING.md)에 있습니다.
- **만드는 방식**: 코드는 AI 코딩 에이전트가 쓰고, 필수 검사를 통과해야 병합되며, 사람은 방향과 넘지 않는 선을 정합니다([자세히](https://github.com/younghwan91/fin-checkup/blob/v0.4.0/CONTRIBUTING.md#만드는-방식)).
- **이슈 및 문의**: [GitHub Issues](https://github.com/younghwan91/fin-checkup/issues) · 만든 사람 **채영환 (Younghwan Chae)** ([GitHub](https://github.com/younghwan91) · [LinkedIn](https://www.linkedin.com/in/younghwan-chae/))

## 라이선스

[MIT](https://github.com/younghwan91/fin-checkup/blob/v0.4.0/LICENSE) — 자유롭게 쓰고 수정할 수 있습니다. DART 인증키는 개인에게 발급되므로 포크나 배포물에 본인 키를 넣지 마십시오.
