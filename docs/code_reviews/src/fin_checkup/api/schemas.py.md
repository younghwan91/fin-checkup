# `src/fin_checkup/api/schemas.py` 심층 리뷰

기준 커밋: c28fe7f (2026-12-07)

## 1. 역할

HTTP API 의 응답·요청 모델(pydantic `BaseModel`)이다. 내부 모델(`Metric`, `Checkup`)을 그대로 내보내지 않고, 무엇이 밖으로
나가는지 이 파일 하나에서 보이게 한다. 목적은 인증키·이메일이 실수로 새지 않게 하는 것이다(`schemas.py:1-5`).

일부러 맡지 않는 것: 판정·계산은 하지 않는다. `Metric`·`Checkup` 의 값을 옮겨 담기만 한다. 신호·경계값은 엔진이 정한 것을
그대로 노출한다.

호출부(Grep `api.schemas`): `api/app.py` 하나다.

## 2. 공개 인터페이스

| 모델 | 위치 | 필드 | 생성 |
|---|---|---|---|
| `DISCLAIMER: str` | `schemas.py:15-18` | API 전용 면책 문구다. `disclaimer.DISCLAIMER` 와 **문장이 다르다**(§6 M1). | |
| `MetricOut` | `schemas.py:21-54` | key, label, category, value(float\|None), unit, signal, signal_label, description, formula, note, band_good, band_warn, higher_is_better | `MetricOut.of(metric)`: `unit == MONEY` 이면 `"currency"` 로 바꾼다. band 가 없으면 경계값 세 필드가 None 이다. |
| `RedFlagOut` | `schemas.py:57-65` | key, label, detail, reference | `RedFlagOut.of(flag)` |
| `YearlyFigure` | `schemas.py:68-76` | year, revenue, operating_income, net_income, total_assets, total_liabilities, total_equity, operating_cash_flow (모두 `float \| None`) | `CheckupOut.of` 안에서 만든다. |
| `CheckupOut` | `schemas.py:79-122` | corp_code, corp_name, stock_code, market, sector, sector_label, bsns_year, currency, metrics, red_flags, history, counts(`signal.value → 개수`), disclaimer | `CheckupOut.of(data: Checkup)` |
| `SearchHit` / `WatchItem` | `schemas.py:125-134` | corp_code, corp_name, stock_code | |
| `AccountCreate` | `schemas.py:137-140` | email(3~254자) | 요청 본문 |
| `AccountOut` | `schemas.py:143-145` | user_id, watchlist_count | |
| `IssuedKeyOut` | `schemas.py:148-153` | user_id, api_key, warning | 키 원문이 나가는 유일한 응답이다. |
| `HealthOut` | `schemas.py:156-163` | status, corp_codes, dart_calls_today, dart_daily_quota, alerts_last_poll, alerts_worker(`off`·`running`·`stopped`) | |

모든 `of()` 는 순수 함수다. 예외는 내부 모델의 속성이 없을 때 나는 `AttributeError` 뿐이다. 부수효과는 없다.

## 3. 데이터 흐름 명세

```mermaid
flowchart LR
  S[service.run → Checkup] --> C[CheckupOut.of]
  C --> M[result.metrics → MetricOut.of 각각]
  C --> R[data.red_flags → RedFlagOut.of]
  C --> H[data.history → YearlyFigure]
  C --> K[result.counts → signal.value: n]
  C --> D[disclaimer = API DISCLAIMER 기본값]
```

- `Checkup.result.sector` 의 enum 값과 라벨을 `sector` / `sector_label` 로 내보낸다.
- `market` 은 `data.company.market.value` 이고, 개황이나 시장이 없으면 None 이다.
- `history` 는 서비스가 준 연도 순서를 그대로 쓴다. 금액이 없으면 None 이다. 0 으로 채우지 않는다.
- `counts` 키는 `Signal.value`(예: `green`, `unknown`)다.

## 4. 제어 흐름과 예외 경로

검증은 pydantic 이 맡는다. `AccountCreate.email` 길이를 벗어나면 FastAPI 가 422 를 돌려준다. 형식 검사는 `auth.normalize_email`
이 `app.py` 에서 따로 한다. 응답 모델 검증이 실패하면(예: 필수 필드가 None) 서버 500 이 된다. 지금 필드 구성으로는 그럴 경로가
보이지 않는다.

## 5. 불변식과 가정

