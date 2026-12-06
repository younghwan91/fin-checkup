# 아키텍처

DART·SEC EDGAR 공시를 받아 DuckDB 캐시에 원본 계정 줄을 저장하고, 정규화 → 지표 계산·신호등 판정 → 해설을 거쳐
CLI·Streamlit·FastAPI·MCP 서버·정적 사이트(GitHub Pages)로 내보내는 도구다. 판정 로직은 `metrics/` 한 곳에만 있고,
화면들은 그 결과를 옮기기만 한다.

기준 커밋: `main` c28fe7f. 아래 `경로:줄` 은 이 커밋 기준이다.

---

## 1. 구성 요소 지도

| 구성 요소 | 진입점 | 데이터 경로 |
|---|---|---|
| CLI | `src/fin_checkup/cli.py` (`fin-checkup` 콘솔 스크립트, `pyproject.toml` `[project.scripts]`) | 명령마다 다르다 — 아래 표 |
| Streamlit 화면 | `src/fin_checkup/app.py` | `CheckupService.search`·`run` (DART 호출 허용, `app.py:80-82`, `app.py:381-392`) |
| HTTP API | `src/fin_checkup/api/app.py` (`cli serve`) | `CheckupService.search`·`run`·`dart_budget`. 계정·관심종목은 `Cache` 직접. 알림 워커를 같은 프로세스에서 돌린다 (`api/app.py:76-108`) |
| MCP 서버 | `src/fin_checkup/mcp/server.py` (`fin-checkup-mcp`) | 기본은 공개 사이트 JSON. 키가 있으면 사이트에 없는 회사·연도만 `CheckupService` 로 DART 에서 (`mcp/client.py:365-392`) |
| 정적 사이트 | `src/fin_checkup/site/build.py` (`cli site build`) | `CheckupService(키 비운 설정).run(allow_fetch=False)` — DART 호출 0 (`site/build.py:83-85`, `:105`) |
| 알림 워커 | `src/fin_checkup/alerts/worker.py` (`cli poll`·`cli bot`·`cli serve`) | `DartClient.search_disclosures` 직접 (`alerts/worker.py:133`). `CheckupService` 를 거치지 않는다 |
| 증분 수집 | `src/fin_checkup/collect.py` (`cli collect`, `collect.yml`) | `CheckupService.ensure_corp_codes`·`ensure_company`·`fetch_key_accounts`·`get_financials` + `call_limit` 예산 (`collect.py:131-133`) |

### 표면별로 실제 쓰는 경로 (코드 확인)

"모든 표면이 `service.py` 를 쓴다" 는 국내 재무 진단 경로에서만 맞다. 예외는 다음과 같다.

| 표면 | 경로 | 근거 |
|---|---|---|
| `cli checkup` (DART 키 있음) | `CheckupService.ensure_corp_codes` → `search` → `run` | `cli.py:121-156` |
| `cli checkup` (키 없음) | `mcp.core.diagnose_company` + `mcp.client.SiteSource` → 공개 사이트 JSON. 값을 다시 계산하지 않고 사이트 판정을 그대로 옮긴다 | `cli.py:122-123`, `cli.py:159-230` |
| `cli us` | **service 를 거치지 않는다.** `SecClient` → `sec.normalize` → `metrics.engine.checkup`·`detect_red_flags` 를 CLI 가 직접 부른다. 재무는 캐시에 저장하지 않고 티커 목록만 저장 | `cli.py:275-321` |
| `cli disclosures fetch` | `DartClient` 직접 + `disclosures.fetch_recent_risks`. 호출은 `on_call` 로 `dart_call_log` 에 센다 | `cli.py:550-585` |
| `cli poll`·`cli bot` | `AlertWorker` → `DartClient` 직접 (`on_call` 없음). `bot` 의 관심종목 등록만 `CheckupService.search` | `cli.py:379-486`, `alerts/bot.py:18` |
| `cli account`·`cli watch` | `Cache` + `auth` 직접 (`watch` 의 회사 찾기만 service) | `cli.py:324-376` |
| `cli site build`·`site cards` | `Cache(read_only=True)` + 키 비운 `CheckupService`, `allow_fetch=False` | `cli.py:646`, `site/build.py:83-85` |
| `cli snapshot` | `snapshot.py` — 허용목록 테이블만 parquet 으로 | `cli.py:528-547`, `snapshot.py:29-64` |
| MCP `FIN_CHECKUP_MCP_SOURCE` 비움·키 없음 | `SiteSource` (공개 사이트 JSON, 메모리+디스크 캐시, ETag) | `mcp/client.py:379-384` |
| MCP 키 있음 (`site+dart`) | `DartLiveSource`: 사이트 먼저, 없거나 연도가 다르면 `CheckupService.run(allow_fetch=True)` → `site.pages.api.company_json` | `mcp/live.py:100-111`, `:223-266` |
| MCP `=dart` | 진단은 늘 DART (`always_live=True`) | `mcp/client.py:386-391` |
| MCP `=local` | `LocalSource` → `CheckupService(키 비운 설정).run(allow_fetch=False)` → `company_json`. 최근 위험 공시는 지원하지 않는다 | `mcp/client.py:376-378`, `:282-334`, `:350-351` |

MCP 의 세 출처는 모두 사이트 JSON 과 같은 스키마(`site/pages/api.py:108` `company_json`)를 돌려주고, 도구 본체
`mcp/core.py` 는 그 JSON 만 읽는다. 그래서 MCP·키 없는 CLI·사이트가 같은 판정을 낸다.

```mermaid
flowchart TB
  subgraph 진입점
    CLI["cli.py"]
    ST["app.py Streamlit"]
    API["api/app.py FastAPI"]
    MCP["mcp/server.py"]
    SB["site/build.py"]
    COL["collect.py"]
    WK["alerts/worker.py"]
  end
  SVC["service.py CheckupService"]
  CORE["mcp/core.py"]
  SRC["mcp/client.py SiteSource"]
  LIVE["mcp/live.py DartLiveSource"]
  PUB["공개 사이트 JSON"]
  DC["dart/client.py DartClient"]
  SECC["sec/client.py SecClient"]
  DB[("DuckDB Cache")]

  CLI --> SVC
  CLI -- "checkup 키 없음" --> CORE
  CLI -- "us" --> SECC
  CLI -- "poll / bot" --> WK
  CLI -- "disclosures fetch" --> DC
  ST --> SVC
  API --> SVC
  API -- "serve 워커" --> WK
  MCP --> CORE
  CORE --> SRC
  CORE --> LIVE
  SRC --> PUB
  LIVE --> SRC
  LIVE --> SVC
  SB --> SVC
  COL --> SVC
  WK --> DC
  SVC --> DC
  SVC --> DB
  SB -- "빌드 산출물" --> PUB
```

