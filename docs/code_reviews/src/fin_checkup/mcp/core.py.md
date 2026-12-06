# `src/fin_checkup/mcp/core.py` 심층 리뷰

기준 커밋: c28fe7f (2026-12-07)

## 1. 역할

MCP 도구 8개 중 7개가 돌려줄 값(dict)을 만든다. 나머지 하나 `setup_guide` 는 `mcp/guide.py` 가 맡는다. MCP 프로토콜은 모른다.
`server.py` 가 감싸서 노출하고, 테스트와 다른 클라이언트가 그대로 부를 수 있다(`core.py:1`). 데이터는 `Source`(사이트 JSON, 로컬
DuckDB, DART 라이브)에서 받는다. 이 모듈은 받은 JSON 을 **다시 판정하지 않고** 에이전트가 쓰기 좋은 모양으로 고쳐 담는다.

규제 선(`core.py:3-7`, `docs/REGULATORY.md`):

- 측정값만 다룬다. 판정은 사이트 JSON(= `metrics.engine`)에 이미 있는 것을 쓰고, '왜 이 색' 문장은 `explain.why_color` 를 쓴다.
  새 판정, 종합 점수, 순위를 만들지 않는다.
- 없는 값은 None(⚫)이다. 사이트에 없는 연도는 '없다'고 답한다.
- 모든 결과에 `DISCLAIMER` 와 출처 링크를 붙인다.

일부러 맡지 않는 것: 데이터 수집·캐시(`client.py`, `live.py`), MCP 등록·입력 검증(`server.py`), 설치 안내 본문(`guide.py`).

## 2. 공개 인터페이스

### 상수

| 이름 | 위치 | 설명 |
|---|---|---|
| `MAX_COMPARE = 4`, `SEARCH_LIMIT = 10` | `core.py:29-30` | |
| `SIGNAL_ORDER` | `core.py:32-39` | 🟢🟡🔴⚪⊘⚫ 순서다. "나쁜 쪽부터 줄 세우지 않는다." |
| `SIGNAL_LEGEND`, `POLICY` | `core.py:41-80` | MCP 리소스 `fin-checkup://legend`·`policy` 의 본문이다. POLICY 끝에 `DISCLAIMER` 가 붙는다. |
| `PRESENTATION_GUIDANCE`, `COMPARE_GUIDANCE` | `core.py:82-102` | 결과에 실어 에이전트에게 보여 주는 법을 지시한다. |
| `ToolInputError(ValueError)` | `core.py:105-106` | 메시지를 사용자·모델에게 그대로 보여 준다. |

### 도구 함수

| 함수 | 위치 | 입력 | 출력 `status` | 예외 | 부수효과 |
|---|---|---|---|---|---|
| `search_companies(source, query, limit=10)` | `core.py:164-183` | 이름·코드·초성 | (status 키 없음) `query, count, results[], note, disclaimer` | 빈 검색어면 `ToolInputError`. 출처 실패면 `SourceError` | 출처 조회. 결과가 없으면 `refresh_companies()`(DART 라이브) |
| `resolve_company(source, query)` | `core.py:186-191` | | `(found \| None, candidates)` | `SourceError` | 위와 같다 |
| `diagnose_company(source, company, year=None)` | `core.py:432-535` | 회사, 사업연도 | `ok`, `ambiguous`, `not_found`, `no_data`, `year_unavailable` | 빈 입력이면 `ToolInputError`. `SourceError` | 회사 JSON 과 공시 피드 조회 |
| `compare_companies(source, companies)` | `core.py:541-620` | 2~4개 | `ok`(2곳 이상 풀림) 또는 `insufficient` | 개수가 맞지 않으면 `ToolInputError`. `SourceError` | 회사마다 조회 |
| `explain_metric(source, key_or_label)` | `core.py:626-670` | 키·이름 | `ok` 또는 `not_found`(전체 목록 포함) | 빈 입력이면 `ToolInputError` | 없음(동기, 로컬 데이터) |
| `recent_risk_disclosures(source, company=None, days=7, limit=30)` | `core.py:676-716` | | `ok` 또는 `_unresolved` 결과 | 피드가 없으면 `SourceError` | 피드 조회 |
| `data_status(source)` | `core.py:722-747` | | `ok` | `SourceError` | `build.json` 조회 |
| `setup_status(source, check_key=False)` | `core.py:753-826` | | `ok` | (사이트 실패는 결과 안에 담는다) | `check_key` 면 `onboarding.validate_key` 로 DART 를 한 번 부른다. **키 값은 결과에 넣지 않는다.** |
| `banned_in(obj, proper_nouns=())` | `core.py:829-834` | 결과 객체 | 금지 표현 목록 | | 테스트·자체 점검용 |

