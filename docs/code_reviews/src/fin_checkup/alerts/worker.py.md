# `src/fin_checkup/alerts/worker.py` 심층 리뷰

기준 커밋: c28fe7f (2026-12-07)

## 1. 역할

기간을 정해 DART 공시검색을 공시유형별로 한 번씩 긁는다. 그 결과를 제목으로 분류(`classify_all`)해 위험 공시만 남긴 뒤,
두 가지로 내보낸다.

- `poll`: 관심종목을 등록한 대상(chat_id)마다 그 종목의 위험 공시를 보낸다.
- `broadcast`: 관심종목과 무관하게 시장 전체의 CRITICAL 공시를 채널 하나로 보낸다.

알림 문구는 "어떤 공시가 떴다는 사실 + DART 원문 링크"까지다(`alerts/message.py`, REGULATORY). 이 모듈은 문구를 만들지 않고
`format_alert`·`format_channel_alert` 를 부른다.

일부러 맡지 않는 것:

- 주기 실행과 "마지막 성공 시점부터" 계산은 `alerts/scheduler.py` 가 맡는다.
- 발송 수단은 `Notifier` 프로토콜 뒤에 숨긴다. **텔레그램 발송은 실제 API 로 검증된 적이 없다**(CLAUDE.md). 이 리뷰는 알림이
  "동작한다"고 말하지 않는다.
- 본문을 내려받지 않는다. 제목만으로 분류해 호출을 아낀다.

## 2. 공개 인터페이스

| 이름 | 위치 | 설명 |
|---|---|---|
| `WATCH_TYPES` | `worker.py:34-40` | B(주요사항)·C(발행)·D(지분)·F(외부감사)·I(거래소)다. 정기공시 A 는 뺀다. `disclosures.py:20` 이 같은 튜플로 사이트 공시 목록을 모은다. |
| `_collapse_same_event(risks) -> (kept, absorbed)` | `worker.py:43-67` | 같은 (회사, 접수일, 종류)를 묶어 접수번호가 가장 빠른 것만 남긴다. `absorbed` 는 `{대표 접수번호: [빠진 접수번호들]}` 이다. |
| `PollReport` (dataclass) | `worker.py:70-85` | scanned, risky, sent, skipped_duplicate, failed, by_chat. `summary()` 는 한 줄짜리 한국어 요약이다. |
| `AlertWorker.__init__(cache, notifier, settings=None, min_severity=None, record=True)` | `worker.py:88-104` | `min_severity` 기본값은 `MEDIUM` 으로, 가장 낮은 등급이라 사실상 거르지 않는다. `record=False` 면 발송 기록을 남기지 않는다(미리보기·콘솔용). |
| `AlertWorker.collect(days, today, report, only_corp_codes=None) -> list[RiskDisclosure] \| None` | `worker.py:110-147` | async. 인증키가 없으면 None 이다. `[today-(days-1), today]` 를 유형별로 `search_disclosures` 하고, `only_corp_codes` 로 거른 뒤 분류하고 접수번호로 중복을 없앤다. 부수효과: DART HTTP, `dart_call_log` 기록(클라이언트 내부). |
| `AlertWorker.broadcast(channel_id, days=1, today=None, min_severity=CRITICAL, max_per_run=30, bot_username="") -> PollReport` | `worker.py:149-207` | async. 부수효과: `notifier.send`, `notified` INSERT(record 가 참일 때). |
| `AlertWorker.poll(days=1, today=None) -> PollReport` | `worker.py:209-247` | async. 부수효과는 위와 같다. |

## 3. 데이터 흐름 명세

호출부(Grep):

- `alerts/scheduler.py:77`: `run_once` → `worker.poll(days=lookback, today=now)`
- `cli.py:397-418`: `cmd_poll`. 한 번 돌리거나 `--daemon` 으로 스케줄러를 쓴다. `record=isinstance(notifier, TelegramNotifier)` 라서 콘솔 출력은 기록하지 않는다.
- `cli.py:460-477`: `cmd_bot`. 스케줄러로 `poll` 한 뒤 `broadcast` 를 부른다.
- `api/app.py:91`: `serve` 안의 스케줄러다(토큰이 있을 때만).

