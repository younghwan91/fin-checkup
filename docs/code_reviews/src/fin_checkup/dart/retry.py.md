# `src/fin_checkup/dart/retry.py` 리뷰

기준 커밋: c28fe7f (2026-12-07)

## 1. 역할

DART 호출의 **재시도 정책**(어떤 실패를 다시 시도하나, 얼마나 기다리나)을 한 곳에 둔다. `DartClient` 가 모든 요청을
`with_retry` 로 감싼다(`dart/client.py:193-197`, `dart/client.py:220`).

일부러 하지 않는 것:

- **영구 실패는 재시도하지 않는다**(키 오류 010~014, 일별 한도 020, 회사 수 초과 021, 100/101). 다시 해도 같고 남은
  호출량만 태운다(`retry.py:6-8`, `retry.py:29-33`). 020 을 재시도하지 않는 것은 CLAUDE.md 가 적은 **의도된 선택**이다.
- 호출 수를 세지 않는다. 세는 일은 `DartClient._get_once`(`dart/client.py:172-175`)와 `CheckupService._record_call` 몫이다.
  모듈 docstring 제목의 "호출량 추적" 은 이 파일 안에는 없다.

## 2. 공개 인터페이스

| 이름 | 위치 | 시그니처·동작 |
|---|---|---|
| `RETRYABLE_STATUSES` | `retry.py:27` | `{"800","900","901"}` — 점검·정의되지 않은 오류. |
| `FATAL_STATUSES` | `retry.py:33` | `{"010","011","012","013","014","020","021","100","101"}`. **코드에서 참조되지 않는 문서용 상수**다(아래 소견). |
| `RETRYABLE_HTTP` | `retry.py:36` | `{408,429,500,502,503,504}`. |
| `RetryPolicy` | `retry.py:39-52` | frozen dataclass. `max_attempts=4`, `base_delay=1.0`, `max_delay=30.0`, `jitter=0.3`. |
| `RetryPolicy.delay_for(attempt, rng=None) -> float` | `retry.py:47-52` | `raw = min(base·2^(attempt−1), max)`, `raw ± raw·jitter` 균등분포, 0 미만은 0. 단위 초. |
| `is_retryable(exc) -> bool` | `retry.py:55-63` | `DartError` → status ∈ RETRYABLE_STATUSES; `httpx.HTTPStatusError` → 상태코드 ∈ RETRYABLE_HTTP; 그 밖엔 `httpx.TransportError` 이면 True. `DartError` 를 지연 import 한다(순환 참조 회피). |
| `async with_retry(operation, policy=None, context="", sleep=asyncio.sleep, rng=None) -> T` | `retry.py:66-95` | 성공하면 값, 재시도 불가 예외는 즉시 그대로, 재시도 가능 예외가 `max_attempts` 번 이어지면 마지막 예외를 다시 올린다. 부작용: `logger.warning`(재시도마다), `logger.error`(포기할 때), `sleep`. |

## 3. 데이터 흐름 명세

```mermaid
sequenceDiagram
  participant C as DartClient._get_json / _get
  participant R as with_retry
  participant O as operation (_get_once + 상태 판정)
  C->>R: with_retry(attempt, policy, context)
  loop attempt = 1..max_attempts
    R->>O: await operation()
    alt 성공
      O-->>R: 값
      R-->>C: 값
    else 예외
      O-->>R: exc
      alt is_retryable(exc) == False
        R-->>C: raise exc (그대로)
      else 마지막 시도
        R-->>C: logger.error + raise exc
      else
        R->>R: logger.warning, sleep(delay_for(attempt))
      end
    end
  end
```

- 기본 정책 대기: 1초, 2초, 4초(각 ±30%) → 최대 3번 기다리고 4번 시도한다. 호출 하나의 최악 소요는
  `4 × dart_timeout(30초) + 약 7초 × 1.3` ≈ 129초다.
- 상태 판정을 operation 안에 둬야 HTTP 200 + status 800 이 재시도된다 — 이 배치는 호출 쪽(`dart/client.py:199-220`)의 책임이다.

## 4. 제어 흐름과 예외 경로

