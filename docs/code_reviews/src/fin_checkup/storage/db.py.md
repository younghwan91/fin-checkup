# `src/fin_checkup/storage/db.py` 심층 리뷰

기준 커밋: c28fe7f (2026-12-07)

## 1. 역할

DuckDB 파일 하나(`data/fin_checkup.duckdb` 기본)를 감싼 캐시 계층이다. 프로젝트의 모든 영속 상태가 여기 있다.
DART 원본 계정 줄, 기업개황, 계산된 지표 값, 분기 주요계정, SEC 티커, 관심종목·알림 기록, 계정·API 키, 운영
메타, DART 호출량, 빈 응답 기록을 담는다. 외부에는 `Cache` 클래스, `CacheLocked` 예외, `today_key` 함수를
내놓고, `storage/__init__.py` 가 이 셋을 다시 내보낸다.

일부러 맡지 않는 것:

- 계산(정규화·지표·판정)은 하지 않는다. 원본 줄을 그대로 저장해 계산 규칙이 바뀌어도 다시 받지 않고
  재계산할 수 있게 한다(`storage/__init__.py` 머리말).
- `metrics` 패키지를 import 하지 않는다. 그래서 금액 지표 키를 `_MONEY_METRIC_KEYS` 로 따로 적는다(`db.py:189-191`).
- 프로세스 사이 동시성은 다루지 않는다. DuckDB 가 단일 writer 라서 두 번째 쓰기 프로세스는 `CacheLocked` 로 거절된다(`db.py:204-210`, `241-250`).
- 트랜잭션 경계를 따로 두지 않는다. 모든 문장이 autocommit 이다(§6 참고).

## 2. 공개 인터페이스

### 모듈 수준

| 이름 | 위치 | 설명 |
|---|---|---|
| `today_key(when: date \| None = None) -> str` | `db.py:32-34` | KST 오늘(`clock.kst_today`) 또는 주어진 날짜의 ISO 문자열이다. `dart_call_log.day` 키로 쓴다. 부수효과는 없다. |
| `SCHEMA: str` | `db.py:37-183` | `CREATE TABLE/INDEX IF NOT EXISTS` 묶음이다. 쓰기 모드로 열 때마다 실행한다. |
| `BULK_CHUNK = 2000` | `db.py:187` | 다중 행 INSERT 한 문장에 담는 행 수다. |
| `CacheLocked(RuntimeError)` | `db.py:204-210` | 다른 프로세스가 파일 락을 쥐고 있을 때 생성자가 던진다. |

### `Cache` 생애주기

| 메서드 | 위치 | 입력 → 출력 | 예외·부수효과 |
|---|---|---|---|
| `__init__(db_path, read_only=False)` | `db.py:237-260` | 경로를 받는다. | 부모 디렉터리를 `mkdir` 한다(파일시스템). `duckdb.connect` 실패 메시지에 `lock` 이 있으면 `CacheLocked`, 아니면 `duckdb.IOException` 을 그대로 올린다. 쓰기 모드면 `SCHEMA` 와 `_migrate()` 를 실행한다. |
| `conn` (property) | `db.py:262-280` | 현재 스레드용 연결을 돌려준다. | 소유 스레드는 원본 연결을 쓰고, 다른 스레드는 처음 접근할 때 `cursor()` 복제를 만들어 `threading.local` 과 `_cursors` 목록에 등록한다. |
| `__enter__` / `__exit__` / `close()` | `db.py:308-328` | 컨텍스트 매니저다. | 복제 연결을 전부 닫은 뒤 원본을 닫는다. 복제 연결의 `duckdb.Error` 는 삼킨다. |

### corp_code·기업개황

