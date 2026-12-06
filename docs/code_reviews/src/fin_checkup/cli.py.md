# `src/fin_checkup/cli.py` 리뷰

기준 커밋: c28fe7f (2026-12-07)

## 1. 역할

`fin-checkup` 명령(=`python -m fin_checkup.cli`)의 **진입점**. argparse 로 말단 명령 19개(`snapshot`·`disclosures`·`account`·`site` 아래 중첩 포함)를 정의하고, 각 명령을 `async def cmd_*`
로 구현해 `asyncio.run` 으로 돌린다. 명령 대부분은 얇은 접착층이다 — 설정 확인 → `Cache` 열기 → `CheckupService`/`SecClient`/수집기/사이트 빌더
호출 → 터미널 출력. 재무 판정 화면(`_print_checkup`)은 신호등과 함께 **계산식·경계값 한 줄**과 **면책 문구**를 반드시 찍는다(`docs/REGULATORY.md`).

일부러 하지 않는 것:

- 판정·계산을 하지 않는다(engine·service 몫). 키 없는 경로는 공개 사이트의 신호를 **다시 계산하지 않고** 옮긴다(`cli.py:159-164`).
- 인증키를 명령줄 인자로 받지 않는다 — `setup` 은 표준입력·클립보드·대화형만(`cli.py:815-821`).
- 미리보기(`poll --dry-run`, 토큰 없는 콘솔)는 발송 기록을 남기지 않는다(`cli.py:396-400`) — CLAUDE.md 의 함정.
- `/accounts` 이메일 소유 검증을 하지 않는 것은 의도된 설계이고, 키를 잃은 사용자의 복구 수단이 `account issue-key` 다(`cli.py:358-363`).

## 2. 공개 인터페이스

### 진입점

`main(argv=None) -> int` (`cli.py:802-1033`): 로깅을 WARNING·`"%(levelname)s %(message)s"` 로 설정 → 파서 구성 → `asyncio.run(args.func(args))`.
잡는 예외는 세 가지다: `CacheLocked` → 메시지 한 줄·1, `DartError`(020 포함) → "DART 오류: …"·1, `KeyboardInterrupt` → "중지했습니다."·130.
`if __name__ == "__main__": sys.exit(main())`(`cli.py:1036-1037`).

### 하위 명령