```mermaid
sequenceDiagram
  participant S as Scheduler.run_once
  participant W as AlertWorker.poll
  participant D as DartClient
  participant C as Cache
  participant N as Notifier
  S->>W: poll(days)
  W->>C: all_watchers(), watched_corp_codes()
  loop WATCH_TYPES (5)
    W->>D: search_disclosures(bgn_de, end_de, 유형) 최대 10페이지 x 100건
  end
  W->>W: only_corp_codes 필터 → classify_all → rcept_no 중복 제거
  loop chat_id x corp x risk
    W->>C: was_notified?
    W->>N: send(chat_id, format_alert)
    N-->>W: ok
    W->>C: mark_notified (ok and record)
  end
  W-->>S: PollReport
  S->>C: set_meta(alerts.last_poll) (record 일 때)
```

`broadcast` 는 `collect(only_corp_codes=None)` 로 시장 전체를 받는다. 그다음 순서는 이렇다.

1. 등급이 CRITICAL 이상인 것만 남긴다.
2. 이미 보낸 것을 뺀다.
3. `_collapse_same_event` 로 같은 사건을 묶는다.
4. 접수번호 오름차순(오래된 것부터)으로 정렬한다.
5. `max_per_run` 건까지만 보낸다.
6. 보낸 대표 공시와, 그 대표에 묶여 빠진 공시를 함께 `notified` 에 기록한다.

DB 테이블: `watchlist`(읽기), `notified`(읽기·쓰기). `dart_call_log` 는 DartClient 가 쓴다.

## 4. 제어 흐름과 예외 경로

- **인증키 없음**: `collect` 가 경고 로그를 남기고 None 을 돌려준다. `poll`·`broadcast` 는 빈 보고서를 돌려준다.
- **DART 오류**(`DartError`, `RateLimitExceeded`, `httpx.HTTPError`): 이 모듈은 잡지 않는다. `scheduler.run_once` 가 받아
  `consecutive_failures` 를 올리고, `last_poll` 은 갱신하지 않는다. 그래서 다음 회차가 같은 구간을 다시 본다. 이것이
  "놓친 구간이 없을 것"의 핵심이다.
- **발송 실패**: `send` 가 False 면 기록하지 않는다. 다음 회차에 다시 시도한다(`worker.py:242-244`).
- **폭주 방지**: `broadcast` 는 `max_per_run`(30)을 넘으면 경고를 남기고 나머지를 다음 회차로 넘긴다. `poll` 에는 상한이 없다.
- **재시도·타임아웃**: 이 모듈에는 없다. DartClient 와 TelegramNotifier(429 를 한 번 재시도) 설정을 따른다.

## 5. 불변식과 가정

- `(chat_id, rcept_no)` 는 `record=True` 일 때만, 그리고 보낸 뒤에만 `notified` 에 들어간다. 미리보기는 기록을 소비하지 않는다
  (`tests/test_alerts.py::test_dry_run_does_not_consume_the_dedup_record`).
- 한 공시가 여러 유형 조회에 함께 잡혀도 접수번호로 한 번만 남는다(`worker.py:130-146`).
- 접수번호는 시간순으로 단조 증가한다고 가정한다(대표 선정, 오래된 것부터 정렬).
- **가정**: 공시검색 결과가 기간 안의 공시를 빠짐없이 담는다. 이 가정이 깨지는 경로는 §6 M1 에 있다.
- `chat_id` 는 텔레그램 채팅 id 라고 가정한다. API 사용자의 `user_id` 도 같은 열에 들어간다(§6 M2).

## 6. 리뷰 소견