## 3. 데이터 흐름 명세

호출부(Grep): `mcp/server.py`(모든 도구), `cli.py:159-`(`_checkup_from_site`: 키 없는 `checkup` 이 `core.diagnose_company` 를 SiteSource 로 부른다), `tests/test_mcp.py`, `tests/test_mcp_setup.py`,
`tests/test_quarter.py`, `tests/test_gemini_extension.py`.

### `diagnose_company`

```mermaid
flowchart TD
  Q[company 문자열] --> R[resolve_company: search-index.json]
  R -- 없음 또는 여럿 --> U[_unresolved: not_found 또는 ambiguous + candidates]
  R -- 하나 --> C[source.company code, year → api/c/code.json]
  C -- NotFound --> ND[no_data]
  C --> Y{year 요청 != fiscal_year?}
  Y -- 예 --> YU[year_unavailable + 개인 키 안내]
  Y -- 아니오 --> M[metrics마다 _metric_view: signal·value·formula·thresholds·peer·last_year·why]
  M --> F[_feed: data/disclosures.json → for_company]
  F --> O[ok: summary 사실 문장, sources, data_freshness, presentation_guidance, disclaimer]
```

- `_metric_view`(`core.py:315-346`)는 사이트 JSON 의 지표 한 칸을 그대로 옮긴다. 다만 `value` 는 `_finite` 로 NaN·inf·bool 을
  None 으로 바꾼다. `why` 는 `_metric_from_json` → `Metric`·`PeerStat`·`SelfDelta` 를 재구성해 `why_color` 를 부른다. 재구성에
  실패하면 None 이다. 문장을 지어내지 않는다.
- `_metric_from_json` 은 경계값의 정수를 실수로 바꾸지 않는다(`_bound`). 경계값 문장이 사이트와 글자 그대로 같아야 하기 때문이다.
  `proxy` 는 "경계값이 있는데 ⚪"에서 거꾸로 추론한다(`core.py:262-263`).
- `_summary`(`core.py:361-383`)는 회사·연도·보고서 기준, 업종, 신호 수(고정 순서), 🔴·🟡·⊘·⚫ 지표 이름, 재무 위험 신호, 기간 안의
  위험 공시 건수를 **사실 문장**으로만 만든다.
- 출처 링크: 사이트에 있는 회사면 회사 페이지와 JSON 을 준다. DART 라이브로 받은 연도면 "최신 사업연도" 페이지만, 사이트에 없는
  회사면 사이트 링크를 주지 않는다(`core.py:481-494`).

### `compare_companies`

입력 순서대로 회사를 풀고, 같은 종목코드는 한 번만 넣는다. 지표는 `engine.METRIC_DEFS` 순서로 행을 만든다. `values[i]` 가
`companies[i]` 다. 회사 JSON 에 그 지표가 없으면 ⚫ 와 `value=None` 이다(`core.py:589-592`).

### `recent_risk_disclosures`

피드의 `[begin, end]` 안에서 `days` 를 자른다. 회사를 주면 `for_company`, 아니면 `market_wide`(같은 사건 묶음 적용)다. 피드가
수집 상한에 걸렸으면(`truncated_types`) note 에 그렇게 알린다.