---

## 2. 데이터 흐름

### 국내 (DART) — 수집에서 화면까지

```mermaid
flowchart LR
  D["DART OpenAPI"] -->|"fnlttSinglAcntAll.json"| C["DartClient.fetch_statements"]
  C -->|"RawStatements"| T[("statement_lines")]
  T -->|"Cache.get_statements"| N["dart/normalize.py normalize_statements"]
  N -->|"Financials"| U["metrics/units.py mark_unit_suspects"]
  U --> S["metrics/sector.py sector_for"]
  S --> E["metrics/engine.py checkup"]
  U --> R["metrics/redflags.py detect_red_flags"]
  E -->|"CheckupResult"| P["metrics/peers.py peer_stats / self_delta"]
  E --> K["service.Checkup"]
  R --> K
  P --> K
  K --> X["presentation.py · explain/"]
  X --> O["CLI · Streamlit · API · 사이트 · MCP"]
```

1. **받기** — `CheckupService.get_financials` 가 캐시를 먼저 본다(`service.py:142-175`). 없으면 연결(CFS) → 개별(OFS)
   순으로 `DartClient.fetch_statements` 를 부르고, 빈 응답은 `fetch_misses` 에 기록해 TTL 동안 다시 묻지 않는다.
2. **저장** — 원본 계정 줄을 그대로 `statement_lines` 에 넣는다. 정규화 규칙을 고쳐도 다시 받지 않고 재계산하려는 설계다
   (`storage/__init__.py:1-6`).
3. **정규화** — `normalize_statements` (`dart/normalize.py:500`) 가 계정 줄을 `models.Financials` 필드(매출·영업이익·부채총계 등)로
   바꾼다. 못 찾은 계정은 `None` 으로 남는다(0 으로 채우지 않는다).
4. **단위 오류 표시** — `load_history` 가 앞뒤 해 보고서와 견줘 ×1000 의심 연도에 `unit_suspect` 를 단다 (`service.py:177-198`).
5. **업종 판정** — `sector_for(industry_code, corp_name, financials)` (`metrics/sector.py:114`). 업종코드 64 는 재무상태표를 봐야 가른다.
6. **지표·신호등** — `checkup(latest, prior, sector=...)` (`metrics/engine.py:633`) 이 지표 17개와 신호(🟢🟡🔴⚪⊘⚫)·계산식·경계값을 낸다.
7. **위험 신호** — `detect_red_flags(history, sector, market)` (`metrics/redflags.py:91`).
8. **대조군·작년 대비** — `peer_comparison` 은 `metric_values`(미리 계산한 값, `cli backfill`)를 먼저 읽고, 업종 표본이 부족하면
   전체 상장사로 넓힌다 (`service.py:313-372`). `self_comparison` 은 작년 자기 값과 견준다 (`service.py:283-311`).
9. **결과 묶음** — `service.Checkup` (`service.py:41-54`).
10. **표시** — `presentation.py` (신호 요약·경계값 문장, Streamlit·사이트 공용)와 `explain/` (지표·위험 신호·공시 해설, `why_color`)이
    문장을 만든다. 사이트는 `site/view.py` 가 값을 미리 만들어 템플릿이 판정하지 않게 한다.

### 미국 (SEC EDGAR) — CLI 전용

```mermaid
flowchart LR
  A["company_tickers.json"] --> B[("sec_tickers")]
  B -->|"find_cik"| C["SecClient.fetch_history"]
  C -->|"companyfacts"| N["sec/normalize.py normalize_company_facts"]
  N -->|"Financials"| S["sector_for_sic"]
  S --> E["engine.checkup"]
  E --> O["cli _print_checkup"]
```

재무는 캐시에 저장하지 않고 매번 받는다 (`cli.py:284-301`).

### 위험 공시

- **관심종목 알림**: `AlertScheduler` 가 마지막 성공 시점(`meta.alerts.last_poll`)부터 조회 → `AlertWorker.collect` 가 공시유형
  5개(B·C·D·F·I)로 `list.json` 을 기간 조회 → `alerts/classify.py` 로 위험 공시만 → `notified` 로 중복 제외 → `TelegramNotifier`
  (`alerts/worker.py:33-39`, `:110-147`, `alerts/scheduler.py:22`).
- **사이트용 시장 전체 목록**: `cli disclosures fetch` → `disclosures.py` 가 같은 유형·분류기로 JSON 을 쓴다 → `site build --disclosures`
  가 회사 페이지·첫 화면·Atom 피드·`/data/disclosures.json` 에 싣는다 → MCP `recent_risk_disclosures` 가 그 JSON 을 읽는다.

### 정적 사이트 빌드

```mermaid
flowchart LR
  R["data-* 릴리스 parquet"] -->|"snapshot import"| DB[("DuckDB")]
  DB -->|"backfill"| MV[("metric_values")]
  DB --> CC["collect_companies: service.run allow_fetch=False"]
  MV --> CC
  CC --> SITE["Site 컨텍스트"]
  SITE --> PG["site/pages/* @page 빌더"]
  PG --> J["Jinja2 templates"]
  J --> OUT["site-out: HTML · JSON · XML · PNG"]
  OUT --> G["site check · site links"]
  G --> GP["GitHub Pages"]
```

페이지 종류는 `site/pages/` 의 모듈 하나씩이고 `registry.load_pages()` 가 전부 import 한다 (`site/registry.py:1-20`).
`--jobs` 가 2 이상이고 DB 가 읽기 전용이면 `ProcessPoolExecutor(spawn)` 로 건강검진을 나눠 계산한다 (`site/build.py:116-130`, `:172`).

---

## 3. 모듈 의존성

### 패키지 단위 import 그래프

`src/fin_checkup` 의 `from fin_checkup.X` 줄을 모은 것이다(함수 안 지연 import 포함, 같은 패키지 안은 뺐다). 화살표는 "import 한다".

