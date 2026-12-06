# `src/fin_checkup/metrics/engine.py` 리뷰

기준 커밋: c28fe7f (2026-12-07)

## 1. 역할

정규화된 `Financials` 한 해(와 견줄 작년)를 받아 **지표 17개의 값·신호등·계산식·경계값·비고**를 만든다. 신호등 체계
🟢🟡🔴⚪⊘⚫ 의 판정 규칙이 모두 여기 있다. 설계 원칙 두 가지가 맨 위에 적혀 있다(`engine.py:3-5`):
없는 값은 None(→ ⚫), 판정 근거(공식·경계값)는 전부 노출.

일부러 하지 않는 것:

- **종합 점수·순위를 만들지 않는다.** `CheckupResult` 는 지표 목록과 신호 개수(`counts`)만 준다.
- 경계값을 시장 분포에서 매번 다시 계산하지 않는다. 경계값은 **2024 상장사 실측 분위수로 맞춘 고정값**이다
  (수익성은 p75 = 🟢, 0 = 흑자/적자; 안정성은 절대 기준; `engine.py:113-129`). 이 리뷰는 경계값 변경을 제안하지 않는다.
- 단위 오류(×1000)를 고치지 않는다 — 의심 연도는 전부 ⚫(`engine.py:654-668`).
- 대조군·작년 대비를 계산하지 않는다(`metrics.peers`, `service.self_comparison`).

## 2. 공개 인터페이스

### 타입

| 이름 | 위치 | 설명 |
|---|---|---|
| `MONEY = "money"` | `engine.py:22` | 금액 지표의 unit 표식. 실제 통화는 `CheckupResult.currency`. |
| `Category(str, Enum)` | `engine.py:25-32` | 수익성·안정성·성장성·이익의 질·효율성. |
| `Metric` (dataclass) | `engine.py:35-50` | key, label, category, value(float\|None), unit("%", "배", "회", MONEY), signal, description, formula, note="", band=None, proxy=False. |
| `CheckupResult` (dataclass) | `engine.py:53-77` | corp_code, bsns_year, metrics, currency="KRW", sector=GENERAL. `by_key`, `by_category`, `counts`(Counter), `worst`(SEVERITY 최댓값). |
| `MetricDef` (frozen dataclass) | `engine.py:196-216` | key, label, category, unit, description, formula, compute, band, override, sector_bands, is_proxy. `band_for(sector)`. |
| `Compute`, `Override` | `engine.py:104-110` | `(cur, prior) → (value, note)`, `(cur, prior, value) → (signal, note) \| None`. |

### 상수(문구·업종 규칙)

`FINANCIAL_NOT_APPLICABLE`(`engine.py:135-146`), `NO_SALES_REASON`(`156-160`), `BANK_CASH_FLOW_REASON`(`165-169`),
`BANKING_NOT_APPLICABLE`(`170-178`), `REAL_ESTATE_NOT_APPLICABLE`(`181-183`), `NOT_APPLICABLE_BY_SECTOR`(`188-193`),
`MISSING_ACCOUNT_NOTE`(`186`), `INTEREST_PAID_NOTE`·`FINANCE_COSTS_PROXY_NOTE`·`NET_INTEREST_PROXY_NOTE`(`247-261`),
`DAYS_PER_YEAR`, `TINY_*_NOTE`, `TINY_REVENUE_MARGIN`(`375-387`), `ZERO_REVENUE_NOTE`(`396`), `RECEIVABLE_AGGREGATE_NOTE`(`438-441`),
`CAPEX_ITEMIZED_NOTE`·`CAPEX_WITH_INTANGIBLES_NOTE`(`460-466`), `BASIS_NOTES`(`481-484`), `METRIC_DEFS`(`487-619`).
이 문구들은 `explain.why`·`site.*` 가 그대로 가져다 쓴다(Grep: `explain/why.py:21`, `site/pages/metric.py:19` 등).

### 함수

| 함수 | 위치 | 설명 |
|---|---|---|
| `comparison_base(current, prior) -> Financials \| None` | `engine.py:622-630` | 올해 보고서의 전기 열(`current.comparative`)이 있으면 그것, 없으면 넘겨받은 작년 보고서. |
| `checkup(current, prior=None, sector=GENERAL) -> CheckupResult` | `engine.py:633-723` | 지표 17개를 계산한다. 순수 함수, 부작용 없음, 예외 없음(정상 입력). |

### 지표 표 (METRIC_DEFS)