## 4. 제어 흐름과 예외 경로

- 사용자 입력 오류는 `ToolInputError` 다. `server.guarded` 가 `ToolError` 로 바꿔 모델에 문장을 그대로 보여 준다.
- 출처 실패는 `SourceError` 다. 같은 방식으로 `ToolError` 가 된다. `SiteSource` 는 예전 사본이 있으면 예외 대신 `stale=True` 로
  돌려준다. 이 모듈은 그 값을 `data_freshness.note` 로 드러낸다.
- 공시 피드 실패는 진단을 실패시키지 않는다. `disclosures_note` 에 사유를 적고 `recent_risk_disclosures=None` 으로 둔다
  (`core.py:476-479`, `527-530`).
- 사이트 JSON 스키마가 바뀌어 지표 하나를 해석하지 못하면 `why=None` 으로 비운다(`core.py:306-308`). 반면 `found["code"]`,
  `m["label"]`(`core.py:374`) 같은 직접 인덱싱은 `KeyError` 로 올라간다. 이것은 `guarded` 가 잡지 않으므로 MCP 일반 오류가 된다.
- 재시도·타임아웃은 이 모듈에 없다. 출처가 맡는다.

## 5. 불변식과 가정

- 결과의 모든 분기(`ok`, `ambiguous`, `not_found`, `no_data`, `year_unavailable`)에 `disclaimer` 가 있다. 예외는 §6 L3 의 비교
  `unresolved` 항목이다.
- 신호는 사이트 JSON 의 `signal.key` 를 그대로 쓴다. 이 모듈에서 경계값과 값을 비교해 색을 다시 정하지 않는다.
- 회사 순서는 입력 순서, 검색 순서는 "얼마나 맞았나 → 이름순"이다. 지표값으로 정렬하는 코드가 없다.
- `SiteSource` 는 회사마다 최신 사업연도 하나만 싣는다고 가정한다. 다른 연도는 `year_unavailable` 이다.
- "⚪ + 경계값 있음 ⇔ proxy" 가정은 엔진의 현재 규칙에 기댄다(`engine.py:48-50`).

## 6. 리뷰 소견

### [Low] L1. 영문이 섞인 종목코드는 정확 일치 경로를 타지 못한다

`_resolve` 는 `q = normalize_name(query)`(소문자)와 `str(i.get("code"))`(원래 대소문자)를 비교한다(`core.py:196-199`). KRX 신형
코드처럼 영문이 들어간 코드(`site/build.py:89` 주석 "신형은 영문 포함")는 대문자라서 정확 일치가 늘 실패한다. 그다음
`_search` 는 `code.lower()` 로 비교하므로(`core.py:115`) 대개 후보 하나로 풀리기는 한다. 하지만 이름·초성에 같은 문자열을 가진
회사가 있으면 `ambiguous` 가 된다.
**제안**: `str(i.get("code")).lower() == q` 로 맞춘다. 영문 코드 하나를 픽스처에 넣는다.

### [Low] L2. 비교에서 사업연도가 섞여도 알리지 않는다

사이트는 회사마다 **그 회사의** 최신 사업연도를 싣는다. A 는 2025, B 는 2024 일 수 있다. `compare_companies` 는 열마다
`fiscal_year` 를 담지만, `COMPARE_GUIDANCE` 와 `note` 는 연도가 다를 수 있다는 점을 말하지 않는다(`core.py:97-102`, `617`).
에이전트가 서로 다른 해의 값을 같은 해처럼 나란히 놓을 수 있다.
**제안**: 열들의 `fiscal_year` 가 다르면 `note` 에 "회사마다 사업연도가 다릅니다: …"를 더한다.

### [Low] L3. 비교의 `unresolved` 항목 모양이 제각각이다

