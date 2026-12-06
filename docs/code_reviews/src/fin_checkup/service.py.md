# `src/fin_checkup/service.py` 리뷰

기준 커밋: c28fe7f (2026-12-07)

## 1. 역할

캐시(`storage.Cache`)와 DART(`DartClient`)를 묶어 **한 회사의 건강검진 묶음(`Checkup`)**을 만드는 조율 계층. CLI·Streamlit·FastAPI·
MCP·사이트 빌드·수집기가 모두 이 클래스를 쓴다(CLAUDE.md: "UI 를 모른다"). 하는 일:

1. corp_code 매핑 갱신(TTL), 이름/종목코드 검색.
2. 재무 확보 — 캐시 우선, 없으면 DART(CFS → OFS), 빈 응답은 기록해 TTL 동안 다시 묻지 않는다.
3. 이력 적재와 단위 오류(×1000) 의심 표시(앞뒤 해는 캐시에서만).
4. 업종 판정 → `metrics.engine.checkup` → 위험 신호 → 대조군 분포 → 작년 대비.
5. DART 호출 수 집계와 호출 예산(`call_limit`) 집행.
6. 대조군용 지표 값 미리 계산(backfill).

일부러 하지 않는 것:

- 화면 문구·서식을 만들지 않는다.
- 대조군을 위해 DART 를 부르지 않는다 — 캐시에 있는 회사만(`service.py:324-325`).
- 단위 판정을 위해 범위 밖 해를 DART 에서 받지 않는다(`service.py:186-188`).
- 판정 규칙을 갖지 않는다(engine·redflags·sector·units 몫).

## 2. 공개 인터페이스

| 이름 | 위치 | 시그니처 → 반환 | 예외 | 부작용 |
|---|---|---|---|---|
| `Checkup` (dataclass) | `service.py:40-54` | company, corp, result, red_flags, history, from_cache_only=True, peers, deltas | — | — |
| `CallBudgetExhausted(RuntimeError)` | `service.py:57-58` | 예산 소진. 요청은 보내지 않았다. | — | — |
| `CheckupService(cache, settings=None)` | `service.py:61-68` | `calls_made=0`, `call_limit=None` | — | — |
| `_client()` | `service.py:70-73` | 키가 있으면 새 `DartClient(on_call=_record_call)`, 없으면 None | — | — |
| `_record_call(endpoint)` | `service.py:75-86` | DartClient 가 요청 **전에** 부른다 | `CallBudgetExhausted` | `calls_made += 1`, `cache.record_dart_call`(실패는 DEBUG 로그로 삼킴) |
| `dart_budget() -> (int, int)` | `service.py:88-90` | (오늘 KST 사용량, 설정 허용량) | — | DB 읽기 |
| `miss_ttl(today=None) -> timedelta` | `service.py:92-97` | 시즌(3/20~4/30)이면 3일, 아니면 30일(설정값) | — | — |
| `ensure_corp_codes(force=False) -> int` | `service.py:103-116` | 갱신 건수(0 = 그대로/키 없음) | `DartError`, `RateLimitExceeded`, httpx | DART 1회, DB 쓰기, 키 없으면 WARNING |
| `search(keyword, limit=20) -> list[CorpCode]` | `service.py:118-126` | 6자리 숫자 → 종목코드 정확 일치, 아니면 이름 부분일치(이름 길이·이름순) | — | DB 읽기 |
| `fetch_key_accounts(corp_codes, bsns_year, reprt_code)` | `service.py:132-140` | `list[KeyAccountRow]`, 키 없으면 `[]` | DART 예외 | DART 1회(저장은 호출자) |
| `get_financials(corp_code, bsns_year, reprt_code=ANNUAL, allow_fetch=True, miss_ttl=None) -> Financials \| None` | `service.py:142-175` | 캐시 → (허용 시) DART CFS/OFS | DART 예외, `CallBudgetExhausted` | DART 0~2회, `save_statements`/`record_miss` |
| `load_history(corp_code, end_year, years=5, allow_fetch=True) -> list[Financials]` | `service.py:177-198` | 연도 오름차순, **빠진 해는 없음**, 단위 의심 표시 | 위와 같음 | 해마다 `get_financials` |
| `ensure_company(corp_code, allow_fetch=True) -> Company \| None` | `service.py:224-237` | 캐시 → DART | DART 예외 | DART 0~1회, DB 쓰기 |
| `run(corp, end_year, years=5, allow_fetch=True) -> Checkup \| None` | `service.py:243-281` | 이력이 비면 None | 위 전부 | 위 전부 |
| `self_comparison(result, prior, sector) -> dict[str, SelfDelta]` | `service.py:283-307` | ⊘·대체값 제외 | — | — |
| `peer_comparison(company, result, bsns_year) -> dict[str, PeerStat]` | `service.py:313-372` | 업종 → 부족분만 시장 전체 | — | DB 읽기 |
| `backfill_metric_values(bsns_year, batch=300) -> int` | `service.py:410-445` | 값이 하나라도 저장된 회사 수 | — | DB 쓰기(`save_metric_values`) |
| `run_sync(coro)` | `service.py:477-478` | `asyncio.run` 래퍼 | 실행 중인 루프 안에선 `RuntimeError` | — |

