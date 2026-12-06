# `src/fin_checkup/alerts/classify.py` 심층 리뷰

기준 커밋: c28fe7f (2026-12-07)

## 1. 역할

DART 공시 제목(`report_nm`)만 보고 위험 공시를 여덟 종류로 분류한다. 종류마다 강도(CRITICAL·HIGH·MEDIUM)와 "왜 알림 대상인지"를
말하는 사실 문장을 붙인다. 본문을 받지 않으므로 호출 수가 늘지 않는다(`classify.py:1-8`).

이 분류는 세 곳이 함께 쓰는 **단일 기준**이다.

- 알림: 워커의 관심종목 알림과 채널 방송
- 사이트 첫 화면의 공시 목록: `site/disclosures.py` 의 `is_market_wide`·`same_event_key`
- 해설 페이지: `explain/disclosures.py`, `explain/glossary.py`

일부러 맡지 않는 것:

- 감사의견의 종류(적정·한정·부적정·거절)를 판별하지 않는다. 그래서 감사보고서는 모두 HIGH 로 분류하고, 의견은 "원문에서 확인할
  것"이라고 안내한다(`classify.py:64-67`).
- 행동 지시를 하지 않는다. `why` 는 사실 진술만 담는다(`classify.py:60`, REGULATORY).

## 2. 공개 인터페이스

| 이름 | 위치 | 설명 |
|---|---|---|
| `Severity(str, Enum)` | `classify.py:19-32` | `CRITICAL`/`HIGH`/`MEDIUM`. `rank`(3/2/1)와 `emoji`(🚨/🔴/🟡) 프로퍼티가 있다. |
| `RiskKind(str, Enum)` | `classify.py:35-88` | `DISTRESS`, `LISTING_STATUS`, `AUDIT_OPINION`, `CAPITAL_REDUCTION`, `CONVERTIBLE_BOND`, `CAPITAL_RAISE`, `MAJOR_SHAREHOLDER`, `INSIDER_TRADING`. `label`·`why`·`severity` 프로퍼티가 있다. |
| `RiskDisclosure` (frozen dataclass) | `classify.py:91-105` | `disclosure`, `kind`, `matched`(제목에서 걸린 표현), `is_correction`. `severity`·`why` 는 kind 에 위임한다. |
| `PATTERNS` | `classify.py:109-130` | (종류, 정규식) 튜플이다. 위에 있을수록 우선한다. |
| `classify(disclosure) -> RiskDisclosure \| None` | `classify.py:150-166` | 순수 함수다. |
| `classify_all(disclosures) -> list[RiskDisclosure]` | `classify.py:169-173` | 분류된 것만 남기고 (rank, rcept_dt) 내림차순으로 정렬한다. |
| `MARKET_WIDE_MIN_SEVERITY = CRITICAL` | `classify.py:178` | 채널 방송과 사이트 첫 화면이 같은 기준을 쓴다. |
| `is_market_wide(kind) -> bool` | `classify.py:181-183` | |
| `same_event_key(corp_code, rcept_dt, kind) -> tuple` | `classify.py:186-191` | 같은 사건으로 묶는 열쇠다. 워커와 사이트가 함께 쓴다. |

종류와 강도 대응:

| 종류 | 강도 | 패턴 |
|---|---|---|
| DISTRESS | CRITICAL | 부도발생, 회생절차, 파산신청, 영업정지, 채권(자)은행…관리절차 |
| LISTING_STATUS | CRITICAL | 상장폐지, 관리종목, 매매거래정지, 투자주의환기종목 (바로 뒤에 해제·해소가 붙으면 제외) |
| AUDIT_OPINION | HIGH | 감사보고서, 감사의견 |
| CAPITAL_REDUCTION | HIGH | 감자결정, 자본금감소 |
| CONVERTIBLE_BOND | HIGH | 전환·신주인수권부·교환사채(권)발행 |
| CAPITAL_RAISE | HIGH | 유상증자 |
| MAJOR_SHAREHOLDER | MEDIUM | 최대주주…변경, 대량보유상황보고 |
| INSIDER_TRADING | MEDIUM | 특정증권등소유상황보고 |

부수효과는 없다. 모듈을 불러올 때 정규식을 컴파일하는 것뿐이다.

## 3. 데이터 흐름 명세

호출부(Grep): `alerts/worker.py`, `alerts/message.py`, `disclosures.py`, `site/disclosures.py`, `site/pages/disclosures.py`,
`explain/disclosures.py`, `explain/glossary.py`, `cli.py`.

```mermaid
flowchart LR
  T[report_nm] --> SQ[_squash: 공백 제거]
  SQ --> CO[_CORRECTION 검색 → is_correction]
  SQ --> P{PATTERNS 순서대로 search}
  P -- 매치 없음 --> N[None]
  P -- LISTING_STATUS 이고 뒤가 해제/해소 --> P
  P -- 매치 --> R[RiskDisclosure kind, matched, is_correction]
```

`classify_all` 은 이 결과를 강도가 높은 순, 같은 강도 안에서는 접수일이 늦은 순으로 정렬한다.

## 4. 제어 흐름과 예외 경로

예외 경로가 없다. 입력 제목이 비어 있으면 매치가 없어 None 이다. `Severity.rank`·`RiskKind.label` 등은 dict 조회라서, enum 에 새
값을 더하고 사전을 빠뜨리면 `KeyError` 가 난다. 그 경우는 `test_every_risk_kind_has_a_plain_explanation` 이 막는다.

## 5. 불변식과 가정

- **패턴 순서가 우선순위다.** 구체적인 표현을 앞에 둔다. 예를 들어 "유상증자"를 담은 전환사채 공시는 CB 로 분류된다
  (`test_more_specific_pattern_wins`).