| 명령 | 함수(위치) | 주요 인자 | 하는 일 · 부작용 | 종료 코드 |
|---|---|---|---|---|
| `setup` | `cmd_setup` (`50-60`) | `--check` / `--key-stdin` / `--from-clipboard`(상호배타), `--env-file`, `--sec-user-agent`, `--no-verify` | `onboarding.run_setup` 위임. 키를 파일에 쓰고 DART 로 확인(1회). | run_setup 반환값 |
| `sync` | `cmd_sync` (`63-71`) | `--force` | corp_code 매핑 갱신(DART corpCode.xml 1회, DB 쓰기). | 키 없으면 1 |
| `collect` | `cmd_collect` (`74-118`) | `--budget 2000`, `--years`, `--limit`, `--max-minutes`, `--summary-json` | 증분 수집(`collect.collect`). 마지막 줄 `collect-summary {json}`, 파일로도. | 오류 누적 멈춤이면 1, 예산·020·시간 멈춤은 0 |
| `checkup` | `cmd_checkup` (`121-149`) | `query`, `--year`, `--years 5` | 키 있으면 서비스 경로(DART 호출 가능), 없으면 `_checkup_from_site`. | 못 찾으면 1 |
| `us` | `cmd_us` (`275-321`) | `ticker`, `--year`, `--years 5` | SEC 티커 목록(7일 TTL 캐시)·companyfacts·submissions. | 1 / 0 |
| `watch add\|remove\|list` | `cmd_watch` (`324-355`) | `query`, `--chat local` | 관심종목 DB 쓰기. add/remove 는 corp_code 갱신(TTL) 후 검색 첫 결과. | 1 / 0 |
| `poll` | `cmd_poll` (`379-422`) | `--days 0`, `--min-severity`, `--dry-run`, `--daemon`, `--interval 1800` | 관심종목 위험 공시 조회·알림. 텔레그램일 때만 기록·`mark_polled`. | 키 없으면 1 |
| `bot` | `cmd_bot` (`425-486`) | `--channel`, `--interval 1800` | 텔레그램 봇 + 채널 브로드캐스트를 한 프로세스에서. | 토큰·키·봇 확인 실패 1 |
| `serve` | `cmd_serve` (`489-510`) | `--host 127.0.0.1`, `--port 8000`, `--no-worker` | uvicorn 으로 API(+알림 워커). | 의존성 없으면 1 |
| `backfill` | `cmd_backfill` (`513-525`) | `--year`(기본 `default_fiscal_year()`), `--years 2` | 대조군 지표 값 미리 계산(DART 없음). | 0 |
| `snapshot export\|import` | `cmd_snapshot` (`528-547`) | export `--out`, `--db` / import `src`, `--db` | 허용목록 테이블만, export 는 비밀값 목록을 넘겨 검사. | `SnapshotError` 면 1 |
| `disclosures fetch` | `cmd_disclosures` (`550-585`) | `--days 7`, `--out`, `--max-pages 50` | 사전 예산 점검 후 시장 전체 위험 공시 JSON. 020 이면 파일을 바꾸지 않는다. | 1 / 0 |
| `account issue-key` | `cmd_account` (`358-376`) | `email` | 계정 생성(없으면)·API 키 발급, **평문 키를 한 번 출력**. | 이메일 오류 1 |
| `budget` | `cmd_budget` (`588-603`) | — | 오늘(KST) DART 호출량·엔드포인트별, 80% 경고. | 0 |
| `site build` | `cmd_site_build` (`606-685`) | `--year`, `--out site-out`, `--limit`, `--base-url /`, `--images/--no-images`, `--image-workers`, `--disclosures`, `--snapshot`, `--jobs 1`, `--incremental` | 캐시 읽기 전용으로 정적 사이트. | DB 없음·스냅샷 오류·`FileExistsError` 1 |
| `site check` | `cmd_site_check` (`688-709`) | `out_dir`, `--min-companies 0` | 가드·커버리지·SEO 위반 검사. 신선도는 경고만. | 위반 있으면 1 |
| `site links` | `cmd_site_links` (`712-729`) | `out_dir`, `--base-url /` | 깨진 내부 링크. | 있으면 1 |
| `site cards` | `cmd_site_cards` (`732-774`) / `_site_market_cards` (`777-799`) | `stock_code` 또는 `--market`, `--out`, `--year`, `--base-url` | 카드뉴스 PNG(캐시만, 업로드 없음). | 인자 오류 2, 그 밖 1 |

### 출력 헬퍼

- `_format(metric, currency)` (`46-47`): `format.format_metric` 위임.
- `KEYLESS_HINT` (`153-156`): 키 없는 경로의 안내.
- `_checkup_from_site(args)` (`159-230`): MCP 와 같은 `mcp.core.diagnose_company` 로 공개 사이트 JSON 을 읽고 `CheckupResult`/`RedFlag` 를 재구성.
- `_basis(metric)` (`233-241`): "계산식: … · 기준: …". 업종 ⊘ 이면 "이 업종에는 판정 기준을 적용하지 않음".
- `_print_checkup(title, subtitle, result, red_flags, currency)` (`244-272`): 범주별 지표 줄(신호 이모지·라벨·값·비고) + 근거 줄, 위험 신호(🔴 + 규정 안내),
  신호 개수 요약(🟢🟡🔴⚪⊘⚫ 각각 — 종합 점수 아님), `DISCLAIMER`.

## 3. 데이터 흐름 명세

### `checkup` (키 있음 / 없음)

