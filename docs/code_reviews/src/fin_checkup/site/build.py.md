# `src/fin_checkup/site/build.py` 심층 리뷰

기준 커밋: c28fe7f (2026-12-07)

## 1. 역할

정적 사이트 빌드를 조율한다. 흐름은 "캐시 → 회사별 건강검진 → 등록된 페이지 전부 → 출력 폴더"다(`build.py:1`). `cli site build`
(`cli.py:646-660`)가 DB 를 **읽기 전용**으로 열고 `build_site` 를 부른다. GitHub Pages 배포 워크플로가 그 출력을 올린다.

일부러 맡지 않는 것:

- **DART 를 부르지 않는다.** 인증키를 비운 설정과 `allow_fetch=False` 로 두 겹을 막는다. 캐시에 없는 회사·연도는 페이지가
  생기지 않을 뿐이다(`build.py:3-5`, `83-85`).
- 개별 페이지의 HTML·JSON 생성은 하지 않는다. `site/registry.load_pages()` 가 등록한 빌더가 만든다. sitemap 은 `site/sitemap.py`,
  build.json 은 `site/buildinfo.py`, 증분 캐시는 `site/incremental.py` 가 맡는다.
- 데이터 수집은 하지 않는다. docstring 은 `scripts/collect_universe.py` 를 가리키지만, 매일 수집은 이제 `cli collect`(`collect.py`)가
  한다(§6 L4).

## 2. 공개 인터페이스

| 이름 | 위치 | 설명 |
|---|---|---|
| `MARKER = ".fin-checkup-site"` | `build.py:48` | 출력 폴더 표식이다. 이 표식이 있는 폴더만 지운다. |
| `HISTORY_YEARS = 5` | `build.py:50` | 추이·급변에 쓰는 연수다. |
| `PARALLEL_MIN_PER_JOB = 25` | `build.py:52` | 일꾼 하나당 최소 회사 수다. 이보다 적으면 병렬로 돌리지 않는다. |
| `BuildReport` (frozen dataclass) | `build.py:59-80` | companies, skipped, files, load_seconds, render_seconds, pages(이름 → (파일 수, 초)), image_warning, warnings, cache_summary, `per_company_ms` |
| `collect_companies(cache, year, limit=None, progress=None, jobs=1, build_cache=None) -> (list[CompanyEntry], skipped)` | `build.py:134-195` | async. 캐시만 읽는다. |
| `build_site(cache, out, year, limit=None, base_url="/", built_on=None, progress=None, images=True, image_workers=1, fonts=None, disclosures=None, built_at=None, snapshot=None, jobs=1, incremental_dir=None) -> BuildReport` | `build.py:229-311` | async. 부수효과: 출력 폴더를 **통째로 지우고** 다시 쓴다. 증분 캐시 디렉터리를 읽고 쓰며 정리한다. `--jobs` 면 프로세스를 띄운다. |
| `pages_written(out) -> int` | `build.py:314-315` | 출력 안의 `*.html` 개수다. |

내부 함수:

- `_offline_service`(83): 키 없는 서비스를 만든다.
- `_valid_stock_code`(88): 6자리 ASCII 영숫자 대문자인지 본다. 경로에 들어가므로 엄격하다.
- `_checkup_key`(93): 증분 열쇠다. 코드 판, 데이터 지문, 연도, 연수, 회사로 만든다.
- `_run_corps`(100), `_run_chunk`(110), `_run_parallel`(116): 순차·병렬 계산이다.
- `_prepare_out`(198): 표식을 확인한 뒤 지우고 다시 만든다.
- `_write`(210): `safe_output_path` 로 경로를 검증한다.
- `_image_fonts`(219): 한국어 글꼴이 없으면 PNG 를 뺀다.

## 3. 데이터 흐름 명세

호출부(Grep): `cli.py:648`(`site build`), `site/disclosures.py`(참조), 약 50개의 `tests/test_site_*.py`.

