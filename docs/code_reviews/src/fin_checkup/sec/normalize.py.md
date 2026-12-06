# `src/fin_checkup/sec/normalize.py` 리뷰

기준 커밋: c28fe7f (2026-12-07)

## 1. 역할

SEC companyfacts(XBRL us-gaap 태그별 값 목록)에서 한 회계연도의 연간 값을 골라 DART 와 같은 `Financials` 로 만든다.
두 가지 함정을 다룬다(`normalize.py:3-10`): 한 10-K 에 전년도 값이 함께 들어 있으므로 `fy` 가 아니라 **결산일(`end`)** 로 고르고,
손익·현금흐름에 섞인 분기 값은 **기간 300일 이상**만 연간으로 인정한다. 이자비용 대체 순서는 DART 와 같게 맞췄다.

일부러 하지 않는 것:

- `capital_stock` 을 채우지 않는다 — 한국 상법의 자본잠식률을 US-GAAP `CommonStockValue` 로 흉내 내면 미국 기업에 엉뚱한 딱지가 붙는다(`normalize.py:105-107`).
- `comparative`·`owners_equity`·`customer_fund_liabilities` 를 채우지 않는다(SEC 경로는 업종을 SIC 로 가른다).
- 통화를 환산하지 않는다(USD 그대로).

## 2. 공개 인터페이스

| 이름 | 위치 | 설명 |
|---|---|---|
| `MIN_ANNUAL_DAYS = 300` | `normalize.py:29` | 연간으로 인정할 최소 기간(일). |
| `TagSpec(field, tags, is_flow, absolute=False)` | `normalize.py:32-40` | 필드별 태그 우선순위. |
| `TAG_SPECS` | `normalize.py:43-103` | 자산·부채·자본(`StockholdersEquity` → NCI 포함)·유동자산·유동부채·재고·매출채권(순수 → 합계)·매출(4태그)·영업이익·순이익(`NetIncomeLoss` → `ProfitLoss`)·이자비용(총액 3태그, 절댓값)·영업CF·설비투자(PP&E → 생산적 자산, 절댓값). |
| `INTEREST_PAID_TAG`, `NET_INTEREST_TAG` | `normalize.py:120,124` | 이자 대체값. |
| `CAPEX_TAG_SOURCE`, `RECEIVABLE_TAG_SOURCE` | `normalize.py:128-136` | 태그 → 출처 열거형. |
| `EARLY_JANUARY_CUTOFF_DAY = 7` | `normalize.py:145` | 1월 1~7일 결산은 전년도 회계연도. |
| `LIABILITIES_AND_EQUITY_TAG` 외 임시자본 태그 | `normalize.py:205-216` | 부채 역산용. |
| `latest_fiscal_year(facts) -> int \| None` | `normalize.py:244-258` | TAG_SPECS 태그들의 10-K 값 중 가장 늦은 결산일의 회계연도. 10-K 가 없으면 None. |
| `normalize_company_facts(facts, fiscal_year, cik="") -> Financials \| None` | `normalize.py:261-302` | 한 회계연도 → `Financials`(USD, ANNUAL, CFS). 값이 하나도 없으면 None. |

내부: `_parse_date`, `_is_annual_form`(form 이 "10-K" 로 시작 — 10-K/A·10-KT 포함), `_fiscal_year_of`, `_pick`, `_pick_tag`,
`_interest_expense`, `_derived_liabilities`. 모두 순수 함수다.

## 3. 데이터 흐름 명세

호출자: `sec/client.py:135,147,151`(Grep). 입력 `facts` 는 companyfacts JSON 원본.

```mermaid
flowchart TD
  F["facts['facts']['us-gaap'][tag]['units']['USD'] (list)"] --> P["_pick(units, FY, is_flow)"]
  P --> P1{form 이 10-K*?}
  P1 -- 아니오 --> X[버림]
  P1 -- 예 --> P2{"_fiscal_year_of(end) == FY?"}
  P2 -- 아니오 --> X
  P2 -- 예 --> P3{"is_flow 면 (end − start) ≥ 300일?"}
  P3 -- 아니오 --> X
  P3 -- 예 --> P4{val 이 숫자?}
  P4 -- 예 --> C[후보]
  C --> S["(filed, end) 정렬 후 마지막 = 가장 늦게 제출된 값"]
  S --> V[필드 값]
  V --> I["이자: 총액 → InterestPaidNet(≠0) → 순이자(<0 일 때 −값)"]
  V --> L["부채가 없으면: 부채및자본총계 − 자본(NCI 포함) − 임시자본"]
  I & L --> FIN["Financials(USD, ANNUAL, CFS, 출처)"]
```

- **회계연도**: 결산일의 연도, 단 1월 1~7일 결산(52/53주)은 전년. WMT 처럼 1월 31일 결산은 그해(예: 2024-01-31 → FY2024).
- **정정**: 같은 결산일 값이 여러 번 제출되면 `filed` 가 가장 늦은 것. 이후 연도 10-K 에 비교용으로 다시 실린 값도 후보이므로,
  결과적으로 **가장 최근에 제출된(재작성된) 값**이 쓰인다.
- **부호**: 이자비용·설비투자는 절댓값. 순이자(`InterestIncomeExpenseNet`)는 음수일 때만 `−net` 으로 쓰고 출처 `NET_INTEREST`(대체값).
  지급액 0 과 순이자 0 은 쓰지 않는다(`normalize.py:184-200`).
- **부채 역산**(`normalize.py:219-241`): NCI 포함 자본이 없고 `MinorityInterest` 가 0 이 아니면 추정하지 않는다(None → ⚫).
  임시자본은 합계 태그 우선, 없으면 두 부분 태그 합(없으면 0).
