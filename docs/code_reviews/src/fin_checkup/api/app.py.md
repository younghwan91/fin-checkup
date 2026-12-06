# `src/fin_checkup/api/app.py` 심층 리뷰

기준 커밋: c28fe7f (2026-12-07)

## 1. 역할

FastAPI 애플리케이션 팩토리다. `cli serve`(`cli.py:489-509`)가 `create_app(run_worker=not args.no_worker)` 로 만들고
uvicorn 으로 띄운다. 이 프로세스 하나가 다음을 함께 맡는다.

- `Cache` 를 소유한다. **DuckDB 는 단일 writer** 라서 워커·CLI·Streamlit 을 따로 띄우면 `CacheLocked` 가 난다.
- 알림 워커(`AlertScheduler.run_forever`)를 같은 이벤트 루프의 백그라운드 태스크로 돌린다.
- 계정·API 키 발급, 인증, 검색, 건강검진, 관심종목 CRUD 를 제공한다.

일부러 맡지 않는 것:

- **이메일 소유를 검증하지 않는다.** 같은 이메일로 다시 가입하면 409 를 돌려주고, 복구는 운영자의 `cli account issue-key`
  로 한다. 의도된 절충이다.
- 계산·판정은 하지 않는다. `CheckupService` 결과를 `schemas.CheckupOut` 으로 옮길 뿐이다.
- 요청 속도 제한, CORS, 키 폐기 엔드포인트가 없다.
- 텔레그램 토큰이 없으면 워커를 띄우지 않는다. 콘솔 출력은 아무에게도 가지 않기 때문이다(`app.py:85-87`).

## 2. 공개 인터페이스

### 모듈 수준

| 이름 | 위치 | 설명 |
|---|---|---|
| `AppState` (dataclass) | `app.py:40-46` | `cache, service, settings, scheduler, worker_task` 를 담는다. `app.state.ctx` 에 붙는다. |
| `_report_worker_exit(task)` | `app.py:49-59` | 태스크가 끝나면 부르는 콜백이다. 예외로 끝났으면 `logger.error(..., exc_info=exc)` 로 남긴다. 취소면 아무것도 하지 않는다. |
| `worker_status(state) -> "off" \| "running" \| "stopped"` | `app.py:62-66` | `/health` 가 쓴다. |
| `create_app(settings=None, cache=None, run_worker=True) -> FastAPI` | `app.py:69-273` | `cache` 를 넘기면 그 캐시를 쓰고 닫지 않는다(테스트용). 넘기지 않으면 lifespan 에서 `Cache(settings.fin_checkup_db_path)` 를 열고 닫는다. |

### 라우트

| 메서드·경로 | 위치 | 인증 | 입력 | 출력 | 오류 | 부수효과 |
|---|---|---|---|---|---|---|
| `GET /health` | `app.py:152-162` | 없음 | | `HealthOut`: status, corp_codes, dart_calls_today, dart_daily_quota, alerts_last_poll, alerts_worker | | DB 읽기 |
| `POST /accounts` (201) | `app.py:169-188` | 없음 | 본문 `AccountCreate{email}`. 쿼리스트링으로는 받지 않는다. | `IssuedKeyOut`(원문 키는 이때 한 번만 나간다) | 422 형식 오류, 409 이미 있음 | `accounts`·`api_keys` INSERT |
| `GET /me` | `app.py:194-199` | 키 | | `AccountOut{user_id, watchlist_count}` | 401 | `last_used_at` UPDATE(`resolve_api_key`) |
| `POST /me/keys` (201) | `app.py:201-206` | 키 | | `IssuedKeyOut` | 401 | `api_keys` INSERT. 개수 상한이 없다. |
| `GET /search` | `app.py:208-218` | 키 | `q`(1자 이상), `limit` 1~100 | `list[SearchHit]` | 401, 422 | DB 읽기 |
| `GET /checkup/{query}` | `app.py:220-240` | 키 | `query`, `year` 2015~2100(선택), `years` 2~10 | `CheckupOut` | 401, 404(회사·재무 없음), **500(DART 오류, §6 M2)** | `service.run(allow_fetch=True)` 라서 캐시에 없으면 **DART HTTP 를 부르고 DB 에 쓴다** |
| `GET /watchlist` | `app.py:242-247` | 키 | | `list[WatchItem]` | 401 | |
| `POST /watchlist/{query}` (201) | `app.py:249-260` | 키 | `query` | 갱신된 목록 | 401, 404 | `watchlist` INSERT(`chat_id = user_id`) |
| `DELETE /watchlist/{corp_code}` | `app.py:262-271` | 키 | `corp_code` | `{"removed": corp_code}` | 401, 404 | `watchlist` DELETE |