```mermaid
flowchart TB
  cli --> service
  cli --> alerts
  cli --> api
  cli --> mcp
  cli --> site
  cli --> sec
  cli --> collect
  cli --> snapshot
  cli --> onboarding
  app["app (Streamlit)"] --> service
  app --> presentation
  api --> service
  api --> alerts
  api --> auth
  mcp --> service
  mcp --> site
  mcp --> explain
  mcp --> storage
  collect --> service
  site --> service
  site --> explain
  site --> presentation
  site --> snapshot
  site --> disclosures
  disclosures --> alerts
  alerts --> service
  alerts --> dart
  explain --> service
  explain --> alerts
  presentation --> service
  presentation --> explain
  service --> dart
  service --> metrics
  service --> storage
  service --> quarter
  storage --> quarter
  storage --> models
  quarter --> metrics
  quarter --> format
  dart --> config
  dart --> models
  sec --> config
  metrics --> format
  format --> metrics
  metrics --> models
  config -.->|"지연 import"| onboarding
  onboarding -.-> config
  onboarding -.-> dart
```

`clock`·`fiscal`·`disclaimer`·`theme`·`brand`·`models` 는 잎(leaf)에 가깝다. 그림에서 일부 잎 간선(`→ clock`, `→ config` 등)은 생략했다.

**관찰한 것**

- `metrics` ↔ `format` 순환: `format.py:9` 가 `metrics.engine` 을, `metrics/redflags.py:14` 가 `format.format_money` 를 모듈 최상단에서
  import 한다. `engine` 이 `redflags` 를 import 하지 않아 지금은 import 순서 오류가 나지 않는다.
- `storage` 는 metrics 를 모르는 것으로 적혀 있다(`storage/db.py:190` 주석). 하지만 `storage/db.py:23` → `quarter.py:26-27` →
  `format`·`metrics.signals` → `metrics.engine` 으로 이어져 실제로는 import 된다.
- `mcp` 가 `site` 에 의존한다: `site.pages.api.company_json`·`site.context.CompanyEntry` (`mcp/live.py:227-228`, `mcp/client.py:322-323`),
  `site.hangul` (`mcp/core.py:26`), `site.disclosures` (`mcp/core.py:407`). 사이트와 같은 JSON 을 만들려는 의도다.
- `explain` 과 `presentation` 이 `service.Checkup` 데이터클래스를 import 한다 (`explain/summary.py:14`, `presentation.py:16`).
  `service` 는 이 둘을 import 하지 않아 순환은 없다.
- `config` ↔ `onboarding` 은 양쪽 다 함수 안 지연 import 다 (`config.py:23-26`, `onboarding.py:131`, `:433`).
- `service.run_sync` (`service.py:477`) 는 어디서도 쓰지 않는다. Streamlit 은 `asyncio.run` 을 직접 부른다 (`app.py:392`).

### 진입점 → 호출하는 함수

**CLI** (`cli.py:802-1019`, `python -m fin_checkup.cli <명령>`)

| 명령 | 부르는 것 | DART 호출 |
|---|---|---|
| `setup [--check]` | `onboarding.run_setup` — 키를 사용자 설정 파일에 쓰고 `company.json` 1건으로 확인 | 확인 1건 (`--no-verify` 면 0) |
| `sync [--force]` | `CheckupService.ensure_corp_codes` | `corpCode.xml` |
| `collect --budget N` | `collect.collect` → `CheckupService` | 예산 안 |
| `checkup <코드·이름>` | 키 있음: `CheckupService.run` / 없음: `mcp.core.diagnose_company` + `SiteSource` | 캐시에 없을 때 |
| `us <티커>` | `SecClient` + `metrics.engine.checkup` | SEC |
| `watch add/remove/list` | `Cache.add_watch` 등 + `CheckupService.search` | corp_code 갱신 시 |
| `poll [--dry-run] [--daemon]` | `AlertWorker.poll` / `AlertScheduler.run_forever` | `list.json` |
| `bot [--channel]` | `TelegramBot.run_forever` + `AlertScheduler.run_once` + `AlertWorker.broadcast` | `list.json` |
| `serve` | `api.create_app(run_worker=...)` + uvicorn | 요청·워커 |
| `backfill` | `CheckupService.backfill_metric_values` | 0 |
| `snapshot export/import` | `snapshot.export_snapshot`·`import_snapshot` | 0 |
| `disclosures fetch` | `disclosures.fetch_recent_risks` | `list.json` (최대 5 × `--max-pages`) |
| `account issue-key` | `Cache.create_account`·`auth.generate_key`·`Cache.save_api_key` | 0 |
| `budget` | `CheckupService.dart_budget`·`Cache.dart_calls_by_endpoint` | 0 |
| `site build` | `site.build.build_site` | 0 |
| `site cards` | `site.images.cards`·`market` (캐시만) | 0 |
| `site check` | `site.guard.check_site`·`check_coverage`·`seo.check_seo`·`buildinfo.check_freshness` | 0 |
| `site links` | `site.links.check_links` | 0 |

`main` 은 `CacheLocked`·`DartError` 를 잡아 한 줄로 알리고 종료 코드 1 을 돌려준다 (`cli.py:1021-1033`).

**HTTP API** (`api/app.py`)

| 경로 | 인증 | 부르는 것 |
|---|---|---|
| `GET /health` (`:152`) | 없음 | `service.dart_budget`, `cache.count_corp_codes`, 워커 상태 |
| `POST /accounts` (`:169`) | 없음 | `auth.normalize_email`·`user_id_for` → `cache.create_account` (같은 이메일이면 409) |
| `GET /me` (`:194`) | `X-API-Key` 또는 `Bearer` | `cache.count_watch` |
| `POST /me/keys` (`:201`) | 키 | `auth.generate_key` → `cache.save_api_key` |
| `GET /search` (`:208`) | 키 | `service.search` |
| `GET /checkup/{query}` (`:220`) | 키 | `service.search` → `service.run` → `CheckupOut.of` |
| `GET /watchlist` (`:242`) | 키 | `cache.list_watch` |
| `POST /watchlist/{query}` (`:249`) | 키 | `service.search` → `cache.add_watch` |
| `DELETE /watchlist/{corp_code}` (`:262`) | 키 | `cache.remove_watch` |

키는 해시만 저장하고 `cache.resolve_api_key(hash_key(token))` 로 찾는다 (`api/app.py:127-146`).

**MCP** (`mcp/server.py`, 도구 8개 · 프롬프트 1개 · 리소스 3개)

| 이름 | 부르는 것 |
|---|---|
| `search_companies` (`:107`) | `core.search_companies` → `source.search_index` |
| `diagnose_company` (`:129`) | `core.diagnose_company` → `source.company` |
| `explain_metric` (`:150`) | `core.explain_metric` → `explain.get_explainer` |
| `compare_companies` (`:168`) | `core.compare_companies` (최대 4곳, 순위 없음) |
| `recent_risk_disclosures` (`:188`) | `core.recent_risk_disclosures` → `source.disclosures` |
| `data_status` (`:208`) | `core.data_status` → `source.build_info` |
| `setup_status` (`:224`) | `core.setup_status` → `onboarding` 점검 |
| `setup_guide` (`:243`) | `guide.setup_guide` |
| 프롬프트 `diagnose` (`:256`) | 진단 안내 문장 |
| 리소스 `fin-checkup://legend`·`://policy`·`://metrics` (`:279-310`) | 신호 범례·넘지 않는 선·지표 표 |

