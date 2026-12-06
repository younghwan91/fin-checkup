# `src/fin_checkup/collect.py` 심층 리뷰

기준 커밋: c28fe7f (2026-12-07)

## 1. 역할

상장사 전체를 하루 호출 예산 안에서 조금씩 채우는 **증분 수집기**다. GitHub Actions `collect.yml` 이 매일
`cli collect --budget N` 으로 부르고, `cli.cmd_collect`(`cli.py:74-113`)가 유일한 운영 호출부다. 한 번 실행할 때 네 단계를 거친다.

1. corp_code 매핑이 오래됐으면 새로 받는다.
2. 기업개황이 없는 종목코드 보유 회사의 개황을 받는다. 시장 구분을 알아야 상장사를 가릴 수 있어서다.
3. 최근 분기 주요계정을 받는다. 100곳씩 묶어 다중회사 API 로 묻는다.
4. 연간 사업보고서 재무를 받는다. 빈 (회사, 연도)만 묻는다.

일부러 맡지 않는 것:

- 예외로 끝나지 않는다. 멈춘 이유는 `summary.stopped` 로만 알린다(`collect.py:127`).
- 020(일별 허용량)은 재시도하지 않는다. **의도된 동작**이다(CLAUDE.md, 2026-10 판단).
- 지표 계산·사이트 빌드·스냅샷은 하지 않는다. `CheckupService` 의 fetch 계열만 부른다.
- 분기 주요계정의 빈 응답은 기록하지 않는다. 아직 공시하지 않은 회사는 다음 날 같은 묶음에 다시 들어간다(`collect.py:10-12`).

## 2. 공개 인터페이스

| 이름 | 위치 | 설명 |
|---|---|---|
| `STOP_BUDGET/QUOTA/TIME/ERRORS` | `collect.py:45-48` | `summary.stopped` 값이다. `cli` 의 `reasons` 사전과 `collect.yml` 의 `stopped == "quota"` 분기가 이 문자열에 기댄다. |
| `KEY_STATUSES = {"010","011","012","101"}` | `collect.py:51` | 인증키·접근 문제다. 이 상태가 오면 첫 번째에서 멈춘다. |
| `MAX_ERRORS_IN_ROW = 5` | `collect.py:53` | 그 밖의 오류가 연달아 이만큼 나면 멈춘다. |
| `CollectSummary` (dataclass) | `collect.py:59-106` | 아래 필드 표 참고. `new_data`·`changed` 프로퍼티가 있고, `to_dict()` 는 오류를 20개까지만 담는다. |
| `collect(cache, settings, budget, years=None, today=None, max_seconds=None, limit=0, progress=print, clock=time.monotonic) -> CollectSummary` | `collect.py:116-275` | async 함수다. 부수효과로 DART HTTP 호출과 DuckDB 쓰기(corp_codes·companies·key_accounts·statement_lines·fetch_misses·dart_call_log)를 하고, `progress` 로 출력한다. |

`CollectSummary` 필드:

- `years`, `budget`(실제로 허락한 호출 수), `miss_ttl_days`
- 개수: `corp_codes_refreshed`, `listed`, `missing`, `fetched`, `empty`, `skipped`, `failed`, `companies`, `remaining`
- 분기: `quarter_reports`, `quarter_fetched`
- 그 밖: `calls`, `stopped`, `errors`
- `new_data`: fetched·companies·quarter_fetched 중 하나라도 0이 아니면 참이다.
- `changed`: `new_data` 이거나 empty 가 있으면 참이다. 빈 응답 기록도 스냅샷에 남겨야 다음 실행이 같은 회사를 다시 묻지 않는다.

`collect.yml` 은 `changed`, `new_data`, `fetched`, `calls`, `stopped`, `remaining`, `quarter_*` 를 jq 로 읽는다(`collect.yml:106-115`).
그래서 키 이름이 곧 계약이다(`collect.py:61`).