| key | 공식 | 단위 | 경계(good/warn) | 특수 처리 |
|---|---|---|---|---|
| operating_margin | 영업이익 ÷ 매출액 × 100 | % | 7 / 0 | 매출 0 → ⚫ `ZERO_REVENUE_NOTE`; \|값\| ≥ 1,000 → 비고 |
| net_margin | 당기순이익 ÷ 매출액 × 100 | % | 8 / 0 | 같음 |
| roe | 당기순이익 ÷ 자기자본 × 100 | % | 8 / 0 | 자기자본 ≤ 0 → 값 None, ⚫ "자본잠식 상태여서 ROE는 의미를 갖지 않는다." |
| roa | 당기순이익 ÷ 총자산 × 100 | % | 5 / 0; 금융·은행 1.0 / 0.5 | |
| debt_ratio | 부채총계 ÷ 자기자본 × 100 | % | 100 / 200 (낮을수록 좋음) | 자기자본 ≤ 0 → 값 None, 🔴 "자본잠식 상태" |
| current_ratio | 유동자산 ÷ 유동부채 × 100 | % | 150 / 100 | |
| interest_coverage | 영업이익 ÷ 이자비용 | 배 | 3 / 1 | 이자 0 → 🟢 무차입; 대체값 → ⚪(proxy); < 1 → 🔴; 현금흐름 이자 → 비고 |
| equity_ratio | 자기자본 ÷ 총자산 × 100 | % | 50 / 30 | |
| revenue_growth | (당해 − 전년) ÷ 전년 × 100 | % | 10 / 0 | 전년 ≤ 0 은 `_turnaround` |
| operating_income_growth | 같음 | % | 10 / 0 | 흑→적 🔴, 적→흑 🟢, 적자 지속 🔴(축소/확대 구분), 전년 0 ⚫ |
| net_income_growth | 같음 | % | 10 / 0 | 같음 |
| operating_cash_flow | 영업활동현금흐름 | MONEY | 0 / 0 | 음수 + 순이익 > 0 → 🔴 "장부상 흑자인데…" |
| ocf_to_net_income | 영업CF ÷ 순이익 | 배 | 1.0 / 0.5 | 순이익 ≤ 0 → ⊘ |
| fcf | 영업CF − 유형자산 취득 | MONEY | 0 / 0 | 설비투자 출처 비고 |
| asset_turnover | 매출액 ÷ 총자산 | 회 | 없음 → ⚪ | |
| inventory_turnover | 매출액 ÷ 재고자산 | 회 | 없음 → ⚪ | 재고 0(매출 있음) → ⊘; > 365회 → 비고 |
| receivable_turnover | 매출액 ÷ 매출채권 | 회 | 없음 → ⚪ | 같음 + 합계 줄 비고 |

`Band.evaluate`(`metrics/signals.py`)는 `higher_is_better` 면 `≥ good` 🟢, `≥ warn` 🟡, 아래 🔴. 경계값과 같으면 좋은 쪽이다
(예: 영업CF 0 원 → 🟢).

## 3. 데이터 흐름 명세

### 호출자 (Grep)

`service.run`(`service.py:269`), `service.self_comparison`(`service.py:298`), `service._collect_peer_values`(`service.py:405`),
`service.backfill_metric_values`(`service.py:435`), `cli.cmd_us`(`cli.py:312`), `presentation.py:86`, `site/charts.py:186,206,976`,
`site/pages/feeds.py:95`, `site/pages/agents.py:54`. `comparison_base` 는 `service.run`(`service.py:258`)과 `explain/worked.py:124` 도 부른다.

### 판정 순서 (`checkup`, `engine.py:644-715`)

```mermaid
flowchart TD
  S[spec in METRIC_DEFS] --> U{"current.unit_suspect<br/>또는 (성장성 && 작년 unit_suspect)"}
  U -- 예 --> K1["⚫ value=None, note=단위 의심 메모"]
  U -- 아니오 --> NA{"spec.key ∈ 업종 적용 불가?"}
  NA -- 예 --> K2["⊘ value=계산값(표시만), band=None,<br/>note='{업종}에는 적용하지 않는다 — 이유'"]
  NA -- 아니오 --> C["value, note = compute(current, prior)"]
  C --> V{value}
  V -- None --> UNK[⚫]
  V -- 있음, band 있음 --> B[band.evaluate]
  V -- 있음, band 없음 --> NE[⚪]
  UNK & B & NE --> O{"override(current, prior, value)"}
  O -- "(signal, note)" --> OV[덮어씀 — note 도 교체]
  O -- None --> KEEP[유지]
  OV & KEEP --> M{"⚫ 이고 note 비었나"}
  M -- 예 --> MN["note = MISSING_ACCOUNT_NOTE"]
  M -- 아니오 --> R[Metric]
  MN --> R
```