인증 의존성 `get_user_id`(`app.py:127-146`)는 `X-API-Key` 를 먼저 보고, 없으면 `Authorization: Bearer` 를 본다. 둘 다 없으면 401
"API 키가 필요합니다", 해시가 맞는 키가 없거나 폐기됐으면 401 "유효하지 않은 API 키입니다"를 돌려준다.

## 3. 데이터 흐름 명세

```mermaid
flowchart TD
  L[lifespan 시작] --> C{cache 인자?}
  C -- 없음 --> O[Cache 열기 owned=True]
  C -- 있음 --> U[주입 캐시]
  O & U --> S[CheckupService]
  S --> W{run_worker and has_api_key}
  W -- 아니오 --> Y[yield]
  W -- 예 --> T{has_telegram}
  T -- 아니오 --> WARN[경고 로그, 워커 없음] --> Y
  T -- 예 --> N[TelegramNotifier + AlertScheduler + create_task run_forever] --> Y
  Y --> F[종료: task.cancel → await, notifier.aclose, owned면 cache.close]
```

요청 처리 흐름은 다음과 같다.

- `/checkup/{query}`: `service.search(query)` 로 찾는다. 6자리 숫자면 종목코드 정확 일치, 아니면 이름 ILIKE 를 길이순으로
  정렬한다. 그 결과의 **첫 번째**를 `service.run(..., end_year=year or default_fiscal_year(), years)` 로 넘기고,
  돌아온 값을 `CheckupOut.of(data)` 로 바꾼다.
- `/watchlist/{query}`: 같은 검색에서 첫 번째를 고르고 `cache.add_watch(user_id, corp)` 한다. 그다음 같은 모듈의 `list_watch`
  함수를 직접 불러 목록을 돌려준다.
- DB 테이블: `accounts`, `api_keys`, `watchlist`, `meta`(`alerts.last_poll` 읽기), `dart_call_log`(읽기). `/checkup` 은 서비스를
  거쳐 `statement_lines`·`companies`·`metric_values`·`fetch_misses`·`dart_call_log` 를 읽고 쓴다.

스레드 모델: 동기 엔드포인트(`def`)는 Starlette 스레드풀에서 돈다. 그래서 `Cache.conn` 이 스레드마다 커서를 따로 만든다.
async 엔드포인트(`/checkup`)와 워커는 이벤트 루프 스레드에서 돈다. lifespan 에서 `Cache` 를 만든 스레드가 이 스레드이므로,
여기서는 원본 연결을 쓴다. 모든 DB 호출은 `Cache` 의 RLock 하나로 직렬화된다. 이것은 **의도된 절충**이다(CLAUDE.md).

## 4. 제어 흐름과 예외 경로

- **기동 실패**: `Cache(...)` 가 `CacheLocked` 를 던지면 lifespan 이 실패하고 uvicorn 이 기동을 멈춘다. 메시지는 "다른 프로세스가
  쓰고 있습니다"다.
- **워커 사망**: `_report_worker_exit` 가 로그를 남기고, `/health.alerts_worker` 가 `stopped` 로 바뀐다. 다시 띄우는 장치는 없다.
  다만 `AlertScheduler.run_forever` 가 루프 안의 예외를 삼키므로(`scheduler.py:104-110`) 실제로 죽는 경우는 드물다.
- **종료**: 워커 태스크를 취소하고 기다린 뒤 notifier 와 cache 를 닫는다. `CancelledError` 는 억제한다.
- **DART 오류**: `/checkup` 에는 `try` 가 없다. `service.run` → `load_history` → DART 호출이 `DartError`·`RateLimitExceeded`·
  `CallBudgetExhausted`·`httpx.HTTPError` 를 던지면, 등록된 exception handler 가 없으므로(Grep `exception_handler` 결과 없음)
  500 "Internal Server Error" 가 된다(§6 M2).
