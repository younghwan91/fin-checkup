# `src/fin_checkup/dart/client.py` 리뷰

기준 커밋: c28fe7f (2026-12-07)

## 1. 역할

OpenDART Open API 의 **비동기 HTTP 클라이언트**. 엔드포인트 6종(corpCode.xml · company.json · list.json ·
fnlttSinglAcntAll.json · fnlttMultiAcnt.json, 그리고 CFS→OFS 폴백 헬퍼)을 호출하고, 응답을 `models` 의 pydantic 객체로
바꿔 돌려준다. 약관 준수를 이 계층에서 책임진다(`client.py:3-7`):

- 제19조 — 인증키를 응답·예외 메시지·로그에 싣지 않는다(`_MaskApiKey`, `HTTPStatusError` 메시지 교체).
- 제10조 — 호출 사이 최소 대기(`dart_min_delay`)와 호출 수 집계 훅(`on_call`).
- 제23조 — 값 누락을 메우지 않는다(`_amount` 는 못 읽으면 None).

일부러 하지 않는 것:

- 캐시하지 않는다. 캐시·빈 응답 기록은 `CheckupService`/`storage` 몫이다.
- 정규화하지 않는다. 계정 줄을 그대로 `AccountLine` 으로 옮길 뿐이다(`dart/normalize.py` 가 고른다).
- 호출 예산을 판단하지 않는다. `on_call` 훅에서 예외를 올리면 요청을 막을 수 있게 해 둘 뿐이다(`service.py:75-86`).

## 2. 공개 인터페이스

### 모듈 수준

| 이름 | 위치 | 설명 |
|---|---|---|
| `MULTI_ACCOUNT_BATCH = 100` | `client.py:42` | fnlttMultiAcnt 한 번에 넣을 회사 수 상한. `collect.py` 가 배치 크기로 쓴다. |
| `class DartError(RuntimeError)` | `client.py:45-51` | `status`, `message` 속성. 메시지 `"[status] message (context)"`. |
| `class RateLimitExceeded(DartError)` | `client.py:54-58` | status 고정 "020". |
| `NO_DATA_STATUSES = {"013"}` | `client.py:62` | 빈 결과로 취급. |
| `QUOTA_STATUS = "020"` | `client.py:64` | |
| `_MaskApiKey` / `_install_key_mask()` | `client.py:69-93` | **import 부작용**: `httpx`·`httpcore` 로거에 `crtfc_key=…` 를 `***` 로 바꾸는 필터를 단다(중복 설치 방지). |
| `_error_status(content) -> (status, message)` | `client.py:96-109` | ZIP 자리에 온 JSON/XML 오류에서 status·message 추출. 실패하면 `("", "")`. |
| `_amount(value) -> float \| None` | `client.py:112-121` | 쉼표 제거, `""`/`"-"`/파싱 실패 → None. 단위는 DART 원본(대개 원). |

### `class DartClient`

생성자 `DartClient(settings=None, client=None, retry_policy=None, on_call=None)` (`client.py:127-148`)

- 키가 없으면 `ValueError`(`client.py:135-139`). 메시지에 키 값은 없다.
- `client` 를 주지 않으면 `httpx.AsyncClient(timeout=dart_timeout)` 를 만들고 소유한다(`aclose` 에서 닫음).
- 상태: `calls_made`(보낸 요청 수, 재시도 포함), `last_search_truncated`(마지막 공시검색이 `max_pages` 에서 멈췄나), `_throttle`(인스턴스별 `asyncio.Lock`).
- `async with` 지원(`client.py:150-163`).

