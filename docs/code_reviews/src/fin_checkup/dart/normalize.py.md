# `src/fin_checkup/dart/normalize.py` 리뷰

기준 커밋: c28fe7f (2026-12-07)

## 1. 역할

DART 전체 재무제표(`fnlttSinglAcntAll`)의 계정 줄(`RawStatements.lines`)에서 지표 계산에 필요한 계정 17개 남짓을 골라
`Financials` 로 만든다. 회사마다 다른 표기를 흡수하는 규칙(표준 태그 → 한글 계정명, 공백·로마 숫자 머리·주석 번호 무시)과,
업종·공시 관행 때문에 생긴 예외 규칙(보험수익, 창출된 현금, 이자 지급, 설비투자 종류별 합, 매출채권 합계 줄)을 담는다.
같은 보고서의 전기 열로 작년 `Financials`(`comparative`)도 함께 만든다.

일부러 하지 않는 것:

- **못 찾은 값을 0 으로 채우지 않는다**(`normalize.py:3-5`). 후보가 없으면 None.
- 단위 오류(×1000)를 고치지 않는다 — 앞뒤 해 보고서가 필요해 `service`·`metrics.units` 가 단다.
- 업종을 판정하지 않는다. 판정 근거(`customer_fund_liabilities`)만 모은다.
- 분기 누적 금액을 다루지 않는다(호출자가 사업보고서만 넘긴다 — `dart/client.py` 리뷰 참고).

## 2. 공개 인터페이스

### 상수·명세

| 이름 | 위치 | 설명 |
|---|---|---|
| `BS`, `INCOME`(`IS`+`CIS`), `CF` | `normalize.py:24-26` | 재무제표 구분 집합. |
| `FieldSpec(name, sections, account_ids=(), account_names=(), absolute=False, aliases=())` | `normalize.py:29-39` | 한 필드를 찾는 방법. 후보는 우선순위 순. `aliases` 는 쓰이지 않는다. |
| `REVENUE`, `INSURANCE_REVENUE(_ID/_NAME)` | `normalize.py:43-60` | 매출 후보, 보험수익(맨 끝 후보). |
| `OPERATING_CASH_FLOW` | `normalize.py:62-75` | |
| `PROFIT_TO_OWNERS_ID`, `PROFIT_TO_NONCONTROLLING_ID` | `normalize.py:80-81` | 순이익 합계 줄이 없을 때 더하는 두 태그. |
| `INTEREST_REVENUE_IDS` | `normalize.py:84-87` | 이자수익 태그(보험 부문 거르기). |
| `FIELD_SPECS` | `normalize.py:90-180` | 일반 규칙으로 찾는 필드: total_assets, total_liabilities, total_equity, owners_equity, current_assets, current_liabilities, inventories, capital_stock, revenue(뒤에서 덮어씀), operating_income, net_income, interest_expense(단독 계정만, 절댓값), operating_cash_flow(뒤에서 덮어씀). |
| `CUSTOMER_FUND_SPECS` | `normalize.py:185-200` | 예수부채·보험계약부채·투자계약부채. |
| `PPE_PURCHASE_ID`, `PPE_TOTAL_NAMES`, `PPE_CLASS_IDS`, `PPE_CLASS_NAMES` | `normalize.py:204-224` | 설비투자 합계·종류별 규칙. |
| `TRADE_RECEIVABLES`, `TRADE_AND_OTHER_RECEIVABLES` | `normalize.py:234-257` | 순수 매출채권 → 합계 줄. |
| `FINANCE_COSTS` | `normalize.py:264-269` | 이자비용 마지막 대체값(절댓값). |
| `INTEREST_PAID_IDS`, `INTEREST_PAID_NAMES` | `normalize.py:272-283` | 현금흐름표 이자 지급. |

### 함수

