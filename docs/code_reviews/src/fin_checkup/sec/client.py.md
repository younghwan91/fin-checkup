# `src/fin_checkup/sec/client.py` 리뷰

기준 커밋: c28fe7f (2026-12-07)

## 1. 역할

SEC EDGAR 의 공개 JSON(티커 목록, companyfacts, submissions)을 받는 **비동기 HTTP 클라이언트**. 인증키 대신 연락처가 든
User-Agent 를 요구하는 SEC 규칙을 생성자에서 강제하고, 호출 사이 0.15초 간격으로 초당 10회 권고를 지킨다(`client.py:3-4`, `client.py:23-24`).
`fetch_history` 는 companyfacts 를 **한 번만** 받아 여러 회계연도를 `sec.normalize` 로 뽑는다.

일부러 하지 않는 것:

- 캐시하지 않는다(티커 목록 캐시는 `cli.cmd_us` 가 `Cache.save_sec_tickers` 로 한다).
- 재시도하지 않는다(DART 와 달리 `with_retry` 를 쓰지 않는다).
- 정규화 규칙을 갖지 않는다(`sec/normalize.py`).

## 2. 공개 인터페이스

| 이름 | 위치 | 설명 |
|---|---|---|
| `TICKERS_URL` | `client.py:22` | `https://www.sec.gov/files/company_tickers.json` — 설정의 `sec_base_url` 과 별개로 고정. |
| `MIN_DELAY = 0.15` | `client.py:24` | 초. |
| `class SecError(RuntimeError)` | `client.py:27-28` | 200/404 가 아닌 응답. |
| `class SecTicker` | `client.py:31-44` | `cik`(문자열, 0 채움 없음), `ticker`, `title`; `cik_padded` → 10자리. |
| `SecClient(settings=None, client=None)` | `client.py:48-63` | User-Agent 가 없으면 `ValueError`. 없으면 `httpx.AsyncClient(timeout=30.0, headers={"User-Agent": …})` 를 만들어 소유. `async with` 지원. |
| `_get(url)` | `client.py:80-84` | 인스턴스 락 안에서 GET 후 `MIN_DELAY` 수면. 상태코드는 보지 않는다. |
| `fetch_tickers() -> list[SecTicker]` | `client.py:86-104` | 200 아니면 `SecError`. dict(`{"0": {...}}`)·list 둘 다 받는다. ticker·cik 이 빈 줄은 버린다. |
| `fetch_company_facts(cik) -> dict \| None` | `client.py:106-115` | 404 → None, 그 밖의 비200 → `SecError`. |
| `fetch_sic(cik) -> str \| None` | `client.py:117-129` | submissions 의 `sic`. 네트워크 오류·비200 → None(INFO 로그). |
| `fetch_financials(cik, fiscal_year) -> Financials \| None` | `client.py:131-135` | companyfacts 1회 + `normalize_company_facts`. `src/` 에 호출자가 없다(Grep). |
| `fetch_history(cik, end_year, years=5) -> list[Financials]` | `client.py:137-154` | 연도 오름차순. `end_year` 가 None 이면 `latest_fiscal_year(facts)`. 그 해에 값이 하나도 없으면 건너뛴다. |

부작용: 네트워크(`www.sec.gov`, `data.sec.gov`), INFO 로그, 수면.

## 3. 데이터 흐름 명세

호출자는 `cli.cmd_us` 하나다(`cli.py:285-299`, Grep `SecClient(`).

```mermaid
sequenceDiagram
  participant CLI as cli.cmd_us
  participant C as Cache
  participant S as SecClient
  participant SEC as SEC EDGAR
  CLI->>C: sec_tickers_age()
  alt 없음·7일 초과
    CLI->>S: fetch_tickers()
    S->>SEC: GET company_tickers.json
    SEC-->>S: {"0": {cik_str, ticker, title}, …}
    S-->>CLI: list[SecTicker]
    CLI->>C: save_sec_tickers
  end
  CLI->>C: find_cik(ticker)
  CLI->>S: fetch_history(cik, end_year=args.year, years)
  S->>SEC: GET /api/xbrl/companyfacts/CIK##########.json
  SEC-->>S: facts
  S->>S: end_year 없으면 latest_fiscal_year(facts)
  loop year = end_year−years+1 .. end_year
    S->>S: normalize_company_facts(facts, year) (None 이면 건너뜀)
  end
  S-->>CLI: list[Financials] (USD)
  CLI->>S: fetch_sic(cik) (history 가 있을 때만)
  S->>SEC: GET /submissions/CIK##########.json
  S-->>CLI: "6021" 등 | None
```

- 금액 단위는 USD(`Financials.currency="USD"`), 회계연도는 결산일 기준(`sec/normalize._fiscal_year_of`).
- `fetch_history` 결과의 연도는 **빠질 수 있다**(그 해 10-K 값이 없으면). 이 목록은 그대로 `detect_red_flags` 로 간다(`cli.py:318`).

