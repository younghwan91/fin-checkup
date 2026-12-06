# `src/fin_checkup/models.py` 리뷰

기준 커밋: c28fe7f (2026-12-07)

## 1. 역할

DART 원본 응답과 정규화 결과를 담는 **데이터 모델과 열거형**을 정의한다. 계산 로직은 두 개의 파생 속성
(`free_cash_flow`, `capital_impairment_rate`)과 출처 열거형의 표시용 속성뿐이다.

일부러 하지 않는 것:

- 값을 채우지 않는다. `Financials` 의 금액 필드는 전부 `float | None` 이고 기본값이 None 이다 — "공시에서 못 찾음" 을
  0 과 구분하는 것이 이 모델의 존재 이유다(`models.py:222-226`).
- 지표·신호를 모른다. 신호 판정은 `metrics.engine`, 정규화는 `dart.normalize`/`sec.normalize` 몫이다.
- 통화 변환을 하지 않는다. `currency` 는 표시 단위를 알려 줄 뿐이다(`models.py:232-233`).

## 2. 공개 인터페이스

### 열거형·상수

| 이름 | 위치 | 값/의미 |
|---|---|---|
| `ReportCode(str, Enum)` | `models.py:8-23` | `Q1=11013`, `HALF=11012`, `Q3=11014`, `ANNUAL=11011`. `label` → '1분기보고서' 등. |
| `FsDiv` | `models.py:26-30` | `CFS`(연결) / `OFS`(개별). |
| `SjDiv` | `models.py:33-40` | BS/IS/CIS/CF/SCE. 정의만 있고 정규화는 문자열(`"BS"` 등)로 비교한다(`dart/normalize.py:24-26`). |
| `Market` | `models.py:43-47` | KOSPI/KOSDAQ/KONEX/OTHER. |
| `CORP_CLS_TO_MARKET` | `models.py:50-55` | DART `corp_cls` Y/K/N/E → Market. `dart/client.py:270` 가 쓴다. |
| `LISTED_MARKETS` | `models.py:59` | OTHER('E', 상장폐지·비상장 전환의 옛 코드)를 뺀 셋. `collect.py:55`, `storage/db.py:29` 가 쓴다. |
| `PblntfTy` | `models.py:89-98` | 공시유형 A~F, I. |
| `InterestSource` | `models.py:147-177` | 이자비용 출처 4종. `label`, `is_proxy`(FINANCE_COSTS·NET_INTEREST → True). |
| `ReceivableSource` | `models.py:180-195` | TRADE / TRADE_AND_OTHER. |
| `CapexSource` | `models.py:198-218` | PPE / PPE_ITEMIZED / PPE_AND_INTANGIBLE. |

### pydantic 모델

| 이름 | 위치 | 필드 요약 | 파생 |
|---|---|---|---|
| `CorpCode` | `models.py:62-72` | corp_code, corp_name, stock_code="", modify_date="" | `is_listed` = 종목코드가 비어 있지 않음 |
| `Company` | `models.py:75-86` | 기업개황. `market: Market \| None`, `industry_code`, `fiscal_month=12` | — |
| `Disclosure` | `models.py:101-121` | list.json 한 건 | `url`(DART 원문 링크), `rcept_date_display`(YYYY-MM-DD) |
| `AccountLine` | `models.py:124-134` | sj_div, account_id, account_nm, thstrm/frmtrm/bfefrmtrm_amount(원 단위 float \| None), currency, ord | — |
| `RawStatements` | `models.py:137-144` | 한 회사·한 기간·한 fs_div 의 줄 모음 | — |
| `Financials` | `models.py:221-296` | 정규화 결과(아래) | `free_cash_flow`, `impairment_equity`, `capital_impairment_rate` |

`Financials` 필드(금액 단위는 `currency` — DART 는 대부분 KRW 원, SEC 는 USD 달러):

- 재무상태표: `total_assets`, `total_liabilities`, `total_equity`, `current_assets`, `current_liabilities`, `inventories`,
  `trade_receivables`(+`trade_receivables_source`), `capital_stock`, `owners_equity`*, `customer_fund_liabilities`*.
- 손익: `revenue`, `operating_income`, `net_income`, `interest_expense`(+`interest_expense_source`).
- 현금흐름: `operating_cash_flow`, `capex`(+`capex_source`).
- 메타: `comparative`*(같은 보고서 전기 열로 만든 작년 `Financials`), `unit_suspect`*(단위 오류 의심 메모).

\* 표시: `Field(exclude=True, repr=False)` — 직렬화·repr 에서 빠진다(`models.py:248,251,270,274`).

파생 속성:

- `free_cash_flow` (`models.py:276-280`): `operating_cash_flow − capex`. 둘 중 하나라도 None 이면 None.
- `impairment_equity` (`models.py:282-285`): `owners_equity` 가 있으면 그것, 없으면 `total_equity`.
- `capital_impairment_rate` (`models.py:287-296`): `(capital_stock − impairment_equity) ÷ capital_stock × 100` (%).
  자본금이 None·0 이하이거나 자기자본이 None 이면 None. **음수가 나올 수 있다**(잠식 아님).

부작용·예외: 없음(순수 데이터). `ReportCode.label`·`InterestSource.label` 등은 dict 조회라 열거형 값이 아닌 것이 들어올 수 없다.

## 3. 데이터 흐름 명세

```mermaid
flowchart LR
  A["DART JSON/XML"] -->|dart/client.py| CC[CorpCode] & CO[Company] & DI[Disclosure] & RS["RawStatements(AccountLine*)"]
  RS -->|storage 캐시| RS
  RS -->|dart/normalize.normalize_statements| F[Financials]
  SEC["SEC companyfacts"] -->|sec/normalize| F
  F -->|service.load_history → metrics.units| F2["Financials(unit_suspect)"]
  F2 --> E[metrics.engine.checkup] & R[metrics.redflags]
```