```mermaid
flowchart TD
  A[cache.list_listed_with_statements year] --> L[limit 자르기]
  L --> BC{build_cache?}
  BC -- 예 --> FP[incremental.data_fingerprint cache → 회사별 _checkup_key → get_object]
  BC -- 아니오 --> TODO
  FP --> TODO[남은 회사]
  TODO --> J{jobs>1 and read_only and 남은 수 ≥ jobs*25}
  J -- 예 --> PP[ProcessPool spawn: 덩어리마다 Cache read_only로 다시 열고 service.run allow_fetch=False]
  J -- 아니오 --> SQ[순차 service.run]
  PP & SQ --> PUT[build_cache.put_object]
  PUT --> E[history 마지막 해 == year 인 것만 CompanyEntry, 나머지 skipped]
  E --> SITE[Site 객체: 글꼴, 공시 피드, 분기 주요계정 latest_quarters]
  SITE --> PO[_prepare_out: 표식 확인 → rmtree → mkdir → 표식]
  PO --> PG[페이지 이름순으로 builder site → _write, indexable 수집]
  PG --> SM[crawl_outputs: sitemap 등]
  SM --> BJ[build.json 마지막: 자기 자신까지 센 파일 수]
  BJ --> PR[build_cache.prune → BuildReport]
```

- 모집단은 `list_listed_with_statements(year)` 다. 시장 구분이 KOSPI·KOSDAQ·KONEX 이고 그해 사업보고서가 캐시에 있는 회사, 종목코드순이다.
- 회사마다 `service.run(corp, end_year=year, years=5, allow_fetch=False)` 를 돌린다. 종목코드 형식이 이상하면 계산하지 않고 None 이다.
- **최신 연도 일치 검사**(`build.py:191`): 결과의 마지막 해가 빌드 연도가 아니면 페이지를 만들지 않는다. 작년 데이터를 올해 것처럼
  내지 않는다.
- 분기 표는 `cache.key_account_rows(페이지를 만들 회사들)` → `latest_quarters` 다. 지표·신호 계산에는 들어가지 않는다.
- 출력 파일은 `safe_output_path` 를 거친다. 문자열이면 UTF-8 로, 바이트(PNG)면 그대로 쓴다.

DB 는 읽기만 한다. 읽는 테이블은 `corp_codes`, `companies`, `statement_lines`, `metric_values`, `key_accounts` 와, 지문용 `table_fingerprint` 다.

## 4. 제어 흐름과 예외 경로

- **출력 폴더 보호**: 비어 있지 않은데 표식이 없으면 `FileExistsError` 로 멈춘다. 메시지는 "다른 폴더를 지우지 않도록 멈춘다 — 빈
  폴더나 새 경로를 지정하세요"다.
- **글꼴 없음**: 경고 로그를 남기고 PNG 페이지와 og:image 를 뺀다. 그런 사정은 `BuildReport.image_warning` 에 담긴다. "두부(□) 그림을
  내느니 없는 편이 낫다"는 판단이다.
- **병렬 일꾼 실패**: `future.result()` 가 일꾼 예외를 다시 던진다. `ProcessPoolExecutor` 컨텍스트가 나머지 일꾼이 끝나기를 기다린 뒤
  빌드 전체가 예외로 끝난다.
- **쓰기 모드 DB 로 `--jobs`**: 병렬을 포기하고 info 로그를 남긴다. DuckDB 단일 writer 때문에 다른 프로세스가 열 수 없다.
- **신선도**: 데이터의 최신 사업연도가 기대보다 오래됐으면 `warnings` 에 담는다(`freshness_warning`). 빌드는 실패하지 않는다.
- 재시도·타임아웃은 없다(로컬 계산).

## 5. 불변식과 가정

- 빌드는 DART 를 부르지 않는다. 키를 비운 설정과 `allow_fetch=False` 를 함께 쓴다.
- 페이지가 있는 회사는 "상장 시장 + 빌드 연도 사업보고서가 캐시에 있음 + 결과의 마지막 해 == 빌드 연도"를 모두 만족한다.
- 출력 폴더는 매 빌드마다 통째로 새로 쓴다. 지난 빌드의 회사가 남지 않는다.
- `build.json` 은 맨 마지막에 쓰고, 자기 자신까지 센 파일 수를 싣는다.
- 증분 캐시 열쇠는 코드 판과 데이터 지문(네 테이블)을 포함한다. 그래서 코드나 데이터가 바뀌면 자동으로 무효가 된다. **가정**: 건강검진
  결과가 이 네 테이블과 코드 밖의 것(오늘 날짜, 환경 설정)에 기대지 않는다. `_offline_service` 가 `_env_file=None` 으로 설정을 고정하므로
  이 가정은 대체로 맞다.

## 6. 리뷰 소견

### [Low] L1. 출력 폴더를 지운 뒤 렌더링이 실패하면 반쯤 쓴 사이트가 남는다