- **재시도·타임아웃**: API 계층에는 없다. DART 클라이언트 쪽 설정을 따른다.

## 5. 불변식과 가정

- 응답 모델(`schemas.py`)을 거치지 않고 나가는 것은 `DELETE /watchlist` 의 `JSONResponse` 뿐이다. 이메일·키 해시는 어떤 응답에도
  없다(`tests/test_api.py::test_response_never_leaks_the_email_or_key`).
- 키 원문은 `IssuedKeyOut` 에만 나간다.
- `chat_id` 열에는 API 사용자의 `user_id` 가 들어간다. 텔레그램 봇(`alerts/bot.py:120`)은 같은 열에 텔레그램 채팅 id 를
  넣는다. 두 이름공간이 한 테이블을 나눠 쓴다.
- `serve` 의 워커는 `run_worker and has_api_key and has_telegram` 일 때만 돈다. CLAUDE.md 에 따르면 지금 운영 환경은
  `TELEGRAM_BOT_TOKEN` 이 비어 있어 워커가 꺼져 있다. 텔레그램 발송은 실제 API 로 검증된 적이 없다.

## 6. 리뷰 소견

### [Medium] M1. API 관심종목이 텔레그램 발송 대상으로 섞여 매 회차 실패한다

`add_watch` 는 `chat_id` 자리에 `user_id`(sha256 앞 32자)를 넣는다(`app.py:259`). 같은 프로세스의 워커는
`cache.all_watchers()` 의 모든 chat_id 로 `TelegramNotifier.send(chat_id, ...)` 를 부른다(`alerts/worker.py:212-241`).
텔레그램 입장에서 `user_id` 는 존재하지 않는 채팅이므로, 실제로 보내면 거절된다. 그런데 실패는 기록하지 않고 다음 폴링에서 다시
시도한다(`worker.py:242-244`). 그러면 위험 공시 하나마다 30분 간격으로 영원히 실패를 되풀이하고 오류 로그가 쌓인다. 텔레그램 쪽
거절 응답은 실측하지 않았다. 토큰이 없어 검증된 적이 없기 때문이다. 다만 코드상 성공 경로가 없다는 점은 확인했다.
반대로 보면 **API 사용자에게는 알림을 전달할 경로 자체가 없다.** 관심종목 등록은 되지만 알림으로 이어지지 않는다.
**제안**: (a) `watchlist` 에 `channel` 열(`telegram`/`api`)을 두고 워커가 텔레그램 행만 고르게 한다. 또는 (b) API 관심종목은
`api:` 접두사를 붙여 저장하고 `TelegramNotifier` 가 숫자나 `@채널` 이 아닌 chat_id 를 건너뛰게 한다. 어느 쪽이든 "API 로 등록한
종목은 알림이 가지 않는다"는 사실을 OpenAPI 설명에 적는다. 채널을 어떻게 할지는 사용자가 결정한다(CLAUDE.md).

### [Medium] M2. `/checkup` 이 DART 오류를 500 으로 돌려준다

`app.py:235` 의 `await state.service.run(...)` 은 캐시가 없으면 DART 를 부른다. 이때 일별 허용량 초과(`RateLimitExceeded`),
인증키 오류(`DartError`), 네트워크 오류(`httpx.HTTPError`)가 그대로 올라와 500 이 된다. 사용자는 "Internal Server Error" 만
보고 재시도해도 되는지 알 수 없다. 020 은 그날 안에는 풀리지 않는다.
**제안**: `RateLimitExceeded`·`CallBudgetExhausted` 는 503 + `Retry-After`(다음 KST 자정), `DartError` 는 502,
`httpx.HTTPError` 는 504 로 매핑하는 exception handler 를 등록한다. 메시지에 인증키가 들어가지 않는지 검증하는 테스트도 함께 둔다.

### [Low] L3. 검색 결과 첫 번째를 말없이 고른다