- `AccountLine` 금액은 `dart/client._amount` 가 쉼표·'-'·빈칸을 None 으로 바꾼 float 이다(`dart/client.py:112-121`).
- `Financials.comparative` 는 `dart/normalize.normalize_statements` 만 채운다(`dart/normalize.py:500-505`). SEC 경로는 채우지 않는다.
- `Financials.unit_suspect` 는 정규화가 아니라 이력을 읽는 쪽(`service.load_history` → `metrics.units.mark_unit_suspects`)이 단다(`service.py:196-197`).
- `owners_equity` 는 DART 정규화만 채운다. SEC 는 채우지 않으므로 `impairment_equity` 가 `total_equity`(SEC 에선 지배주주 몫 `StockholdersEquity` 우선)로 떨어진다.
- `CorpCode`/`Company` 는 `storage` 에 저장되고 `service.search`·`ensure_company` 로 다시 나온다.

## 4. 제어 흐름과 예외 경로

순수 모델이라 예외 경로는 pydantic 검증뿐이다. `Financials(**values)` 에 `ReportCode` 가 아닌 값이 들어가면 `ValidationError`.
정규화 코드는 열거형을 직접 넘겨 이 경로를 타지 않는다.

## 5. 불변식과 가정

- **None 은 "못 찾음", 0 은 "0 으로 공시됨"** 이다. 이 구분을 engine 이 그대로 쓴다(예: 재고 0 → ⊘, 재고 None → ⚫).
- `*_source` 필드는 대응 값이 None 이면 None 이다(정규화가 함께 채운다).
- `comparative` 의 `comparative` 는 None 이다(한 단계만).
- `capital_stock` 은 SEC 에서 일부러 비운다(`sec/normalize.py:105-107`) — 한국 상법 개념이라서.
- `Disclosure.url` 은 `rcept_no` 를 그대로 붙인다 — DART 접수번호는 14자리 숫자다.

## 6. 리뷰 소견

**[Low] `CorpCode.is_listed` 는 쓰이지 않고 이름이 사실과 어긋난다** — `models.py:70-72` vs `models.py:57-58`.
같은 파일의 주석이 "종목코드가 남아 있어도 상장사가 아니다(OTHER)" 라고 적는데, `is_listed` 는 종목코드만 본다. 저장소 전체에서
`.is_listed` 호출을 찾지 못했다(Grep). 지우거나 `has_stock_code` 로 이름을 바꿔, 나중에 누가 이 속성으로 상장 여부를 거르는 실수를 막는다.

**[Low] `exclude=True` 필드는 직렬화 왕복에서 사라진다** — `models.py:248,251,270,274`. 지금은 `Financials` 를
`model_dump`/`model_validate` 하는 경로가 없다(Grep, `src/` 전체). 그러나 누가 `Financials` 를 JSON 캐시에 넣는 순간
`unit_suspect`·`owners_equity` 가 조용히 빠져 ⚫ 이어야 할 해가 판정되고, 자본잠식 기준이 자본총계로 바뀐다. 필드 주석에
"직렬화하지 않는다 — 캐시하려면 원본(RawStatements)을 캐시할 것" 한 줄, 또는 이를 단언하는 테스트를 권한다.

**[Low] `Company.fiscal_month` 는 저장만 된다** — `models.py:85`. 저장(`storage/db.py:410`) 외에 읽는 곳이 없다. 12월 결산이 아닌
회사의 `bsns_year` 가 무엇을 뜻하는지(사업연도 시작/끝)는 이 모델도, 정규화도 다루지 않는다. 화면이 "2024년" 으로 적는 기간이
3월 결산 회사에선 2024-04~2025-03 일 수 있다는 점을 문서에 남겨 두는 편이 낫다(판정 변경 제안은 아니다).

**[Info] `capital_impairment_rate` 의 음수** — `models.py:287-296`. 음수는 "잠식 아님" 이고, 소비자(`metrics/redflags.py:133`)는
`>= 50` 만 본다. 표시하는 쪽이 음수를 그대로 찍지 않는지는 이 파일 밖의 일이다.

잘 된 점

- 출처 열거형(`InterestSource`·`ReceivableSource`·`CapexSource`)에 근거 숫자와 함께 "왜 출처를 남기는가" 가 적혀 있어
  engine 의 판정 보류(⚪)·비고 규칙이 모델 수준에서 추적된다.
- `impairment_equity` 로 거래소 기준(비지배지분 제외)과 별도재무제표(그 줄 없음)를 한 속성에서 가른다.
- 금액 필드에 0 기본값이 하나도 없다.

## 7. 테스트 현황

- import 하는 테스트 34개 파일(Grep). 주요한 것:
  - `test_normalize.py` — `Financials` 각 필드·출처 열거형·`comparative`·`owners_equity`.
  - `test_metrics.py` — `capital_impairment_rate`(`test_equity_ratio_and_capital_impairment_rate`), `free_cash_flow`(`test_fcf`).
  - `test_redflags.py` — `impairment_equity` 폴백(`test_impairment_falls_back_to_total_equity_without_owners_line` 등).
  - `test_client.py` — `Disclosure.url`(`test_disclosure_url_points_to_dart_original`), `CorpCode` 파싱.
- 빈 곳: `ReportCode.label`·`rcept_date_display`(8자리가 아닐 때)·`InterestSource.is_proxy` 진리표를 직접 단언하는 테스트는
  찾지 못했다(engine 테스트가 간접으로 덮는다). `exclude` 필드의 직렬화 동작도 테스트가 없다.