### [Medium] M1. 공시검색이 페이지 상한에 걸려도 성공으로 기록해 그 공시들이 영영 빠진다

`DartClient.search_disclosures` 는 기본 `max_pages=10`(유형당 1,000건)에서 멈춘다. 멈추면 `last_search_truncated=True` 로 표시하고
경고 로그만 남긴다(`dart/client.py:311-342`). 결과는 최신순이라서 잘리는 쪽은 **기간의 오래된 끝**이다. `collect` 는 이 표시를
보지 않는다(`worker.py:133-146`, Grep `last_search_truncated` 는 `disclosures.py:60` 에서만 확인한다). 그래서 `poll` 이
성공으로 끝나고, 스케줄러가 `last_poll` 을 오늘로 옮긴다. 잘린 앞부분의 공시는 다음 회차에도 조회 구간 밖이다.
스케줄러는 최대 30일을 거슬러 본다(`scheduler.py:25`). D(지분공시)는 위험 공시의 78%가 임원·대주주 소유 변동이라는 실측이
있다(`worker.py:160-161`, 위험 공시 하루 145건). 그러면 며칠만 멈춰 있어도 D 유형이 1,000건을 넘을 수 있다. 정확한 임계 일수는
실측하지 않았다.
**제안**: 유형별로 `client.last_search_truncated` 를 확인한다. 걸렸으면 (a) 기간을 반으로 나눠 다시 조회하거나, (b) `collect`
가 예외 또는 플래그를 돌려 스케줄러가 `last_poll` 을 **잘리지 않은 가장 오래된 날짜**까지만 옮기게 한다. 회귀 테스트로
"상한에 걸린 회차는 last_poll 을 오늘로 옮기지 않는다"를 더한다.

### [Medium] M2. API 사용자의 관심종목도 텔레그램으로 보내려 한다

`poll` 은 `all_watchers()` 의 모든 chat_id 로 `notifier.send` 를 부른다(`worker.py:212`, `228-237`). `serve` 의 API 는 `user_id` 를
chat_id 로 저장한다(`api/app.py:259`). 텔레그램에는 그런 채팅이 없다. 실제 API 응답은 실측하지 않았지만, 성공할 경로가 없다.
실패는 기록하지 않으므로 같은 공시를 회차마다 다시 보내려 하고, 오류 로그가 쌓인다. 자세한 내용과 제안은
`docs/code_reviews/src/fin_checkup/api/app.py.md` M1 에 있다. 워커 쪽에서는 `Notifier` 에 `accepts(chat_id) -> bool` 을 두어
보낼 수 없는 대상을 건너뛰고 `report` 에 따로 세는 방법이 있다.

### [Medium] M3. `cmd_bot` 의 채널 방송이 장애 뒤의 공백 구간을 보지 않는다(호출부)

`cli.py:466-471` 은 `scheduler.run_once()` 를 먼저 부른다. 이 호출이 성공하면 `last_poll` 이 오늘로 바뀐다. 그 **뒤에**
`broadcast(days=scheduler.lookback_days())` 를 부르므로, 이때 `lookback_days()` 는 `0 + OVERLAP_DAYS = 1` 이다. 봇이 사흘 꺼져
있었다면 관심종목 알림은 사흘치를 보지만, 채널은 하루치만 본다. 그 사이의 CRITICAL 공시는 채널로 나가지 않는다. 코드 위치는
이 파일 밖이지만 `broadcast` 의 `days` 계약과 맞물린 문제라 여기에 적는다.
**제안**: `days = scheduler.lookback_days()` 를 `run_once` 전에 계산해 두 호출에 같이 넘긴다. 또는 채널용 `last_broadcast`
meta 키를 따로 둔다.

### [Low] L4. "수집을 공유한다"는 docstring 과 달리 `poll`·`broadcast` 가 각자 DART 를 긁는다