| 메서드 | 위치 | 입력 → 출력 | 예외 | 부작용 |
|---|---|---|---|---|
| `_get_once(path, params)` | `client.py:169-189` | → `httpx.Response` | `httpx.HTTPStatusError`(키 없는 메시지), `httpx.TransportError`, `on_call` 이 올린 예외 | 락 획득, `calls_made += 1`, `on_call(path)`, GET, 성공 시 `dart_min_delay` 수면 |
| `_get(path, params)` | `client.py:191-197` | 재시도 감싼 `_get_once` | 위 + 재시도 소진 | |
| `_get_json(path, params, context)` | `client.py:199-220` | → `dict`(status 000) \| `None`(013) | `RateLimitExceeded`(020), `DartError`(그 외), `ValueError`(JSON 아님) | 013 은 INFO 로그 |
| `fetch_corp_codes()` | `client.py:226-253` | → `list[CorpCode]` | ZIP 이 아니면 `RateLimitExceeded`/`DartError` | INFO 로그 |
| `fetch_company(corp_code)` | `client.py:255-276` | → `Company \| None` | `_get_json` 과 같음 | |
| `search_disclosures(corp_code=None, bgn_de=None, end_de=None, pblntf_ty=None, corp_cls=None, page_count=100, max_pages=10)` | `client.py:278-343` | → `list[Disclosure]`(접수일 내림차순) | `_get_json` 과 같음 | `last_search_truncated` 갱신, 상한 도달 시 WARNING |
| `fetch_statements(corp_code, bsns_year, reprt_code=ANNUAL, fs_div=CFS)` | `client.py:349-400` | → `RawStatements \| None` | `_get_json` 과 같음 | |
| `fetch_key_accounts(corp_codes, bsns_year, reprt_code)` | `client.py:402-448` | → `list[KeyAccountRow]` | 100곳 초과 `ValueError`, 그 외 `_get_json` 과 같음 | |
| `fetch_statements_with_fallback(corp_code, bsns_year, reprt_code=ANNUAL)` | `client.py:450-464` | CFS 가 None 이면 OFS | 위와 같음 | 최대 2호출 |

## 3. 데이터 흐름 명세

### 호출자 (Grep 으로 확인)

| 메서드 | 호출자 |
|---|---|
| `fetch_corp_codes` | `service.ensure_corp_codes` (`service.py:115`) |
| `fetch_company` | `service.ensure_company` (`service.py:234`), `onboarding` 키 검증(`onboarding.py:144`, 재시도 1회 정책) |
| `search_disclosures` | `disclosures.fetch_recent_risks` (`disclosures.py:57`), `alerts/worker.py:135` |
| `fetch_statements` | `service.get_financials` (`service.py:169`), 이 파일의 폴백 헬퍼 |
| `fetch_key_accounts` | `service.fetch_key_accounts` (`service.py:140`) ← `collect.py:204` |
| `fetch_statements_with_fallback` | `src/` 안에는 호출자가 없다(테스트만) |

### 요청 한 건의 흐름

```mermaid
sequenceDiagram
  participant Caller
  participant G as _get_json
  participant R as with_retry
  participant O as _get_once
  participant H as httpx
  participant D as DART
  Caller->>G: path, params, context
  G->>R: attempt()
  R->>O: path, params
  O->>O: async with _throttle
  O->>O: calls_made += 1; on_call(path)  (예외면 요청 안 보냄)
  O->>H: GET base/path?crtfc_key=…&params
  H->>D: 요청
  D-->>H: 응답
  alt HTTP 4xx/5xx
    O-->>R: HTTPStatusError("DART path 가 HTTP n 를 돌려줬다")
  else 2xx
    O->>O: sleep(dart_min_delay)
    O-->>G: Response
    G->>G: resp.json() → status
    alt 000
      G-->>Caller: dict
    else 013
      G-->>Caller: None
    else 020
      G-->>R: RateLimitExceeded (재시도 안 함)
    else 기타
      G-->>R: DartError(status) (800/900/901 만 재시도)
    end
  end
```

### 변환 세부

- **corpCode.xml**: ZIP 첫 파일의 XML `<list>` 마다 `corp_code`·`corp_name`·`stock_code`·`modify_date` 를 strip 해 담는다.
  `corp_code` 가 빈 줄은 버린다(`client.py:240-251`). ZIP 이 아니면 `_error_status` 로 status 를 읽어 020 은
  `RateLimitExceeded`, 그 밖은 `DartError(status or "?")`(`client.py:229-235`).