- **출처**: 매출채권·설비투자는 어떤 태그로 잡혔는지(`matched`)로 출처를 정한다.

## 4. 제어 흐름과 예외 경로

예외를 올리지 않는 것이 설계다: 날짜가 10자리 ISO 가 아니면 무시, `val` 이 숫자가 아니면 무시, 태그·단위가 없으면 None.
`us-gaap` 이 비었거나 모든 필드가 None 이면 None → `fetch_history` 가 그 해를 건너뛴다 → CLI 는 "10-K를 찾지 못했습니다" 또는 해가 빠진 이력.

## 5. 불변식과 가정

- 반환 값은 10-K 계열 양식에서만 온다(10-Q·8-K 무시).
- `capital_stock` 은 항상 None → `capital_impairment_rate` None → 부분 자본잠식 신호는 미국 기업에 뜨지 않는다.
- `owners_equity` 가 None 이므로 `impairment_equity` = `total_equity`(= `StockholdersEquity` 우선).
- `corp_code` 에는 CIK 가 들어간다(`normalize.py:291`).

## 6. 리뷰 소견

**[Medium] `total_equity` 의 정의가 DART 와 다르다 — 지배주주 몫 우선** — `normalize.py:47-51`.
SEC 는 `StockholdersEquity`(비지배지분 제외)를 먼저 잡고, DART 는 `ifrs-full_Equity`(자본총계, 비지배지분 포함)를 잡는다
(`dart/normalize.py:102-106`). 그래서 비지배지분이 큰 미국 기업은 같은 이름의 지표가 다른 분모로 계산된다:
부채비율 = `Liabilities ÷ StockholdersEquity`(부채는 NCI 를 포함하지 않으므로 대차가 맞지 않는다), 자기자본비율도 낮게 나온다.
ROE 는 반대로 SEC 쪽이 `NetIncomeLoss`(지배주주 귀속) ÷ 지배주주 자본으로 일관되다. 경계값 변경 제안이 아니라 **정의의 일관성** 문제다.
제안: 둘 중 하나를 고른다 — (a) SEC 도 NCI 포함 태그를 먼저 보고, 지배주주 몫은 `owners_equity` 로 따로 채워 ROE·자본잠식에 쓴다,
(b) 현재 선택을 유지하되 `cli us` 화면과 `docs/OPERATIONS.md` 에 "미국 기업의 자기자본은 지배주주 몫" 을 적는다.

**[Low] 이후 연도 10-K 의 재작성 값이 원래 값을 대체한다** — `normalize.py:174-176`. "정정 공시" 를 위한 정렬이지만, 일반 10-K 가 2~3년 전
손익을 비교용으로 다시 싣기 때문에 FY2022 값은 FY2024 10-K 의 재작성(중단영업 재분류 등)일 수 있다. DART 쪽은 같은 문제를
`comparative`(그해 보고서의 전기 열)로 다뤘다. 미국 경로의 작년 대비·성장률은 "두 해 모두 최신 재작성" 이라 오히려 일관되지만, 화면에 보이는
과거 값이 그해 10-K 원문과 다를 수 있다는 사실은 문서에 없다. `docs/OPERATIONS.md` 에 한 줄 남길 것을 권한다.

**[Low] `latest_fiscal_year` 가 모든 태그의 모든 10-K 값 결산일을 본다** — `normalize.py:250-258`. 10-K 안에 회계연도 말보다 뒤 날짜의
값(예: 후속 사건으로 적힌 시점 값)이 TAG_SPECS 태그로 들어오면 아직 10-K 가 없는 해가 "최신" 이 되어 `fetch_history` 가 빈 해를 끝으로 잡는다
(그해는 `normalize_company_facts` 가 None → 건너뜀이라 치명적이지 않다). 실제 사례는 확인하지 못했다. 흐름 태그(`is_flow`)는 기간 300일 이상만
보게 `_pick` 과 같은 조건을 쓰면 일관된다.

**[Info] `_pick` 은 `bool` 값도 숫자로 받는다** — `normalize.py:167`. `isinstance(True, int)` 가 참이라서다. companyfacts 에 bool 이
올 일은 없어 등급을 매기지 않는다.

잘 된 점

- 결산일 기준 선택·300일 규칙·1월 초 규칙이 각각 실제 기업(Apple FY2023 10-K, 52/53주 결산)으로 설명되어 있다.
- 이자 대체값의 방향(순이자 → 배율이 부풀려짐)을 근거 수치와 함께 적고 판정을 보류하게 한다(engine `NET_INTEREST_PROXY_NOTE` 와 짝).
- `Liabilities` 줄이 없는 회사(Walmart 등 650여 곳)의 부채를 항등식으로 살리되, 비지배지분 때문에 틀릴 수 있는 경우는 ⚫ 로 둔다.
- 임시자본 합계·부분 태그를 이중으로 빼지 않는다(`test_combined_temporary_equity_is_not_subtracted_twice`).

## 7. 테스트 현황

- `tests/test_sec.py`(정규화 관련 30여 개): 결산일 선택, 분기 제외, 시점 값의 start 불필요, 비10-K 무시, 10-K/A 허용, 재작성 시 최신 제출,
  태그 우선순위, 순이자 처리 4종, 총액 우선, 지급액 우선·0 통과, 1월 초 규칙, 출처 2종, 설비투자 부호, 부채 역산 4종,
  자본금 비움, 없는 해·빈 facts·비숫자 값, engine 통합(`test_metrics_engine_works_unchanged_on_us_data`), `latest_fiscal_year` 3종.
- 빈 곳: 비지배지분이 큰 회사에서 `total_equity` 가 어느 태그를 쓰는지(위 Medium)를 고정하는 테스트가 없다. 이후 연도 10-K 재작성 값이
  선택되는 경우도 의도로 고정돼 있지 않다.