| 메서드 | 위치 | 설명 |
|---|---|---|
| `save_corp_codes(codes) -> int` | `db.py:334-348` | `corp_code` 로 중복을 없앤 뒤(뒤가 이김) `DELETE FROM corp_codes` 하고 다시 bulk insert 한다. 요청 건수가 아니라 저장된 행 수(`count_corp_codes`)를 돌려준다. |
| `count_corp_codes() -> int` | `db.py:350-351` | |
| `corp_codes_age() -> timedelta \| None` | `db.py:353-358` | `datetime.now() - max(fetched_at)` 이다. 비어 있으면 None. |
| `find_by_stock_code(stock_code) -> CorpCode \| None` | `db.py:360-366` | 종목코드로 정확히 찾는다. `fetchone()` 이라 여러 행이 맞으면 임의의 한 행을 돌려준다(§6 M2). |
| `search_by_name(keyword, limit=20) -> list[CorpCode]` | `db.py:368-376` | 종목코드가 있는 회사 중 `ILIKE %kw%` 로 찾는다. 이름 길이순, 이름순이다. |
| `listed_corp_codes() -> list[CorpCode]` | `db.py:378-387` | 종목코드가 있는 회사 전부다. 상장 여부는 모른다(호출부: `mcp/live.py`). |
| `statement_years() -> list[int]` | `db.py:389-392` | 재무가 있는 사업연도다(호출부: `mcp/live.py`). |
| `save_company(company)` | `db.py:398-414` | 그 회사 행을 DELETE 한 뒤 INSERT 한다. `market` 은 enum 값 또는 NULL 이다. |
| `get_company(corp_code) -> Company \| None` | `db.py:416-434` | NULL 을 빈 문자열로 바꾸고, `fiscal_month` 가 없으면 12 로 채운다. |
| `list_by_industry(prefix) -> list[str]` | `db.py:436-450` | KSIC 접두사가 맞는 **상장**(`_LISTED_SQL`) 회사의 corp_code 다. 빈 접두사면 `[]` 이다. |

### 재무제표·지표

| 메서드 | 위치 | 설명 |
|---|---|---|
| `get_statements_bulk(corp_codes, bsns_year, reprt_code=ANNUAL) -> dict[str, RawStatements]` | `db.py:452-495` | `IN (...)` 쿼리 한 번으로 가져온다. 회사마다 CFS 를 우선하고 없으면 OFS 를 쓴다. 줄이 없는 회사는 결과 dict 에 들어가지 않는다. |
| `save_metric_values(corp_code, year, values) -> int` | `db.py:501-510` | 그 (회사, 연도)를 DELETE 한 뒤 다시 넣는다. `value` 는 `NOT NULL` 이라 값이 없는 지표(⚫)는 행 자체가 없다. |
| `peer_metric_values(corp_codes, year, exclude="") -> dict[str, list[float]]` | `db.py:512-527` | 지표별 대조군 값 목록이다. |
| `metric_values_count(year) -> int` | `db.py:529-534` | 그 연도에 지표가 채워진 회사 수다(`cli`). |
| `list_with_statements(year, listed_only=True) -> list[str]` | `db.py:536-554` | 시장 전체 대조군 또는 backfill 모집단이다. 상한이 없다(옛 `limit=2000` 이 잘랐던 이력은 docstring 에 있다). |
| `corp_codes_with_statements(year, reprt_code=ANNUAL) -> set[str]` | `db.py:556-564` | 증분 수집이 빈 곳을 찾을 때 쓴다. |
| `list_stock_corp_codes() -> list[tuple[CorpCode, str \| None]]` | `db.py:566-577` | `corp_codes LEFT JOIN companies` 로 종목코드와 시장을 함께 돌려준다. 개황이 없으면 시장은 None 이다(`collect.py`). |
| `list_listed_with_statements(year, reprt_code=ANNUAL) -> list[CorpCode]` | `db.py:579-596` | 시장이 KOSPI·KOSDAQ·KONEX 이고 그 연도 보고서가 있는 회사다. 정적 사이트 모집단이다. |
| `table_fingerprint(table) -> tuple[int, str]` | `db.py:598-618` | `fetched_at` 을 뺀 모든 열의 `hash()` 합과 행 수다. 허용목록(`_FINGERPRINT_TABLES`, `db.py:979`) 밖의 테이블이면 `ValueError` 를 던진다. |
| `save_statements(raw) -> int` | `db.py:624-651` | (회사, 연도, 보고서, fs_div) 단위로 갈아끼운다. 넘겨받은 줄 수를 돌려준다. |
| `get_statements(corp_code, year, reprt_code=ANNUAL, fs_div=None) -> RawStatements \| None` | `db.py:653-686` | fs_div 를 생략하면 CFS 다음 OFS 순으로 찾는다. |