`/checkup/{query}` 와 `/watchlist/{query}` 는 `matches[0]` 을 쓴다(`app.py:235`, `259`). "삼성"처럼 여러 회사가 맞으면 이름이
가장 짧은 회사가 골라지고, 응답에는 다른 후보가 있었다는 표시가 없다. 관심종목은 잘못 등록돼도 사용자가 알아채기 어렵다.
MCP 쪽은 같은 상황에서 `ambiguous` 와 후보를 돌려준다(`mcp/core.py:186-221`).
**제안**: 정확히 일치(이름 또는 종목코드)하지 않고 후보가 둘 이상이면 409 나 300 계열 응답과 함께 후보 목록을 돌려준다.

### [Low] L4. 남용 방지 장치가 없다

`POST /accounts` 와 `POST /me/keys` 에 속도·개수 제한이 없다. 이메일을 검증하지 않으므로(의도된 절충) 가짜 이메일로 계정을
무한히 만들 수 있다. 각 계정의 `/checkup` 은 캐시에 없는 회사를 DART 로 받아 오므로, 공용 DART 일별 허용량을 다른 사람이 다
써 버릴 수 있다. `test_checkup_is_not_rate_limited` 를 보면 "제한 없음"이 의도로 보인다. 하지만 이 테스트가 보는 것은 사용자당
한도이고, DART 예산 보호와는 다른 문제다.
**제안**: `/checkup` 에 `allow_fetch` 를 요청자별 일일 상한과 묶거나, 서버 설정 `api_allow_fetch=False` 를 기본으로 둔다.

### [Low] L5. 키 폐기 엔드포인트가 없다

`Cache.revoke_api_key` 는 있지만 라우트가 없다. 키가 새면 운영자가 서버를 멈추고(단일 writer) SQL 로 지워야 한다.
**제안**: `DELETE /me/keys/{prefix}`(인증 필요)를 둔다.

### [Low] L6. async 엔드포인트가 이벤트 루프에서 동기 DB 를 부른다

`/checkup` 은 `async def` 라서 `service.search`·캐시 읽기를 루프 스레드에서 동기로 실행한다. 대조군 집계가 길면 그동안 다른
요청과 워커가 멈춘다. 전역 RLock 직렬화는 의도된 절충이다. 하지만 루프를 막는 것은 별개 문제다.
**제안**: 측정한 뒤에 필요하면 `run_in_threadpool` 로 동기 구간을 넘긴다. CLAUDE.md 의 "API 지연 문제가 나오면 여기부터"와
같은 맥락이다.

### [Low] L7. `POST /watchlist/{query}` 가 이미 있어도 201 이다

`add_watch` 의 False 반환값(이미 있음)을 무시한다(`app.py:259`). 의미상 200 이 맞다. 클라이언트에 영향은 작다.

### 잘 된 점

- 이메일을 본문으로만 받는다. 쿼리스트링은 접근 로그에 남기 때문이다(`schemas.AccountCreate` docstring, 테스트 있음).
- 같은 이메일 재가입을 409 로 막는다. 이유(남의 user_id 에 키가 묶이는 것)를 docstring 에 적었다(`app.py:171-176`).
- 워커 태스크가 조용히 죽지 않도록 done 콜백과 `/health.alerts_worker` 로 드러낸다.
- 텔레그램 토큰이 없으면 아무에게도 가지 않는 콘솔 워커를 띄우지 않는다.
- OpenAPI description 에 "투자권유·투자자문을 하지 않습니다"가 있다. 테스트(`test_openapi_states_it_is_not_advice`)도 있다.

## 7. 테스트 현황

`tests/test_api.py`(약 30개)는 health, 워커 off/on 과 종료, 계정 생성과 키 1회 노출, 잘못된 이메일, 중복 409, 쿼리스트링 이메일
거절, 추가 키에 기존 키 필요, 보호 엔드포인트 401, Bearer, 폐기 키, `/me`, 검색, 건강검진 지표·경계값, 이자보상·매출채권·FCF
주석 전달, 면책 문구, 은행 업종, 404, 이메일·키 비노출, 속도 제한 없음, 이력 상한 없음, 관심종목 CRUD·무제한·사용자 격리,
OpenAPI 면책을 다룬다.

빈 곳은 다음과 같다.

- `/checkup` 에서 DART 예외가 날 때의 응답 코드(M2).
- API 관심종목과 워커 발송 대상이 섞이는 경우(M1). `test_worker_runs_inside_the_server_and_stops_with_it` 는 기동과 종료만 본다.
- 이름이 모호할 때 무엇을 고르는지(L3).