- `prior` 는 함수 첫 줄에서 `comparison_base` 로 바뀐다(`engine.py:644`) — 올해 보고서의 전기 열이 있으면 넘겨받은 작년 보고서는 쓰이지 않는다.
- `proxy` 는 `is_proxy` 가 있는 지표(이자보상배율)만 계산하고, 단위 의심 경로에서는 False 로 둔다.
- 금액 단위: MONEY 지표의 value 는 원 또는 달러 그대로(환산 없음). 비율 지표는 단위와 무관하다.
- None 의미: value None 은 "못 냈다". 이유는 note 가 구분한다 — 계정 없음(`MISSING_ACCOUNT_NOTE`), 매출 0(`ZERO_REVENUE_NOTE`),
  전년 0, 자본잠식(ROE), 단위 의심.
- 연도 로직: 성장성은 `prior` 가 바로 앞 해라고 가정한다. 이 함수는 `prior.bsns_year == current.bsns_year − 1` 을 확인하지 않는다
  (호출자 `service.run` 이 연도로 골라 넘긴다, `service.py:258-260`).

## 4. 제어 흐름과 예외 경로

`checkup` 은 예외를 올리지 않는다. 0 나누기는 `_ratio` 가 막고(`engine.py:83-87`), 전년 ≤ 0 의 증가율은 `_growth_pct` 가 None 으로 막는다
(`engine.py:95-99`). 모든 실패는 신호로 표현된다:

| 상황 | 결과 |
|---|---|
| 계정 못 찾음 | ⚫ + `MISSING_ACCOUNT_NOTE` |
| 매출 0 | 이익률 ⚫ + `ZERO_REVENUE_NOTE`; 회전율은 분모가 아니라 분자라 값 0 → ⚪ |
| 분모(재고·매출채권) 0, 매출 있음 | ⊘ "…이(가) 0 으로 공시돼 회전율을 계산하지 않는다." |
| 자기자본 ≤ 0 | ROE ⚫, 부채비율 🔴, 자기자본비율은 음수 값으로 🔴 |
| 이자비용 0 | 🟢 무차입(값 None) |
| 이자 대체값 | ⚪ + 대체값 비고, `proxy=True` → 대조군·작년 대비 제외(service) |
| 순이익 ≤ 0 | 현금흐름/순이익 ⊘ |
| 단위 오류 의심 | 그해 전 지표 ⚫; 작년만 의심이면 성장성만 ⚫ |
| 업종 부적합 | ⊘ + 이유·대신 볼 것 |

## 5. 불변식과 가정

- **⚫ 는 "값을 못 냈다", ⊘ 는 "계산은 되지만 이 업종·구간에선 뜻이 없다"** 다. 업종 ⊘ 는 값을 보여 주되 판정하지 않는다(`engine.py:670-682`).
- 대체값(proxy)은 판정하지 않는다(⚪) — 값은 보인다.
- override 는 compute 의 note 를 **교체**한다. 현재 compute 가 note 를 내는 지표(이익률·이자보상배율·FCF)는 override 가 없거나,
  override 가 같은 비고를 다시 붙인다(`engine.py:296-300`) — 비고가 사라지는 경로는 찾지 못했다.
- `NOT_APPLICABLE_BY_SECTOR.get(sector, {})` — 모든 `Sector` 가 키로 들어 있다.
- 금액 지표 경계는 0/0 — 부호만 본다.

## 6. 리뷰 소견

**[Low] 작년 재무가 없을 때 성장성 비고가 "계정을 찾지 못했다" 로 나간다** — `engine.py:558-573`, `engine.py:698-699`, `cli.py:255-256`.
`prior` 가 None 이면 성장성 세 지표는 value None → ⚫ → note 가 비어 `MISSING_ACCOUNT_NOTE` 가 붙는다. 원인은 계정이 아니라 작년 보고서 부재다
(전기 열이 없는 보고서, SEC 이력의 빈 해, `--years 1`). `explain.why._missing_reason` 은 성장성이면 "작년 재무가 없거나…" 로 바꿔 적지만
(`explain/why.py:155-156`), CLI 는 `m.note` 를 그대로 찍는다. "없으면 없다고 하되 이유를 지어내지 않는다" 원칙에 비춰 사실과 다른 이유다.
제안: 성장성 compute 에서 `prior is None` 이면 `(None, "견줄 작년 재무가 없다.")` 를 돌려준다. `explain.why` 의 분기와 맞춰 테스트 한 건.