## 3. 데이터 흐름 명세

입력은 `Cache`, `Settings`(DART 키·`dart_daily_quota`·miss TTL), `budget`, 선택 인자 `years`·`today`·`max_seconds`·`limit` 이다.

```mermaid
flowchart TD
  S[시작: today=KST, years=fiscal.collect_years] --> B[allowed = min budget, quota - 오늘 사용량]
  B --> R{fits 1?}
  R -- 예 --> R1[ensure_corp_codes]
  R1 --> C
  R -- 아니오 --> C[list_stock_corp_codes]
  C --> C1[시장 None 인 회사마다 ensure_company]
  C1 --> Q[interim_targets 마다: key_accounts 없는 상장사 100곳씩 fetch_key_accounts → save_key_accounts]
  Q --> P[pairs = 상장사 x years 중 statement_lines 없는 조합]
  P --> P1[조합마다: is_known_miss 로 CFS/OFS 거름 → fits → get_financials]
  P1 --> E[finally: calls, remaining]
```

단계별 변환은 다음과 같다.

1. `allowed = max(0, min(budget, quota - used_today))`(`collect.py:131-132`). 이 값을 `service.call_limit` 에 넣어, 예산을 넘는
   요청은 보내기 전에 `CallBudgetExhausted` 로 막는다(`service.py:80-81`).
2. `ttl = service.miss_ttl(today)`: 사업보고서 시즌이면 짧아진다.
3. corp_code 갱신(`collect.py:157-165`): `DartError`·`httpx.HTTPError` 가 나면 가진 목록으로 계속한다.
4. 개황(`collect.py:167-187`): `list_stock_corp_codes()` 에서 시장이 None 인 회사만 개황을 받는다. 받은 회사가 상장 시장이면
   `listed` 에 더한다. 그다음 `(stock_code, corp_code)` 순으로 정렬하고, `limit` 이 있으면 앞에서부터 자른다.
5. 분기(`collect.py:193-217`): `interim_targets(today)` 가 고른 (연도, 보고서) 두 개마다 아직 없는 회사를 `MULTI_ACCOUNT_BATCH=100`
   곳씩 묻는다. `save_key_accounts` 가 돌려주는 **회사 수**를 `quarter_fetched` 에 더한다.
6. 연간(`collect.py:219-266`): `pairs` 는 연도 바깥, 회사 안쪽 순서다. 조합마다 TTL 안의 빈 응답 기록이 있는 fs_div 를 빼고,
   남은 게 없으면 `skipped` 로 센다. 남은 fs_div 수만큼 예산이 있을 때만 `get_financials` 를 부른다. 결과가 None 이면 `empty`,
   아니면 `fetched` 다.
7. `finally`(`collect.py:271-274`): `calls = service.calls_made`, `remaining = missing - (fetched+empty+skipped+failed)` 이다.

DB 쓰기는 모두 `CheckupService` 와 `Cache.save_key_accounts` 를 거친다. 이 모듈은 `cache.dart_calls_today`,
`list_stock_corp_codes`, `corp_codes_with_key_accounts`, `corp_codes_with_statements`, `is_known_miss` 만 직접 읽는다.

## 4. 제어 흐름과 예외 경로

| 상황 | 처리 | 결과 |
|---|---|---|
| `RateLimitExceeded`(020) | 안쪽 `except` 에서 다시 올리고, 바깥 `collect.py:267` 에서 받는다. | `stopped="quota"` 다. `collect.yml` 이 이 값을 따로 다룬다. |
| `CallBudgetExhausted` | 바깥 `collect.py:269` 에서 받는다. | `stopped="budget"` |
| `fits()` 거짓 | 루프를 끊는다. | `stopped="budget"` |
| 마감 시각(`max_seconds`) | **연간 조합 루프 앞에서만** 확인한다(`collect.py:235`). | `stopped="time"` |
| `DartError`·`httpx.HTTPError` | `failed()` 가 오류를 세고, 인증키 상태이거나 연달아 5번이면 `stopped="errors"` 로 정한다. 메시지는 `_safe` 로 키를 가린다. | 단계별로 break 또는 continue 한다. |
| 그 밖의 예외(예: `duckdb.Error`, `KeyError`) | 잡지 않는다. | `finally` 를 돈 뒤 예외가 `cli` 까지 올라간다. docstring 의 "예외로 끝나지 않는다"는 DART·HTTP 오류에 한한 말이다. |