### 분기 주요계정·빈 응답

| 메서드 | 위치 | 설명 |
|---|---|---|
| `save_key_accounts(rows) -> int` | `db.py:692-712` | 받은 행에 나오는 (회사, 연도, 보고서) 키마다 DELETE 한 뒤 bulk insert 한다. 넣은 **회사 수**를 돌려준다. |
| `corp_codes_with_key_accounts(year, reprt_code) -> set[str]` | `db.py:714-719` | |
| `key_account_rows(corp_codes=None) -> list[KeyAccountRow]` | `db.py:721-741` | `unnest(?::VARCHAR[])` 로 회사를 거른다. 빈 목록이면 쿼리 없이 `[]` 이다. `ORDER BY ALL`. |
| `record_miss(...)` / `is_known_miss(..., ttl=30일) -> bool` | `db.py:747-773` | 빈 응답 기록이다. TTL 비교는 naive `datetime.now()` 로 한다. |

### 계정·API 키

| 메서드 | 위치 | 설명 |
|---|---|---|
| `create_account(user_id, email) -> bool` | `db.py:780-787` | 이미 있으면 False 다. API 는 이 False 를 409 로 바꾼다. |
| `get_account(user_id)` | `db.py:789-793` | `(user_id, email, created_at)` 튜플이다. |
| `save_api_key(key_hash, user_id, prefix)` | `db.py:795-799` | 해시와 접두사만 저장한다. 원문은 저장하지 않는다. |
| `resolve_api_key(key_hash) -> str \| None` | `db.py:801-811` | 폐기되지 않은 키면 user_id 를 돌려준다. **부수효과로 `last_used_at` 을 UPDATE 한다.** 요청마다 쓰기가 한 번 일어난다. |
| `revoke_api_key(key_hash) -> bool` | `db.py:813-822` | 운영 코드에서 부르는 곳이 없다(§6 L4). |
| `list_api_keys(user_id)` | `db.py:824-831` | 운영 코드에서 부르는 곳이 없다. 테스트만 쓴다. |

### 운영·호출량·SEC·관심종목

| 메서드 | 위치 | 설명 |
|---|---|---|
| `set_meta` / `get_meta` | `db.py:837-843` | key-value 저장이다. DELETE 한 뒤 INSERT 한다. |
| `record_dart_call(endpoint, day, count=1) -> int` | `db.py:849-859` | SELECT, DELETE, INSERT 순서의 읽고-고치고-쓰기다. 그날 그 엔드포인트의 누적값을 돌려준다. |
| `dart_calls_today(day)` / `dart_calls_by_endpoint(day)` | `db.py:861-871` | |
| `count_watch(chat_id)` | `db.py:873-877` | (위치만 DART 섹션에 있다) |
| `save_sec_tickers(rows)` / `sec_tickers_age()` / `find_cik(ticker)` | `db.py:883-906` | 티커를 대문자로 바꾸고 중복을 없앤다. 전체를 갈아끼운다. |
| `add_watch` / `remove_watch` / `is_watching` / `list_watch` / `all_watchers` / `watched_corp_codes` | `db.py:912-962` | `chat_id` 는 텔레그램 채팅 id 일 수도, API `user_id` 일 수도 있다(같은 열을 쓴다. `alerts/worker.py` 리뷰 §6 참고). |
| `was_notified` / `mark_notified` | `db.py:964-975` | 발송 기록이다. `mark_notified` 는 이미 있으면 아무것도 하지 않는다. |

### 클래스 수준 직렬화

`db.py:982-997` 은 `vars(Cache)` 에서 dunder 가 아닌 callable 을 전부 `_synchronized` 로 감싼다. `_bulk_insert`·`_migrate` 같은
밑줄 하나짜리 메서드도 감싸진다. `conn` 은 `property` 객체라서 callable 이 아니므로 감싸지지 않는다.

## 3. 데이터 흐름 명세

### 테이블 DDL (전부 `SCHEMA`, `db.py:37-183`)