```mermaid
flowchart TD
  A[cmd_checkup] --> K{settings.has_api_key}
  K -- 없음 --> W["_checkup_from_site<br/>SiteSource(FIN_CHECKUP_MCP_BASE_URL 또는 기본)"]
  W --> D[core.diagnose_company]
  D -->|ok| J[source.company → doc JSON]
  J --> R["CheckupResult·RedFlag 재구성(값·신호 그대로)"]
  D -->|ambiguous / year_unavailable / no_data / 기타| M[안내 + KEYLESS_HINT, 1]
  K -- 있음 --> Y["year = --year 또는 default_fiscal_year() (KST)"]
  Y --> S["Cache(settings.fin_checkup_db_path) + CheckupService"]
  S --> E[ensure_corp_codes TTL 7일]
  E --> Q["search(query) → matches[0]"]
  Q --> RUN["service.run(corp, end_year=year, years)"]
  RUN --> P[_print_checkup]
  R --> P
  P --> OUT["표준출력: 지표 줄 + 계산식·경계값 + 위험 신호 + 요약 + DISCLAIMER"]
```

- 연도: 키 있는 경로는 `default_fiscal_year()`(KST, 사업보고서가 다 들어온 달 이후면 작년, 아니면 재작년)를 기본으로 하고, 결과 제목에는 실제
  결과 연도(`data.history[-1].bsns_year`)를 쓴다(`cli.py:140-142`). 키 없는 경로는 사이트가 싣는 한 해뿐이며 다른 해를 요청하면 지어내지 않고 1 로 끝난다(`cli.py:190-195`).
- 금액 단위: `_format` 이 `result.currency` 로 원/달러를 붙인다.
- 기준: 연결/개별 표기는 `latest.fs_div`(`cli.py:144`).

### `us`

티커 목록 캐시(나이 > `corp_code_ttl_days` 면 갱신) → `find_cik` → `SecClient.fetch_history(cik, end_year=args.year, years)` →
이력이 있으면 `fetch_sic` → `sector_for_sic(sic, latest)` → `checkup(latest, prior)` → `detect_red_flags(history, sector)`(market 없음 → 규정 안내 없음).
SEC 클라이언트는 `Cache` 의 `with` 안에서 열고 닫는다.

### `poll` / `bot` / `serve` 의 단일 writer

세 명령 모두 같은 DuckDB 를 쓰기 모드로 연다. 동시에 띄우면 두 번째가 `CacheLocked` → `main` 이 한 줄 메시지로 끝낸다. `serve` 는 API 와 워커를
한 프로세스에 두어 이 충돌을 피한다(`cli.py:489-494`).

### `disclosures fetch` 의 예산

`dart_calls_today(KST)` + `worst_case_calls(max_pages)`(= 감시 공시유형 수 × 페이지) 가 `dart_daily_quota` 를 넘으면 시작하지 않는다(`cli.py:559-566`).
호출은 `on_call=record` 로 `dart_call_log` 에 센다.

## 4. 제어 흐름과 예외 경로

| 예외/상황 | 어디서 | 사용자가 보는 것 |
|---|---|---|
| `CacheLocked` | 모든 `Cache(...)` | "\n{메시지}", 종료 1 |
| `DartError`·`RateLimitExceeded` | 서비스·클라이언트 | "\nDART 오류: [status] message (context)", 종료 1 (키는 메시지에 없다) |
| `KeyboardInterrupt` | `asyncio.run` | "\n중지했습니다.", 종료 130 |
| `httpx.HTTPError`(재시도 소진) | DART·SEC·사이트 | **트레이스백** |
| `SecError` | `cmd_us` | **트레이스백** |
| `ValueError` | `disclosures fetch --days 0`(`disclosures.py:48-49`), 설정 검증 | **트레이스백** |
| `SourceError` | 키 없는 checkup | "공개 사이트(…)에서 읽으려 했지만 실패했습니다: …" + 힌트, 1 |
| `SnapshotError` | snapshot·site build | "스냅샷 오류: …", 1 |
| `DisclosureFormatError` | site build | 경고(Actions 에선 `::warning::`) 후 공시 없이 빌드 |
| `FileExistsError` | site build | 메시지, 1 |
| 텔레그램 토큰 없음 | poll | 콘솔 출력으로 전환, 기록 안 함 |
| 봇 토큰 확인 실패 | bot | 메시지, 1 |

## 5. 불변식과 가정

