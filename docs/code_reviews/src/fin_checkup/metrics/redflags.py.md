# `src/fin_checkup/metrics/redflags.py` 리뷰

기준 커밋: c28fe7f (2026-12-07)

## 1. 역할

연도 오름차순 재무 이력에서 **재무제표만으로 확정되는 위험 신호** 4종을 찾는다: 완전자본잠식, 자본잠식률 50% 이상,
3년 이상 연속 영업손실, 흑자인데 영업현금 유출, 3년 이상 연속 이자보상배율 1 미만. 각 신호에 상장 시장의 관련 규정 안내를 붙인다.

일부러 하지 않는 것(`redflags.py:3-7`):

- 감사의견·CB/BW·최대주주 변동처럼 공시가 있어야 판정할 수 있는 것.
- 상장폐지·관리종목 "지정" 을 말하지 않는다. "이 요건에 해당하는 수치가 관측됐다" 까지다. `detail` 은 사실만, `reference` 는 교육용 규정 안내다.
- 코넥스·미국 기업에는 규정 안내를 붙이지 않는다(신호는 그대로).

## 2. 공개 인터페이스

| 이름 | 위치 | 설명 |
|---|---|---|
| `IMPAIRMENT_RATE_MIN = 50` | `redflags.py:20` | % |
| `LOSS_STREAK_MIN = 3` | `redflags.py:22` | 해 |
| `ZOMBIE_COVERAGE_MAX = 1`, `ZOMBIE_STREAK_MIN = 3` | `redflags.py:24-25` | 배, 해. `explain/redflags.py:41-44` 가 문장에 그대로 옮긴다. |
| `REFERENCES: dict[str, dict[Market, str]]` | `redflags.py:42-73` | 신호 키 → KOSPI/KOSDAQ → 규정 문장(2026-12-06 원문 대조, 출처 주석 `redflags.py:32-41`). |
| `reference_for(key, market) -> str` | `redflags.py:76-78` | 해당 없으면 `""`. |
| `RedFlag(key, label, detail, reference="")` | `redflags.py:81-88` | frozen dataclass. |
| `detect_red_flags(history, sector=GENERAL, market=None) -> list[RedFlag]` | `redflags.py:91-187` | 순수 함수. 입력 순서와 무관(내부에서 정렬). |
| `_trailing_loss_streak`, `_trailing_zombie_streak` | `redflags.py:190-218` | 최신 해부터 거꾸로 센다. 단위 의심 해에서 끊긴다. |

## 3. 데이터 흐름 명세

호출자(Grep): `service.run`(`service.py:274-276`, `market=company.market`), `cli.cmd_us`(`cli.py:318`, market 없음). 결과는
`Checkup.red_flags` → CLI `_print_checkup`(`cli.py:259-264`), API `CheckupOut`, 사이트 페이지, `explain.redflags` 로 간다.

```mermaid
flowchart TD
  H[history: list Financials] --> O[bsns_year 로 정렬, latest = 마지막]
  O --> U{latest.unit_suspect?}
  U -- 예 --> E[빈 목록]
  U -- 아니오 --> I{"impairment_equity ≤ 0?<br/>(지배주주 지분, 없으면 자본총계)"}
  I -- 예 --> F1[완전자본잠식]
  I -- 아니오 --> I2{"capital_impairment_rate ≥ 50?"}
  I2 -- 예 --> F2[자본잠식률 50% 이상]
  O --> L["_trailing_loss_streak ≥ 3"] --> F3[N년 연속 영업손실]
  O --> C{"sector ≠ BANKING && 순이익 > 0 && 영업CF < 0"} --> F4[흑자인데 영업현금 유출]
  O --> Z{"금융업 아님 && _trailing_zombie_streak ≥ 3"} --> F5[N년 연속 이자보상배율 1 미만]
```

- 자본잠식 판정은 **최신 해 한 해**만 본다. 금액은 `format_money(…, latest.currency, compact=False)` — 공시 통화(원/달러)로 적는다.
- 연속 영업손실: 최신 해부터 `operating_income < 0` 인 **목록 원소**를 센다. None·0 이상·단위 의심이면 멈춘다.
- 좀비: 최신 해부터 `영업이익 ÷ 이자비용 < 1` 인 원소를 센다. 영업이익·이자 None, 이자 0, 대체값 출처(금융원가·순이자), 단위 의심이면 멈춘다.
  금융업(`Sector.is_financial` = FINANCIAL·BANKING)은 아예 세지 않는다.
- 흑자인데 현금 유출: BANKING 만 제외 — 보험·카드·캐피탈(FINANCIAL)은 판정한다(engine `BANK_CASH_FLOW_REASON` 과 같은 근거).

## 4. 제어 흐름과 예외 경로

예외 없음. 빈 이력 → 빈 목록, 최신 해 단위 의심 → 빈 목록(`redflags.py:108-110`). 값이 없으면 그 신호는 조용히 나오지 않는다(⚫ 같은 "판정 불가"
표시는 없다 — 신호 목록은 "관측된 사실" 만 담는다).

## 5. 불변식과 가정

