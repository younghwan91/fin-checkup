# ROADMAP

2026-12-07 정적 감사(`AUDIT_MASTER.md`, 기준 `c28fe7f`)와 파일별 심층 리뷰에서 나온 할 일을 우선순위로 줄 세운 것이다.
줄 번호는 `main` `3ded0a9` 에서 다시 확인했다.

- **완료 기준**: P1 항목이 모두 PR 머지(CI 초록)로 닫히고, PR 마다 같은 문제가 다시 생기지 않게 막는 테스트·가드가 들어간다.
  P2·P3 는 이 문서의 표에 PR 번호를 적거나 "하지 않음 + 이유" 로 닫는다.
- **ID**: `A-*`·`B-*`·`C-1` 은 `AUDIT_MASTER.md`. `R-*` 은 그 뒤 심층 파일 리뷰·정적 테스트 작성에서 코드를 읽어 확인한 추가 발견이다(아래 표에 출처).
- High 3건(A-1·A-2·B-2)은 `fix/audit-critical-high` 에서 고치고 있어 여기서 뺐다.

## 원칙 — 로드맵이 넘지 않는 선

- **측정 도구다.** 종목 추천·순위·판단 근거를 감춘 종합 점수를 만들지 않는다. 신호등에는 계산식·경계값을 늘 같이 낸다(`docs/REGULATORY.md`).
- **데이터가 없으면 없다고 한다.** 못 찾은 값은 ⚫(0 으로 채우지 않는다), 업종에 뜻 없는 지표만 ⊘. 반대로 값이 있는데 "못 찾았다" 고 적는 것도 같은 결함이다.
- **경계값은 바꾸지 않는다.** `metrics/engine.py` 경계값은 실제 시장 분위수로 맞춘 것이다. 고치는 것은 문장·표시·판정 누락이지 경계가 아니다.
- **일부러 남긴 절충은 묻기 전엔 건드리지 않는다**: Cache 프로세스 전역 RLock, `/accounts` 이메일 미검증, DART `020` 재시도 안 함, `ruff format` 미강제.
- **텔레그램 발송은 실제 API 로 검증된 적이 없다.** 알림 경로 항목은 코드 경로의 결함이지 운영 중 장애가 아니다. 채널 선택은 오너가 한다.

## 지금 — 진행 중인 PR

| PR(브랜치) | 내용 | 끝나면 |
|---|---|---|
| #176 `fix/audit-critical-high` | A-1 알림 워커 페이지 상한 잘림, A-2 빠진 해를 건너뛴 "N년 연속", B-2 DART 연결 재사용 | 아래 R-1(공유 스로틀)이 B-2 의 공유 클라이언트 위에 얹힌다 |
| `refactor/type-hints-and-docstrings` | 타입 힌트·독스트링 래칫, 죽은 코드 B-11~B-18 제거 | mypy 오류 0 → S-1 |
| `refactor/typed-configs-and-schemas` | 설정을 타입 있는 묶음으로 | S-5(환경변수 한곳으로)의 바탕 |
| #178 정적 테스트 보강 | 엣지 케이스 테스트(R-8~R-11 을 찾은 작업) | 찾은 결함은 아래 표로 |
| `docs/roadmap-and-issues` | 이 문서 + 상위 10건 이슈 | — |

#173 에서 CI 가 lint·typecheck·test 잡으로 나뉘었다. typecheck 는 아직 `continue-on-error` 다(`.github/workflows/ci.yml`).

## 다음

P1 = 사용자에게 틀린 사실을 보이거나 운영 예산·일일 작업을 깨뜨림. P2 = 잠재 결함·눈에 띄는 비용. P3 = 정리.
☆ 는 이슈가 있는 항목이다. ☆1~☆10 은 아래 "이슈" 표의 순서다.

### 정확성 — 데이터를 사실대로