| 테이블 | 열 (타입) | 키·인덱스 | 쓰는 곳 → 읽는 곳 |
|---|---|---|---|
| `corp_codes` | corp_code VARCHAR, corp_name VARCHAR NOT NULL, stock_code VARCHAR, modify_date VARCHAR, fetched_at TIMESTAMP NOT NULL | PK corp_code, `idx_corp_codes_stock(stock_code)` | `service.ensure_corp_codes` → 검색·수집·사이트 모집단 |
| `companies` | corp_code, corp_name NOT NULL, stock_code, market, industry_code, ceo_name, established_date (VARCHAR), fiscal_month INTEGER, homepage VARCHAR, fetched_at TIMESTAMP NOT NULL | PK corp_code | `service.ensure_company` → 상장 판정·업종 대조군 |
| `statement_lines` | corp_code, bsns_year INTEGER, reprt_code, fs_div, sj_div, account_id, account_nm (전부 NOT NULL), thstrm_amount·frmtrm_amount·bfefrmtrm_amount DOUBLE, currency VARCHAR, ord INTEGER, fetched_at NOT NULL | PK 없음, `idx_lines_lookup(corp_code, bsns_year, reprt_code, fs_div)` | `save_statements` → 엔진·사이트·지문 |
| `sec_tickers` | ticker PK, cik NOT NULL, title NOT NULL, fetched_at NOT NULL | `idx_sec_tickers_cik` | `cli us` |
| `watchlist` | chat_id, corp_code, corp_name (NOT NULL), stock_code, added_at NOT NULL | PK (chat_id, corp_code) | 봇·API → 알림 워커 |
| `notified` | chat_id, rcept_no, notified_at (NOT NULL) | PK (chat_id, rcept_no) | 워커 |
| `accounts` | user_id PK, email NOT NULL, created_at NOT NULL | `idx_accounts_email` | API `/accounts`, `cli account issue-key` |
| `api_keys` | key_hash PK, user_id NOT NULL, prefix NOT NULL, created_at NOT NULL, last_used_at, revoked_at | `idx_api_keys_user` | API |
| `metric_values` | corp_code, bsns_year INTEGER, metric_key, value DOUBLE (전부 NOT NULL) | PK (corp_code, bsns_year, metric_key), `idx_metric_values_lookup(bsns_year, metric_key)` | `service`(backfill) → 대조군 |
| `meta` | key PK, value NOT NULL, updated_at NOT NULL | | 스케줄러 `alerts.last_poll`, 마이그레이션 표식 |
| `dart_call_log` | day, endpoint, count INTEGER (NOT NULL) | PK (day, endpoint) | `service`·`cli budget` |
| `fetch_misses` | corp_code, bsns_year, reprt_code, fs_div, fetched_at (NOT NULL) | PK 네 열 | `service`·`collect` |
| `key_accounts` | corp_code, bsns_year, reprt_code, fs_div, sj_div, account_nm (NOT NULL), ord INTEGER, thstrm_dt VARCHAR, thstrm_amount DOUBLE, frmtrm_dt VARCHAR, frmtrm_amount DOUBLE, currency, rcept_no, fetched_at NOT NULL | PK 없음, `idx_key_accounts_lookup(corp_code, bsns_year, reprt_code)` | `collect` → `site.build`(분기 표) |

INSERT 는 열 이름 없이 `VALUES` 위치로 넣는다(`db.py:233`, `401`, `756`, `785`, `797`, `839`, `858`, `917`, `974`). 그래서 DDL 의 열 순서가
곧 계약이다. 열을 끼워 넣으려면 `ALTER TABLE ... ADD COLUMN` 이 맨 뒤에 붙는다는 점을 맞춰야 한다.

### 호출부 (Grep 으로 확인)

`Cache` 는 `service.py`, `collect.py`, `cli.py`, `api/app.py`, `app.py`(Streamlit), `alerts/{worker,scheduler,bot}.py`,
`site/build.py`, `site/incremental.py`(`table_fingerprint`), `snapshot.py`, `mcp/client.py`(`LocalSource`, read-only),
`mcp/live.py` 와 `scripts/analyze_universe.py`·`scripts/check_sectors.py` 가 쓴다.

### 연결·락 흐름

```mermaid
flowchart LR
  A[호출 스레드] -->|공개 메서드| L{self._lock RLock}
  L --> C{conn property}
  C -->|소유 스레드| R[_root 연결]
  C -->|다른 스레드| T[threading.local cursor]
  T -->|처음| N[_root.cursor 생성, _cursors 에 등록]
  R & T --> D[(DuckDB 파일)]
```