- **company.json**: `acc_mt`(결산월)를 int 로, 실패·빈 값이면 12. `corp_cls` → `Market`(모르는 값이면 None).
- **list.json**: `page_count` 는 100 으로 상한, 정렬 `date desc`. 한 페이지씩 받아 `total_page` 에 닿으면 멈춘다.
  `while … else` 로, `max_pages` 를 다 돌고도 남은 페이지가 있을 때만 `last_search_truncated = True`(`client.py:311-342`).
  corp_code 없이 조회하면 DART 규칙상 기간이 3개월로 제한된다(docstring).
- **fnlttSinglAcntAll.json**: 각 줄의 `thstrm_amount`(당기)·`frmtrm_amount`(전기)·`bfefrmtrm_amount`(전전기)를
  `_amount` 로 float/None, `ord` 는 int(실패하면 0), `currency` 기본 "KRW". 줄이 하나도 없으면 None(`client.py:392-393`).
  **분기·반기 보고서의 누적 금액 열(`thstrm_add_amount`)은 읽지 않는다** — 현재 호출자는 모두 사업보고서(ANNUAL)만 부른다(아래 소견).
- **fnlttMultiAcnt.json**: 요청한 corp_code 가 아닌 줄은 버린다(`client.py:421-426`). 손익 금액은 그 분기 석 달 값이다(docstring).

## 4. 제어 흐름과 예외 경로

| 상황 | 이 계층의 처리 | 사용자가 보는 것 |
|---|---|---|
| 키 없음 | 생성자 `ValueError` | 서비스는 키가 없으면 클라이언트를 만들지 않는다(`service.py:70-73`) — 정상 경로에서 이 예외는 안 난다. |
| 013 데이터 없음 | None | 서비스가 빈 응답 기록(`record_miss`) 후 다음 fs_div. 화면은 ⚫/"찾지 못했습니다". |
| 020 일별 한도 | `RateLimitExceeded` 즉시 | CLI "DART 오류: [020] …"(`cli.py:1027-1030`), `collect` 는 `quota` 로 멈춤, `disclosures fetch` 는 파일을 바꾸지 않고 종료(`cli.py:574-578`). |
| 800/900/901 | 최대 4회 재시도 | 소진 시 `DartError`. |
| HTTP 5xx/408/429 | 재시도 | 소진 시 `HTTPStatusError` — 메시지에 키 없음. CLI 는 이 예외를 잡지 않아 트레이스백. |
| 연결 실패·타임아웃 | 재시도 | 소진 시 `httpx.TransportError` — 트레이스백. |
| 200 인데 JSON 이 아님 | `resp.json()` 의 `JSONDecodeError`(=`ValueError`) | 재시도 없음, `DartError` 아님 → 아래 소견. |
| `on_call` 이 예외(`CallBudgetExhausted`) | 요청을 보내지 않고 그대로 올림(재시도 대상 아님) | `collect` 가 `budget` 으로 멈춤. |
| 공시검색 상한 | 결과 반환 + `last_search_truncated=True` + WARNING | `disclosures fetch` 는 경고 줄을 찍는다(`cli.py:583-584`). |

## 5. 불변식과 가정

- **인증키는 요청 파라미터에만 있다.** 예외 메시지(`client.py:180-186`)·로그 필터(`client.py:69-93`)가 두 겹으로 막는다.
  `DartError` 메시지는 DART 가 돌려준 message 와 우리가 만든 context(corp_code·연도 등)뿐이다.
- 한 `DartClient` 인스턴스 안에서는 요청이 직렬화되고 성공 응답마다 `dart_min_delay` 를 쉰다(락을 쥔 채로 잔다). **인스턴스 사이에는 공유되지 않는다.**
- 호출 수는 응답을 받기 **전에** 센다 — 타임아웃된 요청도 DART 쪽에선 한 건이다(`client.py:172`).
- 연결(CFS) 우선, 없으면 개별(OFS) — 이 순서는 `service.get_financials` 가 따로 구현한다(빈 응답 기록 때문에).

