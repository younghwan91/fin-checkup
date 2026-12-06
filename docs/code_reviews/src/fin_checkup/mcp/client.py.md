# `src/fin_checkup/mcp/client.py` 심층 리뷰

기준 커밋: c28fe7f (2026-12-07)

## 1. 역할

MCP 도구가 쓰는 **데이터 출처**를 정의한다. 문서는 모두 정적 사이트 JSON 과 같은 스키마다(`docs/api-static.md`).

- `SiteSource`(기본): 공개 사이트의 `search-index.json`, `api/c/<코드>.json`, `build.json`, `data/disclosures.json` 을 읽는다.
  메모리와 디스크 두 겹으로 캐시하고, ETag·Last-Modified 로 다시 확인한다. 연결이 끊기면 예전 사본을 `stale` 로 돌려준다.
- `LocalSource`: 로컬 DuckDB 를 **읽기 전용**으로 열고, `CheckupService(allow_fetch=False)` 와 `site.pages.api.company_json` 으로
  사이트와 같은 JSON 을 만든다. DART 는 부르지 않는다.
- `source_from_env`: 환경변수로 출처를 고른다. `site+dart`·`dart` 는 `mcp/live.py` 의 `DartLiveSource` 다(이 리뷰 범위 밖).

일부러 맡지 않는 것:

- 판정·문장을 만들지 않는다(`core.py`).
- 없는 값을 지어내지 않는다. 네트워크가 끊기고 사본도 없으면 추정하지 않고 `SourceError` 로 끝낸다(`client.py:194-197`).
- 로컬 모드는 공시 목록을 갖고 있지 않다. `NotFound` 로 알린다(`client.py:350-351`).

## 2. 공개 인터페이스

| 이름 | 위치 | 설명 |
|---|---|---|
| `DEFAULT_BASE_URL`, `DEFAULT_TTL_SECONDS=600`, `DISK_CACHE_MAX_FILES=400`, `USER_AGENT` | `client.py:35-40` | TTL 은 사이트의 `Cache-Control: max-age=600` 과 같다. |
| `SourceError(RuntimeError)` / `NotFound(SourceError)` | `client.py:43-48` | 메시지를 사용자에게 그대로 보여 줄 수 있다. NotFound 는 "출처에 없다"는 뜻으로 네트워크 장애와 구분한다. |
| `Fetched` (frozen dataclass) | `client.py:51-58` | `data, fetched_at(epoch 초), stale=False, url=""` |
| `Source` (Protocol) | `client.py:61-75` | `mode`, `base_url`, `search_index()`, `company(code, year)`, `build_info()`, `disclosures()`, `aclose()` |
| `default_cache_dir(env=None) -> Path` | `client.py:78-84` | `FIN_CHECKUP_MCP_CACHE_DIR` → `$XDG_CACHE_HOME/fin-checkup-mcp` → `~/.cache/fin-checkup-mcp` 순서다. |
| `SiteSource(base_url, *, cache_dir=None, ttl=600, http=None, clock=time.time, timeout=20)` | `client.py:91-245` | `get_json(path)` 이 핵심이다. URL 마다 `asyncio.Lock` 을 둬서 같은 URL 을 동시에 두 번 받지 않는다. |
| `LocalSource(db_path, *, base_url, cache=None)` | `client.py:248-356` | `latest_year()`(기본 연도에서 4년까지 거슬러 상장사 재무가 있는 해), `search_index`, `company`, `build_info`, `disclosures`(늘 NotFound), `aclose` |
| `source_from_env(env=None, settings=None) -> Source` | `client.py:365-392` | 아래 표 참고 |

`source_from_env` 의 선택 규칙:

| `FIN_CHECKUP_MCP_SOURCE` | 키 있음 | 결과 |
|---|---|---|
| `local` | 상관없음 | `LocalSource(FIN_CHECKUP_DB_PATH or "data/fin_checkup.duckdb")` |
| `site` | 상관없음 | `SiteSource` |
| `dart` | 상관없음 | `DartLiveSource(site, always_live=True)` |
| 비어 있음 | 예 | `DartLiveSource(site, always_live=False)`(`site+dart`) |
| 비어 있음 | 아니오 | `SiteSource` |

부수효과: HTTPS GET(사이트), 디스크 캐시 파일 쓰기·삭제(`~/.cache/fin-checkup-mcp/*.json`), DuckDB 읽기 전용 열기,
`Settings()` 생성(사용자 설정 파일·`.env` 를 읽는다).

## 3. 데이터 흐름 명세

호출부(Grep `mcp.client import`): `mcp/core.py`, `mcp/server.py`, `mcp/live.py`, `cli.py:166`(`_checkup_from_site`),
`tests/test_mcp.py`, `tests/test_mcp_setup.py`, `tests/test_quarter.py`, `tests/test_docs_agents.py`.