`main` 은 `drop_unset_key()` (빈 값이나 치환 안 된 `${...}` 인 `DART_API_KEY` 를 지운다) 뒤 `source_from_env()` 로 출처를 고른다
(`mcp/server.py:312-342`). 전송은 `stdio`(기본) 또는 `streamable-http`.

**GitHub Actions** (`.github/workflows/`)

| 워크플로 | 언제 | 하는 일 |
|---|---|---|
| `ci.yml` | `main` push·모든 PR | `uv sync --all-extras --frozen` → `ruff check src tests scripts` → `pytest -q` (3.11·3.13). `mcpb` 잡이 번들을 만들어 stdio 로 띄워 본다 |
| `collect.yml` | 매일 04:00 KST (`0 19 * * *`)·수동 | `fetch_snapshot.sh` → `cli collect --budget 12000 --max-minutes 270` → `cli backfill --years 5` → `publish_snapshot.sh`(`data-*` 릴리스) → 최근 7개만 남김 → 새 데이터면 `gh workflow run pages.yml` |
| `pages.yml` | 매일 07:00 KST (`0 22 * * *`)·`data-*` 릴리스·수동 | `fetch_snapshot.sh` → `cli backfill --years 5` → `cli disclosures fetch --days 7 --max-pages 30` (키 있을 때, 실패해도 계속) → `cli site build` → `site.indexnow plan` → `cli site check --min-companies 2000` → `cli site links` → Pages 배포 → `site.indexnow submit` |
| `release.yml` | `v*` 태그 | `scripts/release.py check-tag`·`stage` → `mcpb pack` → GitHub Release 에 `fin-checkup.mcpb` → MCP Registry 에 `server.json` |
| `commit-identity.yml` | 모든 push·PR | 작성자·커미터 이메일 허용목록 검사 (포크 PR 은 통과) |

`collect.yml` 이 `GITHUB_TOKEN` 으로 만든 릴리스는 `pages.yml` 의 `release` 트리거를 깨우지 않아 직접 디스패치한다 (`collect.yml:12-15`).

---

## 4. 외부 연동 명세

### 외부 API

| 대상 | 엔드포인트 | 용도 | 한도·예산 | 타임아웃·재시도 |
|---|---|---|---|---|
| DART | `{DART_BASE_URL}/corpCode.xml` (`dart/client.py:228`) | 고유번호 목록 ZIP (~11만 행) | `CORP_CODE_TTL_DAYS`(7일)마다 1건 | 아래 공통 |
| DART | `company.json` (`:258`) | 기업개황(시장 구분·업종코드) | 캐시에 없을 때만 | 〃 |
| DART | `list.json` (`:314`) | 공시검색. 페이지당 100건, `max_pages` 상한 | 알림 워커·`disclosures fetch`. corp_code 없이 조회하면 기간 3개월 제한 | 〃 |
| DART | `fnlttSinglAcntAll.json` (`:362`) | 단일회사 전체 재무제표 (CFS → OFS) | 캐시·`fetch_misses` TTL 로 반복 방지 | 〃 |
| DART | `fnlttMultiAcnt.json` (`:415`) | 다중회사 주요계정(분기·반기), 100곳 묶음 | `collect` 에서 분기당 ~28건 | 〃 |
| SEC EDGAR | `https://www.sec.gov/files/company_tickers.json` (`sec/client.py:22`) | 티커 → CIK | TTL 7일 (`cli.py:287`) | 30초, 재시도 없음 |
| SEC EDGAR | `{SEC_BASE_URL}/api/xbrl/companyfacts/CIK##########.json` (`:108`) | US-GAAP 재무 | 호출 사이 0.15초 (`:24`) | 30초, 재시도 없음 |
| SEC EDGAR | `{SEC_BASE_URL}/submissions/CIK##########.json` (`:119`) | SIC 업종코드 | 〃 | 실패하면 일반 기준으로 계속 |
| Telegram Bot API | `https://api.telegram.org/bot<토큰>/sendMessage`·`getMe`·`getUpdates` (`alerts/telegram.py:151`, `:119`, `:98`) | 알림 발송·봇 확인·명령 수신(롱폴링 25초) | 429 면 `retry_after` ≤ 60초일 때 한 번 재시도 | 기본 15초 (`:61`), getUpdates 는 `timeout+10` |
| IndexNow | `https://api.indexnow.org/indexnow` (`site/indexnow.py:42`) | 바뀐 페이지 주소 알림. 열쇠는 공개 파일 `<KEY>.txt` | 배포 성공 뒤 1회 | 20초 (`:47`). 실패해도 종료 코드 0 |
| 공개 사이트 | `https://younghwan91.github.io/fin-checkup/` + `search-index.json`·`api/c/<코드>.json`·`build.json`·`data/disclosures.json` (`mcp/client.py:118-129`) | MCP·키 없는 `cli checkup` 의 데이터 | — | TTL 600초 후 ETag 재검증, 실패 시 예전 사본을 `stale` 로 (`mcp/client.py:147-196`) |
| 공개 사이트 | `page-digests.json` (`site/indexnow.py:46`) | 지난 배포의 페이지 지문(IndexNow 변경분 계산) | — | 404 면 전체 전송 |

**DART 공통 규칙** (`dart/client.py`, `dart/retry.py`)

- 인증키는 쿼리 `crtfc_key` 로만 보낸다 (`dart/client.py:176-178`). httpx·httpcore 로거에 `crtfc_key=***` 마스킹 필터를 단다 (`:66-93`).
  HTTP 오류 메시지도 키 없는 문장으로 바꿔 올린다 (`:179-186`).
- 요청마다 `DART_MIN_DELAY`(0.3초) 대기, `asyncio.Lock` 으로 직렬화 (`:170`, `:187-188`). 타임아웃 `DART_TIMEOUT`(30초) (`:140`).
- 재시도: 최대 4회, 지수 백오프 1초~30초 + 지터 30% (`dart/retry.py:39-52`). 재시도 대상은 status `800·900·901`, HTTP `408·429·5xx`,
  연결 오류뿐이다. `020`(일별 한도)·`010~014`·`021`·`100`·`101` 은 재시도하지 않는다 (`dart/retry.py:27-36`).
  `020` 은 `RateLimitExceeded`, `013` 은 "데이터 없음" 으로 `None` 을 돌려준다 (`dart/client.py:45-64`).