`_safe`(`collect.py:109-113`)는 설정의 키 원문을 `***` 로 바꾸고, URL 의 `crtfc_key=` 값도 가린다. DART 약관 제19조 대응이다.

## 5. 불변식과 가정

- `service.calls_made <= allowed` 다. 사전 검사(`fits`)와 사후 차단(`call_limit`)으로 두 번 막는다.
- 같은 날 다시 실행하면 `dart_call_log` 의 오늘 사용량이 빠지므로 예산이 줄어든다(`tests/test_collect.py::test_budget_counts_todays_calls_against_the_daily_quota`).
- 상장 판정은 `companies.market` 이다. 개황이 없는 회사는 개황을 받은 뒤에야 모집단에 들어간다.
- `get_financials` 한 번은 많아야 `len(ask)` 번(CFS·OFS)만 호출한다고 가정한다. 이를 넘으면 `call_limit` 이 막는다.
- 분기 주요계정은 연간 재무보다 먼저 받는다. 분기 하나에 약 28회로 싸고, 연간 수집이 예산을 다 써 버리기 전에 받기 위해서다(`collect.py:193`).

## 6. 리뷰 소견

### [Medium] M1. 시간 제한을 연간 조합 루프에서만 본다

`deadline` 확인은 `collect.py:235` 한 곳뿐이다. 개황 루프(`169-187`)와 분기 루프(`194-214`)에는 시간 검사가 없다. 평소에는
새 상장사가 몇 곳뿐이라 개황 루프가 짧다. 하지만 `companies` 테이블이 비었거나 corp_code 가 크게 바뀐 날에는 시장이 None 인
회사가 수천 곳이 된다. 그러면 예산이 남는 한 개황 호출을 계속하고, 이 루프가 Actions 작업 시간 제한을 넘기면 스냅샷 저장 단계까지
가지 못한다. 모듈 머리말(`collect.py:20`)이 약속한 "Actions 작업 시간 제한에 잘려 저장을 못 하는 일이 없게"가 이 경로에서는
지켜지지 않는다.
**제안**: `deadline` 검사를 `def out_of_time() -> bool` 로 빼고, 개황 루프와 분기 배치 루프 맨 앞에서도 부른다.
`test_time_limit_stops_between_pairs` 옆에 "개황 단계에서 시간 초과" 테스트를 더한다.

### [Low] L2. `remaining` 이 다른 단계의 실패까지 빼서 작게 나온다

`summary.failed` 는 corp_code 갱신·개황·분기 배치 실패도 센다(`collect.py:145`). 그런데 `remaining = missing - (fetched+empty+skipped+failed)`
(`collect.py:273-274`)는 그 값을 연간 조합에서 뺀다. 예를 들어 개황 실패 3건, 연간 조합 10개 중 5개를 처리한 뒤 예산으로 멈추면
실제 남은 조합은 5개지만 2로 보고된다. 또 분기 단계에서 멈춰 `return` 하면 `missing` 이 아직 0이라 `remaining=0` 이 나온다.
그러면 Actions 요약 표가 "남음 0"을 보여 준다.
**제안**: 연간 조합 실패를 `pair_failed` 로 따로 세어 `remaining` 계산에만 쓴다. 분기 단계에서 일찍 끝날 때는 `remaining` 을
None("계산 전")으로 두거나 `pairs` 를 먼저 계산한다.

