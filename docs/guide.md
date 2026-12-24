# fin-checkup 상세 안내

**한국어** | [English](guide.en.md)

처음이라면 [README](../README.md) 부터.

<!-- toc -->
- [자주 묻는 것](#자주-묻는-것)
- [개발자라면](#개발자라면)
- [데이터 라이선스 및 면책](#데이터-라이선스-및-면책)
- [설정](#설정)
- [저장소 구성](#저장소-구성)
<!-- /toc -->

## 자주 묻는 것

<details>
<summary>사라·팔라고 알려 주나요?</summary>

아닙니다. 공시 숫자를 공개된 공식으로 계산한 **측정값**만 보여 줍니다. 무엇을 사고팔지는 말하지 않고, 지표 순위표도 만들지 않습니다. 지키는 선은 [docs/REGULATORY.md](REGULATORY.md) 에 있습니다.
</details>

<details>
<summary>데이터는 어디서 오고 언제 바뀌나요?</summary>

금융감독원 전자공시(DART) 사업보고서입니다. 코스피·코스닥·코넥스 상장사의 최신 사업연도 값과 최근 5개 사업연도 추이가 있습니다. 회사 수·사업연도·기준일은 빌드할 때마다 [`build.json`](https://younghwan91.github.io/fin-checkup/build.json)(`counts.companies`·`fiscal_year`·`built_on`)에 적힙니다. 사이트는 매일 07:00(KST)에 다시 만들어지며, 위험 공시는 매일, 재무제표는 새 사업보고서가 나오면 반영됩니다. 브라우저와 AI 에이전트는 이 정적 사이트만 읽습니다.
</details>

<details>
<summary>기준값(🟢/🟡/🔴 경계)은 누가 정했나요?</summary>

시장 분포에 맞춘 것은 수익성 4개 지표(영업이익률·순이익률·ROE·ROA)의 🟢 경계뿐입니다. 상장사 실측 상위 25%(p75)에 맞췄고, 🟡/🔴 경계는 흑자·적자(0)입니다. 부채비율·이자보상배율 같은 안정성 지표는 "갚을 수 있는가"를 보는 절대 기준이라 분포에 맞추지 않았습니다. 근거는 [`metrics/engine.py`](../src/fin_checkup/metrics/engine.py) 주석에 있고, 모든 지표 옆에 기준이 적혀 있습니다. 같은 업종 비교는 업종코드(KSIC 앞 두 자리) 기준이며, 업종 표본이 5곳 미만이면 전체 상장사와 견줍니다.
</details>

<details>
<summary>숫자가 이상해요.</summary>

회사 코드·지표·DART 원문 링크와 함께 [이슈 "데이터가 이상해요"](https://github.com/younghwan91/fin-checkup/issues/new/choose) 로 알려 주세요. 실제로 이자보상배율·FCF·매출 증가율 같은 계산 오류를 사용자 관점 점검으로 여럿 고쳤습니다.
</details>

## 개발자라면

**CLI** — 국내는 DART, 미국 상장사는 SEC EDGAR 를 씁니다(미국 기업은 CLI 에서만 지원합니다).

```bash
uv sync --all-extras
uv run python -m fin_checkup.cli checkup 005930 # 국내 건강검진 — 키가 없으면 공개 사이트 데이터(최근 사업연도)로
uv run python -m fin_checkup.cli setup          # DART 키 넣기 — 화면·로그에 남기지 않음. 다른 연도·사이트에 없는 회사용
uv run python -m fin_checkup.cli sync           # 종목 목록 (키를 넣은 뒤 최초 1회)
uv run python -m fin_checkup.cli us AAPL        # 미국 (SEC_USER_AGENT 필요)
uv run python -m fin_checkup.cli --help         # watch · poll · serve · site build …
```

**정적 JSON** — 회사 페이지와 같은 값이며 키·호출 제한이 없습니다. 필드는 [`docs/api-static.md`](api-static.md), 명세는 [`openapi.json`](https://younghwan91.github.io/fin-checkup/openapi.json), 예제는 [`examples/`](../examples/README.md) 에서 볼 수 있습니다.

```bash
curl -s https://younghwan91.github.io/fin-checkup/api/c/005930.json | jq '.metrics[] | {label, value_text, signal: .signal.emoji}'
```

**배지** — 블로그·README 용 신호 개수 배지입니다. 근거가 있는 회사 페이지로 꼭 감싸 주세요([`docs/embed.md`](embed.md)). 카드뉴스 생성은 [`docs/card-news.md`](card-news.md) 에 있습니다.

```markdown
[![fin-checkup 삼성전자 2025 재무 신호등](https://younghwan91.github.io/fin-checkup/badge/005930.svg)](https://younghwan91.github.io/fin-checkup/c/005930/)
```

**기여** — 테스트는 `.env` 없이 돕니다(`uv run pytest -q`). 해설·용어집·업종 설명을 고치는 법은 [`CONTRIBUTING.md`](../CONTRIBUTING.md) 에 있습니다.

<details>
<summary>키와 알림 채널</summary>

| 키 | 어디서 | 무엇에 |
|---|---|---|
| `DART_API_KEY` | [opendart.fss.or.kr](https://opendart.fss.or.kr) — 이메일만, 즉시 | CLI 로 국내 기업 직접 수집 |
| `SEC_USER_AGENT` | 직접 작성 (`fin-checkup you@example.com`) | 미국 기업 수집 |
| `TELEGRAM_BOT_TOKEN` | [@BotFather](https://t.me/BotFather) — 무료 | 텔레그램 봇 (실제 발송은 아직 검증되지 않았으며, 현재 동작하는 알림은 RSS/Atom 피드입니다) |

DART 약관 제19조에 따라 인증키를 다른 사람에게 넘기면 안 됩니다. `.env` 는 커밋되지 않습니다.
운영 문서: [OPERATIONS](OPERATIONS.md) · [REGULATORY](REGULATORY.md) · [TERMS](TERMS.md) · [PRIVACY](PRIVACY.md)
</details>

## 데이터 라이선스 및 면책

조회하는 데이터는 fin-checkup 의 소유가 아닙니다. DART(OpenDART) 약관에는 영리 이용·재배포를 금지하는 조항이 없고 공공데이터법을 따릅니다(명시적 허용 문구는 없습니다). SEC EDGAR 는 퍼블릭 도메인입니다. 다만 DART 인증키는 개인에게 발급되므로 포크하거나 배포할 때 본인 키를 포함하지 마세요. 라이선스 외에 지켜야 할 조건은 [docs/REGULATORY.md](REGULATORY.md) 에 정리되어 있습니다.

본 서비스는 소프트웨어 도구이며 투자권유·투자자문을 제공하지 않습니다. 본 결과는 공시 수치를 공개된 재무비율 공식으로 계산한 측정값입니다. 투자권유·자문이 아니며, 데이터 정확성과 이용에 따른 손익에 책임지지 않습니다.

## 설정

키가 없어도 `checkup` 과 MCP 서버는 공개 사이트 데이터로 동작합니다. 키가 필요한 일을 할 때만 아래 값을 넣습니다.
설정은 환경변수 → 작업 폴더의 `.env` → 사용자 설정 파일(`~/.config/fin-checkup/.env`) 순서로 읽습니다.
`cli setup` 은 작업 폴더에 `.env` 가 있으면 그 파일에, 없으면 사용자 설정 파일에 DART 인증키를 저장하고, 키를 화면과 로그에 출력하지 않습니다. 예시는 [`.env.example`](../.env.example) 에 있습니다.

| 이름 | 필요한 경우 | 설명 |
|---|---|---|
| `DART_API_KEY` | DART 에서 직접 받을 때 (`sync`·`collect`·`poll`·`bot`·`watch add`·다른 사업연도 진단) | [OpenDART](https://opendart.fss.or.kr) 에서 무료로 발급합니다 |
| `SEC_USER_AGENT` | `us` (미국 기업) | SEC 가 요구하는 연락처입니다. 예: `fin-checkup you@example.com` |
| `TELEGRAM_BOT_TOKEN` | `bot`·`poll` 발송 | 없으면 `poll` 은 콘솔에만 출력합니다 |
| `FIN_CHECKUP_DB_PATH` | 선택 | 캐시 DB 경로입니다. 기본값은 `data/fin_checkup.duckdb` 입니다 |
| `DART_MIN_DELAY` · `DART_DAILY_QUOTA` | 선택 | DART 호출 간격(기본 0.3초)과 일별 호출 기준선(기본 20,000건)입니다. 오늘 사용량은 `cli budget` 으로 봅니다 |
| `FIN_CHECKUP_MCP_SOURCE` | 선택 (MCP) | `site`(공개 사이트만)·`dart`(늘 DART)·`local`(로컬 캐시) 중 하나입니다. 비우면 공개 사이트를 읽고, 키가 있으면 사이트에 없는 연도만 DART 에서 받습니다 |
| `FIN_CHECKUP_CONFIG_DIR` | 선택 | 사용자 설정 폴더 위치를 바꿉니다 |

전체 환경 변수 목록은 [`ARCHITECTURE.md`](../ARCHITECTURE.md#4-외부-연동-명세) 에 있습니다.

## 저장소 구성

```text
fin-checkup/
├── src/fin_checkup/
│   ├── cli.py          터미널 명령 (checkup · us · sync · collect · poll · serve …)
│   ├── app.py          Streamlit 화면
│   ├── service.py      캐시와 DART 를 묶어 진단 결과를 만드는 공통 계층
│   ├── dart/ · sec/    DART·SEC EDGAR 수집과 정규화
│   ├── metrics/        지표 17개 계산과 신호등 판정 (경계값 근거 주석)
│   ├── explain/        지표·위험 신호·공시 해설 문장
│   ├── storage/        DuckDB 캐시
│   ├── alerts/         위험 공시 알림 (텔레그램)
│   ├── api/            HTTP API (FastAPI)
│   ├── mcp/            MCP 서버
│   └── site/           정적 사이트 생성기 (GitHub Pages)
├── tests/              pytest — .env 없이 돕니다
├── scripts/            스냅샷 올리기·받기, 릴리스, 분석 도구
├── docs/               운영·규제 원칙·에이전트 연동·정적 API 문서
├── plugins/fin-checkup/  Claude Code 플러그인과 스킬 원본
└── mcpb/               Claude Desktop 확장 번들
```

구성 요소 사이의 데이터 흐름과 외부 연동은 [`ARCHITECTURE.md`](../ARCHITECTURE.md) 에 있습니다.