모든 공개 메서드가 같은 인스턴스 RLock 하나 안에서 돈다. 운영에서는 프로세스당 `Cache` 가 하나라서 이 락이 사실상
프로세스 전역 락이다. 스레드마다 커서를 따로 쓰는 이유는 결과 집합이 섞이지 않게 하려는 것이다(`db.py:264-271`).
메서드 단위 락은 같은 행을 동시에 고칠 때 나는 `Conflict on update` 를 피하려는 것이다(`db.py:253-255`). 이것은
2026-10 업그레이드 때 **일부러 고른 절충**이다(CLAUDE.md "일부러 남긴 것"). API 지연 문제가 생기면 여기부터 본다.

### 마이그레이션 (`_migrate`, `db.py:282-306`)

쓰기 모드로 열 때마다 meta 표식 네 개를 확인한다. 표식이 없는 것만 한 번 실행한다.

1. `metric_values_foreign_money`: 통화가 KRW 가 아닌 회사의 `operating_cash_flow`·`fcf` 행을 지운다.
2. `metric_values_interest_source`: `interest_coverage` 행을 전부 지운다.
3. `metric_values_receivable_source`: `receivable_turnover` 행을 전부 지운다.
4. `metric_values_capex_source`: `fcf` 행을 전부 지운다.

지운 뒤에는 `cli backfill` 을 돌릴 때까지 그 지표의 대조군이 비어 있다. 주석이 "틀린 분포보다 낫다"고 밝힌 의도된 동작이다.

## 4. 제어 흐름과 예외 경로

- **열기 실패**: 락 문구가 있는 `IOException` 은 `CacheLocked` 로 바뀐다. 메시지는 "실행 중인 워커나 Streamlit 을 먼저
  종료하세요"다. CLI·API 는 이 문구를 그대로 사용자에게 보여 준다. 그 밖의 IO 오류는 그대로 올라간다.
- **read_only**: SCHEMA·마이그레이션을 건너뛴다. 오래된 DB 파일에 새 테이블(예: `key_accounts`)이 없으면 읽기
  쿼리가 `CatalogException` 으로 실패하고, 이 예외는 바뀌지 않고 그대로 올라간다.
- **재시도·타임아웃 없음**: 로컬 파일이라 재시도하지 않는다. 쿼리가 오래 걸리면 RLock 을 쥔 채로 다른 스레드·코루틴을
  막는다. async 엔드포인트와 알림 워커는 이벤트 루프 스레드에서 이 락을 동기적으로 잡는다.
- **닫기**: 복제 커서를 닫다가 난 `duckdb.Error` 는 삼키고 원본을 닫는다. 복제 연결이 하나라도 남으면 파일 락이 풀리지
  않기 때문이다(`db.py:320`).
- **사용자가 보는 실패**: 이 모듈에서 사용자에게 보이는 메시지는 `CacheLocked` 하나다. 나머지는 상위가 500 이나
  traceback 으로 드러낸다.

## 5. 불변식과 가정

- `metric_values.value` 는 NOT NULL 이다. 값을 못 구한 지표는 **행이 없다**. 0 으로 채우지 않는다(⚫ 규칙과 같다).
- 재무는 (corp_code, bsns_year, reprt_code, fs_div) 단위로 통째로 바뀐다. 한 키 안에 서로 다른 시점에 받은 줄이
  섞이지 않는다.
- `get_statements*` 는 CFS 를 OFS 보다 먼저 본다. 같은 연도에 두 가지가 다 있으면 CFS 만 쓴다.
- 상장 판정은 `companies.market ∈ {KOSPI, KOSDAQ, KONEX}` 이다. 종목코드만으로는 상장사로 보지 않는다
  (`db.py:579-586`).
- `_LISTED_SQL` 은 코드 상수만 SQL 에 끼워 넣는다. 사용자 입력은 전부 `?` 로 바인딩한다. 예외는 `table_fingerprint`
  의 테이블 이름과 `_bulk_insert` 의 `table` 인데, 앞의 것은 허용목록으로 막고 뒤의 것은 내부 상수만 받는다.