| 예외 | 재시도 | 사용자에게 |
|---|---|---|
| `DartError(800/900/901)` | 예 | 4번 실패하면 마지막 `DartError` → `cli.main` 이 "DART 오류: [800] …" 한 줄(`cli.py:1027-1030`). |
| `RateLimitExceeded(020)` | 아니오 | 즉시. CLI 는 같은 경로로 한 줄, `collect` 는 멈춤 사유 `quota`. |
| `DartError(010 등)` | 아니오 | 즉시. |
| `httpx.HTTPStatusError(5xx/408/429)` | 예 | 메시지는 키 없는 문구로 바뀌어 있다(`dart/client.py:179-186`). |
| `httpx.HTTPStatusError(4xx 기타)` | 아니오 | 즉시. |
| `httpx.TransportError`(연결·타임아웃) | 예 | 4번 실패하면 그대로 올라간다 — `cli.main` 은 잡지 않아 트레이스백. |
| 그 밖(`ValueError`, `json.JSONDecodeError`, `CallBudgetExhausted` …) | 아니오 | 즉시. |
| `asyncio.CancelledError` | 잡지 않음 | `except Exception` 이라 취소는 통과한다(올바름). |

## 5. 불변식과 가정

- 재시도 판정은 **예외 타입과 status 문자열만** 본다. 새 DART 오류 코드는 기본적으로 재시도하지 않는다(안전한 쪽 기본값).
- 로그 메시지에 `exc` 의 `str` 이 들어간다(`retry.py:87-90`). 키가 새지 않으려면 예외 메시지에 URL 이 없어야 한다 —
  `DartClient` 가 `HTTPStatusError` 메시지를 바꿔 올리는 것(`dart/client.py:180-186`)과 `httpx`/`httpcore` 로거 필터가 이 가정을 지탱한다.
- `rng`·`sleep` 주입으로 테스트가 결정적이다.

## 6. 리뷰 소견

**[Low] `FATAL_STATUSES` 는 어디서도 쓰이지 않는다** — `retry.py:33`. 실제 판정은 "RETRYABLE 이 아니면 재시도하지 않음"
(`retry.py:58-59`)이라 이 상수는 문서 역할뿐이다. 테스트도 이 상수를 참조하지 않는다(Grep: `src/`·`tests/` 에서 정의 한 곳뿐).
두 집합이 겹치지 않는다는 단언(`assert not RETRYABLE_STATUSES & FATAL_STATUSES`)을 모듈이나 테스트에 두면 문서용 상수가 코드와 어긋나는 일을 막는다.

**[Low] 모듈 docstring 이 "호출량 추적" 을 약속한다** — `retry.py:1`. 이 파일엔 추적 코드가 없다. 독자가 이 파일에서 카운터를
찾게 된다. 제목을 "DART 호출 재시도 정책" 으로 줄이거나 `DartClient.calls_made`·`CheckupService._record_call` 을 가리키는 한 줄을 둔다.

**[Low] 연결 실패 로그가 예외 타입을 잃는다** — `retry.py:87-90`. `httpx.ConnectError` 등은 `str(exc)` 가 빈 문자열이거나
"[Errno 111] …" 처럼 짧아 "실패()" 로 찍힐 수 있다. `type(exc).__name__` 을 함께 찍으면 원인 구분이 쉽다(키가 섞일 여지는 늘지 않는다).

잘 된 점

- 020 을 재시도 대상에서 뺀 이유가 이력과 함께 주석에 남아 있다(`retry.py:30-31`) — 같은 실수를 되풀이하지 않게 한다.
- `sleep`/`rng` 주입으로 지수 백오프·지터·상한을 시간 없이 테스트한다.
- `except Exception` 으로 `CancelledError` 를 건드리지 않는다.

## 7. 테스트 현황

- `tests/test_retry.py`(25개): 판정표(800/900/901·010~·020/021·HTTP 4xx/5xx·네트워크·무관한 예외), 지연(지수·상한·지터·음수 없음),
  `with_retry` 흐름(성공·재시도 후 성공·포기·영구 실패·대기 횟수), `DartClient` 통합(일시적 status 재시도, 020 즉시 중단,
  잘못된 키 비재시도, HTTP 일시 오류 재시도, 재시도 포함 호출 수, 타임아웃 호출도 셈, HTTP 오류 메시지에 키 없음, httpx 로그 마스킹).
- `tests/test_mcp_setup.py` 가 `RetryPolicy` 를 import 해 재시도 없는 정책을 쓴다.
- 빈 곳: 비JSON 200 응답(`JSONDecodeError`)이 재시도되지 않는다는 사실을 고정하는 테스트는 없다(`dart/client.py` 리뷰 참고).