회사를 찾지 못하면 `_unresolved` 형식(`status`, `message`, `candidates`, `disclaimer`)이다. 데이터가 없으면 `message` 와
`disclaimer` 가 없는 dict 다(`core.py:566-568`). 같은 회사를 두 번 넣으면 아무 표시 없이 빠진다(`core.py:560-561`). 2개를 넣었는데
같은 회사면 `insufficient` 가 되고, 사유가 비어 있다.
**제안**: 세 경우 모두 `status`·`query`·`message` 를 갖추게 한다. 중복은 `status="duplicate"` 로 알린다.

### [Low] L4. "17개"가 문자열에 박혀 있다

`explain_metric` 의 not_found 메시지(`core.py:644`)가 "아래 17개 중에서"라고 쓴다. 같은 응답의 `available` 은 `explainers()` 의
실제 개수다. 지표가 늘거나 줄면 문장만 틀린다. `server.py:68`·`302` 도 같다.
**제안**: `f"아래 {len(every)}개 중에서"` 로 바꾼다.

### [Low] L5. 직접 인덱싱 `KeyError` 가 도구 오류 문장으로 바뀌지 않는다

`_summary` 의 `m["label"]`(`core.py:374`), `flags` 의 `f["label"]`(`379`), `found["code"]`(`439`) 는 스키마가 어긋나면 `KeyError`
다. `server.guarded` 는 `ToolInputError`·`SourceError` 만 바꾸므로, 이 경우 모델은 의미 없는 내부 오류를 받는다. 같은 모듈의 `_why` 는
이런 상황을 이미 "비워 둔다"로 다룬다.
**제안**: `.get()` 으로 바꾸거나, `diagnose_company` 의 본문을 `except (KeyError, TypeError)` 로 감싸 "출처 형식이 예상과 다릅니다"
`SourceError` 로 바꾼다.

### [Low] L6. `_summary` 가 이름이 없을 때 `None(...)` 을 쓴다

`company.get('name')` 이 None 이면 "None(005930, …)" 문장이 된다(`core.py:366`). 사실 문장에 None 글자가 들어가면 모델이 그대로
옮길 수 있다.

### 잘 된 점

- 규제 선을 결과 데이터 자체에 싣는다(`presentation_guidance`, `disclaimer`, `note`). 도구 설명에만 적는 것보다 모델이 따르기 쉽다.
- 판정을 다시 하지 않는다. 신호는 사이트 JSON 그대로이고, '왜 이 색' 문장은 사이트와 같은 함수다. 그래서 MCP 와 사이트가 다른 말을
  할 수 없다.
- 데이터가 없을 때 경로가 꼼꼼하다. ⚫ 은 None, 없는 연도는 `year_unavailable`, 없는 회사는 링크를 주지 않는다. 오래된 사본은
  `stale` 로 알린다.
- 경계값 정수를 실수로 바꾸지 않는다. '0%' 와 '0.0%' 같은 표기 차이까지 사이트와 맞춘다(`core.py:240`).
- `setup_status` 가 키 값을 결과에 넣지 않고, "있다/없다"와 출처만 준다. note 로 "키를 채팅에 붙여 넣으라고 하지 마세요"를 명시한다.

## 7. 테스트 현황

`tests/test_mcp.py`(32개)는 검색(이름·코드·초성, 순서, 빈 검색), 진단(모든 지표에 계산식·경계값·why, 공시 포함, ⚫·⊘ 보존, 모호·없음,
없는 연도, 피드 실패), 비교(고정 순서·승자 없음, 2~4 제한), 지표 해설, 최근 공시(시장·회사), 데이터 상태, 로컬 출처, 서버 도구 목록,
MCP 호출, 입력·네트워크 오류, 금지 표현을 다룬다. `tests/test_mcp_setup.py` 는 `setup_status`·`setup_guide` 를 다룬다.
`tests/test_quarter.py` 는 `latest_quarter` 전달을 다룬다.

빈 곳: 영문 종목코드 정확 일치(L1), 사업연도가 다른 회사 비교(L2), 같은 회사 중복 입력(L3), 회사 JSON 필수 키 누락(L5).
