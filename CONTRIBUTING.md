# 기여 안내

fin-checkup 은 DART·SEC 공시 숫자를 공개된 재무비율 공식으로 계산해 신호등(🟢🟡🔴⚪⊘⚫)으로 보여 주는 도구입니다.
코드·해설 문장·데이터 오류 제보 모두 환영합니다.

처음이라면 셋 중 하나로 시작하세요.

- **숫자가 틀렸다** → 이슈만 남겨도 됩니다. 직접 고치려면 [1. 숫자 고치기](#1-숫자-고치기) — `dart/normalize.py`
- **설명이 어렵거나 틀렸다** → [2. 해설과 용어집 고치기](#2-해설과-용어집-고치기) — `explain/`
- **쓰는 예를 더하고 싶다** → [3. 예제 더하기](#3-예제-더하기) — `examples/`

PR 을 내면 무슨 일이 일어나는지는 [PR 이 지나는 길](#pr-이-지나는-길)에, 이 저장소를 누가 어떻게 만드는지는
[만드는 방식](#만드는-방식)에 있습니다.

*English summary at the bottom.*

## 준비

Python 3.11 이상과 [uv](https://docs.astral.sh/uv/getting-started/installation/) 가 필요합니다.

```bash
git clone https://github.com/younghwan91/fin-checkup && cd fin-checkup
uv sync --all-extras                        # 웹·API·테스트 의존성까지 (CI 는 --frozen)
uv run pytest -q                            # 전체 테스트
uv run ruff check src tests scripts         # CI 가 막는 린트
```

**테스트는 `.env` 도 DART 인증키도 없이 돕니다.** `tests/conftest.py` 의 `Settings` 픽스처가 가짜 키를 넣고,
정적 사이트 테스트는 `tests/hub_seed.py` 가 회사 몇 곳을 심은 임시 캐시로 빌드합니다. 네트워크를 부르는 테스트는 없습니다.

전체 테스트(테스트 함수 1,900개 남짓)는 CI 에서 pytest 단계만 4~7분 걸립니다. 고치는 동안에는 그 부분만 돌리세요.

| 고친 곳 | 명령 |
|---|---|
| 계정 정규화 `dart/normalize.py` | `uv run pytest -q tests/test_normalize.py` |
| 지표·판정 `metrics/` | `uv run pytest -q tests/test_metrics.py tests/test_sector.py` |
| 해설·용어집 `explain/` | `uv run pytest -q tests/test_explain_metrics.py tests/test_explain_glossary.py tests/test_explain_why.py` |
| 금액·단위 `format.py` | `uv run pytest -q tests/test_format.py tests/test_edge_format.py` |
| 예제 `examples/` | `uv run pytest -q tests/test_examples.py` |
| 기여 문서 `CONTRIBUTING.md`·`ROADMAP.md` | `uv run pytest -q tests/test_contributing.py tests/test_roadmap.py` |

PR 을 올리기 전에 한 번은 전체(`uv run pytest -q`)와 `uv run ruff check src tests scripts` 를 돌려 주세요.
한국어 글꼴·Node·Playwright 가 없으면 그것이 필요한 테스트는 건너뜁니다(`s` 로 표시). 실패가 아닙니다. CI 가 글꼴을 깔고 다시 돌립니다.

### 키 없이 실데이터 보기

DART 인증키 없이도 실제 숫자를 볼 수 있습니다. 사이트를 만드는 데이터가 매일 `data-YYYYMMDD` 스냅샷 릴리스로 공개되기 때문입니다.

```bash
# 1) 한 회사 진단 — 키가 없으면 매일 빌드한 공개 사이트의 JSON 을 읽습니다
uv run python -m fin_checkup.cli checkup 005930

# 2) 원자료(재무제표 줄 전부)를 로컬 캐시로 — gh 로그인 필요, zip 약 35MB
scripts/fetch_snapshot.sh /tmp/fc-snap            # → /tmp/fc-snap/fin_checkup.duckdb, /tmp/fc-snap/files

# 3) 그 데이터로 사이트를 다시 만들어 보기 (앞 50곳만)
export FIN_CHECKUP_DB_PATH=/tmp/fc-snap/fin_checkup.duckdb
uv run python -m fin_checkup.cli site build --out site-out --snapshot /tmp/fc-snap/files --limit 50
uv run python -m http.server -d site-out 8080      # http://localhost:8080/
```

- `gh` 가 없으면 [Releases](https://github.com/younghwan91/fin-checkup/releases) 의 가장 최근 `data-YYYYMMDD` 에서
  `snapshot-*.zip` 을 받아 풀고 `uv run python -m fin_checkup.cli snapshot import <푼 폴더> --db /tmp/fc-snap/fin_checkup.duckdb` 를 돌립니다.
- 캐시 파일이 이미 있으면 들여오기를 거부합니다. 다시 받으려면 폴더를 지우고 시작하세요.
- 수집(`collect`)은 자기 키가 있어야 합니다. 키는 개인에게 발급되고 나눠 쓸 수 없습니다(OpenDART 이용약관 제19조).
  자기 키는 레포 루트의 `.env` 에 `DART_API_KEY=...` 로 넣고 커밋하지 않습니다(`.gitignore` 에 있음).

배포 전체(받기 → 들여오기 → `backfill` → `site build` → `site check` → `site links`)를 같은 순서로 다시 하는 법은
[`docs/OPERATIONS.md`](docs/OPERATIONS.md) 의 "로컬에서 다시 빌드하기"에 있습니다.

### 커밋 전 검사 (pre-commit)

```bash
uvx pre-commit install                      # 한 번만 — 이후 git commit 때마다 돕니다
uvx pre-commit run --all-files              # 전체 파일에 한 번 돌려 보기
```

`.pre-commit-config.yaml` 은 `ruff check --fix`(`src`·`tests`·`scripts`), YAML·TOML 문법, 파일 끝 줄바꿈·줄 끝 공백,
큰 파일(1MB 초과), 개인 키, `.env` 파일 커밋을 봅니다. `ruff format` 훅은 일부러 넣지 않았습니다(아래 커밋·PR 참고).

### CI 가 돌리는 것

`.github/workflows/ci.yml` 의 잡은 서로 기다리지 않고 따로 돕니다. `check-identity` 는 `commit-identity.yml` 에 있습니다.

| 잡 | 하는 일 | 병합을 막나 |
| --- | --- | --- |
| `lint` | `uv run ruff check src tests scripts` | 막습니다 |
| `test (3.11)` · `test (3.13)` | `uv run pytest -q` (한국어 글꼴을 깔고 그리기 테스트까지) | 막습니다 |
| `mcpb` | Claude Desktop 번들을 만들어 띄워 봅니다 | 막습니다 |
| `package` | 휠·소스 배포본을 만들어 `twine check` 로 검사하고, 잠금 없이 새 가상환경에 깔아 띄워 봅니다. `README.pypi.md` 가 `README.md` 와 어긋나면 `uv run python scripts/pypi_readme.py` 로 다시 만듭니다 | 아직 막지 않습니다 |
| `check-identity` | 저장소 주인의 커밋 신원이 바뀌지 않았는지 봅니다. 포크에서 온 PR 은 기여자 본인의 이메일 그대로 통과합니다 | 막습니다 |
| `typecheck` | `mypy src/fin_checkup` (설정은 `pyproject.toml` 의 `[tool.mypy]`) | 아직 막지 않습니다 |

막는 다섯 개는 `main`·`develop` 브랜치 규칙의 필수 검사이고, 우회할 수 있는 계정이 없습니다(저장소 주인 포함).
`typecheck` 는 오류가 0 이 되면 막는 검사로 바꿉니다. 그 전이라도 새 코드에는 힌트를 붙이고, PR 이 오류 수를 늘리지 않는지 잡 로그로 봐 주세요.

## 넘지 않는 선

자세한 이유는 [`docs/REGULATORY.md`](docs/REGULATORY.md). PR 템플릿의 체크리스트가 같은 내용입니다.

- **추천·투자 판단을 쓰지 않습니다.** "사세요/파세요", 매수·매도, 유망·주목할·저평가, 순위표·"상위 N" 목록 모두 안 됩니다.
  신호등은 "이 수치가 이 구간에 있다"는 측정 결과입니다. 목록은 이름순·업종순으로만 냅니다.
  해설 문장은 `src/fin_checkup/explain/banned.py` 의 금지 표현 목록으로 테스트가 걸러 냅니다.
- **계산식과 경계값을 늘 함께 보여 줍니다.** 근거를 감춘 종합 점수·등급은 넣지 않습니다.
  화면·알림·API·이미지에는 면책 문구(`fin_checkup.disclaimer.DISCLAIMER`)와 출처(DART/SEC)가 붙습니다.
- **없는 값은 ⚫, 0 이 아닙니다.** 계정을 못 찾았으면 비워 두고 무엇이 없었는지 적습니다. 뜻이 다른 계정을 끌어와 채우지 않습니다.
- **⊘ 는 "계산은 되지만 그 업종에서 뜻이 없을 때"만** 씁니다(예: 은행의 부채비율 — 예금이 부채라서). 값이 나쁘게 치우쳤다는 건
  ⊘ 사유가 아닙니다. ⊘ 에는 늘 "대신 볼 것"을 적습니다. 기준은 [`docs/OPERATIONS.md`](docs/OPERATIONS.md) §4.
- **경계값 숫자는 바꾸지 않습니다.** `src/fin_checkup/metrics/engine.py` 의 `Band` 는 근거가 주석에 있습니다 — 수익성 지표 4개는
  상장사 분포의 상위 25%(p75)를 🟢 경계로, 안정성 지표(부채비율·이자보상배율 등)는 "갚을 수 있는가"라는 절대 기준으로 정했습니다.
  "교과서 기준은 200% 인데요" 같은 이유로는 바꾸지 않습니다. 경계값이 이상해 보이면 이슈로 근거를 보여 주세요.
- 정적 사이트는 외부 스크립트·추적기·쿠키 없이 갑니다. 빌드 산출물 가드(`uv run python -m fin_checkup.cli site check site-out`)가 확인합니다.

## 처음 기여 세 가지

### 1. 숫자 고치기

회사 페이지의 값이 DART 원문과 다르거나 ⚫(데이터 없음)인 경우입니다. 원인은 대부분 그 회사가 쓰는 계정 이름·태그를 정규화가 모르는 것입니다.
**고치지 않고 [숫자가 이상해요](https://github.com/younghwan91/fin-checkup/issues/new?template=data.yml) 이슈만 남겨도 됩니다.**
회사 페이지 맨 아래의 "숫자가 이상한가요?" 링크는 종목코드와 사업연도를 미리 채워 이 양식을 엽니다. 직접 고치려면:

1. **원문 줄을 봅니다 — DART 인증키 없이 됩니다.** 위 [키 없이 실데이터 보기](#키-없이-실데이터-보기)의 2) 로 캐시를 받은 뒤:

   ```python
   # uv run python 으로 실행 — 삼성전자(005930)의 가장 최근 사업보고서 줄
   import duckdb

   con = duckdb.connect("/tmp/fc-snap/fin_checkup.duckdb", read_only=True)
   corp = con.execute("select corp_code from corp_codes where stock_code = ?", ["005930"]).fetchone()[0]
   rows = con.execute(
       """
       select bsns_year, fs_div, sj_div, account_id, account_nm, thstrm_amount
       from statement_lines
       where corp_code = ? and reprt_code = '11011'
         and bsns_year = (select max(bsns_year) from statement_lines where corp_code = ? and reprt_code = '11011')
       order by fs_div, sj_div, ord
       """,
       [corp, corp],
   ).fetchall()
   for row in rows:
       print(*row, sep="\t")
   ```

   `sj_div` 는 재무제표 구분입니다(BS 재무상태표 · IS/CIS 손익 · CF 현금흐름). `fs_div` 는 CFS 연결 · OFS 별도.

2. **어느 필드가 비었는지 찾습니다.** `src/fin_checkup/dart/normalize.py` 의 `FIELD_SPECS` 에 필드마다 `FieldSpec` 이 있습니다.
   표준 태그(`account_ids`)를 먼저, 없으면 한글 계정 이름(`account_names`, 공백은 무시)을 순서대로 찾습니다.

3. **그 이름을 더해도 되는지 확인합니다.** 여기가 가장 중요합니다.
   - **뜻이 같은 줄**이어야 합니다. 이름이 비슷하지만 범위가 다른 줄(합계 줄과 그 안의 한 줄, 총액과 순액)은 넣지 않습니다. 없는 값은 ⚫ 가 맞습니다.
   - 그 이름을 쓰는 회사가 몇 곳인지 세어 PR 본문에 적습니다. 다른 회사의 값이 함께 바뀔 수 있습니다.

     ```python
     con.execute(
         "select bsns_year, count(distinct corp_code) from statement_lines "
         "where sj_div = 'BS' and reprt_code = '11011' and replace(account_nm, ' ', '') = ? group by 1 order by 1",
         ["지배기업지분"],
     ).fetchall()
     ```

4. **실패하는 테스트를 먼저 씁니다.** `tests/test_normalize.py` 의 `raw()` · `line()` 으로 그 회사가 적는 꼴 그대로 줄을 만듭니다.

   ```python
   def test_finds_total_assets_under_the_name_this_company_uses():
       fin = normalize_statements(
           raw(
               line("BS", "-표준계정코드 미사용-", "<그 회사가 쓰는 이름>", 900.0),
           )
       )
       assert fin.total_assets == 900.0
   ```

5. `FieldSpec` 에 이름(또는 태그)을 더하고 `uv run pytest -q tests/test_normalize.py` 를 돌립니다.

6. **PR 본문에 적을 것:** 종목코드·사업연도·DART 원문 링크, 원문의 계정 이름, 고치기 전과 후의 값, 3번에서 센 회사 수.
   본보기는 커밋 `3b5c76d`(보험사 매출을 표준 태그로 찾기 — 파일 4개, 83줄)입니다.

경계값(`metrics/engine.py` 의 `Band`)은 이 길로 바꾸지 않습니다. 값이 맞는데 색이 이상해 보이면 이슈로 근거를 보여 주세요.
미국 회사(SEC)는 같은 일을 `src/fin_checkup/sec/normalize.py` 와 `tests/test_sec.py` 에서 합니다.

### 2. 해설과 용어집 고치기

지표 해설·용어집·업종 설명은 `src/fin_checkup/explain/` 에 있고 사이트·CLI·MCP 가 같은 문장을 씁니다.
어느 파일인지는 아래 [무엇을 어디에 더하나](#무엇을-어디에-더하나)에 있습니다. 처음이라면:

- 용어 하나를 더하거나 고치는 PR 이 가장 작습니다. 본보기는 #167(파일 2개, 28줄)입니다.
- 문장은 "~입니다/~합니다" 체(합니다체), 중학생이 읽을 수 있는 말로 씁니다. 좋다/나쁘다 대신 사실을 씁니다.
  해요체가 섞이면 `tests/test_site_register.py` 가 막습니다.
- 숫자(경계값·공식)는 문장에 손으로 쓰지 않습니다. 엔진에서 가져옵니다.
- 금지 표현 목록(`src/fin_checkup/explain/banned.py`)에 있는 말은 테스트가 막습니다. 인용이나 부정문으로도 쓰지 않는 편이 빠릅니다.
- 확인: `uv run pytest -q tests/test_explain_metrics.py tests/test_explain_glossary.py tests/test_explain_why.py`

### 3. 예제 더하기

정적 JSON(`api/index.json` · `api/c/<종목코드>.json`)을 읽는 짧은 예제를 받습니다. 지금은 Python 과 JavaScript 로 두 회사를 나란히 보는 예가 있습니다.
`tests/test_examples.py` 가 지키는 규칙은 새 예제에도 같습니다.

- **표준 라이브러리만** 씁니다(설치 없이 돌아야 합니다). 인증키를 요구하지 않습니다.
- `--base <폴더>` 로 로컬 빌드 폴더에서도 돕니다. 테스트는 네트워크 없이 이 길로 돕니다.
- 출력에 **면책 문구**(`disclaimer`)와 출처를 함께 찍습니다.
- 지표 순서는 엔진 순서 그대로입니다. **값으로 정렬하지 않습니다**(순위표가 됩니다). 회사를 점수로 줄 세우는 예제는 받지 않습니다.
- 없는 값은 0 이 아니라 ⚫ 로, ⊘ 는 ⊘ 로 그대로 보여 줍니다.
- 없는 종목코드·네트워크 오류는 traceback 대신 한 줄 안내로 끝냅니다.
- 본보기는 #158(JavaScript 예제)과 #143(한 줄 오류 안내)입니다. `examples/README.md` 에 실행 예를 한 줄 더합니다.

## 무엇을 어디에 더하나

해설은 UI 와 무관한 `src/fin_checkup/explain/` 패키지에 있고, 사이트·Streamlit·CLI 가 같은 데이터를 씁니다.
문장은 "~입니다/~합니다" 체(합니다체), 중학생이 읽을 수 있는 말로. 좋다/나쁘다는 평가 대신 사실을 씁니다.

### 지표 해설 고치기·더하기

- 파일: `src/fin_checkup/explain/metrics.py` 의 `MetricExplainer` (쉬운 이름·한 줄 정의·왜 보나·경계값 근거·한계).
- 공식·단위·경계값·⊘ 업종은 **엔진에서 가져옵니다** — 해설에 숫자를 손으로 다시 쓰지 마세요. 엔진 경계값이 바뀌면 문장도 따라가야
  화면의 색과 설명이 같은 말을 합니다.
- 새 지표는 먼저 `metrics/engine.py` 의 `METRIC_DEFS` 에 들어가야 하고(계산식·경계값 근거와 함께, 이 부분은 이슈로 먼저 논의),
  `tests/test_explain_metrics.py` 가 엔진 지표마다 해설이 정확히 하나 있는지 확인합니다.

### 용어집에 용어 더하기

- 파일: `src/fin_checkup/explain/glossary.py` 의 `GLOSSARY` 에 `GlossaryTerm(slug, term, definition, ...)` 한 줄.
- `slug` 는 영문 소문자·하이픈(사이트 앵커). 관련 지표·위험 신호·공시 유형·함께 볼 용어를 key 로 이으면
  `tests/test_explain_glossary.py` 가 그 대상이 실제로 있는지 봅니다.
- 정의는 한두 문장. 회계 기준의 세부 예외까지 담기보다 틀리지 않게 덜 말합니다.
- 상한은 80개입니다(`test_size_is_within_40_to_80`, #48 에서 60 → 80). 더 늘리기 전에 화면에 안 나오는 용어부터 뺍니다.
- 해설 문장(`explain/metrics.py`·`redflags.py`·`disclosures.py`)에 영문 약자나 제도 용어 모양의 말(…종목·…심사·…비율 등)을
  새로 쓰면 `test_terms_in_explanations_are_in_the_glossary` 가 용어집에 있는지 봅니다. 문장 안에서 바로 풀었다면
  용어집 대신 그 테스트의 `REVIEWED_NOT_IN_GLOSSARY` 에 이유와 함께 적습니다.

### 업종 설명 고치기

- 업종 이름·한 줄 설명: `src/fin_checkup/explain/sectors.py` 의 `KSIC_DIVISIONS` (KSIC 앞 두 자리 = 업종 비교 단위).
- 업종 때문에 판정하지 않는 지표(⊘)와 그 이유·대신 볼 것: `explain/metrics.py` 의 `SectorCaveat` 인데, 어느 업종에서 ⊘ 인지는
  `metrics/engine.py` 의 `NOT_APPLICABLE_BY_SECTOR` 가 정합니다. ⊘ 를 늘리자는 제안은 코드보다 이슈가 먼저입니다 —
  `scripts/check_sectors.py` 결과처럼 "계산은 되지만 뜻이 없다"는 근거를 붙여 주세요.

### MCP 도구 고치기

- 파일: `src/fin_checkup/mcp/core.py`(도구가 돌려주는 값) · `server.py`(도구 설명·프롬프트·리소스). 쓰는 법은 [`docs/agents.md`](docs/agents.md).
- 판정·문장은 새로 만들지 않고 사이트 JSON 과 `explain` 을 그대로 씁니다. `tests/test_mcp.py` 가 도구 설명·결과 전체의 금지 표현을 봅니다.

## 이슈와 라벨

이슈는 양식으로만 엽니다(빈 이슈는 꺼 두었습니다). 양식이 라벨을 붙입니다.

| 라벨 | 붙는 곳 |
|---|---|
| `데이터 정확성` | "숫자가 이상해요" — 값·신호가 DART 원문과 다를 때 |
| `해설` | "해설 개선" — 지표·용어·위험 신호·업종 설명 |
| `bug` | "버그" — 명령·화면·사이트가 기대와 다르게 동작할 때 |
| `enhancement` | "기능 제안" |
| `good first issue` | 범위를 좁혀 둔 일감. 메인테이너가 손으로 붙이고, 열린 것이 없을 때도 있습니다 |

보안 문제는 이슈로 올리지 말고 [보안 정책](.github/SECURITY.md)의 길로 알려 주세요.

## PR 이 지나는 길

1. **포크에서 `develop` 을 바탕으로 브랜치를 만들고, PR 도 `develop` 으로 보냅니다.**
   `main` 은 릴리스만 받습니다. GitHub 은 기본으로 `main` 을 고르니 PR 을 열 때 base 를 `develop` 으로 바꿔 주세요.
   `main` 으로 열었다면 닫지 않아도 됩니다. 메인테이너가 base 를 바꿉니다.
2. **"Allow edits by maintainers" 를 켜 둡니다**(기본값). 병합하려면 브랜치가 최신 `develop` 위에 있어야 해서,
   메인테이너가 브랜치를 갱신하거나 작은 수정을 직접 올릴 수 있습니다.
3. **처음 기여하는 분의 PR 은 CI 가 "승인 대기"로 멈춰 있습니다.** 고장이 아닙니다.
   메인테이너가 변경 내용을 읽은 뒤에 CI 를 돌립니다.
4. **필수 검사는 다섯 개입니다:** `lint` · `test (3.11)` · `test (3.13)` · `mcpb` · `check-identity`(위 [CI 가 돌리는 것](#ci-가-돌리는-것)).
   다섯 개가 모두 초록이어야 병합할 수 있습니다.
5. **바깥에서 온 PR 은 메인테이너가 직접 읽고 병합합니다.** 자동 병합은 없습니다. 언제 볼지, 받아들일지는 약속하지 못합니다.
   받지 않는 경우에는 이유를 적습니다.
6. 병합은 스쿼시입니다. **PR 제목(커밋이 하나면 그 커밋 제목)이 `develop` 의 커밋 제목으로 남습니다**(아래 커밋·PR).

맡겠다는 댓글은 없어도 됩니다.

## 커밋·PR

- **한 PR 에 한 가지.** 버그 수정에 리팩터링·재포맷을 섞지 않습니다. `ruff format` 은 강제하지 않으니 **기존 파일을 통째로
  재포맷하지 마세요** — 새 파일만 포맷합니다.
- 고친 것에는 테스트를 붙입니다. 실패하는 테스트를 먼저 쓰고 고치면 리뷰가 빠릅니다.
- **PR 제목은 영문 [Conventional Commits](https://www.conventionalcommits.org/)** 로 적습니다:
  `fix(format): carry amounts just below 1 trillion won into the next unit`.
  병합은 스쿼시라 이 제목(커밋이 하나면 그 커밋 제목)이 커밋 제목으로 남습니다. 커밋 메시지도 영문으로 적어 주세요.
- **PR 본문은 한국어·영어 모두 됩니다.** **무엇이 문제였나(실패 시나리오)** 와 어떻게 확인했는지를 적습니다.

## 만드는 방식

이 저장소의 코드 대부분은 AI 코딩 에이전트(Claude Code)가 씁니다. 커밋의 `Co-Authored-By` 꼬리말에 그대로 남아 있습니다.

- **병합을 막는 것은 검사입니다.** 에이전트가 낸 PR 은 필수 검사 다섯 개를 통과하면 병합됩니다. 우회할 수 있는 계정은 없습니다.
  사람이 줄마다 읽는 리뷰 단계는 없습니다. 그래서 고칠 때마다 같은 결함이 다시 생기지 않게 막는 테스트를 함께 넣습니다
  (금지 표현, ⚫·⊘ 의미, 면책 문구, 문서와 코드가 어긋나지 않는지까지 테스트가 봅니다).
- **사람(메인테이너 한 명)은 방향과 선, 절충을 정합니다.** 무엇을 만들고 무엇을 만들지 않는지([`ROADMAP.md`](ROADMAP.md)),
  넘지 않는 선([`docs/REGULATORY.md`](docs/REGULATORY.md)), 일부러 남긴 절충이 그 몫입니다. 바깥에서 온 PR 은 직접 읽습니다.
- **감사도 공개합니다.** [정적 감사](docs/audits/2026-12-static-audit.md)와 [파일별 리뷰](docs/code_reviews/README.md)는
  AI 에이전트가 코드를 읽고 쓴 기록이고, 무엇을 고쳤는지 머리에 적어 둡니다.

### AI 도구로 만든 기여

같은 방식의 기여를 받습니다. 조건은 사람이 쓴 PR 과 같습니다.

- **본인이 읽고 돌려 본 것만 보냅니다.** PR 본문의 "무엇이 문제였나"와 "확인"은 직접 적습니다.
- **썼다면 밝힙니다.** 커밋에 `Co-Authored-By` 를 남기거나 PR 본문에 한 줄 적어 주세요.
- **숫자·계정 이름·조문 번호는 원문에서 확인한 것만 씁니다.** 도구가 지어낸 값이 가장 흔한 오류입니다.

## 질문·행동 규범

- 대화 규칙은 [행동 규범](.github/CODE_OF_CONDUCT.md)에 있습니다. 특정 종목을 띄우거나 깎아내리는 글, 매매 권유, 투자 판단 질문은 지웁니다.
- 보안 문제는 공개 이슈로 올리지 말고 [보안 정책](.github/SECURITY.md)의 길로 알려 주세요.

---

## English

fin-checkup computes public financial ratios from Korean DART (and US SEC EDGAR) filings and shows them as traffic-light signals.
Contributions of code, explanatory text and data-error reports are welcome.

- **Setup:** Python 3.11+ and uv. `uv sync --all-extras`, then `uv run pytest -q` and `uv run ruff check src tests scripts`.
  Tests need no `.env` and no network — a settings fixture injects a fake key and site tests build from a seeded temporary cache.
  The full suite (about 1,900 test functions) takes 4–7 minutes on CI; run the file you touched while working (table above).
- **Real data without a DART key:** `uv run python -m fin_checkup.cli checkup 005930` reads the public site's JSON when no key is set.
  `scripts/fetch_snapshot.sh /tmp/fc-snap` downloads the daily `data-YYYYMMDD` snapshot release into a local cache (needs `gh`),
  and `site build --snapshot /tmp/fc-snap/files --limit 50` rebuilds the site from it.
- **Where to start:** a wrong number → `src/fin_checkup/dart/normalize.py`; a confusing explanation → `src/fin_checkup/explain/`;
  a usage example → `examples/` (standard library only, no ranking, keep the disclaimer). Each has a step-by-step section above (Korean).
- **Pull requests:** branch from `develop` and open the PR against `develop` (`main` only takes releases). CI for a first-time
  contributor waits for the maintainer's approval — that is expected. Required checks: `lint`, `test (3.11)`, `test (3.13)`,
  `mcpb`, `check-identity` (fork PRs pass the identity check with the contributor's own email); nobody can bypass them.
  The maintainer reads and merges outside PRs personally; there is no auto-merge and no promised response time.
- **Titles and language:** PR title in English Conventional Commits (`fix(format): ...`) — it becomes the squash commit.
  The PR body and discussion can be Korean or English.
- **How this repo is built:** most code is written by an AI coding agent (Claude Code), recorded in `Co-Authored-By` trailers.
  Its PRs merge once the five required checks pass — there is no line-by-line human review step, so every fix ships with a
  guard test. The one human maintainer sets direction, red lines and trade-offs, and reads outside PRs.
  AI-assisted contributions are welcome under the same bar: you have read and run what you send, and you say so.
- **Red lines** (`docs/REGULATORY.md`): no stock recommendations or buy/sell wording, no rankings or "top N" lists (Korean law treats
  that as unregistered investment advice); always show the formula and thresholds; missing data is ⚫, never 0; ⊘ (not applicable)
  only when a ratio is computable but meaningless for a sector, always with what to look at instead; **do not change the threshold
  numbers** in `metrics/engine.py` — the four profitability ratios use the listed-company 75th percentile, the stability ratios
  use absolute solvency lines.
- **Security and conduct:** report vulnerabilities privately as described in [`.github/SECURITY.md`](.github/SECURITY.md);
  conversation rules are in [`.github/CODE_OF_CONDUCT.md`](.github/CODE_OF_CONDUCT.md).