모듈 함수 `_neighbours`(`service.py:448-456`), `_comparable`(`service.py:459-471`)은 내부용이다.

## 3. 데이터 흐름 명세

### 호출자 (Grep `CheckupService(`, `.run(`)

`cli.py`(sync·checkup·watch·bot·backfill·budget), `api/app.py:80,235`, `app.py:82,392`(Streamlit, `asyncio.run`), `mcp/live.py:146,251`,
`alerts/bot.py:172`, `collect.py:130,250`(수집, `call_limit` 사용), `site/build.py:85,105`(`allow_fetch=False`).

### `run` 한 번의 흐름

```mermaid
sequenceDiagram
  participant U as 호출자
  participant S as CheckupService
  participant C as Cache
  participant D as DartClient(새 인스턴스)
  participant E as engine / redflags / peers
  U->>S: run(corp, end_year, years)
  S->>C: get_statements(end_year) → had_cache
  loop year = max(2015, end_year−years+1) .. end_year
    S->>C: get_statements(year)
    alt 캐시 있음
      C-->>S: RawStatements → normalize_statements
    else 없음 && allow_fetch && 키 있음
      loop fs_div in CFS, OFS (빈 응답 기록이 TTL 안이면 건너뜀)
        S->>D: fetch_statements
        D-->>S: RawStatements | None
        S->>C: save_statements | record_miss
      end
    end
  end
  S->>C: 범위 밖 앞 2해·뒤 2해 (캐시만)
  S->>S: mark_unit_suspects → history (빠진 해 제외)
  S->>S: latest = history[-1]; prior = comparison_base(latest, 그 전 해)
  S->>C: get_company / (없으면) D.fetch_company
  S->>E: sector_for → checkup(latest, prior, sector)
  S->>E: detect_red_flags(history, sector, market)
  S->>C: peer_metric_values (없으면 원본으로 계산)
  S->>E: checkup(prior) → self_delta
  S-->>U: Checkup
```

- **연도 로직**: 사업연도 범위는 `[max(2015, end_year − years + 1), end_year]`(DART 전체 재무제표는 2015년부터). `latest` 는 `history[-1]` 이라
  `end_year` 보고서가 없으면 그보다 이른 해가 결과가 된다(아래 소견). 작년은 `latest.bsns_year − 1` 로 골라 `comparison_base` 에 넘긴다 —
  올해 보고서에 전기 열이 있으면 그것이 이긴다.
- **단위**: 금액은 원(일부 외화 공시 기업은 그 통화). 대조군 금액 지표는 원화끼리만(`_comparable`, `service.py:471`).
- **None 의미**: `get_financials` None = 캐시 없음 + (받을 수 없음 또는 CFS·OFS 모두 빈 응답). `run` None = 범위 안 어느 해도 없음.
- **대조군**: 업종 묶음(KSIC 앞 2자리, `peer_group_for`)의 상장사가 `MIN_PEERS`(5) 이상이면 업종 분포, 채우지 못한 지표만 시장 전체(그해 재무가 있는
  상장사)로. 값은 미리 계산된 `metric_values` 표가 하나라도 있으면 그것, 없으면 원본을 정규화해 **각 회사의 자기 업종으로** `checkup` 한 값.
  ⊘·대체값·외화 금액은 넣지 않는다.
- **작년 대비**: `checkup(prior, sector=같은 업종)` 의 값과 견준다. ⊘·대체값 지표는 건너뛴다.

## 4. 제어 흐름과 예외 경로

