# `src/fin_checkup/alerts/telegram.py` 심층 리뷰

기준 커밋: c28fe7f (2026-12-07)

> **전제**: 텔레그램 발송은 실제 Bot API 로 검증된 적이 없다. 운영 `.env` 의 `TELEGRAM_BOT_TOKEN` 이 비어 있다(CLAUDE.md,
> 2026-10-12 확인). 이 리뷰는 코드와 가짜 전송(`httpx.MockTransport`) 테스트만 근거로 한다. "알림이 동작한다"고 말하지 않는다.

## 1. 역할

알림 발송 채널을 추상화한다(`Notifier` 프로토콜). 구현은 둘이다.

- `TelegramNotifier`: Bot API 의 `sendMessage`·`getUpdates`·`getMe` 를 httpx 비동기 클라이언트로 부른다.
- `ConsoleNotifier`: 토큰 없이 돌려 볼 때 표준출력에 찍는다.

`split_message` 는 텔레그램 4096자 상한에 맞춰 메시지를 나눈다.

일부러 맡지 않는 것:

- 메시지 문구는 만들지 않는다. 문구는 `alerts/message.py` 가 만들고 HTML 이스케이프도 그쪽이 한다.
- 발송 기록(`notified`)을 다루지 않는다. 호출자(워커)가 `send` 의 bool 을 보고 기록한다.
- 웹훅을 쓰지 않는다. 공인 IP·TLS 없이 롱폴링한다(`telegram.py:92-93`).
- 카카오·이메일 같은 다른 채널은 없다. 프로토콜 모양만 열어 두었다. 채널 결정은 사용자에게 맡긴다(CLAUDE.md).

## 2. 공개 인터페이스

| 이름 | 위치 | 설명 |
|---|---|---|
| `MAX_MESSAGE_LENGTH = 4096`, `SPLIT_AT = 4000`, `MAX_RETRY_AFTER = 60.0` | `telegram.py:19-23` | |
| `split_message(text, limit=4000) -> list[str]` | `telegram.py:26-47` | 줄 단위로 나눈다. 한 줄이 limit 보다 길면 그 줄을 글자 수로 자른다. 순수 함수다. |
| `Notifier` (Protocol) | `telegram.py:50-53` | `async send(chat_id, text) -> bool` |
| `TelegramNotifier(bot_token, client=None, timeout=15.0, sleep=asyncio.sleep)` | `telegram.py:56-72` | 빈 토큰이면 `ValueError` 다. 클라이언트를 넘기지 않으면 직접 만들고 소유한다. |
| `async __aenter__/__aexit__/aclose()` | `telegram.py:74-87` | 소유한 클라이언트만 닫는다. |
| `async get_updates(offset=0, timeout=25) -> list[dict] \| None` | `telegram.py:89-115` | 실패하면 None 이다. 빈 목록(조용한 날)과 구분한다. HTTP 타임아웃은 `timeout+10` 이다. |
| `async me() -> dict \| None` | `telegram.py:117-127` | 봇 정보다. `cmd_bot` 이 username 과 토큰 유효성을 확인할 때 쓴다. |
| `async send(chat_id, text) -> bool` | `telegram.py:129-148` | 나눠서 보낸다. 첫 조각이 실패하면 False, 첫 조각이 나갔으면 뒤 조각이 실패해도 True 다. |
| `_send_one(chat_id, text, retried=False) -> bool` | `telegram.py:150-181` | `parse_mode=HTML`, 링크 미리보기를 끈다. 429 면 `retry_after ≤ 60` 일 때 한 번만 다시 보낸다. |
| `_retry_after(resp) -> float \| None` | `telegram.py:184-194` | 본문 `parameters.retry_after` 를 먼저 보고, 없으면 `Retry-After` 헤더를 본다. |
| `ConsoleNotifier` | `telegram.py:197-206` | `sent` 목록에 쌓고 print 한다. 늘 True 다. |

부수효과: `api.telegram.org` 로 HTTPS 요청, `sleep`(429), 로깅. DB 는 건드리지 않는다.

## 3. 데이터 흐름 명세

호출부(Grep):

- `cli.py:385-421`(`cmd_poll`): 토큰이 있으면 `TelegramNotifier`, 없거나 `--dry-run` 이면 `ConsoleNotifier`.
- `cli.py:442-485`(`cmd_bot`): `me()` → 봇 루프(`get_updates`) + 워커 `send`.
- `api/app.py:89`: `serve` 안의 워커.
- `alerts/bot.py:200`: `get_updates(offset=…)` 롱폴링.