- 신호 문장에 권유·전망이 없다(`test_flags_state_facts_without_recommendation`).
- `reference` 는 상장 시장이 KOSPI·KOSDAQ 일 때만 채워진다.
- **이력의 이웃 원소는 이웃 연도라고 가정한다**(아래 첫 Medium 소견의 전제 — 코드는 이를 확인하지 않는다).
- 자본잠식은 거래소 기준(비지배지분 제외)이며 그 줄이 없으면 자본총계다(`redflags.py:116-121`).

## 6. 리뷰 소견

**[Medium] 연속 기록이 연도의 연속을 확인하지 않는다 — 빠진 해를 건너뛰고 "연속" 이라 적는다** — `redflags.py:190-218`, `redflags.py:151`, `redflags.py:182`.
두 streak 함수는 정렬된 목록의 **원소**를 거꾸로 셀 뿐 `bsns_year` 가 1씩 줄어드는지 보지 않는다. 그런데 이력에는 구멍이 생긴다:
`service.load_history` 는 못 받은 해를 그냥 빼고(`service.py:192-195`), SEC `fetch_history` 도 값이 없는 해를 건너뛴다(`sec/client.py:150-153`).
예: 2020·2022·2023·2024 년만 있고 모두 영업손실이면 결과는 "4년 연속 영업손실 — 2020~2024년 영업이익이 연속 음수다" 다. 실제로는 2021년을
모른다. 코스닥 규정 안내(5사업연도 연속 영업손실, `redflags.py:68-71`)와 함께 나가므로 오해의 무게가 크다. 제안: 루프에서 직전 원소와
`bsns_year` 차이가 1 이 아니면 멈춘다(데이터 없는 해에서 끊는 것은 단위 의심 해에서 끊는 기존 규칙과 같은 원칙). 회귀 테스트 두 건(손실·좀비).

**[Medium] 미국 기업의 음수 자본에 "완전자본잠식" 이라는 한국 제도 용어가 붙는다** — `redflags.py:121-132`, `cli.py:318`.
SEC 정규화는 한국 상법 개념이 미국 기업에 엉뚱한 딱지를 붙이지 않게 `capital_stock` 을 일부러 비웠다(`sec/normalize.py:105-107`) — 그래서
부분 자본잠식은 뜨지 않는다. 그러나 완전자본잠식 분기는 `impairment_equity ≤ 0` 만 보므로, 자사주 매입으로 `StockholdersEquity` 가 음수인
미국 기업(흔한 경우다)에 "완전자본잠식" 신호가 뜬다. detail 문장("자기자본이 −X달러로 0 이하다")은 사실이지만 label 이 한국 상장규정의
상장폐지 사유 용어다. 제안: `market is None and latest.currency != "KRW"` 처럼 한국 상장사가 아닐 때는 label 을 "자기자본 0 이하" 로 바꾸거나
신호 키를 따로 둔다. engine 의 부채비율 override 비고("자본잠식 상태", `engine.py:241-242`)도 같은 문제를 갖는다.

**[Low] 코스닥 연속 영업손실 규정은 별도재무제표 기준인데, 셈은 연결 우선 수치로 한다** — `redflags.py:68-71`, `redflags.py:190-199`.
안내 문장이 "별도재무제표 기준·지주회사는 연결" 을 밝히고 있어 거짓은 아니다. 다만 신호의 숫자는 `service.get_financials` 의 CFS 우선 값이라
연결은 적자, 별도는 흑자인 회사에선 신호와 규정이 다른 대상을 가리킨다. detail 에 "연결재무제표 기준" 처럼 수치의 기준을 적으면 충분하다.

**[Info] 자본잠식 판정은 최신 해만, 연속 신호는 여러 해** — 의도대로다. 최신 해가 ⚫(단위 의심)이면 전 신호가 빠지는 것도 의도(`redflags.py:108-110`)다.

잘 된 점

- 규정 문장을 시장별로 나누고 조문을 "호까지 확인한 것만" 적는다는 원칙과 출처 URL 을 남겼다(`redflags.py:32-41`).
- 대체값 이자(금융원가·순이자)로는 좀비 신호를 내지 않는다(`redflags.py:210-213`) — engine 의 ⚪ 규칙과 일관.
- 은행·증권의 영업현금 유출을 신호에서 빼면서 보험·카드는 남긴 근거가 engine 상수와 같은 출처다.
- 경계값을 상수로 빼 해설 모듈이 같은 숫자를 쓴다.

## 7. 테스트 현황

- `tests/test_redflags.py`(28개): 빈 이력, 건강한 회사, 완전·부분 자본잠식(지배주주 지분·폴백 포함), 자본금 없으면 침묵, 연속 손실 3·2년,
  "끝에서부터" 연속, 흑자+현금 유출, 좀비(무차입 해·금융원가·순이자·현금흐름 이자), 입력 순서 무관, 권유 없음, 공시 통화, 시장별 규정 안내 6종.
- `tests/test_sector.py`(금융업 좀비 제외·은행 현금 유출 제외), `tests/test_units.py`(단위 의심 해에서 끊김), `tests/test_service.py`
  (`test_red_flag_reference_follows_the_company_market`), `tests/test_explain_redflags.py`, `tests/test_site_glance.py`.
- 빈 곳: **연도가 빠진 이력**(위 Medium)과 미국 기업 음수 자본의 label 은 테스트가 없다.