| 함수 | 위치 | 입력 → 출력 |
|---|---|---|
| `normalize_statements(raw)` | `normalize.py:500-505` | `RawStatements` → `Financials`(전기 열이 있으면 `comparative` 포함). 순수 함수, 예외 없음(정상 입력). |
| `_normalize(raw)` | `normalize.py:508-527` | 한 열(당기)만 정규화. |
| `_find(lines, spec)` | `normalize.py:307-326` | 일반 규칙 탐색 → float \| None. |
| `_revenue`, `_net_income`, `_operating_cash_flow`, `_trade_receivables`, `_capex`, `_interest_paid`, `_interest_expense`, `_customer_fund_liabilities`, `_currency_of`, `_prior_column` | `normalize.py:329-497` | 필드별 예외 규칙(아래). |

모든 함수는 부작용이 없다(I/O·전역 상태 없음).

## 3. 데이터 흐름 명세

### 호출자

`normalize_statements` 는 `service.py` 에서만 부른다(Grep): 캐시 적중(`service.py:156`), 새로 받은 보고서(`service.py:174`),
단위 판정용 앞뒤 해(`service.py:206`), 대조군·백필의 이웃 해(`service.py:452,455`). 입력은 항상 사업보고서(ANNUAL)다.

### 변환 단계

```mermaid
flowchart TD
  RAW[RawStatements.lines] --> P{"전기 열(frmtrm)이<br/>하나라도 있나"}
  P -- 예 --> PC["_prior_column: thstrm ← frmtrm,<br/>bsns_year − 1"]
  P -- 아니오 --> NC[comparative = None]
  RAW --> N[_normalize 당기]
  PC --> N2[_normalize 전기]
  N --> F[Financials]
  N2 --> F
  subgraph _normalize
    A[FIELD_SPECS 마다 _find] --> B[revenue ← _revenue]
    B --> C[net_income ← _net_income 합계 또는 지배+비지배]
    C --> D[operating_cash_flow ← '창출' 줄 뒤로]
    D --> E[interest_expense ← 손익 단독 → CF 이자 지급 → 금융원가]
    E --> G[trade_receivables ← 순수 → 합계 줄]
    G --> H[capex ← 합계 → 종류별 합 → 유·무형 합계]
    H --> I[customer_fund_liabilities ← 세 줄 절댓값 합]
    I --> J[currency ← 줄 통화 최빈값]
  end
```

#### `_find` (`normalize.py:307-326`)

1. `spec.sections` 의 줄 중 `thstrm_amount` 가 있는 것만 후보.
2. `account_id`(공백 제거)와 `account_nm`(`_name_key`: 공백·로마 숫자 머리 `Ⅰ.`/`IV.`·끝 주석 `(주7)`·끝 마침표 제거)으로 각각
   **처음 나온 줄의 값**을 사전에 넣는다(`setdefault`).
3. 명세 순서대로 id 후보 → 이름 후보를 찾아 값 목록을 만든다.
4. 0 이 아닌 첫 값, 없으면 첫 값(전부 0 이면 0). `absolute` 면 절댓값.

아라비아 숫자 머리(`1. 매출액`)는 떼지 않는다 — 'Ⅰ. 영업수익' 아래 내역일 수 있어서(`normalize.py:290-292`).

#### 필드별 예외

- **매출(`_revenue`, `normalize.py:355-383`)**: 손익 줄 중 이자수익(태그 또는 이름 '이자수익')의 최댓값을 구하고, 그보다 작은
  보험수익 줄은 후보에서 뺀다(은행·금융지주의 보험 부문). 일반 매출 후보가 0 이 아니면 그것, 없거나 0 이면 보험수익. 단위: 원.
- **순이익(`_net_income`, `normalize.py:329-341`)**: 합계 줄이 없으면 지배기업 귀속 + 비지배 귀속 — **두 줄이 다 있을 때만**.
- **영업활동현금흐름(`_operating_cash_flow`, `normalize.py:344-348`)**: 이름에 '창출' 이 든 줄(이자·법인세 전 소계)은 다른 후보가 없을 때만.
- **이자비용(`_interest_expense`, `normalize.py:463-477`)**: 손익 단독 계정(`INCOME_STATEMENT`) → 현금흐름표 이자 지급 합(>0 일 때만,
  `CASH_FLOW`) → 금융원가(`FINANCE_COSTS`, 대체값). 지급 0 은 무차입의 증거가 아니라 다음으로 내려간다.
  - `_interest_paid`(`normalize.py:444-460`): 신종·혼성자본 이름은 제외, 표준 태그는 **태그별 첫 줄 절댓값을 합산**(영업·투자·재무),
    없으면 앞 번호를 뗀 이름이 `INTEREST_PAID_NAMES` 와 완전일치하는 첫 줄.