## 4. 제어 흐름과 예외 경로

| 상황 | 처리 | 사용자가 보는 것 |
|---|---|---|
| User-Agent 없음 | 생성자 `ValueError` | `cmd_us` 가 먼저 검사해 안내 문구를 찍는다(`cli.py:277-282`). |
| 티커 목록 비200 | `SecError` | `cli.main` 이 잡지 않아 트레이스백. |
| companyfacts 404 | None → `fetch_history` 는 `[]` | "…의 10-K를 찾지 못했습니다."(`cli.py:301-304`) |
| companyfacts 403/429/5xx | `SecError` | 트레이스백. |
| 네트워크 오류(티커·companyfacts) | `httpx.HTTPError` 그대로 | 트레이스백. |
| submissions 실패 | None, INFO 로그 | "업종 정보 없음 — 일반 기준으로 판정"(`cli.py:311`). |
| submissions 200 인데 JSON 아님 | `resp.json()` 의 `ValueError` — **잡지 않는다** | 트레이스백(아래 소견). |

## 5. 불변식과 가정

- 모든 요청에 User-Agent 헤더가 실린다(소유 클라이언트일 때). 외부에서 `client` 를 주입하면 헤더 책임은 주입한 쪽에 있다.
- 한 인스턴스 안에서 요청은 직렬화되고 요청 뒤 0.15초 쉰다 → 초당 최대 약 6.7회.
- CIK 는 10자리로 0 을 채워 URL 에 넣는다.

## 6. 리뷰 소견

**[Low] 일시적 실패에 재시도가 없고, 실패가 트레이스백으로 나온다** — `client.py:80-84`, `client.py:113-114`, `cli.py:1022-1033`.
SEC 는 과호출 시 403/429 를 준다. 지금은 첫 실패가 곧 `SecError`/`httpx.HTTPError` 이고 `cli.main` 은 `CacheLocked`·`DartError`·
`KeyboardInterrupt` 만 잡는다. 제안: `dart.retry.with_retry` 를 재사용하되 `is_retryable` 에 `SecError` 상태코드(429·5xx)를 반영하고,
`cli.main` 에 `SecError` 를 한 줄 메시지로 바꾸는 분기를 추가한다.

**[Low] `fetch_sic` 가 JSON 파싱 실패를 잡지 않는다** — `client.py:128`. 함수의 약속은 "못 받으면 None — 진단은 계속한다" 인데
200 + 비JSON(혹은 dict 가 아닌 JSON)이면 `ValueError`/`AttributeError` 로 진단 전체가 멈춘다. `try` 범위를 `resp.json()` 까지 넓히고
`isinstance(payload, dict)` 를 확인한다.

**[Low] 설정과 하드코딩이 섞여 있다** — `client.py:22`, `client.py:60`. `sec_base_url` 은 설정으로 바꿀 수 있는데 티커 URL 과 타임아웃(30초)은
고정이다. 테스트·프록시 환경에서 한쪽만 바뀐다. 타임아웃은 `dart_timeout` 처럼 `sec_timeout` 설정으로, 티커 URL 은 `sec_www_url` 같은 설정으로 뺄 것을 권한다.

**[Low] `fetch_financials` 는 쓰이지 않는다** — `client.py:131-135`. `src/` 에 호출자가 없다(Grep). 매번 companyfacts 전체(대형 기업은 수 MB)를
받으므로, 누가 연도별로 이것을 부르면 `fetch_history` 의 "한 번만 받는다" 최적화가 무너진다. 지우거나 docstring 에 경고를 단다.

잘 된 점

- `fetch_history` 가 companyfacts 를 한 번만 받아 여러 해를 뽑는다(테스트 `test_fetch_history_makes_one_request_for_many_years`).
- `end_year` 없이 부르면 결산월이 다른 회사(AAPL 9월·WMT 1월)도 "가장 최근 10-K" 로 맞춘다 — 달력 기준 기본값의 함정을 피했다.
- SIC 조회 실패를 진단 실패로 만들지 않고 화면에 사실("업종 정보 없음")로 적는다.

## 7. 테스트 현황

- `tests/test_sec.py`(41개 중 클라이언트 관련): `test_user_agent_is_required`, `test_fetch_tickers`, `test_user_agent_header_is_sent`,
  `test_company_facts_404_returns_none`, `test_company_facts_error_raises`, `test_fetch_history_makes_one_request_for_many_years`,
  `test_fetch_history_without_end_year_ends_at_the_latest_10k`, `test_fetch_sic`.
- `tests/test_cli.py`: `test_us_checkup_still_runs_when_sic_lookup_fails`, `test_us_without_year_shows_the_latest_10k` 등 CLI 통합.
- 빈 곳: 403/429 응답, `fetch_sic` 의 비JSON 200, 요청 간 지연, 연도가 빠진 history 는 테스트가 없다.