`collect` docstring(`worker.py:117-120`)은 "둘이 각자 DART를 긁으면 호출량이 두 배가 된다"고 한다. 그런데 `cmd_bot` 은 회차마다
`poll`(내부 `collect`)과 `broadcast`(내부 `collect`)를 따로 부른다. 그래서 유형 5개 × 페이지 수만큼의 호출이 두 번 나간다.
일별 허용량(20,000)에 견주면 작지만 설명과 다르다.
**제안**: `collect` 결과를 받아 `poll_from(risks)`·`broadcast_from(risks)` 로 나누고, `cmd_bot` 이 한 번 모아 두 곳에 넘기게 한다.

### [Low] L5. 늦게 들어온 같은 사건 공시는 채널로 다시 나간다

`broadcast` 는 아직 안 보낸 것만 남긴 **뒤에** 같은 사건을 묶는다(`worker.py:174-179`). 1회차에 A(대표)와 B(묶임)를 기록했는데,
같은 날 같은 종류의 C 가 2회차에 들어오면 C 가 새 대표가 되어 또 나간다. docstring 이 막으려는 "같은 사건이 두 번 나간다"가
늦게 접수된 공시에서는 남는다.
**제안**: 묶음 열쇠(`same_event_key`) 단위로 "보낸 사건" 기록을 남긴다. 예를 들어 `notified` 에 `event:<corp>:<date>:<kind>`
행을 넣고, 새 공시의 열쇠가 이미 있으면 기록만 하고 건너뛴다.

### [Low] L6. `poll` 은 같은 사건 묶기를 하지 않는다

관심종목 알림에서는 한 사건이 여러 공시로 나뉘면 여러 번 나간다. 채널과 기준이 다르다. 관심종목은 다 받는 것이 의도일 수 있다
(`min_severity` 기본값 주석). 그렇다면 docstring 에 그렇다고 적는다.

### [Low] L7. `PollReport.risky` 의 뜻이 두 경로에서 다르다

`poll` 은 등급과 무관하게 관심 회사의 위험 공시 전체를 센다(`worker.py:225`). `broadcast` 는 등급을 넘은 것만 센다(`172`).
로그를 비교할 때 혼동된다.

### 잘 된 점

- `record=False` 로 미리보기가 중복 방지 기록과 마지막 폴링 시각을 소비하지 않게 했다. 실제 사고를 막는 설계다.
- 발송이 실패하면 기록하지 않아 다음 회차에 다시 시도한다.
- 같은 사건 묶음에서 빠진 접수번호까지 함께 기록한다. 다음 회차에 남은 것이 대표가 되는 문제를 짚어 두었다.
- 채널 폭주를 막는 상한(`max_per_run`)을 두고, 오래된 것부터 보내 밀린 구간을 시간순으로 복구한다.
- 시장 전체에는 CRITICAL 만 보낸다. 실측 근거(하루 145건, 78% 소유 변동)를 주석으로 남겼다.

## 7. 테스트 현황

- `tests/test_alerts.py`: 관심종목 없을 때 아무것도 안 함, 위험 공시 발송, 기본은 모든 등급, 명시한 `min_severity` 필터, 비관심
  회사 무시, 일상 공시 무시, 중복 미발송, 실패 시 다음 폴링 재시도, 미리보기 기록 미소비, 키 없을 때 no-op, `WATCH_TYPES` 전부 조회.
- `tests/test_bot.py`: `broadcast` 의 CRITICAL 발송(관심종목 없이), MEDIUM 소음 제외, 반복 없음, 밀린 것 상한
  (`test_broadcast_caps_a_backlog`), 오래된 것부터, 등급 하한 설정, 같은 사건 한 번만, 같은 날 다른 종류는 따로.
- `tests/test_scheduler.py`: `run_once`·`run_forever` 의 실패와 복구.
- **빈 곳**: 페이지 상한에 걸렸을 때의 동작(M1), user_id chat_id(M2), `cmd_bot` 의 방송 조회 구간(M3), 늦게 들어온 같은 사건(L5).