### [Low] L3. 개황 단계에서 오류로 멈춘 뒤에도 분기 호출을 한 번 더 한다

개황 루프가 `failed()` 로 `break` 하면 `stopped="errors"` 다(`collect.py:180-181`). 그런데 분기 루프 앞에서 `summary.stopped` 를
확인하지 않는다. 그래서 첫 배치 하나를 더 보내고, 그 배치가 실패한 뒤에야 `return` 한다(`213-214`). 인증키 오류(010)라면
쓸모없는 호출 1건이 더 나간다.
**제안**: 개황 루프 뒤에 `if summary.stopped: return summary` 를 둔다.

### [Low] L4. DART 에 개황이 없는 회사를 매일 다시 묻는다

`ensure_company` 가 None 을 돌려주면 저장하지 않는다(`service.py:235-237`). 그러면 그 회사는 시장이 계속 None 이라 매 실행마다
개황 호출 1건을 쓴다. 상장사 빈 응답처럼 `fetch_misses` 류 기록이 없다.
**제안**: 개황 빈 응답도 TTL 로 기록한다. 예를 들어 `record_miss(corp_code, 0, ..., ...)` 를 재사용하거나 meta 키를 쓴다.

### [Low] L5. DART·HTTP 가 아닌 예외는 요약 없이 올라간다

DuckDB 쓰기 오류 같은 것은 `except` 에 걸리지 않는다. `finally` 는 돌지만 함수가 예외로 끝나므로 `cli` 가 요약 JSON 을 찍지
못한다. 그러면 워크플로의 `jq` 단계가 빈 파일을 읽는다. 이것을 의도로 볼 여지도 있다. 데이터가 깨졌으면 시끄럽게 실패하는 편이
낫다. 다만 docstring 은 "예외로 끝나지 않는다"고 범위를 밝히지 않는다.
**제안**: docstring 에 "DART·HTTP 오류에 한해"라고 적는다.

### 잘 된 점

- 사전 예산 검사(`fits`)와 서비스의 `call_limit` 사후 차단을 겹쳐 두었다. 재시도까지 포함해 예산을 넘지 않는다.
- 020 을 재시도하지 않고 바로 `quota` 로 끝낸다. 인증키 상태는 첫 번째에서 멈추고, 일반 오류는 연속 횟수로 판단한다.
  운영에서 필요한 세 종류를 구분했다.
- 오류 문자열을 `_safe` 로 두 겹 가린다. 키 원문 치환과 URL 파라미터 치환이다.
- 시간·호출 수가 주입 가능하다(`clock`, `today`, `progress`). 그래서 테스트가 결정적이다.
- `changed` 에 빈 응답을 포함한다. 다음 실행이 같은 질문을 반복하지 않게 하는 운영 지식이 코드에 남아 있다.

## 7. 테스트 현황

`tests/test_collect.py`(14개)는 빈 조합만 받기, TTL 안 건너뜀, 시즌 TTL, 설정 가능한 TTL, 예산 정지와 저장 유지, 일별 사용량 반영,
020 무재시도, 새 상장사 개황 먼저, corp_code 갱신, 잘못된 키 즉시 정지, 시간 제한, `call_limit` 사전 차단, CLI 요약 JSON,
오류 정지 종료 코드를 다룬다. `tests/test_quarter.py` 는 분기 주요계정 단계를 다룬다.

빈 곳은 다음과 같다.

- 개황·분기 단계에서 시간이 초과되는 경우(M1).
- 다른 단계의 실패가 섞일 때의 `remaining` 정확도(L2).
- 개황 단계에서 `STOP_ERRORS` 뒤에 추가 호출이 나가지 않는지(L3).
- `_safe` 가 실제 키를 가리는지 보는 단위 테스트를 Grep 으로 찾지 못했다(`_safe` 를 직접 참조하는 테스트가 없다).