| 우선 | ID | 위치 | 할 일 | 완료 기준 | 검증 |
|---|---|---|---|---|---|
| P1 ☆02 | R-5 | `api/schemas.py:15-18`, `app.py:43-47` | API·Streamlit 면책 문구를 정본 `disclaimer.DISCLAIMER` 로 | 문구를 정의하는 곳이 `disclaimer.py` 하나 | `body["disclaimer"] == DISCLAIMER`, 소스에 다른 면책 정의가 없는지 가드 |
| P1 ☆03 | R-8 | `metrics/engine.py:83-85`, `:697-699` | 분모(유동부채·자산총계 등)가 0 으로 공시되면 ⚫ 는 두되 "계정을 찾지 못했다" 대신 "분모가 0" 이유 문장(#170 매출 0 과 같은 결) | 계정이 있는데 '못 찾았다' 고 적는 경로 0 | 분모 0 픽스처로 지표별 note 확인 |
| P1 ☆06 | R-4 | `cli.py:133`, `:347`, `api/app.py:235`, `:259`, `alerts/bot.py:135` | 이름 검색이 여러 곳에 맞으면 첫 번째를 조용히 고르지 않고 후보를 보여 준다(봇 `/watch` `alerts/bot.py:111-114`·MCP `mcp/core.py:186-221` 는 이미 그렇게 한다) | `watch add 삼성` 이 등록하지 않고 후보를 낸다 | CLI·API·봇 `/unwatch` 후보 2개 이상 테스트 |
| P1 ☆07 | R-2 | `metrics/redflags.py:121-132`, `cli.py:318` | 미국 기업(시장 없음)의 자기자본 ≤ 0 을 국내 상장규정 용어 "완전자본잠식" 대신 사실 문장으로 | `market=None` 에서 국내 규정 용어가 안 나온다 | `detect_red_flags(..., market=None)` 제목 확인 |
| P2 ☆09 | A-10·R-9 | `metrics/engine.py:352-356` | 전년 적자 뒤 손익 0 은 "적자가 이어지고" 가 아니고, 손실이 같으면 "커졌다" 가 아니다. 신호는 그대로, 문장만 | 0·같음·줄음·커짐 네 경우 문장이 사실과 맞다 | `_turnaround` 파라미터 테스트 |
| P2 ☆10 | A-7·R-10 | `format.py:68-86`, `site/charts.py:239`, `:246`, `format.py:42-43` | 엔·위안 차트 단위를 "달러" 로 적지 않는다. `compact=False` 음수 USD 가 `$-1,500,000` 이 아니라 `-$1,500,000` | 통화별 단위 이름·부호 위치가 `compact=True` 와 같다 | `chart_scale([5e9], "JPY")`, 음수 USD 테스트 |
| P2 | A-12 | `storage/db.py:360-366` | 종목코드 중복이 실캐시에 있는지 쿼리 하나로 먼저 확인. 있으면 상장 시장·`modify_date` 순으로 고른다 | 확인 결과를 이 표에 기록 | 확인 쿼리(AUDIT 부록 A-12), 있으면 중복 픽스처 테스트 |

### 운영 안정성

| 우선 | ID | 위치 | 할 일 | 완료 기준 | 검증 |
|---|---|---|---|---|---|
| P1 ☆01 | C-1 | `alerts/worker.py:133` | 워커의 DART 호출을 `dart_call_log` 에 기록 | `cli budget`·`/health`·`collect` 예산이 워커 호출을 센다 | `poll` 1회 뒤 오늘 합계 = 요청 수 |
| P1 ☆04 | R-3 | `dart/client.py:209`, `collect.py:249-256` | HTTP 200 + JSON 아닌 본문(점검 페이지 등)을 `DartError` 로 바꿔 올린다 | 한 건의 깨진 응답이 `collect` 전체를 멈추지 않는다 | HTML 본문 모킹 → 그 조합만 실패로 세고 계속 |
| P1 ☆05 | A-5 | `api/app.py:220-240` | `/checkup` 에 일별 한도 가드와 올 수 없는 사업연도(≤ 기본연도+1) 검증 | 한도 근처·미래 연도면 DART 0 건, 캐시만 | 한도 채운 캐시로 respx 호출 0 확인 |
| P1 ☆08 | R-7 | `collect.py:169-187`, `:194-214`, `:235` | 시간 제한을 개황·분기 루프에서도 본다 | `--max-minutes` 를 넘으면 어느 단계든 멈추고 스냅샷 단계로 간다 | 개황·분기 단계 시간 초과 테스트 |
| P2 | R-6 | `api/app.py:235` | DART 오류가 500 으로 나간다 → 020 은 503+`Retry-After`(다음 KST 자정), `DartError` 502, 네트워크 504 | 원인별 상태 코드, 메시지에 인증키 없음 | 예외별 응답 코드·본문 테스트 |
| P2 | A-9 | `storage/db.py:346-347`, `:624-650`, `:883-892` | 지우고 다시 넣는 쓰기를 트랜잭션으로, 빈 corp-code 목록은 거부 | 중간 실패에 이전 행이 남는다 | `_bulk_insert` 실패 주입 테스트 |
| P2 | R-1 | `dart/client.py:142`, `:170`, `:187-188`, `service.py:70-73` | `DART_MIN_DELAY` 스로틀이 클라이언트마다라 동시 API·MCP 요청이 DART 를 병렬로 친다 → 프로세스(서비스) 단위로 공유. B-2 공유 클라이언트 위에 | 동시 요청 두 개가 0.3초 간격을 지킨다 | 가짜 시계로 동시 요청 간격 테스트 |
| P2 | A-6 | `dart/client.py:66`, `:79`, `alerts/telegram.py:98`, `:119`, `:151` | httpx 로그 마스크에 `/bot<토큰>` 경로를 더한다 | INFO 로그에 토큰이 안 남는다 | caplog 테스트 |
| P3 | A-8 | `dart/retry.py:27`, `collect.py:51` | DART 개발가이드 상태표로 `901` 의미를 확인한 뒤, 영구 오류면 재시도에서 빼고 키 오류로 | 확인 날짜·출처를 주석에 | `tests/test_retry.py:28` 이동 |
| P3 | R-11 | `dart/retry.py:93-95` | `RetryPolicy(max_attempts=0)` 이 `python -O` 에서 `raise None` → 생성 시 1 이상 검증 | 0 이하를 생성 시 거부 | `ValueError` 테스트 |
| 대기 | A-3·A-4·A-11 | `alerts/worker.py`, `cli.py:466-471` | 텔레그램 아닌 수신자 거르기, 채널 조회 기간 순서, 회차 걸친 같은 사건 묶기 | 알림 채널 결정 뒤 | AUDIT 부록 테스트 |

### 성능

수치는 코드 경로 추정이다. 고치기 전에 한 번 재고, PR 에 전·후 숫자를 적는다.

| 우선 | ID | 위치 | 할 일 | 완료 기준 | 검증 |
|---|---|---|---|---|---|
| P2 | B-4 | `service.py:410`, `storage/db.py:501-510` | `backfill` 을 배치마다 트랜잭션 하나로(매 Pages 배포·collect 에서 돈다) | 회사마다 자동 커밋 0 | 결과가 회사별 저장과 같은지 비교 테스트 |
| P2 | B-6 | `api/app.py:220-240` | `/checkup` 의 동기 DuckDB·계산을 이벤트 루프 밖으로 | 느린 진단이 같은 루프의 워커를 막지 않는다 | 동시 요청 중 워커 틱 확인 |
| P2 | B-1 | `service.py:313-408` ← `site/build.py:105` | 정적 빌드에서만 대조군 범위를 (범위, 연도)마다 한 번 읽는다 | 조회 수가 O(그룹) | memo 켬/끔 `Checkup.peers` 동일 + 쿼리 수 |
| P2 | B-3 | `service.py:192-207`, `:250` | 한 회사 이력을 범위 쿼리 하나로 | 회사당 DuckDB 왕복 ≤ 3 | 연도별 조회와 같은 결과 |
| P2 | B-5 | `site/charts.py:204-207` | 재작성 비교 `checkup()` 을 연도마다 한 번 | 회사당 `checkup()` ~10회 | 호출 수 카운트 |
| P3 | B-7~B-10 | `app.py:392`, `snapshot.py:88`, `site/build.py`·`render.py`, `storage/db.py:849` | Streamlit 캐시, 비밀값 검사 한 번 읽기, 빌드 잔손질, 호출 기록 upsert | 각 AUDIT 부록 | 각 AUDIT 부록 |

### 구조 — 가는 방향

`service.py` 가 유일한 조율 계층이고, 판정은 `metrics/` 에만, 설정은 `config.py` 에만 있는 모양으로 간다.

| 우선 | ID | 위치 | 할 일 | 완료 기준 | 검증 |
|---|---|---|---|---|---|
| P1 | S-1 | `.github/workflows/ci.yml` typecheck, `pyproject.toml [tool.mypy]` | 타입 힌트 PR 뒤 mypy 를 막는 검사로(`continue-on-error` 제거, 필수 검사), 그다음 `check_untyped_defs` 를 켠다 | mypy 빨강이면 머지 불가 | CI |
| P2 | S-2 | `cli.py:275-321` | `cli us` 가 `SecClient`·엔진을 직접 부른다 → `service` 에 미국 진단 함수를 두고 CLI 는 출력만 | CLI 가 `metrics`·`sec` 를 import 하지 않는다 | 서비스 함수 단위 테스트 + import 가드 |
| P2 | S-3 | `format.py:9`, `metrics/redflags.py:14` | `metrics` ↔ `format` 순환을 끊는다(`MONEY`·지표 표시를 잎 모듈이나 `presentation` 으로) | `format` 이 `metrics` 를 import 하지 않는다 | AST import 그래프 테스트(금지 간선 목록) |
| P2 | S-4 | `storage/db.py:23` → `quarter.py:26-27` | `KeyAccountRow` 를 `models` 로 옮겨 `storage` 가 `metrics` 를 끌어오지 않게 | `storage` → `metrics` 간선 0 | S-3 과 같은 가드 |
| P2 | S-5 | `mcp/client.py:373-390`, `cli.py:170`, `onboarding.py:197`, `site/buildinfo.py:65` | 환경변수를 `config.Settings` 한곳에서 읽는다. 지금 `FIN_CHECKUP_DB_PATH` 는 MCP 출처 선택에서 `.env` 값이 무시된다 | `os.environ` 직접 읽기가 허용 목록(설정 폴더 탐색 등) 밖에 없다 | 소스 스캔 가드 + `.env` 값 반영 테스트 |
| P2 | S-6 | = R-1 | DART 호출 간격·연결·호출 계수를 `CheckupService` 가 소유 | 워커(C-1)·`disclosures fetch` 도 같은 경로 | R-1 테스트 |
| P3 | S-7 | `mcp/live.py:227-228`, `mcp/client.py:322-323`, `mcp/core.py:26`, `:407` | `mcp` → `site` 의존은 같은 JSON 을 내려는 의도다. 바꾸려면 `company_json` 을 중립 모듈로 | 의도를 `ARCHITECTURE` 에 적거나 옮긴다 | import 가드 |
| P3 | B-19 | `models.py:70-72` | `CorpCode.is_listed` 는 상장폐지 회사도 참 — `has_stock_code` 로 이름을 바꾸거나 지운다 | 상장 여부로 오해할 이름 0 | 기존 테스트 |

### 접근성·사용성

| 우선 | ID | 위치 | 할 일 | 완료 기준 | 검증 |
|---|---|---|---|---|---|
| P1 | R-4 | 위 정확성 표 | 모호한 이름에 후보 목록 | — | — |
| P3 | U-1 | 회사 페이지(390px 에서 18,304px, 약 22화면 — `docs/superpowers/plans/2026-12-06-open-issues.md` 2-5) | 섹션 접기·목차로 길이를 줄인다. 계산식·경계값은 접어도 한 번 눌러 보이게 | 첫 화면에 신호 요약, 페이지 높이 상한 | Playwright 높이 테스트 |
| P3 | U-2 | `api/schemas.py:21-54` | API 에도 사이트·MCP 처럼 `threshold_text`·`proxy` 를 낸다(경계값 문장을 클라이언트가 다시 만들지 않게) | 세 표면의 경계값 문장이 같다 | 사이트 JSON 과 비교 테스트 |

## 이슈

우선순위 순서다(☆ 번호와 같다).

| ☆ | 이슈 | 제목 |
|---|---|---|
| 1 | [#179](https://github.com/younghwan91/fin-checkup/issues/179) | alerts: record the alert worker's DART calls in the daily budget |
| 2 | [#180](https://github.com/younghwan91/fin-checkup/issues/180) | api, app: use the canonical disclaimer text on every surface |
| 3 | [#181](https://github.com/younghwan91/fin-checkup/issues/181) | metrics: say "denominator is 0" instead of "account not found" for zero denominators |
| 4 | [#182](https://github.com/younghwan91/fin-checkup/issues/182) | dart: raise DartError for a 200 response whose body is not JSON |
| 5 | [#183](https://github.com/younghwan91/fin-checkup/issues/183) | api: guard /checkup against the shared DART daily quota and impossible years |
| 6 | [#184](https://github.com/younghwan91/fin-checkup/issues/184) | cli, api: list candidates instead of silently picking the first name match |
| 7 | [#185](https://github.com/younghwan91/fin-checkup/issues/185) | redflags: describe US negative equity without the Korean listing-rule term |
| 8 | [#186](https://github.com/younghwan91/fin-checkup/issues/186) | collect: check the time limit in the company and quarterly steps too |
| 9 | [#187](https://github.com/younghwan91/fin-checkup/issues/187) | metrics: correct the growth note for break-even and unchanged losses |
| 10 | [#188](https://github.com/younghwan91/fin-checkup/issues/188) | format: name JPY/CNY in chart units and put the minus sign before the currency symbol |

## 오너 결정 대기

| 결정 | 막혀 있는 것 |
|---|---|
| 알림 채널 — 텔레그램은 미검증·오너 미사용, 이메일은 도메인 필요, 카카오 알림톡은 사업자등록 전제라 불가 | A-3·A-4·A-11, 실제 발송 검증, A-6 우선순위 |
| 구글 서치콘솔 색인 현황 공유 | 검색 노출 트랙 |
| 네이버 서치어드바이저 등록(확인 파일만 주면 PR 은 Claude) | 국내 검색 노출 |
| PyPI 배포 여부(Trusted Publisher 등록) | 설치 명령 일괄 교체, v0.3.0 |
| 사이트 영어판 | 해외 사용자 |
| API 요청자별 상한(`/accounts` 미검증 절충과 맞물림) | A-5 의 다음 단계 |

## 하지 않는 것

- 종목 추천·매매 문구·순위·판단 근거를 감춘 종합 점수.
- `metrics/engine.py` 경계값을 통용 기준으로 바꾸는 일.
- 티어·구독·결제·PG·사업자등록, 옛 `PLAN.md`·`LAUNCH.md` 되살리기.
- 커뮤니티·SNS 게시로 알리기.
- "알림이 동작한다" 는 주장 — 실제 API 로 검증되기 전까지.
- 물어보지 않고 일부러 남긴 절충(전역 RLock, 이메일 미검증, `020` 재시도 안 함, `ruff format` 미강제)을 "고치는" 일.
- 값이 나쁘게 치우쳤다는 이유만으로 ⊘ 를 더하는 일(`docs/OPERATIONS.md` §4).

## 추가 발견 출처 (R-*)

| ID | 출처 |
|---|---|
| R-1~R-4 | 심층 파일 리뷰 1차(`dart/client.py`·`service.py`·`metrics/redflags.py`·`cli.py`) |
| R-5 | `code_reviews/src/fin_checkup/api/schemas.py.md` M1 (Streamlit 문구는 이 문서에서 함께 확인) |
| R-6 | `code_reviews/src/fin_checkup/api/app.py.md` M2 |
| R-7 | `code_reviews/src/fin_checkup/collect.py.md` M1 |
| R-8~R-11 | 정적 테스트 작성 중 코드 읽기로 확인(`engine.py:697-699`, `:354-356`, `format.py:42-43`, `dart/retry.py:93-95`) |