- 응답 어디에도 이메일·키 해시·`last_used_at` 이 없다. 키 원문은 `IssuedKeyOut.api_key` 에만 있다.
- `value=None` 은 ⚫(데이터 없음)이다. `signal` 이 `not_applicable` 이면 ⊘ 이고, `note` 에 대신 볼 것이 들어 있다.
- 경계값(`band_good`·`band_warn`·`higher_is_better`)을 항상 함께 낸다. 판단 근거를 감추지 않는다는 규칙(REGULATORY)을 지킨다.
- `CheckupOut.disclaimer` 는 기본값이라서 호출부가 빠뜨려도 들어간다.

## 6. 리뷰 소견

### [Medium] M1. API 면책 문구가 정본(`disclaimer.DISCLAIMER`)과 다른 문장이다

`schemas.py:15-18` 의 문장은 "본 응답은 … 측정 결과입니다. 투자권유·투자자문이 아니며, 데이터 정확성 및 이용에 따른 손익에
책임지지 않습니다."이다. 정본 `src/fin_checkup/disclaimer.py:9-12` 는 "본 결과는 … 측정값입니다. 투자권유·자문이 아니며,
데이터 정확성과 이용에 따른 손익에 책임지지 않습니다."이다. AGENTS.md 는 "면책 문구는 `src/fin_checkup/disclaimer.py` 의
`DISCLAIMER` 를 글자 그대로"라고 한다. `disclaimer.py` 머리말도 "고칠 땐 여기 한 곳만"이라고 한다. REGULATORY.md:47 은 API 의
자리를 `CheckupOut.disclaimer` 로 지정하지만 문장을 따로 두라고 하지는 않는다. 지금은 정본을 고쳐도 API 만 옛 문장으로 남는다.
`tests/test_api.py::test_checkup_response_always_carries_the_disclaimer` 는 `"투자권유" in` 만 확인해서 이 차이를 잡지 못한다.
**제안**: `from fin_checkup.disclaimer import DISCLAIMER` 로 바꾸고, 테스트를 `body["disclaimer"] == DISCLAIMER` 로 강화한다.

### [Low] L2. 대체 계정 지표(`proxy`)가 API 에 드러나지 않는다

`Metric.proxy=True`(금융원가로 계산한 이자보상배율 등)이면 엔진은 경계값이 있어도 판정하지 않고 ⚪ 로 둔다(`engine.py:48-50`).
`MetricOut` 은 `proxy` 를 내보내지 않는다. 그래서 클라이언트는 "경계값이 있는데 신호가 neutral"인 조합만 보게 되고, 이유는
`note` 문장을 읽어야 안다. MCP 쪽은 이 조합에서 `proxy` 를 거꾸로 추론한다(`mcp/core.py:262-263`). API 소비자도 같은 추론을
해야 하는 셈이다.
**제안**: `proxy: bool = False` 필드를 더한다.

### [Low] L3. 경계값 문장·신호 기호가 없다

정적 사이트 JSON 과 MCP 는 `threshold_text`(예: "정상 ≤ 100% · 주의 ≤ 200%")와 이모지 신호를 함께 준다. API 는 숫자 경계값과
`higher_is_better` 만 준다. 단위가 `%` 인지 배수인지에 따라 클라이언트가 문장을 다시 만들어야 하고, 그 과정에서 사이트 표기와
어긋날 수 있다.
**제안**: `MetricOut` 에 `threshold_text`(엔진·explain 의 `band_text`)와 `signal_emoji` 를 더한다.

### [Low] L4. `counts` 키가 기계용 값이라 표시용 라벨과 짝이 없다

`counts={"green": 10, ...}` 이다. 표시할 때 필요한 라벨·이모지 매핑을 클라이언트가 따로 알아야 한다. 영향은 작다.

### 잘 된 점

- 응답 모델을 한곳에 모았다. 키 원문이 나가는 모델이 하나뿐이라는 것을 docstring 으로 못 박았다.
- 경계값을 숫자로 함께 내보낸다. 왜 이 색인지 감추지 않는다.
- `value: float | None` 으로 ⚫ 을 null 로 보존한다.
- 이메일은 본문으로만 받는다. 이유(접근 로그)가 docstring 에 있다.

## 7. 테스트 현황

간접 커버리지: `tests/test_api.py` 의 `test_checkup_returns_metrics_and_bands`, 주석 전달 3종, `test_checkup_response_always_carries_the_disclaimer`,
`test_bank_is_reported_with_its_sector`, `test_response_never_leaks_the_email_or_key`, `test_account_creation_returns_the_key_once`,
`test_health*`.

빈 곳: 면책 문구가 정본과 같은지(M1), `proxy` 지표가 어떻게 표현되는지(L2), `value=None`(⚫)이 `signal=unknown` 과 짝지어
나가는지를 직접 보는 스키마 단위 테스트가 없다.