- **매출채권(`_trade_receivables`, `normalize.py:386-401`)**: BS 줄 중 비유동(id 에 `Noncurrent`/`LongTerm`, 이름에 '장기'/'비유동')을 뺀 뒤
  순수 매출채권(`TRADE`) → 이름에 '매출채권' 이 든 합계 줄(`TRADE_AND_OTHER`).
- **설비투자(`_capex`, `normalize.py:404-441`)**: CF 줄을 앞 번호 제거 이름으로 분류. '처분' 포함·'사용권' 시작은 제외.
  '무형' 이 든 줄은 '유' 로 시작하고 '취득'/'증가' 가 있으면 유·무형 합계 후보. 합계 태그/이름 → `PPE`, 종류별 태그/이름 → 합산 `PPE_ITEMIZED`,
  둘 다 없으면 유·무형 합계 `PPE_AND_INTANGIBLE`. 모두 절댓값(양수 = 유출).
- **고객 돈 부채(`_customer_fund_liabilities`)**: 세 명세 각각 `_find` 후 절댓값 합, 하나도 없으면 None.
- **통화(`_currency_of`)**: 금액 있는 줄의 통화 최빈값, 없으면 KRW. 금액은 그 통화 단위 그대로다(환산하지 않는다).

#### 전기 열(`_prior_column`, `normalize.py:492-497`)

모든 줄의 `frmtrm_amount` 가 None 이면 None. 아니면 각 줄의 `thstrm_amount` 를 `frmtrm_amount` 로 바꾼 사본을 `bsns_year − 1` 로 만들어
같은 규칙으로 정규화한다. 사업보고서에서 BS 의 전기 열은 전기말, 손익·현금흐름의 전기 열은 전년 한 해다. `fs_div`·`reprt_code` 는 당기와 같다.

## 4. 제어 흐름과 예외 경로

예외를 올리지 않는다. 모든 "못 찾음" 은 None(+출처 None)이고, engine 이 그것을 ⚫ 로 바꾼다. `RawStatements` 는 이미 pydantic 검증을
거친 값이라 타입 오류 경로가 없다. 사용자에게 보이는 결과는 engine 의 ⚫ 와 비고(`MISSING_ACCOUNT_NOTE` 등)다.

## 5. 불변식과 가정

- 반환 `Financials` 의 금액은 None 이거나 공시값 그대로(또는 명세에 따라 절댓값)다 — 추정·보간이 없다.
- `interest_expense`, `capex`, `customer_fund_liabilities` 는 0 이상이다. `trade_receivables` 는 부호를 바꾸지 않는다.
- `*_source` 는 값이 None 일 때 None 이다.
- 줄의 순서는 DART 응답 순서이고, 같은 키가 둘이면 **앞 줄이 이긴다**(`setdefault`). 명세 간 우선순위는 문서 순서가 아니라 명세 순서다
  (`test_first_match_wins_by_priority_not_by_document_order`).
- 입력은 사업보고서다. Q 보고서를 넣으면 손익이 석 달 값이 되지만 이 모듈은 그것을 모른다.

## 6. 리뷰 소견

**[Low] 활동별 이자 지급 태그와 일반 태그(`ifrs-full_InterestPaid`)가 함께 있으면 합산된다** — `normalize.py:272-277`, `normalize.py:451-456`.
`by_id` 는 태그별 첫 줄을 모아 **전부 더한다**. 활동별 세 태그를 합하는 것은 의도이지만, 같은 금액을 활동별 태그 한 줄과 일반 태그 한 줄로
겹쳐 적은 회사가 있으면 이자비용이 두 배가 되어 이자보상배율이 절반으로 나온다(판정이 🟡/🔴 로 내려갈 수 있다). 그런 회사가 실제로
있는지는 이 리뷰에서 확인하지 못했다. 제안: 활동별 태그가 하나라도 있으면 일반 태그는 무시하고, 없을 때만 일반 태그를 쓴다. 회귀 테스트 한 건.