```mermaid
flowchart TD
  T[text HTML] --> SP[split_message ≤4000]
  SP --> L{조각마다 _send_one}
  L -->|200 ok:true| NX[다음 조각]
  L -->|429, retry_after ≤60, 처음| SL[sleep → 한 번 더]
  L -->|그 밖 실패| F{첫 조각?}
  F -- 예 --> RF[False: 워커가 기록 안 함, 다음 회차 재시도]
  F -- 아니오 --> RT[True + 오류 로그: 꼬리 유실]
  NX --> DONE[True]
```

## 4. 제어 흐름과 예외 경로

- **네트워크 오류**(`httpx.HTTPError`): `send` 는 False, `get_updates`·`me` 는 None 이다. `logger.exception`/`warning` 으로 남긴다.
- **HTTP 비정상 상태**: 200 이 아니면 False 또는 None 이다. 전송이 거절되면 본문 앞 200자를 로그에 남긴다(`telegram.py:176-179`).
- **429**: 최대 60초 기다린 뒤 한 번만 다시 보낸다. 더 길면 실패로 돌려 다음 회차에 맡긴다. 기다리는 동안 같은 이벤트 루프의
  워커 회차가 멈춘다. API 요청은 다른 태스크라 막히지 않는다.
- **타임아웃**: 클라이언트 기본 15초, `getUpdates` 는 `timeout+10`.
- **사용자가 보는 것**: 발송 실패는 사용자에게 보이지 않는다. 운영자 로그와 `PollReport.failed` 에만 남는다.

## 5. 불변식과 가정

- `send` 는 원칙적으로 예외를 올리지 않는다. 알림 하나 때문에 워커 전체가 멈추면 안 되기 때문이다(`telegram.py:130-131`).
  예외가 새는 경로는 §6 L3 에 있다.
- "첫 조각이 나갔으면 보낸 것"이다. 그래야 다음 회차에 같은 첫 조각이 중복으로 나가지 않는다.
- 메시지는 HTML 이 이미 이스케이프된 상태로 들어온다고 가정한다(`message._escape`, `tests/test_alerts.py::test_alert_message_escapes_html`).
- 태그는 한 줄 안에서 열리고 닫힌다고 가정한다. 줄 단위로 나누므로 이 가정이 맞으면 태그가 잘리지 않는다.

## 6. 리뷰 소견

### [Medium] M1. 봇 토큰이 URL 경로에 있는데 로그 마스킹이 없다

모든 요청 URL 이 `https://api.telegram.org/bot{token}/…` 이다(`telegram.py:98`, `119`, `151`). `dart/client.py:70-83` 의 주석은
"httpx 는 INFO 레벨로 요청 URL 전체를 남긴다. 디버깅하려고 로깅 레벨을 올리는 순간 모든 호출마다 인증키가 로그에 찍힌다"고
적고, DART 키(`crtfc_key=`)만 가리는 필터를 httpx·httpcore 로거에 단다. 텔레그램 토큰은 쿼리가 아니라 경로에 있어서 그 정규식에
걸리지 않는다. 지금은 `cli.py:803` 이 루트 로거를 WARNING 으로 두므로 기본 설정에서는 찍히지 않는다. 하지만 같은 프로젝트가
DART 키로 이미 한 번 막은 문제와 같은 종류다. 토큰이 새면 누구나 그 봇으로 메시지를 보내고 `getUpdates` 로 받은 메시지를 읽을 수
있다.
**제안**: DART 필터와 같은 방식으로 `/bot\d+:[A-Za-z0-9_-]+/` 를 `/bot***/` 로 바꾸는 필터를 httpx·httpcore 로거에 단다.
`logger.exception` 의 traceback 도 같은 필터를 지나게 한다. 테스트는 "INFO 로그에 토큰이 없다"로 고정한다.

### [Low] L2. 한 줄이 4000자를 넘으면 HTML 태그나 엔티티 중간이 잘릴 수 있다