### `SiteSource.get_json`

```mermaid
flowchart TD
  G[get_json path] --> LK[URL 별 asyncio.Lock]
  LK --> E{메모리 또는 디스크 entry?}
  E -- 있고 TTL 안 --> RET[Fetched entry 그대로]
  E -- 없음 또는 만료 --> REQ[GET + If-None-Match / If-Modified-Since]
  REQ -- httpx.HTTPError --> FB{entry 있음?}
  REQ -- 304 --> R304[fetched_at=now 로 갱신, 저장]
  REQ -- 404 --> NF[NotFound]
  REQ -- 4xx/5xx --> FB
  REQ -- JSON 아님 --> FB
  REQ -- 200 JSON --> SAVE[entry 저장: 메모리 + 디스크 tmp→replace, prune]
  FB -- 예 --> STALE[Fetched stale=True + 경고 로그]
  FB -- 아니오 --> SE[SourceError: 추정하지 않음]
```

- 디스크 파일 이름은 `sha256(url)[:32].json` 이다. 읽을 때 `entry["url"] == url` 이고 `"data"` 가 있는지 확인한다. 깨진 파일은
  없는 것으로 본다.
- `_prune` 은 mtime 이 오래된 것부터 지워 400개를 넘지 않게 한다.

### `LocalSource.company`

`find_by_stock_code` 로 회사를 찾는다. 그다음 `CheckupService(Settings(_env_file=None, dart_api_key="")).run(..., allow_fetch=False)`
를 돌린다. 마지막 해가 요청 연도가 아니면 `NotFound` 다. 결과는 `CompanyEntry` 로 감싸 `company_json(entry, SimpleNamespace(built_on=오늘))`
에 넘긴다. 정적 사이트 빌드(`site/build.py:_offline_service`)와 같은 방식이다.

## 4. 제어 흐름과 예외 경로

- **네트워크·5xx·비 JSON**: 사본이 있으면 `stale=True` 로 돌려준다. `core._freshness` 가 "예전에 받은 사본" note 를 붙인다. 사본이
  없으면 `SourceError` 를 내고, 사용자는 "네트워크 연결을 확인하거나 잠시 뒤 다시 시도하세요. 값을 추정해 채우지 않습니다."를 본다.
- **404**: 사본이 있어도 `NotFound` 다. 회사 JSON 이 사라졌다는 사실을 따른다.
- **디스크 쓰기 실패**: `OSError` 를 debug 로그만 남기고 삼킨다. 디스크 캐시는 덤이다.
- **로컬 DB 없음·잠김**: `SourceError` 메시지가 `FIN_CHECKUP_DB_PATH` 와 "다른 프로세스(serve·수집)가 쓰고 있으면 끝난 뒤"를
  안내한다(`client.py:268-279`). 원인 예외는 `Exception` 전체로 받는다.
- **동시성**: 같은 URL 은 asyncio.Lock 으로 직렬화한다. 다른 URL 은 병렬로 받는다. 프로세스 사이(여러 MCP 클라이언트)의 디스크
  캐시 경쟁은 tmp→replace 로만 다룬다(§6 L1).
- **타임아웃**: httpx 20초. 재시도는 없다. 실패하면 바로 사본으로 넘어간다.

## 5. 불변식과 가정

- `stale` 은 "오래된 사실"이고 `SourceError` 는 "모름"이다. 둘을 섞지 않는다(`client.py:9-10`).
- `Fetched.fetched_at` 은 마지막으로 **확인한** 시각이다. 304 면 현재 시각으로 바뀐다. stale 이면 예전 시각 그대로다.
- `LocalSource` 는 인증키를 비운 설정을 쓴다. 캐시에 없는 회사·연도는 '없다'로 끝나고 DART 호출로 번지지 않는다.
- `Source` 프로토콜 밖의 속성(`refresh_companies`, `settings`, `cache_years`, `db_path`)은 `core.py` 가 `getattr`/`hasattr` 로
  확인한다. 프로토콜은 최소 계약이고, 확장은 덕 타이핑으로 붙인다.

## 6. 리뷰 소견

### [Low] L1. 여러 프로세스가 같은 tmp 파일 이름을 쓴다

`_remember` 는 `path.with_suffix(".tmp")` 에 쓰고 `replace` 한다(`client.py:233-235`). MCP 클라이언트가 둘(예: Claude Desktop 과
Claude Code)이면 같은 URL 을 같은 tmp 경로에 동시에 쓸 수 있다. 그러면 내용이 섞인 파일이 `replace` 될 수 있다. 읽는 쪽이
JSON·`url` 검사로 거르므로 잘못된 값이 쓰이지는 않는다. 캐시를 한 번 잃고 다시 받을 뿐이다.
**제안**: `tempfile.NamedTemporaryFile(dir=cache_dir, delete=False)` 로 프로세스마다 다른 이름을 쓴다.