- 재무 판정을 찍는 화면은 항상 계산식·경계값 줄과 `DISCLAIMER` 를 함께 찍는다(`_print_checkup` 한 곳, `cli.py:257`, `cli.py:272`).
- 신호 요약은 신호별 개수이며 종합 점수를 만들지 않는다(`cli.py:266-271`).
- 인증키·봇 토큰은 출력하지 않는다. 예외: `account issue-key` 는 **발급한 API 키 평문**을 의도적으로 한 번 출력한다(운영자 도구).
- 상대경로 DB(`data/fin_checkup.duckdb`)와 `.env` 는 실행 디렉터리 기준이다.
- 미리보기는 `notified`·마지막 폴링 시각을 갱신하지 않는다.
- `site build`·`site cards` 는 DB 를 읽기 전용으로 열고 DART 를 부르지 않는다.

## 6. 리뷰 소견

**[Medium] 이름이 여러 회사에 맞아도 첫 결과를 조용히 고른다 — `watch add` 는 엉뚱한 회사를 등록할 수 있다** — `cli.py:129-133`, `cli.py:343-347`.
`service.search` 는 이름 부분일치를 이름 길이·이름순으로 최대 20건 돌려준다(`storage/db.py:368-376`). `checkup 삼성`·`watch add 신한` 은 그중 첫 번째로
진행한다. 진단은 제목에 회사명이 찍혀 사용자가 알아챌 수 있지만, `watch add` 는 "등록: ○○" 한 줄 뒤 그 회사의 위험 공시만 오게 되어 원래 회사의
공시를 놓친다. 같은 저장소의 키 없는 경로는 후보가 여럿이면 목록을 보여 주고 1 로 끝난다(`cli.py:186-189`). 제안: 이름과 정확히 같은 후보가 하나면
그것, 아니면 후보 목록(종목코드·이름)을 찍고 1 로 끝내는 규칙을 두 명령에 같이 쓴다(`mcp.core` 의 모호성 판정을 재사용할 수 있으면 더 좋다).

**[Low] 네트워크·SEC·입력 검증 실패가 트레이스백으로 나온다** — `cli.py:1022-1033`. `main` 은 `CacheLocked`·`DartError`·`KeyboardInterrupt` 만 잡는다.
재시도 소진 후의 `httpx.HTTPError`, `SecError`, `disclosures fetch --days 100` 의 `ValueError` 는 스택 전체를 찍는다. 키가 새지는 않지만(메시지 교체·
마스크 필터), 사용자 메시지로는 나쁘다. 제안: `httpx.HTTPError` → "네트워크 오류: {type} — 잠시 뒤 다시", `SecError` → 한 줄, `--days` 는 argparse
`choices=range(1, 91)` 또는 `type` 검증기로 앞단에서 막는다.

**[Low] `cmd_poll`·`cmd_bot` 안의 `except KeyboardInterrupt` 는 닿지 않는다** — `cli.py:408-411`, `cli.py:480-483`. 이 저장소는 Python ≥ 3.11
(`pyproject.toml:14`)이고, 3.11 의 `asyncio.run` 은 Ctrl+C 를 받으면 메인 태스크를 **취소**(코루틴 안에서는 `CancelledError`)한 뒤 바깥에서
`KeyboardInterrupt` 를 올린다. 그래서 안쪽 `except` 대신 `main` 의 분기가 메시지를 찍고, 그 결과 `cmd_poll` 의 `notifier.aclose()`(`cli.py:420-421`)와
`cmd_bot` 의 `notifier.aclose()`(`cli.py:485`)가 건너뛰어진다(프로세스 종료 직전이라 실해는 작다). 제안: `try/finally` 로 `aclose` 를 감싸고 안쪽
`except KeyboardInterrupt` 는 지운다.

**[Low] `account issue-key` 는 이전 키를 폐기하지 않는다** — `cli.py:370-375`, `storage/db.py:795-799`. 새 키를 INSERT 할 뿐이라, "키를 잃었다" 가
"키가 샌 것 같다" 인 경우에도 옛 키가 계속 유효하다. 복구 경로를 운영자 명령으로 둔 설계는 그대로 두고, `--revoke-others` 같은 선택지(기존 키의 `revoked_at`
채우기)를 더할 것을 권한다.