`split_message` 는 긴 줄을 `line[:limit]` 로 자른다(`telegram.py:33-38`). `parse_mode=HTML` 이라서 `<a href="…">` 나 `&amp;`
중간이 잘리면 텔레그램이 해당 조각을 엔티티 파싱 오류로 거절한다고 알려져 있다. 실측하지는 않았다. 그 조각이 첫 조각이면 `send` 가
False 를 돌려주고, 워커는 회차마다 같은 메시지를 다시 보내려 한다. 지금 알림 문구(`message.py`)는 줄이 짧아 실제로 걸릴 가능성은
낮다. 다만 다이제스트·회사명이 비정상적으로 길면 생길 수 있다.
**제안**: 긴 줄을 자를 때 마지막 `<`·`&` 앞에서 끊는다. 또는 조각이 HTML 파싱 오류로 거절되면 `parse_mode` 없이 평문으로 한 번 더
보낸다.

### [Low] L3. 200 응답이 JSON 이 아니면 예외가 샌다

`_send_one` 의 `resp.json()`(`telegram.py:181`), `get_updates`(`112`), `me`(`126`)는 `ValueError` 를 잡지 않는다. 프록시나 점검
페이지가 200 HTML 을 돌려주면 `send` 가 예외를 올린다. docstring 의 "실패해도 예외를 올리지 않는다"와 어긋난다. 그 예외는
`poll` 을 지나 `scheduler.run_once` 가 받는다. 그러면 그 회차 전체가 실패로 처리되고, 그 회차에서 이미 보낸 다른 알림의 기록은
남는다. 데이터는 맞게 유지되지만 같은 회차의 나머지 발송이 밀린다.
**제안**: 세 곳 모두 `try: payload = resp.json() except ValueError: …` 로 감싸 False·None 을 돌려준다.

### [Low] L4. 길이를 Python 글자 수로 센다

텔레그램 상한은 엔티티를 파싱한 **뒤**의 UTF-16 코드 단위로 센다고 알려져 있다. 이모지(🚨🔴🟡🔗)는 2단위다. `SPLIT_AT=4000` 의
여유 96은 HTML 태그가 빠지는 만큼 대개 충분하다. 다만 이모지가 많은 다이제스트에서는 경계에 닿을 수 있다. 실측하지는 않았다.
**제안**: `len(text.encode("utf-16-le")) // 2` 로 센다.

### [Low] L5. 429 를 기다리는 동안 워커 루프 전체가 멈춘다

`_sleep(retry_after)` 는 최대 60초다. 한 회차에 발송이 많으면 여러 번 쌓일 수 있다. 같은 이벤트 루프에서 도는 API 요청은 막히지
않는다. 다만 `cmd_bot` 의 봇 롱폴링은 `gather` 로 함께 돌기 때문에 영향이 없다. 정리하면 회차 소요 시간만 늘어난다. 지금 설계로
받아들일 만하다.

### 잘 된 점

- `get_updates` 가 실패를 `[]` 가 아니라 None 으로 돌려준다. 401·409 상황에서 초당 수백 번 다시 부르는 것을 막는다. 이유가
  docstring 에 있다.
- 분할 전송의 "첫 조각이 나갔으면 True" 규칙으로 중복 발송과 유실 사이에서 중복 쪽을 피했다. 꼬리 유실은 로그로 남긴다.
- 429 의 `retry_after` 를 지키고 상한을 둔다. 무시하고 계속 보내 차단 시간이 늘어나는 것을 막는다.
- `sleep`·`client` 를 주입할 수 있어 테스트가 실제 네트워크와 시간 없이 돈다.

## 7. 테스트 현황

`tests/test_alerts.py`: 토큰 필수, HTML 전송, 실패 시 예외 없이 False, 네트워크 오류 False, 429 를 기다린 뒤 한 번 재시도,
`retry_after` 가 너무 길면 포기, 긴 메시지 분할, 꼬리 조각 실패도 보낸 것으로 침, 첫 조각 실패는 미발송, `split_message` 의 줄 보존과
전체 포함. `tests/test_bot.py` 는 `get_updates`·`me` 를 가짜 전송으로 다룬다.

빈 곳은 다음과 같다.

- 실제 Bot API 를 상대로 한 검증이 없다(토큰 없음). 엔티티 파싱 오류·UTF-16 길이 같은 서버 쪽 규칙은 가정에 머문다.
- 로그에 토큰이 남지 않는지(M1).
- 200 + 비 JSON(L3).
- 긴 줄 안의 HTML 태그 절단(L2).