| 상황 | 처리 | 사용자가 보는 것 |
|---|---|---|
| 키 없음 | `_client()` None → 캐시만 | CLI 는 공개 사이트 경로로(`cli.py:122-123`), API·Streamlit 은 캐시에 없으면 "재무제표가 없습니다". |
| `call_limit` 소진 | `_record_call` 이 `CallBudgetExhausted` — DartClient 안에서 요청 전에 올라옴(재시도 안 함) | `collect` 가 `budget` 으로 멈추고 받은 것은 캐시에 남음. |
| 호출 기록 DB 실패 | DEBUG 로그로 삼킴(`service.py:83-86`) | 조회는 계속, `cli budget` 이 적게 셈. |
| DART 020 | `RateLimitExceeded` 그대로 전파 | CLI "DART 오류: [020]…", API 는 핸들러에 따름. |
| CFS·OFS 모두 013 | 두 구분 모두 `record_miss`, None | ⚫/"찾지 못했습니다". TTL(평시 30일, 시즌 3일) 동안 다시 묻지 않는다. |
| 네트워크 실패 | 재시도 소진 후 httpx 예외 전파 | CLI 트레이스백. |
| 기업개황 없음 | company None → 업종 GENERAL, 대조군 없음, 규정 안내 없음 | 화면에 대조군이 빈다. |

## 5. 불변식과 가정

- 날짜는 KST(`kst_today`, `today_key`) — 호출량 집계와 빈 응답 TTL 이 한국 날짜로 돈다(CLAUDE.md, 76d1b7d).
- **DuckDB 단일 writer**: 서비스는 `Cache` 하나를 받아 쓴다. 쓰기(`save_statements`·`record_miss`·`record_dart_call`·`save_metric_values`)가
  여러 경로에서 일어나므로 같은 DB 를 두 프로세스가 열면 `CacheLocked` — 이는 `storage` 의 의도된 설계(프로세스 전역 RLock 포함)다.
- `call_limit` 는 요청을 **보내기 전에** 집행된다 — 예산을 넘는 요청은 DART 에 가지 않는다.
- 대조군·작년 대비에는 ⊘·대체값이 섞이지 않는다(`_comparable`, `self_comparison`).
- 인증키는 서비스 어디에서도 다루지 않는다(클라이언트에 설정을 넘길 뿐).

## 6. 리뷰 소견

**[Medium] 호출마다 새 `DartClient` — 동시 요청 사이에 최소 대기·직렬화가 공유되지 않는다** — `service.py:70-73`, `service.py:160-165`, `service.py:230-234`.
`get_financials`·`ensure_company`·`ensure_corp_codes`·`fetch_key_accounts` 가 각자 새 클라이언트(새 `asyncio.Lock`, 새 연결 풀)를 만든다.
FastAPI 핸들러는 `service.run` 을 그대로 await 하므로(`api/app.py:235`) 동시 요청 N 개가 DART 를 병렬로 부른다. `dart_min_delay`(0.3초)는
한 클라이언트 안에서만 지켜진다. 한 `run` 안에서도 5개 연도마다 클라이언트를 새로 만들어 TCP·TLS 연결을 다시 맺는다.
제안: 서비스가 `DartClient` 하나를 지연 생성해 재사용하고(`aclose` 는 서비스 종료 시), 또는 `dart/client.py` 에 프로세스 전역 스로틀을 둔다
(`dart/client.py` 리뷰 같은 소견). 수집기처럼 순차 호출만 하는 경로에는 영향이 없다.

**[Medium] 빠진 해가 있는 이력을 그대로 넘겨 "연속" 위험 신호가 틀릴 수 있다** — `service.py:192-198`, `service.py:274-276`.
`load_history` 는 못 받은 해를 빼고 원소만 이어 붙인다. `detect_red_flags` 는 원소를 연속 연도로 가정한다(`metrics/redflags.py` 리뷰). 고치는 곳은 redflags 쪽이
자연스럽지만, 서비스가 "이력에 구멍이 있다" 는 사실을 `Checkup` 에 싣지 않는 것도 원인이다. 최소한 redflags 의 streak 가 연도 차이를 보게 하는 수정과 함께
회귀 테스트를 `test_service.py` 에 둔다(캐시에 2020·2022·2023 만 넣고 신호 문구 확인).