- 시각은 naive `datetime.now()`(서버 로컬 시간)다. 날짜 키(`today_key`)만 KST 다.
- 같은 (chat_id, corp_code)·(chat_id, rcept_no) 는 PK 로 한 번만 있다. 메서드는 먼저 확인한 뒤 넣는다.
  RLock 으로 직렬화돼 있어 같은 프로세스 안에서는 경쟁이 없다.

## 6. 리뷰 소견

### [Medium] M1. DELETE 와 INSERT 사이에 트랜잭션이 없다

`save_corp_codes`(`db.py:346-347`), `save_statements`(`626-650`), `save_metric_values`(`504-509`), `save_key_accounts`(`695-711`),
`save_sec_tickers`(`891-892`), `set_meta`(`838-839`), `record_dart_call`(`855-858`)는 모두 지운 다음 넣는다. DuckDB 연결은
autocommit 이다. 그래서 두 문장 사이에 프로세스가 죽거나 INSERT 가 실패하면 지운 상태로 남는다. 다른 스레드는 같은 RLock 때문에
그 중간 상태를 보지 못한다. 문제는 프로세스 종료다. 특히 `save_corp_codes` 는 11만 행을 여러 청크로 넣는다. 도중에
Actions 작업이 잘리면 corp_codes 가 일부만 남고, `corp_codes_age` 가 "방금 갱신"이라고 판단해 다음 갱신도 미룬다.
`record_dart_call` 이 중간에 끊기면 그날 호출 수가 0 으로 돌아가 예산 계산을 속인다.
**제안**: 이 메서드들의 본문을 `self.conn.execute("BEGIN")` … `COMMIT`(실패하면 `ROLLBACK`)으로 감싼다. 예를 들어
`_transaction()` 컨텍스트 매니저 하나를 두고 쓴다. `record_dart_call` 은 `INSERT ... ON CONFLICT (day, endpoint) DO UPDATE SET count = count + excluded.count`
한 문장으로 바꾸면 더 간단하다.

### [Low] M2. `find_by_stock_code` 가 같은 종목코드의 여러 행 중 임의로 하나를 고른다

`db.py:360-366` 은 `ORDER BY` 없이 `fetchone()` 한다. docstring(`db.py:381`, `569`)이 인정하듯 corpCode.xml 에는 상장폐지
회사의 옛 코드가 남는다. KRX 가 코드를 재사용해 두 corp_code 가 같은 종목코드를 가지면, API `/checkup/005930`·`LocalSource.company`
가 폐지된 회사를 집을 수 있다. 실제 DB 에 중복이 있는지는 이 리뷰에서 확인하지 않았다(실행 금지).
**제안**: `LEFT JOIN companies` 로 상장 시장인 행을 먼저 고르고, 그다음 `modify_date DESC` 로 정렬한다. 중복 여부를 보는
테스트 픽스처도 하나 둔다.

### [Low] M3. `search_by_name` 이 `%`·`_` 를 이스케이프하지 않는다

`db.py:374` 는 사용자 입력을 `%{keyword}%` 에 그대로 넣는다. `_` 한 글자 검색이 모든 회사에 맞는다. 바인딩은 되므로
주입 문제는 아니고 결과가 넓어지는 문제다. API 의 `/watchlist/{query}` 는 첫 결과를 바로 등록하므로(`api/app.py:255-259`)
엉뚱한 회사가 등록될 수 있다.
**제안**: `ILIKE ? ESCAPE '\\'` 를 쓰고 입력의 `\ % _` 를 이스케이프한다.

### [Low] L4. API 키 폐기 경로가 운영 코드에 없다

`revoke_api_key`·`list_api_keys`(`db.py:813-831`)를 부르는 곳은 `tests/test_auth.py` 뿐이다. 키가 새면 운영자가 SQL 을
직접 쳐야 하고, 그러려면 `serve` 를 멈춰야 한다(단일 writer). 이메일을 검증하지 않는 것은 의도된 절충이다. 그 결과
복구는 `cli account issue-key` 로 하지만, **폐기**에 해당하는 운영 명령은 없다.
**제안**: `cli account revoke-key <prefix>` 를 두거나, 인증된 `DELETE /me/keys/{prefix}` 엔드포인트를 둔다.