### [Low] L2. 사이트 배포 중의 일시적 404 가 사본 대신 오류가 된다

`search-index.json`·`build.json`·`data/disclosures.json` 은 늘 있어야 하는 파일이다. GitHub Pages 배포가 바뀌는 순간이나 CDN
오류로 404 가 나면, 사본이 있어도 `NotFound` → `SourceError` 가 되어 모든 도구가 실패한다(`client.py:171-172`). 회사 JSON 의 404 는
"그 회사가 빠졌다"는 사실이라 지금 처리가 맞다. 하지만 색인 파일은 다르다.
**제안**: `get_json(path, missing_is_fact=True)` 플래그를 두고, 색인 파일은 404 에서도 사본이 있으면 `stale` 로 돌려준다.

### [Low] L3. `LocalSource.company` 가 가짜 `Site` 객체에 기댄다

`company_json(entry, SimpleNamespace(built_on=…))`(`client.py:334`, `type: ignore`)은 지금 `company_json` 이 `site.built_on` 만 읽는다는
가정에 기댄다. `site/pages/api.py` 가 `site.base_url`·`site.quarters` 같은 속성을 더 읽게 바뀌면 `AttributeError` 가 난다. 이 예외는
`SourceError` 가 아니라서 MCP 일반 오류가 된다. `tests/test_mcp.py::test_local_source_builds_the_same_schema_from_the_cache` 가 지금
모양을 지키지만, 실패 메시지가 원인을 알려 주지 않는다.
**제안**: `company_json` 이 받는 최소 인터페이스를 `Protocol`(`HasBuiltOn`)으로 선언하거나, `Site` 생성 도우미를 공유한다.

### [Low] L4. `LocalSource.build_info` 가 무거운 쿼리를 매번 다섯 번 돈다

`list_listed_with_statements(y)` 는 JOIN 과 EXISTS 가 든 쿼리다. `build_info` 는 이것을 5개 연도에 대해 매 호출 실행한다
(`client.py:339`). `latest_year` 는 결과를 캐시하지만 이쪽은 하지 않는다. `data_status`·`setup_status` 를 자주 부르면 체감될 수 있다.
**제안**: 연도 목록을 `_year` 와 함께 캐시하거나, `statement_years()` 하나로 대신한다.

### [Low] L5. 잘못된 `FIN_CHECKUP_MCP_TTL` 이면 서버가 traceback 으로 죽는다

`float(env.get("FIN_CHECKUP_MCP_TTL") or …)`(`client.py:379`)는 `"10m"` 같은 값에서 `ValueError` 다. MCP 클라이언트 화면에는 서버가
"연결 끊김"으로만 보인다.
**제안**: 숫자가 아니면 경고 로그를 남기고 기본값을 쓴다.

### [Low] L6. 로컬 모드 기본 경로가 상대경로다

`"data/fin_checkup.duckdb"`(`client.py:377`)는 MCP 서버를 띄운 프로세스의 현재 디렉터리를 기준으로 한다. Claude Desktop 같은
호스트는 현재 디렉터리를 정하지 않는다. 그래도 `_open` 의 메시지가 `FIN_CHECKUP_DB_PATH` 를 안내하므로 사용자가 길을 찾을 수 있다.
CLAUDE.md 의 "환경 함정(상대경로 캐시 DB)"과 같은 종류라서 기록만 해 둔다.

### 잘 된 점

- '오래된 사실'(stale)과 '모름'(SourceError)을 구분한다. 없는 값을 지어내지 않는다는 규칙을 네트워크 계층까지 이어 간다.
- ETag·Last-Modified 재검증, URL 별 락, 원자적 교체, 디스크 상한까지 작은 크기로 갖췄다.
- 404 와 네트워크 장애를 다른 예외로 나눴다. 그래서 `core` 가 `no_data` 와 "연결 실패"를 다르게 말할 수 있다.
- 로컬 모드가 인증키를 비운 설정으로 서비스를 만든다. 캐시 미스가 DART 호출로 번지지 않는다.
- 시계·HTTP 클라이언트를 주입할 수 있어 TTL·재검증 테스트가 결정적이다.

## 7. 테스트 현황

`tests/test_mcp.py`: 메모리 캐시 후 ETag 재검증, 재시작 뒤 디스크 캐시, 네트워크 실패 시 stale 사본과 알림, 사본 없는 실패는 추정이
아닌 명확한 오류, 없는 회사는 NotFound, `source_from_env` 기본값과 local, 로컬 출처 스키마, DB 없을 때 안내. `tests/test_mcp_setup.py`:
키가 있을 때 `site+dart` 선택, setup 상태.

빈 곳: 색인 파일 404 + 사본(L2), 여러 프로세스의 디스크 캐시 경쟁(L1), 잘못된 TTL(L5), `_prune` 상한 동작.