- 정정 공시(`[기재정정]` 등)도 같은 종류로 분류하고 `is_correction` 만 켠다.
- 해제·해소 제외는 **LISTING_STATUS 에만** 적용한다. 그리고 그 패턴이 처음 나타난 자리 바로 뒤만 본다(`classify.py:158`).
- 제목의 공백은 의미가 없다고 가정한다(`_squash`).
- 이 분류는 "어떤 공시가 떴다"는 사실 분류다. 그 공시가 회사에 나쁜지 판단하지 않는다.

## 6. 리뷰 소견

### [Low] L1. 해제·종결 공시가 DISTRESS 로 분류될 수 있다(실측 필요)

해제 제외(`_RELEASE_SUFFIX`)는 LISTING_STATUS 에만 걸린다. 그래서 "회생절차" 패턴은 회생절차 **종결**·**폐지**처럼 상황이 풀렸거나
다른 국면으로 넘어간 공시 제목에도 걸려 CRITICAL 로 나갈 수 있다. "영업정지" 패턴도 영업 재개를 알리는 공시 제목에 그 단어가
들어 있으면 같은 일이 생긴다. 이 리뷰는 실제 DART 제목 표본을 조회하지 못했다(실행 금지). 그래서 그런 제목이 실제로 어떤 모양인지는
확인하지 않았다. 지금 테스트(`tests/test_classify.py:31-33`)는 개시신청·영업정지·파산신청 같은 시작 공시만 고정한다.
**제안**: `data/` 캐시나 사이트 `data/disclosures.json` 에서 DISTRESS 로 분류된 제목을 모아 종결·재개류가 섞였는지 확인한다.
섞였다면 DISTRESS 에도 `(종결|해제|재개|기각)` 뒤붙음 제외를 더하고, 그 제목을 `test_release_disclosures_are_not_flagged` 에 넣는다.
⊘ 기준처럼 "값이 나쁘게 치우친 것"과 "사건이 끝난 것"은 다르다. 끝난 사건을 위험 공시로 보내지 않는 쪽이 규칙에 맞다.

### [Low] L2. 같은 패턴이 제목에 두 번 나오면 첫 번째만 본다

`pattern.search(title)` 는 첫 매치만 돌려준다. 첫 매치가 해제로 판정되면 그 패턴의 **다음 매치**를 보지 않고 다음 패턴으로 넘어간다
(`classify.py:155-159`). 예를 들어 "관리종목지정해제및관리종목재지정" 같은 제목이 있다면 놓친다. 지금 테스트가 다루는
"매매거래정지해제및관리종목지정"은 **다른** 패턴(관리종목)이 받아 주므로 통과한다. 실제로 이런 제목이 있는지는 확인하지 못했다.
**제안**: `for match in pattern.finditer(title)` 로 바꾸고, 해제가 아닌 첫 매치를 쓴다.

### [Low] L3. "유상증자" 패턴이 철회·결과 공시에도 걸린다

`유상증자` 는 결정뿐 아니라 철회, 발행결과, 청약 관련 제목에도 들어간다. 그 공시들도 HIGH "새로 주식을 발행해 자금을 조달하는 결정이다"
라는 `why` 와 함께 나간다. 철회 공시에 "결정이다"라고 쓰면 사실과 어긋난다. CB(`…발행`)도 비슷하다.
**제안**: 실제 제목 표본으로 범위를 확인한 뒤 `유상증자결정` 으로 좁히거나 `철회` 제외를 더한다.

### [Low] L4. 감사보고서는 모두 HIGH 다(의도된 범위, 소음 관찰)

`감사보고서` 는 모든 회사의 연례 감사보고서 제출에 걸린다. 그래서 3월에는 관심종목마다 HIGH 알림이 하나씩 나간다. docstring 이
"원문에서 의견 종류를 확인할 것"이라고 밝힌 의도된 범위다. 시장 전체(CRITICAL)에는 들어가지 않으므로 채널 소음은 아니다. 다만
관심종목 사용자에게는 HIGH 의 무게가 흐려진다. 의견 종류를 보려면 본문 조회가 필요하다. 이것은 호출량과 맞바꾸는 문제라 그대로 둘 수
있다.

### 잘 된 점

- 우선순위 목록, 정정 표시, 해제 제외를 각각 왜 그렇게 했는지 주석으로 남겼다. 특히 "제목에 해제가 있다고 통째로 버리면 해제와 신규
  지정이 함께 온 공시를 놓친다"는 실제 사례 기반 주석이 좋다(`classify.py:138-142`).
- `why` 가 행동 지시 없이 사실만 말한다. "그러니 파세요"류가 없다.
- 시장 전체 기준(`MARKET_WIDE_MIN_SEVERITY`)과 사건 묶음 열쇠(`same_event_key`)를 한곳에 두어, 알림 채널과 사이트가 어긋나지 않는다.
- `matched` 로 왜 그 종류인지 근거를 남긴다.

## 7. 테스트 현황

- `tests/test_classify.py`(11개 함수, parametrize 포함): 알려진 위험 공시 17건 분류, 일상 공시 미분류, 해제 4종 제외,
  해제+신규지정 조합, 강도 순서, 구체 패턴 우선, 정정 표시, 공백 무시, `why` 의 사실성, 모든 종류에 설명이 있는지.
- `tests/test_alerts.py::test_critical_kinds_outrank_medium`, `tests/test_site_disclosures.py`, `tests/test_explain_disclosures.py`,
  `tests/test_explain_glossary.py`, `tests/test_site_feeds.py` 가 간접으로 쓴다.
- **빈 곳**: DISTRESS 종결·재개류(L1), 같은 패턴 두 번(L2), 유상증자 철회(L3)를 다루는 사례가 없다.