- 호출 수는 요청 **전에** `on_call` 로 센다 — 타임아웃된 호출도 DART 쪽에선 한 건이다 (`dart/client.py:171-175`).
- SEC 는 키 대신 연락처가 든 `User-Agent` 를 요구한다(없으면 403). `SEC_USER_AGENT` 가 비면 `SecClient` 생성이 실패하고
  `cli us` 는 안내만 하고 끝난다 (`sec/client.py:55-60`, `cli.py:277-282`).

### DB — DuckDB

- 파일: `FIN_CHECKUP_DB_PATH`, 기본 `data/fin_checkup.duckdb` (작업 폴더 기준 상대경로, `config.py:38`). 부모 폴더를 만든다 (`storage/db.py:240`).
- 쓰기 모드로 열 때마다 `SCHEMA` 를 실행하고 `_migrate()` 로 `metric_values` 정정을 한 번씩 적용한다(`meta` 에 표시) (`storage/db.py:258-260`, `:282-306`).
- 스키마 DDL: `storage/db.py:37-183`.

| 테이블 | 키 | 주요 칸 | 용도 | 스냅샷 |
|---|---|---|---|---|
| `corp_codes` | `corp_code` | `corp_name`, `stock_code`, `modify_date`, `fetched_at` | DART 고유번호 ↔ 종목코드 (인덱스 `stock_code`) | 상장사만 |
| `companies` | `corp_code` | `market`, `industry_code`, `fiscal_month`, … | 기업개황 — 시장 구분·업종 판정 | 포함 |
| `statement_lines` | (인덱스) `corp_code, bsns_year, reprt_code, fs_div` | `sj_div`, `account_id`, `account_nm`, `thstrm/frmtrm/bfefrmtrm_amount`, `currency`, `ord` | 원본 재무 계정 줄 | 포함 |
| `key_accounts` | (인덱스) `corp_code, bsns_year, reprt_code` | `account_nm`, `thstrm_dt/amount`, `frmtrm_dt/amount`, `rcept_no` | 분기·반기 주요계정. 신호등 계산에는 안 쓴다 | 포함(선택) |
| `metric_values` | `corp_code, bsns_year, metric_key` | `value` | 대조군 집계용 파생값 (`cli backfill`) | 포함 |
| `fetch_misses` | `corp_code, bsns_year, reprt_code, fs_div` | `fetched_at` | 빈 응답 기록 — TTL 동안 다시 묻지 않음 | 포함 |
| `sec_tickers` | `ticker` | `cik`, `title` | SEC 티커 → CIK | 제외 |
| `watchlist` | `chat_id, corp_code` | `corp_name`, `stock_code`, `added_at` | 관심종목 (`chat_id` = 텔레그램 채팅·API user_id·`local`) | 제외(개인정보) |
| `notified` | `chat_id, rcept_no` | `notified_at` | 보낸 알림 — 중복 발송 방지 | 제외 |
| `accounts` | `user_id` | `email`, `created_at` | API 계정 (비밀번호 없음) | 제외 |
| `api_keys` | `key_hash` | `user_id`, `prefix`, `last_used_at`, `revoked_at` | API 키 해시 | 제외 |
| `meta` | `key` | `value`, `updated_at` | `alerts.last_poll`, `alerts.bot_offset`, 마이그레이션 표시 | 제외 |
| `dart_call_log` | `day, endpoint` | `count` | KST 날짜별 DART 호출 수 | 제외 |

스냅샷 허용목록과 제외 사유는 `snapshot.py:29-64`. 새 테이블은 둘 중 한쪽에 넣어야 한다.

**동시성 장치** (`storage/db.py`)

- DuckDB 는 한 파일에 쓰는 프로세스가 하나뿐이다. 락을 못 잡으면 `CacheLocked` 를 올린다 (`:241-250`). 쓰는 프로세스가 있으면
  `read_only=True` 연결도 거부된다.
- 한 프로세스 안에서는 연결을 만든 스레드가 원본을, 다른 스레드는 각자 `cursor()` 복제를 쓴다 (`:262-280`).
- 모든 공개 메서드를 클래스 단위 `RLock` 으로 감싼다 (`:982-996`). API 지연 문제가 나오면 여기부터 본다(CLAUDE.md "일부러 남긴 것").
- 시각 칸(`fetched_at` 등)은 시간대 없는 `datetime.now()` 다 (`:340`, `:631`, `:756` …). 그래서 `collect.yml` 은 `TZ=Asia/Seoul` 로
  돌린다 (`collect.yml:43-45`) — 스냅샷을 만든 로컬과 시간대가 다르면 빈 응답 TTL 이 9시간 어긋난다.

### 파일시스템

| 경로 | 누가 | 내용 |
|---|---|---|
| `./.env` | `Settings` (작업 폴더 기준) | 설정 값. 사용자 설정 파일보다 우선 (`onboarding.py:182-184`) |
| `~/.config/fin-checkup/.env` | `Settings`, `cli setup` 이 씀 | 사용자 설정. `FIN_CHECKUP_CONFIG_DIR` > Windows `%APPDATA%\fin-checkup` > `$XDG_CONFIG_HOME/fin-checkup` (`onboarding.py:166-178`). 파일 권한 600 |
| `data/fin_checkup.duckdb` | `Cache` | 캐시 DB (`FIN_CHECKUP_DB_PATH`) |
| `~/.cache/fin-checkup-mcp/` | `SiteSource` (MCP, 키 없는 `cli checkup`) | 공개 사이트 JSON 디스크 캐시, 최대 400개 (`mcp/client.py:37`, `:78-84`). `FIN_CHECKUP_MCP_CACHE_DIR=off` 면 끈다 |
| `~/.cache/fin-checkup-mcp/dart.duckdb` | `DartLiveSource` | MCP 가 개인 키로 받은 재무 캐시. `FIN_CHECKUP_DB_PATH` 가 환경변수로 있으면 그쪽 (`mcp/client.py:390`) |
| `site-out/` (`--out`) | `site build` | 빌드 산출물. 매번 비우며, 비어 있지 않으면 표식 `.fin-checkup-site` 가 있을 때만 지운다 (`site/build.py:47`, `:198-208`) |
| `--incremental DIR` (Actions 는 `_build-cache/`) | `site build` | 증분 빌드 캐시(pickle). 포크가 만든 캐시를 읽지 않게 PR 에선 쓰지 않는다 (`pages.yml` 주석) |
| `_snapshot/` | `fetch_snapshot.sh` | 받은 스냅샷과 재구성한 DB (Actions) |
| `_site-data/disclosures.json` | `disclosures fetch` | 사이트용 위험 공시 JSON (Actions) |
| `_collect/summary.json` | `collect --summary-json` | 수집 요약 (워크플로가 `jq` 로 읽는다) |
| `_indexnow/payload.json` | `site.indexnow plan` | IndexNow 전송 본문 |