**[Low] `FieldSpec.aliases` 는 쓰이지 않는다** — `normalize.py:39`. 어떤 명세도 값을 주지 않고 `_find` 도 읽지 않는다. 지우거나
의도를 주석으로 남긴다(이름 후보 `account_names` 와 혼동된다).

**[Low] `FIELD_SPECS` 의 `REVENUE`·`OPERATING_CASH_FLOW` 는 계산 후 버려진다** — `normalize.py:151,178` vs `normalize.py:510,512`.
`_normalize` 가 두 값을 곧바로 덮어쓴다. 결과에는 영향이 없지만, 명세 목록만 읽은 사람은 매출이 일반 규칙으로 정해진다고 오해한다.
주석은 있으나(`normalize.py:150,177`) 목록에서 빼고 `_normalize` 에서만 다루는 편이 명확하다.

**[Low] `_interest_paid` 의 이름 경로는 '첫 줄' 만 본다** — `normalize.py:457-460`. 표준 태그가 없는 회사가 영업·재무 활동에 각각
'이자의 지급' 이름 줄을 적으면(같은 이름 두 줄) `setdefault` 로 앞 줄만 잡혀 이자가 작게 나온다(배율은 부풀려진다). 표준 태그 경로는
합산하는데 이름 경로는 하지 않는 비대칭이다. 실제 빈도는 확인하지 못했다. 이름 경로도 같은 이름 줄을 합할지, 아니면 의도적으로 한 줄만
보는지(중복 소계 위험) 주석으로 근거를 남길 것을 권한다.

**[Info] 종류별 설비투자 합산은 중복 줄을 거르지 않는다** — `normalize.py:431-438`. 같은 종류가 두 번(예: 소계와 내역) 적히면 둘 다 더해진다.
합계 줄과 종류별 줄이 함께 있으면 합계만 쓰는 규칙(`normalize.py:407-408`)이 대부분을 막아 주고, 실제 사례는 확인하지 못해 등급을 매기지 않는다.

잘 된 점

- 모든 예외 규칙에 실데이터 근거(회사명·연도·건수)가 주석으로 붙어 있어 규칙을 고칠 때 무엇이 깨지는지 알 수 있다
  (예: 한화생명 2023 '영업수익' 0 머리 줄, 금융지주 보험 부문 매출, 인팩 '창출된 현금').
- 출처(`*_source`)를 남겨 engine 이 대체값을 판정하지 않을 수 있게 한다 — "값은 보이되 판정은 보류" 원칙을 데이터에 실었다.
- 간접법 조정 항목('이자비용 조정', '처분이익 조정')이 완전일치 규칙 때문에 걸리지 않게 설계했다(`normalize.py:205-206`, `normalize.py:278-279`).
- 전기 열로 `comparative` 를 만들어 재작성·연결/개별 전환이 성장률을 왜곡하지 않게 했다.

## 7. 테스트 현황

- `tests/test_normalize.py`(54개)가 거의 모든 규칙을 덮는다: 표준 태그/한글명/공백·접미사, 매출채권 순수·합계·비유동·기타채권,
  설비투자(부호·합계·종류별 합·합계 태그 단 종류 줄·사용권·유무형 합계·우선순위·없음), 이자(단독·출처·현금흐름 우선·활동별 합산·
  신종자본·번호 이름·간접법 조정·지급 0·금융원가·없음), 구분 섹션, 통화 다수결, 보험수익 4종, 0 머리 줄, 로마 숫자·주석,
  아라비아 번호, 연결 순이익 이름, 지배+비지배 합, '창출' 줄, 전기 열, 고객 돈 부채, 지배기업 소유주지분.
- `tests/test_metrics.py` 가 `normalize_statements` 결과를 engine 에 넣는 통합 경로를 일부 본다(삼성전자 회귀).
- 빈 곳: 활동별 + 일반 이자 지급 태그 동시 존재, 같은 이름의 이자 지급 줄 두 개, 종류별 설비투자 중복 줄은 테스트가 없다.