**[Low] 요청한 연도가 없으면 더 이른 해의 결과를 조용히 돌려준다** — `service.py:257`, `cli.py:135-148`, `api/app.py:234-240`.
`latest = history[-1]` 이라 `end_year` 보고서가 아직 없으면 그 전 해로 진단한다. 제목에 실제 연도가 찍히긴 하지만(CLI `cli.py:142`), API 는
`end_year` 를 요청했던 사실과 다른 해를 404 없이 준다. `site cards` 는 이를 직접 확인한다(`cli.py:760`). `Checkup` 에 `requested_year` 를 싣거나,
호출자가 고를 수 있게 `strict` 인자를 둘 것을 권한다.

**[Low] `Checkup.from_cache_only` 는 아무도 읽지 않고, 값도 이름과 다르다** — `service.py:49-50`, `service.py:250`, `service.py:278`.
`src/` 에서 이 필드를 읽는 곳이 없다(Grep). 값은 "`end_year` 보고서가 호출 전에 캐시에 있었나" 라서, 다른 해를 DART 에서 받았어도 True,
`end_year` 가 빈 응답으로 기록돼 호출이 없었어도 False 다. 지우거나 `calls_made` 의 전후 차이로 정확히 계산한다.

**[Low] 미리 계산된 대조군 값이 "일부만" 있어도 그것만 쓴다** — `service.py:389-391`. `peer_metric_values` 가 비어 있지 않으면 원본 계산으로
보충하지 않는다. backfill 이후 새로 수집된 회사는 다음 backfill 전까지 대조군에서 빠진다(표본 크기는 `PeerStat.sample_size` 로 보이므로 거짓은 아니다).
`site build` 처럼 대량 경로는 문제가 없고, 운영 문서에 "수집 뒤 backfill" 순서를 적어 두면 충분하다.

**[Low] `backfill_metric_values` docstring 이 현재 동작과 어긋난다** — `service.py:413-414`. "전년 재무를 안 넘기면 성장성이 통째로 빠진다" 고
하지만, 지금은 `checkup` 이 올해 보고서의 전기 열(`comparative`)을 먼저 쓰므로 전년 보고서 없이도 성장성이 나온다(테스트
`test_backfill_growth_needs_no_previous_report_when_the_prior_column_exists`). 전년 보고서는 전기 열이 없는 보고서를 위한 보충이라고 고쳐 적는다.

**[Info] `get_financials` 의 `reprt_code` 인자** — `service.py:146`. 분기 보고서를 넘기면 석 달 손익이 연간 경계값으로 판정된다(`dart/client.py` 리뷰).
지금 호출자는 모두 ANNUAL 이다(Grep: `collect.py:250`, `service.py:193`).

잘 된 점

- 호출 예산을 **요청 전에** 막는 훅 구조(`on_call` → `CallBudgetExhausted`)로, 예산 초과 요청이 DART 에 가지 않는다.
- 빈 응답 기록과 시즌별 TTL 로 "없던 회사가 4월 내내 ⚫" 와 "매일 같은 빈 요청" 사이의 균형을 잡았다.
- 대조군 회사를 **각자의 업종**으로 재서 증권사 ⊘ 값이 보험사 대조군에 섞이지 않게 했다(`service.py:401-405`) — 근거가 주석에 있다.
- 단위 판정에 필요한 앞뒤 해를 캐시에서만 읽어 호출 예산을 쓰지 않는다.
- 값이 하나도 없어도 `save_metric_values` 를 불러 지난 계산의 행을 지운다(`service.py:441-442`) — 단위 의심 연도가 대조군에 남지 않는다.

## 7. 테스트 현황

- `tests/test_service.py`(35개): 캐시 우선·`allow_fetch=False`·두 번째 호출 오프라인·빈 응답 재요청 안 함, 검색 3종, `run`(성장성·전기 열 우선·없음·2015 하한·키 없음),
  corp_code TTL, 대조군(표본 부족·충분·비상장 제외·시장 폴백·2자리 묶음·기업개황 없음·미리 계산 표·backfill 없이·시장 상한 없음·⊘ 제외·64 지주 판정),
  backfill(성장성 포함·금융원가 대체값 제외), 작년 대비(⊘·대체값 제외), 규정 안내의 시장.
- `tests/test_collect.py`(예산·020·빈 응답 TTL·시즌), `tests/test_units.py`(단위 의심), `tests/test_bot.py`, `tests/test_presentation.py`, `tests/test_site.py` 가 서비스를 쓴다.
- 빈 곳: 동시 `run` 호출의 DART 호출 간격, 빠진 해가 있는 이력의 위험 신호, `end_year` 보고서가 없을 때의 결과 연도, `run_sync` 는 테스트가 없다.