### 환경 변수

`Settings` (`config.py`) 는 `env_prefix` 없이 필드 이름을 대소문자 무시로 환경변수 이름에 맞춘다. 우선순위는
생성자 인자 > 환경변수 > `./.env` > 사용자 설정 파일 (`config.py:9-26`, `onboarding.py:182-184`).

| 이름 | 읽는 곳 | 기본값 | 필수 | 용도 |
|---|---|---|---|---|
| `DART_API_KEY` | `config.py:29`; `onboarding.py:197` (출처 표시); `mcp/server.py:312-321` (빈 값 제거); `mcpb/manifest.json:41`; `collect.yml:76,130`·`pages.yml:82` | `""` | DART 를 부르는 모든 명령 (`sync`·`collect`·`poll`·`bot`·`disclosures fetch`, 키 경로 `checkup`, MCP live). 없으면 `checkup`·MCP 는 공개 사이트를 읽는다 | OpenDART 인증키 |
| `DART_BASE_URL` | `config.py:30` | `https://opendart.fss.or.kr/api` | 아니오 | DART 주소 |
| `DART_MIN_DELAY` | `config.py:32` | `0.3` | 아니오 | 호출 사이 대기(초) |
| `DART_TIMEOUT` | `config.py:33` | `30.0` | 아니오 | DART HTTP 타임아웃(초) |
| `DART_DAILY_QUOTA` | `config.py:36` | `20000` | 아니오 | 자체 일별 한도 기준선 |
| `FIN_CHECKUP_DB_PATH` | `config.py:38`; `mcp/client.py:377,390` (환경변수 직접); `scripts/fetch_snapshot.sh:15`; `collect.yml:42`·`pages.yml:37` | `data/fin_checkup.duckdb` | 아니오 | 캐시 DB 경로 |
| `CORP_CODE_TTL_DAYS` | `config.py:40` | `7` | 아니오 | corp_code·SEC 티커 갱신 주기(일) |
| `MISS_TTL_DAYS` | `config.py:42` | `30` | 아니오 | 빈 응답 기록을 믿는 기간(일) |
| `MISS_TTL_SEASON_DAYS` | `config.py:43` | `3` | 아니오 | 사업보고서 시즌(3/20~4/30, `fiscal.py:34-35`)의 위 기간 |
| `TELEGRAM_BOT_TOKEN` | `config.py:46` | `""` | `bot` 필수. `poll` 은 없으면 콘솔 출력, `serve` 는 없으면 워커를 안 띄움 | 텔레그램 봇 토큰 |
| `SEC_USER_AGENT` | `config.py:49` | `""` | `us` 필수 | SEC 요청 User-Agent (이름·이메일) |
| `SEC_BASE_URL` | `config.py:50` | `https://data.sec.gov` | 아니오 | SEC API 주소 (티커 목록 주소는 고정) |
| `FIN_CHECKUP_FONT_REGULAR` / `FIN_CHECKUP_FONT_BOLD` | `config.py:54-55` → `site/images/fonts.py:168-172` | `""` (시스템에서 찾음) | 아니오 | 공유 카드·카드뉴스 PNG 의 한국어 글꼴 |
| `FIN_CHECKUP_CONFIG_DIR` | `onboarding.py:169`; `tests/conftest.py:7` | 없음 → OS 기본 | 아니오 | 사용자 설정 폴더 |
| `APPDATA` | `onboarding.py:172` (Windows) | — | 아니오 | 위 기본 위치 |
| `XDG_CONFIG_HOME` | `onboarding.py:174` | `~/.config` | 아니오 | 위 기본 위치 |
| `FIN_CHECKUP_MCP_SOURCE` | `mcp/client.py:375` | `""` (사이트, 키 있으면 +DART) | 아니오 | `local`·`site`·`dart` |
| `FIN_CHECKUP_MCP_BASE_URL` | `mcp/client.py:374`; `cli.py:170` | `https://younghwan91.github.io/fin-checkup/` | 아니오 | 공개 사이트 주소 |
| `FIN_CHECKUP_MCP_TTL` | `mcp/client.py:379` | `600` | 아니오 | 사이트 JSON 재검증 주기(초) |
| `FIN_CHECKUP_MCP_CACHE_DIR` | `mcp/client.py:80,380` | `~/.cache/fin-checkup-mcp` | 아니오 | 디스크 캐시 폴더. `off`·`none`·`0` 이면 끈다 |
| `XDG_CACHE_HOME` | `mcp/client.py:83` | `~/.cache` | 아니오 | 위 기본 위치 |
| `GITHUB_ACTIONS` | `cli.py:637,681,698` | — | 아니오 | 경고를 `::warning::` 주석으로 |
| `GITHUB_SHA` | `site/buildinfo.py:65` | 없으면 `git rev-parse` | 아니오 | `/build.json` 의 커밋 |
| `GH_TOKEN`·`GH_REPO`·`GITHUB_REPOSITORY`·`GITHUB_OUTPUT` | `scripts/fetch_snapshot.sh:15-21`, `publish_snapshot.sh:67`, 워크플로 | — | 스냅샷 스크립트 | `gh` CLI·단계 출력 |
| `RELEASE_TAG` | `pages.yml:66` → `fetch_snapshot.sh` 인자 | — | 아니오 | 받을 `data-*` 태그 |
| `SNAPSHOT_NOTES` | `scripts/publish_snapshot.sh:57` | — | 아니오 | 릴리스 설명 덧붙임 |
| `TZ` | `collect.yml:45` | — | 수집 잡 | 캐시 시각을 KST 로 |
| `BUDGET`·`YEARS` | `collect.yml:77-78` (셸) | `12000`·`""` | — | `cli collect` 인자 |
| `SITE_URL`·`YEAR`·`DISCLOSURES_OK` | `pages.yml:35,119-120` (셸) | — | — | `site build` 인자 |
| `MCPB_VERSION`·`MCP_PUBLISHER_VERSION`·`TAG`·`BUNDLE`·`UPLOADED`·`NEW_TAG` | `ci.yml:64`, `release.yml:26-30`, `collect.yml:140,155` | — | — | 릴리스·정리 단계 |
| `ALLOWED_EMAILS`·`FORK_PR`·`REPO` | `commit-identity.yml:42-51` (job env) | — | — | 커밋 신원 검사 |