## 6. 리뷰 소견

**[Medium] 200 + 비JSON 응답은 재시도도, `DartError` 도 아니다** — `client.py:209`.
`_get_json` 은 HTTP 상태가 2xx 면 곧장 `resp.json()` 을 부른다. 점검 안내 HTML 같은 비JSON 본문이 200 으로 오면
`json.JSONDecodeError` 가 나고, 이는 `is_retryable` 에서 False(`dart/retry.py:55-63`)라 즉시 올라간다. 호출자는 이 타입을 예상하지 않는다:
`collect.py:249-256` 은 회사별로 `(DartError, httpx.HTTPError)` 만 잡으므로 수집 전체가 한 번에 끝나고, `cli.main` 은
트레이스백을 찍는다. DART 가 실제로 이런 응답을 주는 빈도는 이 리뷰에서 확인하지 못했다. 제안: `attempt()` 안에서
`ValueError` 를 `DartError("", "JSON 이 아닌 응답", context)` 로 바꿔 올리고, 재시도 대상에 넣을지(점검 페이지라면 넣는 편이 맞다)는
`RETRYABLE_STATUSES` 에 내부 코드를 하나 더해 정한다.

**[Medium] 최소 대기·직렬화가 인스턴스 단위라 동시 호출자끼리는 지켜지지 않는다** — `client.py:142`, `client.py:170`, `service.py:70-73`.
`CheckupService` 는 `get_financials`·`ensure_company` 를 부를 때마다 새 `DartClient` 를 만든다. FastAPI 핸들러가 `service.run` 을
그대로 await 하므로(`api/app.py:235`) 동시 요청 N 개는 N 개의 락·N 개의 연결 풀로 DART 를 병렬로 때린다. 분당 한도가 따로 있다면
(CLAUDE.md 의 "020 이 분당 한도에도 쓰인다면" 단서) 이 경로가 먼저 닿는다. 제안: 프로세스 전역 `asyncio.Lock`(또는 `Semaphore(1)`)과
마지막 호출 시각을 모듈 수준에 두어 `_get_once` 가 공유하게 한다. 서비스가 클라이언트를 재사용하게 바꾸는 것보다 변경 폭이 작다.

**[Low] `on_call` 이 선택 인자라 호출량 집계에서 빠지는 경로가 있다** — `client.py:132`, `alerts/worker.py:133`.
알림 워커는 `DartClient(settings=self.settings)` 로 만들어 `on_call` 을 주지 않는다. 그 호출은 `dart_call_log` 에 남지 않아
`cli budget` 과 `disclosures fetch` 의 사전 점검(`cli.py:559-566`)이 실제보다 적게 센다. 제안: 기본 `on_call` 을 "캐시에 기록"
으로 두기는 어렵다(클라이언트가 캐시를 모른다). 대신 워커에서 서비스의 `_record_call` 과 같은 기록 함수를 넘기고, 테스트로
"DartClient 를 만드는 모든 곳이 on_call 을 준다" 를 고정한다(Grep 기반 가드 테스트가 이 저장소의 관례다).

**[Low] 공시검색의 잘림 신호가 결과가 아니라 인스턴스 속성이다** — `client.py:146-147`, `client.py:310`, `client.py:338-342`.
`disclosures.py:60` 은 확인하지만 `alerts/worker.py:135-139` 는 확인하지 않는다. 기본 `max_pages=10`(1,000건)이라 오래 멈췄다
재개한 워커의 시장 전체 조회에서 상한에 닿으면 WARNING 로그만 남고 일부 공시가 알림 없이 지나갈 수 있다. 반환 타입을
`(list, truncated)` 로 바꾸거나, 워커가 잘림을 보면 기간을 반으로 나눠 다시 조회하게 한다.

**[Low] `fetch_statements_with_fallback` 은 `src/` 에 호출자가 없다** — `client.py:450-464`. 서비스는 빈 응답 기록 때문에 같은
폴백을 직접 구현한다(`service.py:166-174`). 이 헬퍼를 쓰면 `record_miss` 를 건너뛰어 같은 빈 요청을 매번 다시 보내게 된다.
지우거나 docstring 에 "캐시를 쓰는 경로에선 쓰지 말 것" 을 적는다.

