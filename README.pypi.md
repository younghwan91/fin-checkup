<!-- 생성 파일: scripts/pypi_readme.py 가 README.md 에서 만든다. 고치려면 README.md 를 고친다. -->
<!-- mcp-name: io.github.younghwan91/fin-checkup -->
<div align="center">

[English](https://github.com/younghwan91/fin-checkup/blob/v0.2.0/README.en.md) | **한국어**

<img src="https://raw.githubusercontent.com/younghwan91/fin-checkup/v0.2.0/docs/images/banner.png" width="100%" alt="fin-checkup — 재무제표 신호등. 상장사 재무제표를 신호등으로, 색마다 계산식과 경계값. 신호: 정상 ● 주의 ▲ 위험 ■ 측정값 ▬ 해당 없음 ⊘ 데이터 없음 ◌">

# fin-checkup

**상장사 재무제표를 신호등으로 읽어 주는 무료 도구**

회사 이름만 넣으면 수익성·안정성·성장성 17개 지표가 🟢🟡🔴 신호로 나옵니다. 색마다 계산식·경계값·작년 대비 막대·섹터 분포(박스앤위스커)를 함께 보여 드리며, 설치·가입·API 키가 필요 없습니다.

[![CI](https://github.com/younghwan91/fin-checkup/actions/workflows/ci.yml/badge.svg)](https://github.com/younghwan91/fin-checkup/actions/workflows/ci.yml) [![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](https://github.com/younghwan91/fin-checkup/blob/v0.2.0/LICENSE) [![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/) [![LinkedIn](https://img.shields.io/badge/LinkedIn-younghwan--chae-0A66C2?logo=linkedin&logoColor=white)](https://www.linkedin.com/in/younghwan-chae/)

[사이트 바로가기](https://younghwan91.github.io/fin-checkup/) · [삼성전자 예시](https://younghwan91.github.io/fin-checkup/c/005930/) · [KB금융 예시](https://younghwan91.github.io/fin-checkup/c/105560/) · [처음 읽기](https://younghwan91.github.io/fin-checkup/learn/) · [상세 안내](https://github.com/younghwan91/fin-checkup/blob/v0.2.0/docs/guide.md)

</div>

<p align="center"><img src="https://raw.githubusercontent.com/younghwan91/fin-checkup/v0.2.0/docs/images/demo.gif" width="840" alt="사이트 데모 — 첫 화면에서 초성 ㅅㅅㅈㅈ로 삼성전자를 찾고, 한눈에 보기(신호 요약·비율 바)와 영업이익률 카드의 박스앤위스커 분포, 5개년 신호 히트맵, 지표 해설을 확인하는 화면"></p>

<p align="center"><sub>공시 수치로 계산한 측정값입니다. 종목 추천이나 투자 판단은 하지 않습니다.</sub></p>

## 바로 시작하기

AI 도구에 연결하는 가장 빠른 방법입니다. 키나 가입 없이 공개 사이트 데이터를 읽습니다.

| 쓰는 도구 | 한 줄로 시작하기 |
|---|---|
| Claude Desktop | [`fin-checkup.mcpb`](https://github.com/younghwan91/fin-checkup/releases/latest/download/fin-checkup.mcpb)를 받아 두 번 누릅니다 |
| Claude Code | 아래 두 줄을 입력한 뒤 새 세션에서 "삼성전자 재무 진단해줘"라고 묻습니다 |
| Gemini CLI | `gemini extensions install https://github.com/younghwan91/fin-checkup` |
| Cursor · VS Code · Codex 등 MCP | `uvx --from "fin-checkup[mcp] @ git+https://github.com/younghwan91/fin-checkup" fin-checkup-mcp` |

```bash
claude plugin marketplace add younghwan91/fin-checkup
claude plugin install fin-checkup@fin-checkup
```

- **브라우저에서 보기**: [사이트](https://younghwan91.github.io/fin-checkup/)에서 회사 이름이나 초성(`ㅅㅅㅈㅈ`)으로 바로 검색합니다.
- **AI에게 물어보기**: ChatGPT·Claude에 [아래 문장](#ai-에이전트-연동)을 붙여 넣으면 표와 계산식으로 답합니다.
- **터미널에서 실행하기**: 개발자라면 로컬에서도 바로 실행합니다([자세한 CLI·JSON·배지 안내](https://github.com/younghwan91/fin-checkup/blob/v0.2.0/docs/guide.md#개발자라면)).

```bash
uv sync --all-extras
uv run python -m fin_checkup.cli checkup 005930
```

실행하면 국내 상장사 17개 재무 지표의 신호등과 계산식·경계값이 나옵니다(섹터 중앙값은 사이트의 회사 페이지 참고). DART 키가 없어도 공개 사이트가 매일 만든 최신 사업연도 데이터를 읽고 출처와 기준일을 함께 적으며, 다른 연도는 `cli setup`으로 키를 등록해 DART에서 받습니다.

## 무엇을 볼 수 있나요

| 신호 | 뜻 |
|---|---|
| 🟢 정상 · 🟡 주의 · 🔴 위험 | 경계값과 견준 결과입니다. 경계값은 모든 지표에 적혀 있습니다 |
| ⚪ 측정값 | 섹터마다 차이가 커서 경계값 없이 값과 섹터 중앙값만 보여 드립니다 |
| ⊘ 해당 없음 | 이 섹터에 맞지 않는 지표입니다(예: 은행의 부채비율). 대신 볼 지표를 알려 드립니다 |
| ⚫ 데이터 없음 | 공시에서 숫자를 찾지 못했습니다. `0`으로 채우지 않습니다 |

**예시** — 삼성전자 2025년 영업이익률 **13.07% 🟢**: 기준 *7% 이상이면 정상* · 작년 10.88% · 같은 섹터 294곳 분포(가운데 50% 위) · 섹터 중앙값 2.00%.

| 메뉴 | 할 수 있는 일 |
|---|---|
| [회사 페이지](https://younghwan91.github.io/fin-checkup/c/005930/) | 한눈에 보기(신호 비율 바·요약), 지표 17개 신호등과 박스앤위스커 동종업계 분포, 5개년 × 17개 지표 신호 히트맵·시계열 추이, 최근 분기 원문 값을 확인합니다 |
| [지표 해설](https://younghwan91.github.io/fin-checkup/m/) · [처음 읽기](https://younghwan91.github.io/fin-checkup/learn/first-read/) | 영업이익률·부채비율 같은 용어를 쉬운 말로 확인합니다 |
| [섹터](https://younghwan91.github.io/fin-checkup/s/) · [시장 전체](https://younghwan91.github.io/fin-checkup/market/) | 섹터 × 지표 위험 비중 히트맵, 100% 신호 구성 막대, 사분위수(IQR) 분포 차트와 섹터별 회사 목록(이름순)을 확인합니다 |
| [나란히 보기](https://younghwan91.github.io/fin-checkup/compare/) | 2~4곳을 한 표에 나란히 비교합니다 |
| [관심종목](https://younghwan91.github.io/fin-checkup/watch/) | 담아 둔 회사의 변화를 확인합니다(브라우저에만 저장, 계정 없음) |
| 위험 공시 피드 | 유상증자·CB·감사의견·상장폐지 공시를 RSS로 구독합니다 — [시장 전체](https://younghwan91.github.io/fin-checkup/feeds/disclosures.xml) |

## AI 에이전트 연동

**1) 설치 없이 — ChatGPT · Claude.ai · Perplexity**

```text
https://younghwan91.github.io/fin-checkup/llms.txt 를 읽고 그 방법대로 삼성전자 재무 진단해줘
```

**2) Claude Code** — [바로 시작하기](#바로-시작하기)의 두 줄을 입력한 뒤 새 세션에서 "진단해줘"라고 묻습니다.

**3) Cursor · VS Code · Claude Desktop · Codex (MCP 서버)** — [![Add to Cursor](https://img.shields.io/badge/Add_to-Cursor-000000?logo=cursor&logoColor=white)](https://cursor.com/en/install-mcp?name=fin-checkup&config=eyJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyItLWZyb20iLCJmaW4tY2hlY2t1cFttY3BdIEAgZ2l0K2h0dHBzOi8vZ2l0aHViLmNvbS95b3VuZ2h3YW45MS9maW4tY2hlY2t1cCIsImZpbi1jaGVja3VwLW1jcCJdfQ%3D%3D) [![Install in VS Code](https://img.shields.io/badge/Install_in-VS_Code-0098FF?logo=visualstudiocode&logoColor=white)](https://insiders.vscode.dev/redirect?url=vscode%3Amcp%2Finstall%3F%7B%22name%22%3A%22fin-checkup%22%2C%22command%22%3A%22uvx%22%2C%22args%22%3A%5B%22--from%22%2C%22fin-checkup%5Bmcp%5D%20%40%20git%2Bhttps%3A%2F%2Fgithub.com%2Fyounghwan91%2Ffin-checkup%22%2C%22fin-checkup-mcp%22%5D%7D)

- **Claude Desktop 원클릭**: [`fin-checkup.mcpb`](https://github.com/younghwan91/fin-checkup/releases/latest/download/fin-checkup.mcpb)를 받아 두 번 누르면 설치됩니다([자세히](https://github.com/younghwan91/fin-checkup/blob/v0.2.0/docs/agents.md#claude-desktop-원클릭-mcpb)).
- **Gemini CLI 확장**: `gemini extensions install https://github.com/younghwan91/fin-checkup` — MCP 서버와 측정 규칙([`GEMINI.md`](https://github.com/younghwan91/fin-checkup/blob/v0.2.0/GEMINI.md))을 함께 설치합니다.
- **MCP 서버 명령** ([uv](https://docs.astral.sh/uv/getting-started/installation/)·git 필요): `uvx --from "fin-checkup[mcp] @ git+https://github.com/younghwan91/fin-checkup" fin-checkup-mcp`
- 프로그램별 설정은 [`docs/agents.md`](https://github.com/younghwan91/fin-checkup/blob/v0.2.0/docs/agents.md), Codex·Cursor 스킬은 [`docs/agents-skill.md`](https://github.com/younghwan91/fin-checkup/blob/v0.2.0/docs/agents-skill.md)에 있습니다.

<details>
<summary>에이전트 응답 예시 (에코프로, 2025 사업연도 일부)</summary>

```text
에코프로 (086520, KOSDAQ): 2025 사업연도 사업보고서(연결) 기준. 신호 🟢 2 · 🟡 6 · 🔴 5 · ⚪ 3 · ⊘ 1 · ⚫ 0

| 지표       | 값      | 신호 | 계산식 / 경계값                                  | 업종 중앙값 · 작년        |
| 부채비율   | 117.92% | 🟡   | 부채총계 ÷ 자기자본 × 100 / 정상 100%↓ · 주의 200%↓ | 61.58% · 작년 112.02%     |
| 이자보상배율 | 1.58배 | 🟡   | 영업이익 ÷ 이자비용 / 정상 3배↑ · 주의 1배↑        | 4.24배 · 작년 -2.50배     |
| 현금흐름/순이익 | —  | ⊘    | 적자 구간에서는 이 비율이 뜻을 잃어 계산하지 않음 — 영업활동현금흐름을 대신 보세요 |

본 결과는 공시 수치를 공개된 재무비율 공식으로 계산한 측정값입니다. 투자권유·자문이 아니며 …
출처: https://younghwan91.github.io/fin-checkup/c/086520/ · DART
```
</details>

## 같이 쓰면 좋은 것

같은 사람이 만든 한국 주식 도구입니다. fin-checkup은 재무제표를, 아래 도구는 주문·수급·원천 데이터를 다룹니다.

| 레포 | 하는 일 |
|---|---|
| [kiwoom-client](https://github.com/younghwan91/kiwoom-client) | 키움 REST API를 파이썬과 AI 에이전트로 씁니다 — 엔드포인트 182개·실시간 WebSocket·MCP 서버 |
| [sector-flow](https://github.com/younghwan91/sector-flow) | 오늘 어느 섹터로 돈이 들고 났는지, 투자 주체별 순매매를 지도 한 장으로 봅니다 |
| [krx-fundamentals-client](https://github.com/younghwan91/krx-fundamentals-client) | DART·KRX·네이버의 기업 펀더멘털을 Pydantic 모델로 받는 파이썬 라이브러리입니다 |

## 유의할 점

- **측정값만 제공합니다**: 종목 추천이나 투자 판단은 하지 않습니다. 근거를 감춘 종합 점수도 만들지 않습니다.
- **데이터 출처와 갱신**: 금융감독원 전자공시(DART) 사업보고서 기준 2,642곳을 다루며, 사이트는 매일 07:00(KST)에 다시 만듭니다(미국 기업은 CLI에서만 지원합니다).
- **경계값 근거**: 🟢/🟡/🔴 경계는 실제 상장사 분포(분위수)에 맞췄으며 [`metrics/engine.py`](https://github.com/younghwan91/fin-checkup/blob/v0.2.0/src/fin_checkup/metrics/engine.py) 주석에 근거가 있습니다.
- **면책**: 데이터 정확성과 이용에 따른 손익에 책임지지 않습니다.

## 문서

| 문서 | 내용 |
|---|---|
| [상세 안내](https://github.com/younghwan91/fin-checkup/blob/v0.2.0/docs/guide.md) | 자주 묻는 질문, CLI·정적 JSON·배지 사용법, 환경변수·저장소 구성 |
| [에이전트 설정](https://github.com/younghwan91/fin-checkup/blob/v0.2.0/docs/agents.md) · [스킬](https://github.com/younghwan91/fin-checkup/blob/v0.2.0/docs/agents-skill.md) | Claude·Cursor·VS Code·Codex·Gemini CLI 연동 및 진단 스킬 |
| [정적 API](https://github.com/younghwan91/fin-checkup/blob/v0.2.0/docs/api-static.md) · [배지](https://github.com/younghwan91/fin-checkup/blob/v0.2.0/docs/embed.md) · [카드뉴스](https://github.com/younghwan91/fin-checkup/blob/v0.2.0/docs/card-news.md) | JSON 필드 명세, 배지 삽입 규칙, 카드뉴스 생성 |
| [운영](https://github.com/younghwan91/fin-checkup/blob/v0.2.0/docs/OPERATIONS.md) · [규제 원칙](https://github.com/younghwan91/fin-checkup/blob/v0.2.0/docs/REGULATORY.md) | 호출 예산, 업종 판정 기준, 표현 원칙 |
| [약관](https://github.com/younghwan91/fin-checkup/blob/v0.2.0/docs/TERMS.md) · [개인정보](https://github.com/younghwan91/fin-checkup/blob/v0.2.0/docs/PRIVACY.md) | 서비스 약관 및 개인정보 처리방침 초안 |

## 기여 및 문의

- **기여**: 테스트는 `.env` 없이 돕니다(`uv run pytest -q`). 자세한 규칙은 [`CONTRIBUTING.md`](https://github.com/younghwan91/fin-checkup/blob/v0.2.0/CONTRIBUTING.md)에 있습니다.
- **이슈 및 문의**: [GitHub Issues](https://github.com/younghwan91/fin-checkup/issues) · 만든 사람 **채영환 (Younghwan Chae)** ([GitHub](https://github.com/younghwan91) · [LinkedIn](https://www.linkedin.com/in/younghwan-chae/))

## 라이선스

[MIT](https://github.com/younghwan91/fin-checkup/blob/v0.2.0/LICENSE) — 자유롭게 쓰고 수정할 수 있습니다. DART 인증키는 개인에게 발급되므로 포크나 배포물에 본인 키를 넣지 마십시오.