`scripts/release.py:175` 는 번들 스모크 테스트 때 `UV_*`·`VIRTUAL_ENV`·`FIN_CHECKUP_*` 를 환경에서 뺀다.

**config.py 밖에서 직접 읽는 환경변수**: `FIN_CHECKUP_MCP_*`·`XDG_CACHE_HOME` (`mcp/client.py`), `FIN_CHECKUP_CONFIG_DIR`·`APPDATA`·`XDG_CONFIG_HOME`
(`onboarding.py`), `DART_API_KEY` (`onboarding.py:197`, `mcp/server.py:312`), `FIN_CHECKUP_MCP_BASE_URL`·`GITHUB_ACTIONS` (`cli.py`), `GITHUB_SHA`
(`site/buildinfo.py`). 이 중 `FIN_CHECKUP_DB_PATH` 는 `mcp/client.py:377,390` 이 `os.environ` 에서만 읽어 `.env` 에 적은 값은 MCP 출처 선택에 반영되지 않는다.

---

## 5. 디렉터리 구조

```text
fin-checkup/
├── src/fin_checkup/          패키지 (아래)
├── tests/                    pytest (아래)
├── scripts/                  운영·분석 스크립트
│   ├── fetch_snapshot.sh       최근 data-* 릴리스 → snapshot import (collect.yml·pages.yml 공용)
│   ├── publish_snapshot.sh     snapshot export → data-YYYYMMDD 릴리스
│   ├── collect_universe.py     cli collect 와 같은 수집의 스크립트 진입점
│   ├── analyze_universe.py     정규화 적중률·지표 분포(경계값 근거) 분석
│   ├── check_sectors.py        업종별로 뜻 없는 지표가 있는지 점검
│   ├── release.py              버전 확인·mcpb 번들 stage·server.json·스모크
│   ├── sync_agent_skills.py    plugins/…/skills → .agents/skills 사본 생성
│   └── brand_assets.py · brand_images.py · record_demo.py   로고·배너·데모 GIF
├── docs/                     OPERATIONS·REGULATORY·TERMS·PRIVACY·guide·agents·api-static·embed·card-news, images/, brand/
├── plugins/fin-checkup/      Claude Code 플러그인 (skills/ 원본, .mcp.json)
├── .claude-plugin/           플러그인 마켓플레이스 정의
├── .agents/skills/           Codex·Cursor 용 스킬 사본 (생성물)
├── mcpb/                     Claude Desktop 확장 번들 manifest + server/main.py
├── examples/                 정적 JSON 을 읽는 예제 (Python·JS)
├── .github/workflows/        ci · collect · pages · release · commit-identity
├── .streamlit/config.toml    Streamlit 테마
├── server.json · glama.json · gemini-extension.json · GEMINI.md   MCP 레지스트리·디렉터리·Gemini CLI 확장
├── AGENTS.md · CLAUDE.md · CONTRIBUTING.md · CHANGELOG.md
├── .env.example              설정 예시 (키 값 없음)
└── pyproject.toml · uv.lock
```

```text
src/fin_checkup/
├── cli.py            argparse 진입점 — 명령 → service·site·alerts·mcp
├── app.py            Streamlit 화면
├── service.py        조율 계층: 캐시 우선 조회, DART 호출 계수, 진단(run), 대조군, backfill
├── collect.py        증분 수집 (예산·020·시간·오류에서 멈추고 다음 실행이 이어받음)
├── config.py         pydantic-settings Settings (전역 settings)
├── onboarding.py     cli setup — 설치 점검, 키 저장(파일 권한 600), 키 확인
├── models.py         pydantic 모델: CorpCode·Company·Disclosure·AccountLine·RawStatements·Financials, 코드 Enum
├── quarter.py        분기·반기 주요계정 (최근 분기 섹션, 판정 없음)
├── fiscal.py         기본 사업연도, 공시 시즌, 수집 연도, 빈 응답 TTL
├── clock.py          KST 현재 시각·날짜 (모든 날짜의 기준)
├── format.py         금액·지표 표시 형식
├── presentation.py   화면 공통 문장 (경계값 문장·신호 요약)
├── disclaimer.py     면책 문구 DISCLAIMER
├── disclosures.py    시장 전체 위험 공시 수집 → 사이트용 JSON
├── snapshot.py       공개 스냅샷 export/import (허용목록 테이블, 비밀값 검사)
├── auth.py           계정 id·API 키 생성·해시
├── theme.py · brand.py   색·스타일, 로고 마크
├── dart/             DART OpenAPI
│   ├── client.py       비동기 클라이언트, 키 마스킹, 호출 계수 훅
│   ├── retry.py        재시도 정책 (일시적 실패만)
│   └── normalize.py    계정 줄 → Financials
├── sec/              SEC EDGAR (client.py, normalize.py: companyfacts → Financials)
├── storage/db.py     DuckDB Cache — 스키마·마이그레이션·스레드별 커서·RLock
├── metrics/          판정은 여기에만
│   ├── engine.py       지표 17개 정의·계산·신호 (경계값 근거 주석)
│   ├── signals.py      Signal·Band
│   ├── sector.py       업종 판정 (KSIC·SIC), 대조군 묶음
│   ├── redflags.py     재무제표로 판정 가능한 위험 신호
│   ├── peers.py        대조군 분포·작년 대비
│   ├── units.py        ×1000 단위 오류 의심
│   └── changes.py      급변 감지
├── explain/          쉬운 말 해설 데이터 (metrics·redflags·disclosures·glossary·sectors·sector_reading·why·worked·summary·agents)
│   └── banned.py       금지 표현 목록과 검사
├── alerts/           위험 공시 알림 (classify·worker·scheduler·telegram·bot·message)
├── api/              FastAPI 앱(app.py)·응답 모델(schemas.py)
├── mcp/              MCP 서버
│   ├── server.py       도구·프롬프트·리소스 등록, main
│   ├── core.py         도구 본체 (MCP 를 모른다)
│   ├── client.py       SiteSource·LocalSource·source_from_env
│   ├── live.py         DartLiveSource (개인 키)
│   └── guide.py        setup_guide 안내
└── site/             정적 사이트 생성기
    ├── build.py        캐시 → 건강검진 → 페이지 → 출력 폴더
    ├── registry.py     @page 레지스트리
    ├── pages/          페이지 종류별 모듈 (company·api·search_index·compare·market·sector·metric·learn·feeds·llms·openapi·badge·og_image …)
    ├── templates/      Jinja2 템플릿
    ├── static/         CSS·JS (검색·비교·관심종목 localStorage·공유·테마)
    ├── images/         PNG (공유 카드 og·카드뉴스·글꼴 찾기)
    ├── context.py · view.py · charts.py · groups.py   빌드 컨텍스트, 회사 페이지 값, 인라인 SVG 차트, 업종 분포
    ├── guard.py · seo.py · links.py   산출물 가드(면책·CSP·키·금지 표현), 검색 노출, 링크 검사
    ├── buildinfo.py · incremental.py  /build.json·신선도, 증분 빌드 캐시
    └── indexnow.py · sitemap.py · structured.py · verification.py · hangul.py · season.py · related.py · examples.py · disclosures.py · render.py
```