**[Low] 키 있는 `checkup` 은 요청 연도가 없을 때 이전 해를 말없이 보여 준다** — `cli.py:135-148`. `service.run` 이 `end_year` 보고서가 없으면 이전 해로
진단하고(`service.py:257`), CLI 는 제목에 실제 연도만 찍는다. 키 없는 경로(`cli.py:190-195`)와 `site cards`(`cli.py:760-762`)는 같은 상황을 명시적으로
다룬다. `--year` 를 사용자가 직접 줬을 때만이라도 "{year}년 보고서가 없어 {실제}년으로 진단합니다" 한 줄을 권한다.

**[Low] 키 없는 경로가 다른 모듈의 비공개 함수를 쓴다** — `cli.py:204`(`core._metric_from_json`, `mcp/core.py:237`). 사이트 JSON 형식이 바뀌면 두 곳이
함께 깨지는 것은 의도이지만, 이름이 비공개라 `mcp` 쪽에서 "내부 함수" 로 알고 시그니처를 바꿀 수 있다. 공개 이름으로 올리거나 `mcp.core` 에 재구성 함수를 하나 둔다.

**[Info] 파서 기본값이 import 가 아니라 파서 구성 시점에 계산된다** — `cli.py:895`, `cli.py:946`, `cli.py:993`(`default_fiscal_year()`), `cli.py:962`(`os.cpu_count()`).
`main` 을 부를 때마다 다시 계산되므로 문제는 없다. 장기 실행 프로세스가 `main` 을 재사용하지 않는 한 날짜가 묵지 않는다.

잘 된 점

- 판정 화면 출력이 `_print_checkup` 한 곳이라 계산식·경계값·면책 문구가 빠지는 경로가 없다(키 있음·키 없음·미국 모두).
- 키 없는 사용자를 공개 사이트로 보내되 값을 다시 계산하지 않고 출처·기준일·신선도 경고를 적는다(`cli.py:216-222`). 다른 해를 지어내지 않는다.
- 미리보기와 발송의 기록 규칙이 명령 수준에서 분명하다(`record=isinstance(notifier, TelegramNotifier)`).
- `disclosures fetch` 는 최악 호출 수로 사전 점검하고, 020 이면 지난 파일을 빈 목록으로 덮지 않는다(`cli.py:574-578`) — "최근 위험 공시 없음" 으로 오독되는 것을 막는다.
- `DartError` 를 트레이스백이 아닌 한 줄로 바꿔 키·한도 문제를 코드 버그와 구분한다.
- `setup` 이 키를 명령줄 인자로 받는 길을 아예 만들지 않았다.

## 7. 테스트 현황

- `tests/test_cli.py`(7개): 관심종목 add/remove/list, `account issue-key`, `us`(은행 업종 규칙·SIC 실패해도 진행·연도 없이 최신 10-K·계산식/경계값 줄).
- `tests/test_cli_keyless.py`(7개): 키 없는 `checkup` 전 경로(성공·⊘/⚫ 보존·모호한 이름 후보·없는 회사·다른 해 안 지어냄·사이트 장애·계산식 줄).
- 명령별 통합: `test_collect.py`(collect), `test_disclosures.py`(disclosures fetch), `test_snapshot.py`(snapshot), `test_site.py`·`test_site_incremental.py`·
  `test_site_disclosures.py`·`test_site_feeds.py`(site build), `test_site_guard.py`·`test_site_buildinfo.py`(site check), `test_site_links.py`(site links),
  `test_site_cards.py`·`test_site_market_cards.py`(site cards), `test_setup.py`(setup).
- 빈 곳: **키 있는 `checkup`**(서비스 경로 출력), `sync`, `poll`(dry-run 이 기록하지 않음은 `test_alerts.py` 가 워커 수준에서 본다), `bot`, `serve`, `backfill`, `budget`,
  그리고 `main` 의 예외 분기(`CacheLocked`·`DartError` → 1, 트레이스백 경로)는 CLI 수준 테스트를 찾지 못했다.