**[Low] ROE 의 자본잠식 처리(⚫)와 현금흐름/순이익의 적자 처리(⊘)가 다른 신호를 쓴다** — `engine.py:225-228` vs `engine.py:323-330`.
두 경우 모두 "계산은 되지만 뜻이 없다"(음수 분모)인데 ROE 는 ⚫ "데이터 없음", 현금흐름/순이익은 ⊘ "해당 없음" 이다. ⚫ 라벨이 "데이터 없음" 이라
자본잠식 회사의 ROE 를 '자료가 없다' 로 읽게 한다. 다만 ⊘ 기준(`docs/OPERATIONS.md` §4)은 업종 판단 중심으로 적혀 있고, 바꾸면 사이트 집계·
테스트(`test_roe_is_unknown_when_equity_is_negative`)가 함께 움직인다 — **바꾸기 전에 소유자에게 물을 일**이다. 최소한 이 차이의 이유를 주석으로 남길 것을 권한다.

**[Low] `CheckupResult.worst` 는 운영 코드에서 쓰이지 않는다** — `engine.py:71-77`. `src/` 에 `.worst` 호출이 없다(Grep, 테스트
`test_summary_counts_and_worst_signal` 만 쓴다). "가장 나쁜 신호 하나" 는 종합 판정처럼 읽히기 쉬워 `docs/REGULATORY.md` 의 선에 가깝다.
쓰지 않는다면 지우는 편이 안전하다.

**[Low] `checkup` 은 `prior` 의 연도를 확인하지 않는다** — `engine.py:644`. 호출자가 두 해 전 보고서를 넘겨도 "작년 대비" 로 계산된다.
지금 호출자는 모두 연도로 골라 넘기지만(`service.py:258-260`, `cli.py:307`), 값싼 방어로 `prior.bsns_year != current.bsns_year − 1` 이면
None 으로 바꾸는 한 줄을 권한다(성장률 오표기는 사용자가 알아차리기 어렵다).

**[Info] 0 분모의 신호가 지표마다 다르다** — 매출 0 의 이익률은 ⚫(`engine.py:401-402`), 재고·매출채권 0 의 회전율은 ⊘(`engine.py:425-426`),
전년 0 의 증가율은 ⚫(`engine.py:350-351`). 각각 테스트로 고정된 의도된 선택이다(`test_zero_revenue_margin_says_revenue_is_zero_not_missing`,
`test_zero_inventory_is_not_applicable_rather_than_missing`, `test_zero_base_stays_unknown`). 규칙을 한 곳(예: `docs/OPERATIONS.md` §4)에 표로 모아 두면
다음 지표를 추가할 때 같은 판단을 다시 하지 않아도 된다.

잘 된 점

- 경계값마다 근거 분위수와 표본 크기가 주석에 붙어 있다(`engine.py:113-129`, 각 MetricDef 의 `# p75=…`). 판정이 블랙박스가 아니다.
- 판정 순서(단위 의심 → 업종 ⊘ → 값 → 경계 → override → 빈 비고 채우기)가 한 함수에 선형으로 있어 읽기 쉽다.
- 대체값을 값은 보이되 판정·대조군·작년 대비에서 빼는 규칙이 `proxy` 하나로 끝까지 전달된다.
- `comparison_base` 로 재작성·연결/개별 전환이 성장률을 왜곡하던 문제((주)효성 −33.9% → +23.0%)를 데이터로 설명하고 고쳤다.
- 큰 회전율·이익률을 자르거나 ⊘ 로 숨기지 않고 이유만 사실로 적는다(`engine.py:372-387`).

## 7. 테스트 현황

- `tests/test_metrics.py`(59개): 지표별 계산·경계, 자본잠식(ROE ⚫·부채비율 🔴), 이자보상배율(0·적자·대체값·현금흐름·삼성전자 회귀),
  성장성(전기 열 우선·전년 없음·음수 기준·흑자 전환·적자 지속 축소/확대·0 기준), 현금흐름(흑자+유출·적자 ⊘·손익분기 ⊘),
  회전율(0 → ⊘·없음 → ⚫·매출 없음+재고 0 → ⚫·365회 초과 비고), 매출채권 합계 비고, FCF 설비투자 비고, 작은 매출 이익률, 매출 0,
  문구 검사(설명·권유 없음), 경계값이 시장 분포와 맞는지.
- `tests/test_sector.py`(업종 ⊘·ROA 금융 밴드), `tests/test_units.py`(단위 의심 ⚫·작년 의심 성장성 ⚫), `tests/test_sec.py`(미국 데이터),
  `tests/test_explain_why.py`(비고 → 문장), 그 밖 사이트 테스트 다수가 import 한다.
- 빈 곳: 작년이 없을 때 성장성 비고 문구, `prior` 연도 불일치, BANKING 에서 ⊘ 지표의 값이 표시되는지(값 유지)를 직접 단언하는 테스트는 찾지 못했다.