### [Low] L5. naive 로컬 시각과 스냅샷 이동

`fetched_at`·`notified_at` 등은 `datetime.now()` 다. Actions(UTC)에서 만든 스냅샷을 로컬(KST)에 들여오면
`is_known_miss`·`corp_codes_age` 의 비교가 9시간 어긋난다. TTL 이 며칠 단위라 실제 영향은 작다.
**제안**: `clock.kst_now().replace(tzinfo=None)` 으로 통일한다. 스케줄러가 이미 이 방식을 쓴다(`alerts/scheduler.py:67`).

### [Low] L6. read-only 로 연 옛 DB 의 스키마 불일치

`read_only=True` 면 SCHEMA 를 실행하지 않는다(`db.py:258`). 옛 DB 를 `LocalSource`·`site build --jobs` 가 열면 새 테이블에서
`CatalogException` 이 난다. 이 예외는 `CacheLocked` 처럼 읽기 좋은 메시지로 바뀌지 않는다.
**제안**: read-only 로 열 때 `information_schema.tables` 로 필요한 테이블을 확인하고, "쓰기 모드로 한 번 열어 스키마를 올리세요"
같은 메시지를 낸다.

### [Low] L7. 사소한 정리

- `count_watch` 가 DART 호출량 섹션에 있다(`db.py:873`).
- `save_sec_tickers` 는 반환값을 `int()` 로 바꾸지 않는다(`db.py:893`). 다른 count 메서드와 형이 다르다.
- `_CORP_FIELDS` 가 파일 맨 끝(`db.py:1000`)에 정의돼 있다. 메서드 안에서 호출 시점에 찾으니 동작은 하지만, 읽는 사람이
  찾기 어렵다.

### 잘 된 점

- 스레드별 커서와 메서드 단위 RLock 을 클래스 수준에서 일괄 적용한다. 메서드 하나를 빠뜨려 경쟁 상태가 다시 생기는
  일을 구조로 막는다(`db.py:991-997`). 회귀 테스트도 있다(`tests/test_storage.py::test_cache_is_safe_to_share_across_threads`).
- 저장한 결과를 다시 세어 돌려준다(`save_corp_codes`). 유실이 생겨도 성공처럼 보이지 않는다.
- 데이터 정정을 meta 표식으로 한 번만 돌리는 마이그레이션이다. 왜 지우는지 주석으로 남겼다.
- 지문 테이블 허용목록으로 SQL 에 들어가는 이름을 막는다.
- API 키는 해시만 저장한다. 원문은 어디에도 없다.

## 7. 테스트 현황

- `tests/test_storage.py`(26개): corp_code 왕복, 검색, 대체, 대량(11만 행) 저장 속도, 청크 경계, 큰 공시, 스레드 공유,
  마이그레이션 네 개, 상장 모집단·대조군의 비상장 제외, SEC 티커.
- `tests/test_auth.py`: 계정 왕복, 키 해석, 폐기, 원문 미저장, `last_used_at` 기록, 사용자별 키 범위.
- `tests/test_scheduler.py::test_meta_roundtrip`, `tests/test_alerts.py`(watchlist·notified 중복 방지).
- `tests/test_site_incremental.py`: `table_fingerprint` 를 간접으로 검증한다.
- **빈 곳**:
  - 중간 실패 뒤의 상태(M1)를 보는 테스트가 없다.
  - `find_by_stock_code` 의 종목코드 중복(M2), `search_by_name` 와일드카드(M3) 테스트가 없다.
  - `read_only` 로 옛 스키마 DB 를 여는 경우(L6) 테스트가 없다.
  - `CacheLocked` 변환은 `IOException` 문구에 `lock` 이 들어 있는지에 기댄다. `tests/test_app.py` 는 `Cache.__init__` 을
    monkeypatch 해 `CacheLocked` 를 직접 던질 뿐이고, 실제 DuckDB 락 메시지가 변환되는지는 검증하지 않는다. DuckDB 를
    올리다가 오류 문구가 바뀌면 조용히 깨진다. 두 번째 쓰기 프로세스(`multiprocessing`)로 같은 파일을 여는 테스트가 있으면 막을 수 있다.