`_prepare_out` 이 `rmtree` 한 다음 페이지를 하나씩 쓴다(`build.py:274-294`). 페이지 빌더 하나가 예외를 던지면 표식은 있는 반쯤 찬 폴더가
남는다. 배포 워크플로가 빌드 실패 시 올리지 않는다면 무해하다. 하지만 로컬에서 미리보기 서버를 띄워 둔 상태라면 깨진 사이트를 보게
된다.
**제안**: 형제 임시 폴더(`out.with_name(out.name + ".tmp")`)에 쓴 다음, 성공하면 `os.replace` 로 바꿔 끼운다. 표식 검사는 그대로 둔다.

### [Low] L2. 표식 검사가 비싼 계산 뒤에 온다

`collect_companies`(수천 회사 계산)를 마친 뒤에야 `_prepare_out` 이 표식을 본다(`build.py:251`, `274`). 잘못된 경로를 주면 몇 분을
계산한 다음에 `FileExistsError` 가 난다.
**제안**: `build_site` 맨 앞에서 표식 검사만 먼저 한다(지우는 것은 나중에).

### [Low] L3. 병렬 빌드에서 일꾼 하나가 실패해도 나머지가 끝까지 돈다

`_run_parallel` 은 `as_completed` 에서 첫 예외를 만나면 그대로 올린다. 그런데 `with ProcessPoolExecutor` 의 종료가 남은 future 를
기다린다(`build.py:123-130`). 실패가 확정된 빌드가 전체 계산 시간만큼 더 걸린다.
**제안**: 예외가 나면 `pool.shutdown(cancel_futures=True)` 를 부른 뒤 다시 올린다.

### [Low] L4. docstring 의 수집 주체가 현재와 다르다

`build.py:5` 는 "데이터 수집은 `scripts/collect_universe.py` 의 일이다"라고 한다. 지금 매일 수집하는 것은 `cli collect`
(`collect.py`, `collect.yml`)다. 스크립트는 남아 있지만 첫 독자를 오도한다.
**제안**: "`cli collect`(collect.py)"로 고친다.

### [Low] L5. 종목코드 형식이 이상한 회사도 "건너뜀"에만 섞인다

`_valid_stock_code` 를 통과하지 못한 회사는 None 이 되어 `skipped` 에 합쳐진다(`build.py:104-106`, `191-192`). `BuildReport.skipped`
docstring 은 "종목코드 형식 이상 포함"이라고 밝히지만, 몇 곳이 형식 때문에 빠졌는지는 알 수 없다. 상장사가 형식 문제로 사이트에서
빠지면 "데이터가 없다"와 구분되지 않는다.
**제안**: `invalid_codes: list[str]` 를 `BuildReport` 에 더해 build.json 의 counts 에 싣는다.

### 잘 된 점

- 표식이 있는 폴더만 지운다. `rmtree` 가 엉뚱한 폴더를 지우는 사고를 구조로 막는다. 테스트도 있다(`tests/test_site.py:79`).
- DART 차단을 두 겹으로 했다(키 없는 설정, `allow_fetch=False`). "빌드가 몰래 호출 예산을 쓰는" 일이 생길 수 없다.
- 마지막 해 일치 검사로, 지난해 데이터를 올해 페이지처럼 내지 않는다. "데이터가 없으면 없다고 한다"를 지킨다.
- 글꼴이 없으면 PNG·og:image 를 빼고, 경고를 보고서에 남긴다.
- 증분 캐시 열쇠에 코드 판과 데이터 지문을 넣어, 무효화를 사람이 기억할 필요가 없다. 병렬은 읽기 전용일 때만 쓴다(단일 writer).
- 페이지별 시간을 `BuildReport.pages` 로 남겨 무거운 페이지를 찾기 쉽다.

## 7. 테스트 현황

- `tests/test_site.py`: 빌드 산출물, 표식, `collect_companies` 의 limit·skipped, 표식 없는 폴더 보호.
- `tests/test_site_incremental.py`: 증분 재사용, `jobs=2` 병렬, 쓰기 모드 DB 에서 `jobs=4` 일 때 병렬을 포기하는지.
- `tests/test_site_buildinfo.py`: build.json 의 counts·파일 수와 실제 일치.
- 그 밖에 `tests/test_site_*.py` 약 50개가 `build_site` 를 픽스처로 써서 페이지별 결과를 본다.
- **빈 곳**: 렌더링 도중 실패했을 때 출력 상태(L1), 병렬 일꾼 예외(L3), 형식 이상 종목코드 집계(L5).