**tests/** (테스트 파일 93개, `.env` 없이 돈다 — `conftest.py` 가 사용자 설정 폴더를 비운 경로로 돌리고 `test_settings` 픽스처로 키를 넣는다)

| 묶음 | 파일 |
|---|---|
| 정적 사이트 | `test_site_*.py` 41개 (페이지별·가드·SEO·링크·증분·IndexNow·색각·접근성), `site_browser.py`·`site_text.py`·`hub_seed.py`·`colorvision.py` 보조 |
| 해설 | `test_explain_*.py` 6개, `test_banned_lint.py` |
| 지표·정규화 | `test_metrics`·`test_redflags`·`test_peers`·`test_sector`·`test_units`·`test_changes`·`test_normalize`·`test_sec`·`test_quarter`·`test_fiscal`·`test_format`·`test_presentation` |
| 외부 연동 | `test_client`(DART)·`test_retry`·`test_disclosures`·`test_collect`·`test_collect_workflow`·`test_pages_workflow` |
| 서비스·저장소 | `test_service`·`test_storage`·`test_snapshot`·`test_clock` |
| 알림 | `test_alerts`·`test_classify`·`test_scheduler`·`test_bot` |
| 표면 | `test_cli`·`test_cli_keyless`·`test_api`·`test_auth`·`test_app`·`test_setup` |
| MCP·배포물 | `test_mcp`·`test_mcp_setup`·`test_release`·`test_agent_plugin`·`test_gemini_extension`·`test_examples*` |
| 문서 | `test_readme`·`test_docs_agents`·`test_docs_api_static`·`test_docs_embed`·`test_brand` |
| 고정 데이터 | `fixtures/mcp/` (사이트 JSON 표본), `fixtures/schemas/` (mcpb·server.json 스키마) |

---

## 6. 동시성·운영 제약

- **DuckDB 단일 writer.** `serve` 는 API 와 알림 워커를 한 프로세스의 이벤트 루프에서 돌린다 (`api/app.py:76-108`, `cli.py:489-510`).
  워커·CLI·Streamlit 을 따로 띄우면 나중 것이 `CacheLocked` 로 멈춘다. `bot` 도 봇과 채널 브로드캐스트를 한 프로세스에서
  `asyncio.gather` 로 돌린다 (`cli.py:425-486`). `serve` 는 `TELEGRAM_BOT_TOKEN` 이 없으면 워커를 띄우지 않는다 (`api/app.py:84-87`).
  읽기만 하는 `site build`·`site cards`·MCP `local` 은 `read_only=True` 로 연다 — 쓰는 프로세스가 없을 때만 함께 열린다.
- **KST 날짜.** 날짜 계산은 `clock.kst_today()`·`kst_now()` (`clock.py:14-30`)만 쓴다. `src/` 에 `date.today()` 는 없다.
  `dart_call_log` 의 날짜 키도 `today_key()` = KST 날짜다 (`storage/db.py:32-34`). 캐시의 시각 칸만 시간대 없는 로컬 시각이다(4절 DB).
- **DART 일별 한도와 `020`.** 기준선은 `DART_DAILY_QUOTA`(20,000). 이 값을 실제로 확인하는 곳은 셋이다:
  `collect` 는 `min(--budget, 한도 − 오늘 사용량)` 을 `call_limit` 으로 걸고 넘으면 요청 전에 `CallBudgetExhausted` (`collect.py:131-133`,
  `service.py:75-86`); `disclosures fetch` 는 `오늘 사용량 + 5 × --max-pages` 가 한도를 넘으면 시작하지 않는다 (`cli.py:558-566`);
  MCP live 는 회사 하나에 최대 12건(`LIVE_WORST_CALLS`)을 남겨 두고 멈춘다 (`mcp/live.py:34`, `:148-154`).
  `020` 은 재시도 없이 `RateLimitExceeded` 로 올라와 `collect` 는 `stopped=quota` 로 받은 데까지 남기고, `disclosures fetch` 는 지난 파일을
  덮지 않고 멈춘다 (`cli.py:574-578`). `cli budget` 이 오늘 사용량을 엔드포인트별로 보여 준다.
- **collect.yml 하루 12,000건.** `inputs.budget` 기본 `12000`, `--max-minutes 270`, 잡 제한 330분 (`collect.yml:53`, `:77`, `:92`).
  남은 8,000건은 같은 키를 쓰는 로컬과 `pages.yml` 공시 수집(최대 5 × 30 = 150건)의 몫이다. `dart_call_log` 는 스냅샷에 없어서
  Actions 의 수집은 그날 로컬 사용량을 모른다 — 예산 숫자가 그 여유분이다 (`collect.yml:6-8`).
- **호출 계수 빈틈.** `AlertWorker` 는 `DartClient` 를 `on_call` 없이 만든다 (`alerts/worker.py:133`). `poll`·`bot`·`serve` 워커의 `list.json`
  호출은 `dart_call_log` 에 남지 않아 `cli budget`·`/health`·`collect` 의 예산 계산에 잡히지 않는다. `cli setup` 의 키 확인 1건도 같다
  (`onboarding.py:143`). SEC 호출은 계수 대상이 아니다.
- **비밀값.** DART 키는 로그 마스킹·예외 문장 치환·`collect._safe`·스냅샷 비밀값 검사(`cli.py:536-538`)로 막는다. 텔레그램 토큰은
  URL 경로(`/bot<토큰>/…`)에 들어가는데, 마스킹 필터는 `crtfc_key=` 만 가린다 (`dart/client.py:66`). httpx 로그 레벨을 INFO 로 올리면
  요청 URL 과 함께 토큰이 찍힐 수 있다.
- **텔레그램 발송은 실제 토큰으로 검증된 적이 없다** (CLAUDE.md). 코드 경로는 테스트(`respx`)로만 확인됐다.