**[Low] 분기 보고서용 누적 금액 열을 읽지 않는다(잠재)** — `client.py:380-391`. `fetch_statements` 는 `reprt_code` 를 받지만
`thstrm_add_amount` 를 버린다. 분기·반기 보고서에서 손익 `thstrm_amount` 는 석 달 값이라, 누군가 Q 보고서를 `normalize_statements`
→ `checkup` 으로 흘리면 연간 기준 경계값으로 석 달 이익률·회전율을 판정하게 된다. 지금은 모든 호출자가 ANNUAL 만 부르고, 분기 경로는
`fnlttMultiAcnt` + `quarter.py` 로 따로 간다(Grep). `fetch_statements` 의 `reprt_code` 를 ANNUAL 로 제한하거나 docstring 에 명시할 것을 권한다.

**[Low] 로그 마스크 필터는 지정한 로거에만 걸린다** — `client.py:86-90`. `logging.Filter` 는 하위 로거(`httpcore.http11` 등)에서
전파된 레코드에는 적용되지 않는다. 현재 httpx 는 요청 URL 을 `"httpx"` 로거로 찍어 필터가 걸리고(테스트
`test_httpx_request_log_masks_the_api_key`), httpcore 하위 로거가 쿼리스트링을 찍는지는 이 리뷰에서 확인하지 않았다.
더 단단히 하려면 필터를 핸들러 쪽(`logging.basicConfig` 뒤 루트 핸들러)에도 달거나, 로깅 설정 함수 하나에서 설치한다.

**[Info] `calls_made` 는 `on_call` 이 막은 요청도 센다** — `client.py:173-175`. 증가가 훅보다 먼저라 `CallBudgetExhausted` 로 막힌
요청도 1 로 남는다. 이 카운터를 읽는 곳은 테스트뿐이고(Grep, 운영 코드는 `service.calls_made` 를 쓴다) 영향은 없다.

잘 된 점

- 상태 판정을 재시도 **안쪽**에 둬서 HTTP 200 + 800 이 재시도되고, 020 은 바깥으로 즉시 빠진다(`client.py:199-220`) — 이유가 docstring 에 있다.
- `raise_for_status()` 대신 키 없는 메시지로 같은 예외 타입을 만들어 재시도 판정은 그대로 두고 누출만 막았다(`client.py:179-186`).
- corpCode.xml 이 ZIP 대신 오류 XML/JSON 으로 올 때 `BadZipFile` 로 묻히지 않고 DART status 를 살린다(`client.py:229-235`).
- `while … else` 로 "상한에 걸려 멈춤" 과 "끝까지 읽음" 을 정확히 가른다.

## 7. 테스트 현황

- `tests/test_client.py`(16개): 키 필수, corpCode ZIP 파싱과 오류 응답(`test_corp_codes_error_reply_is_a_dart_error_not_a_bad_zip`),
  키가 응답에 안 실림, 계정 줄 매핑·필수 파라미터, 013 → None, 실제 오류 → `DartError`, CFS→OFS 폴백, 빈 목록, 기업개황,
  공시검색(페이지 따라가기·상한·필터·빈 결과), 원문 URL.
- `tests/test_retry.py`: 재시도·020 즉시 중단·호출 수(재시도·타임아웃 포함)·HTTP 오류 메시지에 키 없음·httpx 로그 마스킹.
- `tests/test_quarter.py`: `fetch_key_accounts` 파라미터·매핑과 101곳 `ValueError`(`test_quarter.py:175-183`).
  `tests/test_disclosures.py`·`test_mcp_setup.py` 도 클라이언트를 쓴다.
- 빈 곳: 비JSON 200 응답, 동시 인스턴스 간 지연, `last_search_truncated` 를 워커가 무시하는 경로는 테스트를 찾지 못했다.
