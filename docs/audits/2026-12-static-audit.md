# fin-checkup 정적 감사 (2026-12)

> **지금 상태 (2026-12-20, `develop` 기준)** — 이 문서는 2026-12-07 에 `c28fe7f` 를 읽고 쓴 기록입니다
> (예전 이름 `AUDIT_MASTER.md`). 본문은 그때 그대로 두고, 그 뒤 바뀐 것만 여기에 적습니다.
>
> - **High 3건(A-1 · A-2 · B-2)은 #176 에서 고쳤습니다.** 항목마다 다시 생기지 않게 막는 테스트가 들어갔습니다.
> - 고친 Medium·Low: C-1 #200 · A-5 #201 · A-7 #198 · A-10 #202 · B-4 #209 · B-5 #210 · B-11~B-18(죽은 코드) #191.
> - 감사 뒤 파일별 리뷰에서 나온 10건(이슈 #179~#188)은 모두 닫혔습니다(#198~#206).
> - 남은 항목과 고칠 순서는 [`ROADMAP.md`](../../ROADMAP.md) 의 "다음" 에 있습니다.
> - 본문의 `파일:줄` 은 `c28fe7f` 기준입니다. #191(타입 힌트·독스트링) 뒤로 줄 번호가 밀렸으니 함수 이름으로 찾아 주세요.
> - 이 감사는 AI 에이전트 4개가 코드를 읽기만 해서 썼고, 고친 것의 검증은 CI 가 했습니다(아래 "방법").

- 기준 커밋: `c28fe7f` (2026-12-07, main)
- 방법: 서브 에이전트 4개(A 버그·보안, B 성능·죽은 코드, C 구조, D 정적 테스트)가 동시에 코드를 **읽기만** 했다.
  pytest·ruff·인터프리터·빌드는 로컬에서 하나도 돌리지 않았다(같은 머신의 다른 에이전트와 CPU·RAM 경합을 막으려는 지시).
  검증은 GitHub CI 가 한다.
- High 4건은 통합 단계에서 호출 경로를 직접 다시 읽어 확인했다.
  - A-1, A-2 는 확인했다.
  - B-2 는 확인했다(비용 추정치는 측정이 아니다).
  - B-1 은 실측 근거(`pages.yml` 주석: 회사별 계산 단계 약 45초)에 비춰 **Medium 으로 내렸다**.
- 일부러 남긴 결정은 결함에서 뺐다(`CLAUDE.md` "일부러 남긴 것"):
  - Cache 프로세스 전역 RLock
  - `/accounts` 이메일 미검증
  - DART `020` 재시도 안 함
  - `ruff format` 미강제
  - `metrics/engine.py` 경계값(시장 분위수로 맞춤)
  - ⊘/⚫ 의미
- 알림(텔레그램) 경로의 항목(A-1·A-3·A-4·A-6·A-11)은 **코드 경로의 심각도**다. 텔레그램 발송은 실제 API 로 검증된 적이 없다.

## 요약

| 심각도 | 버그·보안 (A·C) | 성능 (B) | 죽은 코드·의존성 (B) | 합계 |
|---|---|---|---|---|
| Critical | 0 | 0 | 0 | **0** |
| High | 2 (A-1, A-2) | 1 (B-2) | 0 | **3** |
| Medium | 6 (A-3~A-7, C-1) | 5 (B-1, B-3~B-6) | 0 | **11** |
| Low | 5 (A-8~A-12) | 4 (B-7~B-10) | 10 (B-11~B-20) | **19** |

### 상위 5

1. **A-1 [High] 알림 워커가 공시검색 10페이지 상한을 넘는 공시를 버리고, 그 구간을 조회 완료로 기록한다.**
   - 위치: `src/fin_checkup/alerts/worker.py:133-146`
   - 시장 전체를 유형별 1,000건까지만 읽는다. 최신순이라 오래된 공시가 잘린다.
   - 감사보고서 시즌과 장애 복구(최대 30일 몰아 조회)에 실제로 일어난다.
2. **A-2 [High] "N년 연속 영업손실·이자보상배율 1 미만" 이 빠진 해를 건너뛰어 센다.**
   - 위치: `src/fin_checkup/metrics/redflags.py:190-218`
   - 2021·2023·2024 적자에 2022 가 없으면 "3년 연속 … 2021~2024년" 이라고 적는다.
   - 데이터가 없는 해를 사실처럼 단정하는 것이다. "데이터가 없으면 없다고 한다" 원칙에 어긋난다.
3. **B-2 [High] DART 를 한 번 조회할 때마다(회사·연도 하나) 새 HTTP 클라이언트를 만든다. 매번 TCP·TLS 연결을 새로 맺는다.**
   - 위치: `src/fin_checkup/service.py:70-73`
   - 매일 `collect` 는 270분 안에 최대 12,000건을 호출한다. 연결 재사용 하나로 줄일 수 있다.
4. **A-5 [Medium] `GET /checkup/{query}` 에 일별 호출 한도 가드가 없다.**
   - 위치: `src/fin_checkup/api/app.py:223-235`
   - 키를 가진 누구나 공용 DART 한도를 소진해 알림 워커를 멈출 수 있다. 기본 바인딩(127.0.0.1)을 벗어날 때만 문제다.
5. **C-1 [Medium] 알림 워커의 DART 호출이 `dart_call_log` 에 기록되지 않는다.**
   - 위치: `src/fin_checkup/alerts/worker.py:133`
   - `DartClient(settings=...)` 에 `on_call` 이 없다. 그래서 `cli budget`·`/health`·`collect` 예산이 실제보다 적게 센다.

## 1. 치명적 버그와 엣지 케이스

| ID | 심각도 | 위치 | 무엇이 틀리나 |
|---|---|---|---|
| A-1 | High | `alerts/worker.py:133-146`, `dart/client.py:278-343`, `alerts/scheduler.py:337-338` | 유형별 1,000건 상한을 넘는 공시가 조용히 빠지고 구간은 완료 처리된다. `last_search_truncated` 를 아무도 읽지 않는다 |
| A-2 | High | `metrics/redflags.py:190-199`, `:202-218` | 연속 손실·좀비 연속 집계가 빠진 해를 이어 붙인다 |
| A-3 | Medium | `api/app.py:259`, `cli.py` (`watch` 기본 `"local"`), `alerts/worker.py` (`poll`) | 텔레그램 chat id 가 아닌 관심종목 소유자에게도 발송을 시도해 매번 실패한다 |
| A-4 | Medium | `cli.py:466`, `:471` | `bot` 이 `mark_polled` 뒤에 채널 조회 기간을 재서 늘 오늘 하루만 본다. 장애 뒤 놓친 날은 채널로 나가지 않는다 |
| A-7 | Medium | `format.py:68` (`chart_scale`) | 엔·위안 금액의 추이 차트 단위를 "달러" 로 적는다 |
| A-10 | Low | `explain/` 성장률 문장 | 적자 뒤 손익 0(분기점)을 "적자가 이어지고" 로 적는다 |
| A-11 | Low | `alerts/worker.py` (`_collapse_same_event`) | 같은 사건 묶기가 한 회차 안에서만 된다. 두 회차에 걸쳐 오면 두 번 나간다 |
| A-12 | Low (미확인) | `storage/db.py:360` (`find_by_stock_code`) | 종목코드가 재사용되면 임의의 행을 고른다. 실캐시에 중복이 있는지 쿼리 하나로 확인해야 한다 |

## 2. 성능·자원 병목

| ID | 심각도 | 위치 | 비용 |
|---|---|---|---|
| B-1 | Medium (High→) | `service.py:313-408` ← `site/build.py:105` | 사이트 빌드에서 회사마다 업종·시장 대조군을 DuckDB 에서 다시 읽는다(O(n²)). 시장 대조로 넘어가면 2,700개 IN 목록·약 46,000행을 읽는다. 실측 단계 시간이 약 45초라 High 에서 내렸다 |
| B-2 | High | `service.py:70-73`, 호출처 `collect.py:250`·`:176`, `mcp/live.py:249-251` | 회사·연도마다 새 `httpx.AsyncClient`. `DartClient` 는 이미 주입을 받는다(`dart/client.py:140`) |
| B-3 | Medium | `service.py:192-207`, `:250` | 한 회사 이력에 DuckDB 왕복 13~20번. 최신 연도를 두 번 읽고 거의 늘 비는 미래 2년을 조회한다 |
| B-4 | Medium | `service.py:410` (`backfill_metric_values`) | 회사마다 SELECT·DELETE·INSERT 를 자동 커밋으로 한다. 배치당 트랜잭션 하나면 된다 |
| B-5 | Medium | `site/charts.py:151` (`trend_series`) | 지표×연도 루프 안에서 17개 지표 전체를 다시 계산한다. 회사당 약 70회인데 약 10회면 된다 |
| B-6 | Medium | `api/app.py` (`async def /checkup`) | 막는 DuckDB·CPU 작업을 이벤트 루프에서 돌린다. 같은 루프의 알림 워커가 멈춘다 |
| B-7 | Low | `app.py` | Streamlit 이 다시 그릴 때마다 진단 전체를 재계산한다 |
| B-8 | Low | `snapshot.py` | 비밀값 검사가 parquet 를 비밀값 수만큼 다시 읽는다 |
| B-9 | Low | `site/` 3곳 | 빌드 중 작은 중복 작업 |
| B-10 | Low | `storage/db.py:849` (`record_dart_call`) | DART 호출 1건에 SQL 3문 |

## 3. 운영 안정성과 보안

**결함**

| ID | 심각도 | 위치 | 내용 |
|---|---|---|---|
| A-5 | Medium | `api/app.py:223-235` | `/checkup` 이 DART 를 부를 때 일별 한도 가드가 없고, 연도를 2100 까지 받는다 |
| A-6 | Medium | `alerts/telegram.py`, 비교 `dart/client.py:66-83` | 텔레그램 봇 토큰이 URL 경로에 들어간다. httpx 로그 마스크는 `crtfc_key=` 만 가린다. 로그 수준을 INFO 로 올리면 새어 나간다 |
| C-1 | Medium | `alerts/worker.py:133` | 워커의 `DartClient` 에 `on_call` 이 없어 호출 기록·예산 집계에서 빠진다 |
| A-8 | Low | `dart/retry.py` | DART `901`(키 만료로 보임)을 일시 오류로 재시도한다. 온보딩·MCP 는 죽은 키로 본다. DART 상태표로 한 번 확인한 뒤 고친다(`tests/test_retry.py:28` 도 같이) |
| A-9 | Low | `storage/db.py` (교체형 쓰기) | DELETE 뒤 나눠 INSERT 하는 쓰기가 원자적이지 않다. 빈 corp-code 목록이 오면 매핑 전체를 지운다 |

**점검했고 결함 없음**

- **비밀값**
  - DART 키는 응답 오류를 URL 없이 다시 만들고, `_MaskApiKey` 가 httpx·httpcore 로거를 가린다.
  - `collect._safe`·`live._guarded`·`onboarding.validate_key` 는 예외 타입 이름만 출력한다.
  - 스냅샷 parquet 는 올리기 전에 비밀값을 검사한다(`snapshot._leaks`).
- **`.env`·`.gitignore`**
  - `.gitignore` 가 `.env`·`.env.*` 를 막고 `.env.example` 만 허용한다.
  - `cli setup` 은 0600 원자적 교체로 쓴다.
  - #173 에서 `.env` 강제 추가를 막는 pre-commit 훅을 더했다.
- **타임아웃·재시도**
  - 타임아웃: DART 30초, SEC 30초, 텔레그램 15초, MCP 사이트 20초, IndexNow `TIMEOUT`.
  - 재시도는 800/900(+901), 408/429/5xx, 전송 오류만 한다. `020`·`CallBudgetExhausted` 는 재시도하지 않는다.
- **SQL·HTML·경로**
  - 값은 모두 바인딩한다. 끼워 넣는 식별자는 내부 상수나 화이트리스트다.
  - Jinja autoescape 가 켜져 있다. 차트는 `_esc`, JSON-LD 는 `<>&` 를 이스케이프한다.
  - 출력 경로는 `safe_output_path`·`_valid_stock_code` 로 막는다.
- **인증**: API 키는 SHA-256 해시로만 저장하고 해시로 찾는다.
- **날짜**
  - 날짜 판단은 모두 KST(`clock.kst_today`/`kst_now`)다.
  - `db.py` 의 `datetime.now()` 는 행 타임스탬프와 같은 시계 안의 TTL 비교에만 쓴다.
- **print vs logger**
  - `cli.py` 밖의 `print` 는 3곳뿐이고 모두 사용자·워크플로 화면 출력이다. 바꾸지 않는다.
    - `onboarding._say`: 설치 도우미 화면.
    - `alerts/telegram.py` 콘솔 알림기: 토큰 없을 때의 미리보기.
    - `site/indexnow.py`: Pages 워크플로 로그용 CLI.
  - 진단·운영 경로는 `logging` 을 쓴다.

## 4. 죽은 코드와 의존성

참조 0건은 `src/`(템플릿 포함)·`tests/`·`scripts/`·`.github/`·`plugins/`·`mcpb/`·`pyproject.toml` 의 낱말 색인과 대조해 확인했다.
데코레이터 등록·CLI 하위 명령·자동 로드되는 `site/pages/*`·Jinja 에서만 쓰는 속성은 제외했다.

| ID | 심각도 | 위치 | 내용 |
|---|---|---|---|
| B-11 | Low | `service.py:477` (`run_sync`) | 쓰는 곳 없는 동기 래퍼 |
| B-12 | Low | `sec/client.py` (`SecClient.fetch_financials`) | `fetch_history` 로 대체됨 |
| B-13 | Low | `site/images/market.py:290` (`market_og_pngs`) | 미사용 |
| B-14 | Low | `site/images/layout.py:357`, `:140` (`paragraph_height`, `Canvas.bounds`) | 미사용 |
| B-15 | Low | `explain/sector_reading.py:146` (`reading_for`) | 미사용 조회 함수 |
| B-16 | Low | `auth.py` (`Account`) | 미사용 dataclass(Cache 는 튜플을 돌려준다) |
| B-17 | Low | `models.py:33` (`SjDiv`) | 미사용 enum(`AccountLine.sj_div` 는 `str`) |
| B-18 | Low | `dart/retry.py:33` (`FATAL_STATUSES`) | 아무도 참조하지 않는다 |
| B-19 | Low | `CorpCode.is_listed` 외 | 테스트만 쓰는 운영 코드. `is_listed` 는 상장폐지 회사도 종목코드가 남아 참이 되는 이름 함정이다 |
| B-20 | Low | `pyproject.toml` | 선언된 의존성은 모두 쓰인다. `dev` extra 의 `httpx` 중복만 있다 |
| B-21 | — | `snapshot.SENSITIVE_TABLES` | `subscriptions`·`usage_daily` 는 공개 스냅샷 유출 방지 가드라 남긴다. 지울 과금 잔재는 없다 |

## 5. 패치 로드맵

| 순서 | 태그 | ID | 위치 | 할 일 | PR |
|---|---|---|---|---|---|
| 1 | [High] | A-2 | `metrics/redflags.py:190-218` | 연속 집계를 빠진 해에서 끊는다 | `fix/audit-critical-high` |
| 2 | [High] | A-1 | `alerts/worker.py:133-146` | 상장 시장(Y/K/N)별로 나눠 조회하고, 페이지 상한을 올리고, 잘림을 보고서·로그에 남긴다 | `fix/audit-critical-high` |
| 3 | [High] | B-2 | `service.py:70-73`, `collect.py:130` | `collect` 실행 동안 HTTP 연결 하나를 같이 쓴다 | `fix/audit-critical-high` |
| 4 | [Medium] | C-1 | `alerts/worker.py:133` | 워커 DART 호출을 `dart_call_log` 에 기록한다 | 로드맵(ROADMAP.md) |
| 5 | [Medium] | A-5 | `api/app.py:223-235` | `/checkup` 에 일별 한도 가드와 연도 범위 검증 | 로드맵 |
| 6 | [Medium] | A-6 | `alerts/telegram.py` | 로그 마스크에 봇 토큰 경로를 더한다 | 로드맵 |
| 7 | [Medium] | A-3·A-4 | `alerts/worker.py`, `cli.py:466-471` | 텔레그램 id 아닌 수신자 거르기, 채널 조회 기간 순서 | 로드맵 (텔레그램 채널 결정 뒤) |
| 8 | [Medium] | A-7 | `format.py` | 통화별 단위 이름 | 로드맵 |
| 9 | [Medium] | B-1·B-3·B-4·B-5·B-6 | `service.py`, `site/charts.py`, `api/app.py` | 빌드 메모이제이션, 조회 묶기, 트랜잭션, 재계산 줄이기, `run_in_threadpool` | 로드맵 |
| 10 | [Low] | A-8~A-12, B-7~B-10 | 각 위치 | 위 표 참고 | 로드맵 |
| 11 | [Low] | B-11~B-18 | 각 위치 | 죽은 코드 제거 | `refactor/type-hints-and-docstrings` |

각 항목의 실패 시나리오와 고치기 전·후 diff 는 아래 부록에 있다.
부록은 서브 에이전트가 쓴 원문이며 영어다. 줄 번호는 `c28fe7f` 기준이다.

---

# 부록 A — 버그·보안 원문 (Sub-Agent A)


Scope: src/fin_checkup (read-only review, no tests run). Each finding was traced through its callers.
I left out the documented trade-offs (global Cache RLock, /accounts 409 without email check, 020 not
retried, ruff format, engine thresholds, ⊘/⚫ semantics).

Context for all alert findings (A-1, A-3, A-4, A-11): CLAUDE.md says Telegram delivery has never
been tested against the real API (the token is empty). The severities below rate the code path as
written, not current production impact.

---

### A-1 [High] The alert worker drops disclosures past DART's 10-page cap and still marks the window as polled

Severity: incorrect behaviour on a plausible path. The alert silently never arrives, which defeats the
scheduler's stated goal "놓친 구간이 없을 것".

- `src/fin_checkup/alerts/worker.py:133-146` (`AlertWorker.collect`)
- `src/fin_checkup/dart/client.py:278-343` (`search_disclosures`, default `max_pages=10`, sorted `date desc`)
- `src/fin_checkup/alerts/scheduler.py:337-338` (`mark_polled` after a "successful" poll)

**What fails.** `collect()` searches the whole market (no `corp_code`, no `corp_cls`) for each
pblntf_ty with the default `max_pages=10`, so it gets at most 1,000 rows per type per window. Results
come newest first, so the overflow is the **oldest** filings. `client.last_search_truncated` is set
but the worker never reads it. The scheduler then calls `mark_polled()`, and the dropped window is
never asked for again.

Two realistic triggers:
1. **Type F in audit season (late March to mid-April).** 감사보고서제출 filings from unlisted 외감
   companies (corp_cls E) run to thousands per day. Even a 1-day window passes 1,000. Each 30-minute
   poll sees only the newest 1,000 of the day. A listed company's 감사보고서 (HIGH, audit opinion)
   filed in the morning drops out of reach as the day goes on.
2. **Recovery after downtime.** `lookback_days` can reach 30 days. Type D (ownership) alone runs
   about 113 risky filings per day (the "145건, 78%" figure in `worker.broadcast`), so 30 days is far
   past 1,000.

The site's own fetcher already knows about this: `disclosures.py` uses `max_pages=50`, records
`truncated_types`, and keeps only corp_cls Y/K/N (`pages.yml` passes `--max-pages 30` for 7 days).

**Fix.** Search only listed corp_cls (watchlists are listed companies, and the site already uses this
scope), raise the page cap, and report truncation instead of hiding it.
```diff
@@ src/fin_checkup/alerts/worker.py (after WATCH_TYPES, ~line 40)
     PblntfTy.EXCHANGE,  # I 거래소공시 — 관리종목·상장폐지
 )
+#: 유가(Y)·코스닥(K)·코넥스(N). 알림은 상장사만 본다(관심종목은 종목코드로 등록 — `service.search`).
+#: corp_cls 없이 긁으면 외부감사(F)는 비상장 감사보고서가 시즌에 하루 수천 건이라 페이지 상한에서 잘린다.
+WATCH_CORP_CLS: tuple[str, ...] = ("Y", "K", "N")
+#: 유형·시장 하나당 따라갈 최대 페이지(페이지당 100건). 사이트 수집(`disclosures.DEFAULT_MAX_PAGES`)과 같은 결.
+WATCH_MAX_PAGES = 30
@@ class PollReport
     failed: int = 0
     by_chat: dict[str, int] = field(default_factory=dict)
+    #: 페이지 상한에 걸려 오래된 공시가 빠졌을 수 있는 '유형/시장'.
+    truncated: list[str] = field(default_factory=list)
@@ AlertWorker.collect
         async with DartClient(settings=self.settings) as client:
             for pblntf_ty in WATCH_TYPES:
-                found = await client.search_disclosures(
-                    bgn_de=bgn_de, end_de=end_de, pblntf_ty=pblntf_ty
-                )
+                found = []
+                for corp_cls in WATCH_CORP_CLS:
+                    found += await client.search_disclosures(
+                        bgn_de=bgn_de, end_de=end_de, pblntf_ty=pblntf_ty, corp_cls=corp_cls,
+                        max_pages=WATCH_MAX_PAGES,
+                    )
+                    if client.last_search_truncated:
+                        report.truncated.append(f"{pblntf_ty.value}/{corp_cls}")
+                        logger.error(
+                            "[worker] 공시검색 %s/%s 가 %d페이지 상한에 걸려 오래된 공시가 빠졌다 (%s~%s)",
+                            pblntf_ty.value, corp_cls, WATCH_MAX_PAGES, bgn_de, end_de,
+                        )
                 report.scanned += len(found)
```
Side effects:
- Each poll now makes 15 calls instead of 5 (720 a day at 30-minute polling).
- The channel broadcast stops carrying unlisted (E) companies, matching the site scope.
- Existing tests mock `list.json` with one item for every call. The rcept_no dedupe (`seen`) keeps
  `report.sent` unchanged.

Optional follow-up: skip `mark_polled()` when `report.truncated` is non-empty. Weigh that against the
lookback growing while truncation lasts.

**Test.** Mock `list.json` to return `total_page=11` on every page. Assert
`report.truncated == [...]`, an error log line, and that each request carries a `corp_cls` in {Y,K,N}.

---

### A-2 [High] Red-flag "N년 연속" streaks count across missing years

Severity: shows users a red flag asserting a fact about a year with no data, on a plausible path.
The site builds with `allow_fetch=False`, so cache gaps reach the page directly.

- `src/fin_checkup/metrics/redflags.py:190-199` (`_trailing_loss_streak`)
- `src/fin_checkup/metrics/redflags.py:202-218` (`_trailing_zombie_streak`)
- `history` comes from `service.load_history` (`service.py:191-198`), which holds only the years that
  were found.

**What fails.** Take history = [2021 loss, 2023 loss, 2024 loss], with 2022 missing (not in the cache
or a DART miss). The streak is 3. `ordered[-streak]` is 2021, so the flag reads "3년 연속 영업손실 —
2021~2024년 영업이익이 연속 음수다". That claims 2022 was a loss, but 2022 is unknown. The zombie streak (`이자보상배율 1 미만 연속`) has the same flaw.

**Fix.** Stop at the first gap year.
```diff
@@ def _trailing_loss_streak(ordered: list[Financials]) -> int:
     streak = 0
     for fin in reversed(ordered):
-        if fin.unit_suspect:
+        # 빠진 해가 있으면 거기서 끊는다 — 데이터가 없는 해를 '연속' 에 넣지 않는다.
+        if fin.unit_suspect or fin.bsns_year != ordered[-1].bsns_year - streak:
             break
@@ def _trailing_zombie_streak(ordered: list[Financials]) -> int:
     streak = 0
     for fin in reversed(ordered):
-        if fin.unit_suspect:
+        if fin.unit_suspect or fin.bsns_year != ordered[-1].bsns_year - streak:
             break
```
**Test.** Call `detect_red_flags` on Financials for 2021, 2023 and 2024, all with
`operating_income < 0`. Assert there is no `consecutive_operating_loss` flag; the true streak is 2.

---

### A-3 [Medium] Watchlist IDs from the API and CLI are sent to Telegram as chat ids and fail forever

Severity: the API-registered watchlist never delivers. The worker makes a failing Telegram call and
logs an error for every risky disclosure, on every 30-minute poll.

- `src/fin_checkup/api/app.py:259`: `state.cache.add_watch(user_id, matches[0])`. The chat_id is a
  32-hex user_id.
- `src/fin_checkup/cli.py:877`: `--chat` defaults to `"local"`.
- `src/fin_checkup/alerts/worker.py:228-244`: `poll()` sends to every `all_watchers()` key.

**What fails.** `serve` runs `AlertWorker(..., TelegramNotifier)`. `all_watchers()` returns the API
users' user_ids (and `"local"`) next to real Telegram chat ids. `notifier.send("3f2a…", …)` gets
Telegram 400 "chat not found". Because a failed send is not recorded, `report.failed++` repeats on
every poll until the disclosure leaves the lookback window.

**Fix.** Skip ids that cannot be Telegram chats, in the worker only. Don't put the check in
`TelegramNotifier.send`: `tests/test_alerts.py` sends to `"chat1"` through the real notifier.
```diff
@@ src/fin_checkup/alerts/worker.py imports
 import logging
+import re
 from dataclasses import dataclass, field
@@
-from fin_checkup.alerts.telegram import Notifier
+from fin_checkup.alerts.telegram import Notifier, TelegramNotifier
@@ (module level, after WATCH_TYPES)
+#: 텔레그램 chat_id — 숫자(그룹·채널은 음수) 또는 공개 채널 @username. API 계정 user_id(32자 hex)·CLI 기본값
+#: 'local' 은 대화방이 아니다 — 보내면 400 이고, 기록이 안 남아 매 회차 다시 실패한다.
+_TELEGRAM_CHAT = re.compile(r"-?\d+|@[A-Za-z][A-Za-z0-9_]{4,}")
@@ AlertWorker.poll
         floor = self.min_severity
         for chat_id, corps in watchers.items():
+            if isinstance(self.notifier, TelegramNotifier) and not _TELEGRAM_CHAT.fullmatch(chat_id):
+                logger.debug("[worker] 텔레그램 대화방이 아닌 관심종목 대상은 건너뛴다")
+                continue
             for corp in corps:
```
**Test.** Add watches for `"12345"` and for `user_id_for("a@b.co")`. Run `poll()` with a respx-mocked
TelegramNotifier and assert exactly one `sendMessage` call.

---

### A-4 [Medium] `cli bot` measures the channel broadcast window after `mark_polled`, so it always covers only today

Severity: after any downtime, CRITICAL disclosures from the missed days never reach the channel.

- `src/fin_checkup/cli.py:466` and `src/fin_checkup/cli.py:471`

**What fails.** `scheduler.run_once()` succeeds and calls `mark_polled()` (sets "now"). Then
`scheduler.lookback_days()` gives `gap 0 + OVERLAP 1 = 1`. Suppose the bot was down from Monday 15:00
to Wednesday 09:00. The watchlist poll covers Mon–Wed, but `broadcast(days=1)` covers Wednesday only.
The channel misses Monday and Tuesday's 상장폐지 and 회생 filings.

**Fix.**
```diff
             while True:
+                # run_once 가 성공하면 마지막 폴링을 '지금' 으로 적는다 — 그 뒤에 재면 늘 하루치다.
+                days = scheduler.lookback_days()
                 await scheduler.run_once()
                 if args.channel:
                     try:
                         report = await worker.broadcast(
                             args.channel,
-                            days=scheduler.lookback_days(),
+                            days=days,
                             bot_username=username,
                         )
```
This fix still leaves one gap: a failed broadcast does not hold back the mark, because both share
`alerts.last_poll`. A separate meta key for the channel would close it.

**Test.** Set `LAST_POLL_KEY` 3 days back, run one loop iteration with mocked DART, and assert that the
`list.json` `bgn_de` used by broadcast is 3 days back.

---

### A-5 [Medium] `GET /checkup/{query}` lets any key holder burn the shared DART daily quota

Severity: a real weakness once `serve` listens beyond 127.0.0.1 (the default is localhost). Accounts are
free and unverified, and exhausting the quota stops the in-process alert worker (020) for the rest of
the day.

- `src/fin_checkup/api/app.py:223-235`

**What fails.** Each request runs `service.run(..., allow_fetch=True)` with `years` up to 10 and
`year` up to 2100. That is up to 10×2 statement calls plus 1 company call, about 21 calls a request.
Future years (2030–2100) are always DART misses, recorded in `fetch_misses`, so they cost calls without
return. There is no per-key rate limit and no check against `dart_daily_quota`. MCP's live source does
check (`mcp/live.py:148-154`); the API does not. About 1,000 requests reach the 20,000 quota.

**Fix (minimal guard).** Use the cache only when near the quota or when the year cannot exist yet.
Per-key rate limiting is a separate design decision.
```diff
         end_year = year if year is not None else default_fiscal_year()
-        data = await state.service.run(matches[0], end_year=end_year, years=years)
+        # 남의 요청이 일별 허용량을 다 쓰면 같은 프로세스의 알림 워커가 그날 멈춘다(020).
+        # 한도 근처이거나 아직 올 수 없는 사업연도면 캐시만 본다.
+        used, quota = state.service.dart_budget()
+        allow_fetch = end_year <= default_fiscal_year() + 1 and used + years * 2 + 1 <= quota
+        data = await state.service.run(
+            matches[0], end_year=end_year, years=years, allow_fetch=allow_fetch
+        )
```
**Test.** Record `dart_daily_quota` calls for today in the cache, call `/checkup/005930` with a key,
and assert that the respx DART routes get zero calls.

---

### A-6 [Medium] The Telegram bot token is not masked in httpx request logs (the DART key is)

Severity: a latent secret leak. Today the root log level is WARNING (`cli.py:803`, `mcp/server.py:335`),
so nothing leaks yet. But `_MaskApiKey` exists for exactly the case where someone raises the level to
debug. With INFO on, httpx logs every `getUpdates`/`sendMessage` URL, and the URL holds
`/bot<id>:<secret>/`. Anyone holding the token controls the bot.

- `src/fin_checkup/dart/client.py:66` and `src/fin_checkup/dart/client.py:77-83`
- Token-bearing URLs: `src/fin_checkup/alerts/telegram.py:98,119,151`

**Fix.**
```diff
 _KEY_IN_URL = re.compile(r"(crtfc_key=)[^&\s'\"]+")
+#: 텔레그램 봇 토큰은 경로에 든다(`/bot<id>:<secret>/sendMessage`). httpx 가 INFO 로 남기는 URL 에서 가린다.
+_BOT_TOKEN_IN_URL = re.compile(r"(/bot)\d+:[A-Za-z0-9_-]+")
@@ class _MaskApiKey
         message = record.getMessage()
-        masked = _KEY_IN_URL.sub(r"\1***", message)
+        masked = _BOT_TOKEN_IN_URL.sub(r"\1***", _KEY_IN_URL.sub(r"\1***", message))
```
The filter is installed when `dart.client` is imported. Every Telegram path imports it (worker → dart
client; bot → service → dart client).

**Test.** Set `logging.getLogger("httpx")` to INFO, make a respx-mocked `TelegramNotifier.send`, and
assert that "TOKEN"'s numeric:secret form does not appear in caplog.

---

### A-7 [Medium] Trend-chart unit label says "달러" for JPY/CNY amounts

Severity: wrong unit text shown to users on company pages and in the Streamlit trend. It affects DART
companies that report in JPY or CNY; `dart/normalize.py:486` says 24 companies report in USD, JPY or
CNY. It is a label, not a signal.

- `src/fin_checkup/format.py:81-85` (`chart_scale`)
- `src/fin_checkup/site/charts.py:239`, `src/fin_checkup/site/charts.py:246`
- Callers: `site/charts.py:255` ("단위 …" caption), `site/charts.py:297`, `app.py:238`

**What fails.** `chart_scale([...], "JPY")` returns `(1e9, "십억 달러")`, so a JPY reporter's chart
caption reads "단위 십억 달러". Meanwhile `format_money` correctly prints "JPY 1.2B" elsewhere on the
same page.

**Fix.**
```diff
@@ src/fin_checkup/format.py chart_scale
-    if largest >= 1e9:
-        return 1e9, "십억 달러"
-    if largest >= 1e6:
-        return 1e6, "백만 달러"
-    return 1e3, "천 달러"
+    name = "달러" if currency == "USD" else currency
+    if largest >= 1e9:
+        return 1e9, f"십억 {name}"
+    if largest >= 1e6:
+        return 1e6, f"백만 {name}"
+    return 1e3, f"천 {name}"
@@ src/fin_checkup/site/charts.py
-_SHORT_USD = {"십억 달러": "B", "백만 달러": "M", "천 달러": "K"}
+_SHORT_USD = {"십억": "B", "백만": "M", "천": "K"}
@@ _tick_text
-        short = _SHORT_KRW.get(scale_label) or _SHORT_USD.get(scale_label, "")
+        short = _SHORT_KRW.get(scale_label) or _SHORT_USD.get(scale_label.split(" ")[0], "")
```
USD labels are unchanged, so `tests/test_format.py:63-64` still pass.

**Test.** Assert `chart_scale([5e9], "JPY") == (1e9, "십억 JPY")` and that
`_tick_text(2e9, MONEY, 1e9, "십억 JPY") == "2B"`.

---

### A-8 [Low] DART status 901 is retried as transient, yet other modules treat it as a dead key

Severity: wastes calls and time; no data impact. **Needs one confirmation** against the DART 개발가이드
status table. My reading: 901 means "개인정보 보유기간 만료로 사용할 수 없는 키", which is permanent.

- `src/fin_checkup/dart/retry.py:26-27`: `RETRYABLE_STATUSES` includes "901".
- `src/fin_checkup/collect.py:51`: `KEY_STATUSES` lacks "901".
- The code disagrees with itself: `onboarding.py:148` and `mcp/live.py:168` both treat 901 as an invalid key.

**What fails.** With an expired key, every call is tried 4 times with backoff (about 7 s). `collect`
stops only after `MAX_ERRORS_IN_ROW=5`, so 20 wasted calls instead of stopping on the first.

**Fix.**
```diff
-#: 800 시스템점검 · 900/901 정의되지 않은 오류
-RETRYABLE_STATUSES = frozenset({"800", "900", "901"})
+#: 800 시스템점검 · 900 정의되지 않은 오류. 901 은 개인정보 보유기간 만료 키 — 다시 해도 같다.
+RETRYABLE_STATUSES = frozenset({"800", "900"})
@@
-FATAL_STATUSES = frozenset({"010", "011", "012", "013", "014", "020", "021", "100", "101"})
+FATAL_STATUSES = frozenset({"010", "011", "012", "013", "014", "020", "021", "100", "101", "901"})
@@ src/fin_checkup/collect.py
-KEY_STATUSES = frozenset({"010", "011", "012", "101"})
+KEY_STATUSES = frozenset({"010", "011", "012", "101", "901"})
```
`tests/test_retry.py:28` parametrizes 901 as retryable and must move to the non-retryable case.

**Test.** `is_retryable(DartError("901", "x"))` is False, and `collect` stops after 1 call on 901.

---

### A-9 [Low] Replace-style writes (DELETE then chunked INSERT) are not atomic, and an empty corp-code list wipes the mapping

Severity: needs a crash or interrupt in a seconds-long window, or an empty upstream file. The damage
lasts, though: `corp_codes_age()` then reports the table as fresh, so it is not refreshed for 7 days.

- `src/fin_checkup/storage/db.py:346-347` (`save_corp_codes`, about 110k rows in 56 INSERTs)
- Same pattern: `:626-650` (`save_statements`), `:891-892` (`save_sec_tickers`), `:504-509`, `:695-711`

**What fails.** If Ctrl+C, OOM or a disk-full error hits during `_bulk_insert`, corp_codes is left
partly filled. Search then fails for the missing companies until the TTL passes. Separately,
`fetch_corp_codes` returning `[]` (a ZIP with no `<list>` elements) deletes every row.

**Fix (corp_codes shown; apply the same wrap to the others).**
```diff
-        self.conn.execute("DELETE FROM corp_codes")
-        self._bulk_insert("corp_codes", list(deduped.values()), columns=5)
+        if not deduped:
+            raise ValueError("고유번호 목록이 비어 있다 — 기존 매핑을 지우지 않는다")
+        self.conn.execute("BEGIN TRANSACTION")
+        try:
+            self.conn.execute("DELETE FROM corp_codes")
+            self._bulk_insert("corp_codes", list(deduped.values()), columns=5)
+        except BaseException:
+            self.conn.execute("ROLLBACK")
+            raise
+        self.conn.execute("COMMIT")
         return self.count_corp_codes()
```
**Test.** Monkeypatch `_bulk_insert` to raise after the DELETE and assert the previous rows are still there.

---

### A-10 [Low] Growth turnaround text calls break-even (0) a continuing loss

Severity: wrong sentence on a rare value (current exactly 0 after a prior loss). The signal itself is
unchanged.

- `src/fin_checkup/metrics/engine.py:352-356` (`_turnaround`)

**What fails.** With prior = −100 and current = 0, `current > prior` holds, so it returns "적자가
이어지고 있다(손실 폭은 줄었다)". But 0 is not a loss.

**Fix.** Text only; the signal stays as it is today.
```diff
     if current > 0:
         return Signal.GREEN, "전년 적자에서 흑자로 돌아섰다."
+    if current == 0:
+        return Signal.RED, "전년 적자에서 손익 0 이 됐다 — 흑자로 돌아서지는 않았다."
     if current > prior:
```
**Test.** `_turnaround(0.0, -100.0)[1]` does not contain "적자가 이어지고".

---

### A-11 [Low] Channel same-event collapse only works within one poll batch

Severity: a duplicate channel message per split event when the parts arrive in different polls.

- `src/fin_checkup/alerts/worker.py:174-179` (`broadcast`)

**What fails.** At 10:00, A (주권매매거래정지) is sent. At 10:30, B (기타시장안내, same corp, same day,
same kind) arrives. A is already filtered out as notified *before* `_collapse_same_event`, so B becomes
a new leader and is sent: the same event twice. The docstring promises this cannot happen.

**Fix.** Collapse over all eligible disclosures first, then drop leaders that were already sent and
mark their followers as sent.
```diff
-        fresh = [
-            r
-            for r in eligible
-            if not self.cache.was_notified(channel_id, r.disclosure.rcept_no)
-        ]
-        fresh, absorbed = _collapse_same_event(fresh)
+        leaders, absorbed = _collapse_same_event(eligible)
+        fresh = []
+        for r in leaders:
+            if self.cache.was_notified(channel_id, r.disclosure.rcept_no):
+                # 대표가 앞 회차에 나갔다 — 같은 사건으로 늦게 온 공시도 보낸 것으로 친다.
+                for absorbed_no in absorbed.get(r.disclosure.rcept_no, []):
+                    self._mark(channel_id, absorbed_no)
+            else:
+                fresh.append(r)
```
**Test.** Call broadcast twice with mocked lists [A], then [A, B] (same key) and assert one send in total.

---

### A-12 [Low, unconfirmed] `find_by_stock_code` returns an arbitrary row if a stock code repeats

- `src/fin_checkup/storage/db.py:360-366`

The query is `fetchone()` on `WHERE stock_code = ?` with no ORDER BY. corpCode.xml keeps delisted
companies' old codes (see `db.py:381`). If KRX ever reassigned a delisted code, `/watch 123456`, the API
and the CLI could resolve to the delisted corp. **I have not confirmed that duplicates exist.** Running
`SELECT stock_code, count(*) FROM corp_codes WHERE stock_code<>'' GROUP BY 1 HAVING count(*)>1` on the
real cache settles it. If any rows come back, order by `companies.market IN (listed)` DESC, then by
`modify_date` DESC.

---

### Checked and found sound (no finding)

- **DART key handling:** `_get_once` rebuilds HTTPStatusError without the URL; `_MaskApiKey` sits on
  the httpx/httpcore loggers; `collect._safe`; `live._guarded` and `onboarding.validate_key` print only
  type names; `snapshot._leaks` scans the parquet files.
- **Timeouts:** DART 30 s, Telegram 15 s, SEC 30 s, MCP site 20 s, IndexNow `TIMEOUT`.
- **Retry:** only 800/900 (plus 901, see A-8), 408/429/5xx and TransportError are retried; 020 and
  `CallBudgetExhausted` are not.
- **SQL:** all values are bound. Interpolated identifiers are internal constants or the whitelisted
  `_FINGERPRINT_TABLES`; `snapshot._sql_path` escapes quotes.
- **HTML:** Jinja autoescape on; charts go through `_esc`; JSON-LD escapes `<>&`; Telegram uses
  `_escape` and `html.escape`; Streamlit uses `_esc`.
- **Paths:** `safe_output_path` and `_valid_stock_code` in the site build; snapshot file names come from
  the allowlist.
- **Auth:** API keys stored as SHA-256 only, looked up by hash; `.env` written 0600 via atomic replace.
- **Dates:** all date logic uses KST (`clock.kst_today`/`kst_now`). The remaining `datetime.now()` calls
  in `db.py` only stamp rows or measure TTLs against the same clock, which is harmless.
- **Missing data:** the engine and normalizer keep missing values as None (⚫) and never fill 0.

---

# 부록 B — 성능·죽은 코드 원문 (Sub-Agent B)


Method: Read + scoped grep only (no pytest/ruff/python/uv, per constraint). Cost figures are **estimates from
code paths**, not measurements. The one real anchor: `.github/workflows/pages.yml` says the checkup phase of
`site build` takes ~45 s single-process for ~2,700 companies (≈17 ms/company), 12 s on 16 cores.
Deliberately excluded: Cache global RLock, unenforced `ruff format`, `metrics/engine.py` thresholds.

Dead-code evidence: one pass built a word-frequency index over `src/` (includes `site/templates/**`), `tests/`,
`scripts/`, `.github/`, `plugins/`, `mcpb/`, `pyproject.toml`, joined against every top-level/method/constant
definition in `src/fin_checkup` (1,634 names). A name is "dead" only when its **only** token occurrence in all
those trees is its own definition. Decorator-registered (`@page`, `@company_context`, `@app.get`, `@mcp.tool`),
argparse `set_defaults(func=...)`, `HTMLParser.handle_*` overrides and `pkgutil`-loaded `site/pages/*` modules were
excluded by hand. `getattr(...)` call sites were checked; none build these names dynamically.

---

## Performance

### B-1 [High] Peer distributions are re-read from DuckDB for every company in the static build (O(n²))
`src/fin_checkup/service.py:313-372` (`peer_comparison`), `:374-391` (`_collect_peer_values`),
called from `service.run` (`:279`) ← `site/build.py:105` once per company.

Per company the build runs:
- `cache.list_by_industry(group)` (1 query) + `cache.peer_metric_values(industry_codes, year)` — an `IN (...)` with
  one placeholder per group member, returning ~17 rows per member;
- whenever **any** comparable metric has < 5 industry values (small KSIC groups, no industry code, metrics that
  are ⚫ for most of a group — `_comparable` does not look at `value`), additionally
  `cache.list_with_statements(year)` — a `SELECT DISTINCT corp_code FROM statement_lines WHERE bsns_year=? AND corp_code IN (SELECT … FROM companies …)`
  scan over the largest table — and `peer_metric_values` with a **~2,700-placeholder IN list** returning
  ~2,700 × 17 ≈ 46k rows into Python tuples, then 3 sorts per metric in `peer_stats`.

The inputs are identical for every company in the same group / year except for excluding the company itself, and
the cache is read-only for the whole build. Market fallback ≈ tens of ms per hit × up to 2,700 companies ≈
~124M rows fetched per build in the worst case; this is very likely the dominant part of the measured
~17 ms/company. Same waste in each `--jobs` chunk.

Fix: opt-in memo (only the static build turns it on — the API/MCP service is long-lived and the cache changes there).
Read each scope (industry group / market) once, keep sorted per-metric lists, and drop the company's own value per
call (order doesn't matter to median/quantile/percentile, so the result is the same).

```diff
--- a/src/fin_checkup/storage/db.py
+++ b/src/fin_checkup/storage/db.py
@@ def peer_metric_values(
         return grouped

+    def metric_values_by_corp(self, corp_codes: list[str], bsns_year: int) -> dict[str, dict[str, float]]:
+        """corp_code → {지표: 값}. 한 범위(업종·시장)를 한 번 읽어 회사마다 자기만 빼고 다시 쓰려는 것."""
+        if not corp_codes:
+            return {}
+        rows = self.conn.execute(
+            "SELECT corp_code, metric_key, value FROM metric_values "
+            "WHERE bsns_year = ? AND corp_code IN (SELECT unnest(?::VARCHAR[]))",
+            [bsns_year, list(corp_codes)],
+        ).fetchall()
+        out: dict[str, dict[str, float]] = {}
+        for code, key, value in rows:
+            out.setdefault(code, {})[key] = float(value)
+        return out
+
--- a/src/fin_checkup/service.py
+++ b/src/fin_checkup/service.py
@@
-import asyncio
+import asyncio
+import bisect
@@ class CheckupService:
-    def __init__(self, cache: Cache, settings: Settings | None = None) -> None:
+    def __init__(self, cache: Cache, settings: Settings | None = None, *, memoize_peers: bool = False) -> None:
         self.cache = cache
         ...
+        #: 캐시가 바뀌지 않는 동안(정적 빌드)만 켠다 — 대조군 범위를 (범위, 연도)마다 한 번만 읽는다.
+        self._peer_memo: dict[tuple, object] | None = {} if memoize_peers else None
+
+    def _memo(self, key: tuple, load):
+        if self._peer_memo is None:
+            return load()
+        if key not in self._peer_memo:
+            self._peer_memo[key] = load()
+        return self._peer_memo[key]
+
+    def _peer_values(self, key: tuple, scope: list[str], own: str, bsns_year: int, sector: Sector):
+        """`_collect_peer_values(scope - own)` 와 같은 값. memo 가 켜져 있으면 범위를 한 번만 읽는다."""
+        others = [c for c in scope if c != own]
+        if self._peer_memo is None:
+            return self._collect_peer_values(others, bsns_year, sector)
+
+        def load():
+            by_corp = self.cache.metric_values_by_corp(scope, bsns_year)
+            pooled: dict[str, list[float]] = {}
+            for values in by_corp.values():
+                for k, v in values.items():
+                    pooled.setdefault(k, []).append(v)
+            return {k: sorted(v) for k, v in pooled.items()}, by_corp
+
+        pooled, by_corp = self._memo(("values", *key), load)
+        mine = by_corp.get(own, {})
+        values: dict[str, list[float]] = {}
+        for k, vals in pooled.items():
+            if k in mine:
+                i = bisect.bisect_left(vals, mine[k])
+                vals = vals[:i] + vals[i + 1 :]
+            if vals:
+                values[k] = vals
+        # 미리 계산된 값이 없으면(backfill 전) 원래 경로 — 그쪽은 sector 에 따라 달라 memo 하지 않는다.
+        return values or self._collect_peer_values(others, bsns_year, sector)
@@ def peer_comparison(
         group = peer_group_for(company.industry_code)
-        industry_codes = [
-            code for code in self.cache.list_by_industry(group) if code != company.corp_code
-        ]
+        group_codes = self._memo(("industry", group), lambda: self.cache.list_by_industry(group))
+        industry_codes = [code for code in group_codes if code != company.corp_code]
@@
         if len(industry_codes) >= MIN_PEERS:
-            values = self._collect_peer_values(industry_codes, bsns_year, sector)
+            values = self._peer_values(("industry", group, bsns_year), group_codes, company.corp_code, bsns_year, sector)
@@
-        market_codes = [
-            code
-            for code in self.cache.list_with_statements(bsns_year)
-            if code != company.corp_code
-        ]
+        all_codes = self._memo(("market", bsns_year), lambda: self.cache.list_with_statements(bsns_year))
+        market_codes = [code for code in all_codes if code != company.corp_code]
         if len(market_codes) < MIN_PEERS:
             return stats

-        market_values = self._collect_peer_values(market_codes, bsns_year, sector)
+        market_values = self._peer_values(("market", bsns_year), all_codes, company.corp_code, bsns_year, sector)
--- a/src/fin_checkup/site/build.py
+++ b/src/fin_checkup/site/build.py
@@ def _offline_service(cache: Cache) -> CheckupService:
-    return CheckupService(cache, settings=Settings(_env_file=None, dart_api_key=""))
+    return CheckupService(cache, settings=Settings(_env_file=None, dart_api_key=""), memoize_peers=True)
```
Guard to add: a test that builds the same fixture companies with `memoize_peers` on and off and asserts
`Checkup.peers` are equal, plus a query-count assertion (e.g. wrap `cache.peer_metric_values`/`list_with_statements`
and assert they run O(groups), not O(companies)).

### B-2 [High] A new `httpx.AsyncClient` (new TCP+TLS to opendart.fss.or.kr) for every company-year DART fetch
`src/fin_checkup/service.py:70-73` (`_client` builds a fresh `DartClient`, whose ctor at `dart/client.py:140` builds a
fresh `httpx.AsyncClient`), used with `async with client:` at `:114`, `:139`, `:165`, `:233`.
Hot callers: `collect.py:250` (`service.get_financials` per (company, year) — up to the 12,000-call daily budget in
`collect.yml`, with a 270-minute limit), `collect.py:176` (`ensure_company` per new listing), and
`mcp/live.py:249-251` (`service.run(..., allow_fetch=True)` → `load_history` opens a client per year, ~6-11 handshakes
per live diagnosis).

Each new client means a new TCP + TLS handshake (≈2-3 RTT). From a GitHub-hosted runner to Korea that is roughly
0.3-0.6 s per fetch, i.e. on the order of 30-60+ minutes of the 270-minute collect window spent on handshakes
(estimate; depends on RTT). `DartClient` already accepts an injected client and doesn't close it
(`_owns_client=False`), so the fix is small:

```diff
--- a/src/fin_checkup/service.py
+++ b/src/fin_checkup/service.py
@@
-    def __init__(self, cache: Cache, settings: Settings | None = None) -> None:
+    def __init__(self, cache: Cache, settings: Settings | None = None, http: httpx.AsyncClient | None = None) -> None:
         self.cache = cache
         self.settings = settings or default_settings
+        #: 주면 DART 요청이 이 연결 풀을 같이 쓴다(닫는 건 준 쪽). 없으면 호출마다 새로 연다.
+        self._http = http
@@ def _client(self) -> DartClient | None:
         if not self.settings.has_api_key:
             return None
-        return DartClient(settings=self.settings, on_call=self._record_call)
+        return DartClient(settings=self.settings, client=self._http, on_call=self._record_call)
--- a/src/fin_checkup/collect.py
+++ b/src/fin_checkup/collect.py
@@ async def collect(
-    service = CheckupService(cache, settings)
+    http = httpx.AsyncClient(timeout=settings.dart_timeout)
+    service = CheckupService(cache, settings, http=http)
@@
     finally:
+        await http.aclose()
         summary.calls = service.calls_made
```
(`mcp/live.py:_service` can do the same with one client per `DartLiveSource`, closed in `aclose`.) Do **not**
share one client across event loops (see B-6). Test: respx-mocked collect run asserting a single client/transport
handles all requests.

### B-3 [Medium] ~13-20 DuckDB round trips per company to load one history
`src/fin_checkup/service.py:250` (`had_cache` reads the full end-year statement just for a bool, then
`load_history` reads it again), `:192-196` (one `get_financials` per year), `:200-207` (`_cached_reports` for four
more years); `storage/db.py:661-686` (`get_statements` runs a CFS query and, if empty, an OFS query).
For a company without consolidated statements every year costs 2 queries; `end_year+1/+2` are almost always empty →
4 wasted queries. ≈ (1-2) + (5-10) + (4-8) per company ≈ 40-70k queries per full build, each materialising
`AccountLine` objects. One range query per company replaces them:

```diff
--- a/src/fin_checkup/storage/db.py
+++ b/src/fin_checkup/storage/db.py
@@
+    def get_statements_years(
+        self, corp_code: str, years: list[int], reprt_code: ReportCode = ReportCode.ANNUAL
+    ) -> dict[int, RawStatements]:
+        """한 회사의 여러 해를 한 번에. 해마다 CFS 우선, 없으면 OFS — `get_statements` 를 해마다 부른 것과 같다."""
+        if not years:
+            return {}
+        rows = self.conn.execute(
+            "SELECT bsns_year, fs_div, sj_div, account_id, account_nm, thstrm_amount, frmtrm_amount, "
+            "bfefrmtrm_amount, currency, ord FROM statement_lines "
+            "WHERE corp_code = ? AND reprt_code = ? AND bsns_year IN (SELECT unnest(?::INTEGER[])) "
+            "ORDER BY bsns_year, ord",
+            [corp_code, reprt_code.value, list(years)],
+        ).fetchall()
+        grouped: dict[tuple[int, str], list[AccountLine]] = {}
+        for r in rows:
+            grouped.setdefault((r[0], r[1]), []).append(AccountLine(
+                sj_div=r[2], account_id=r[3], account_nm=r[4], thstrm_amount=r[5], frmtrm_amount=r[6],
+                bfefrmtrm_amount=r[7], currency=r[8] or "KRW", ord=r[9] or 0,
+            ))
+        out: dict[int, RawStatements] = {}
+        for year in years:
+            for div in (FsDiv.CFS, FsDiv.OFS):
+                if lines := grouped.get((year, div.value)):
+                    out[year] = RawStatements(corp_code=corp_code, bsns_year=year,
+                                              reprt_code=reprt_code, fs_div=div, lines=lines)
+                    break
+        return out
+
+    def has_statements(self, corp_code: str, bsns_year: int, reprt_code: ReportCode = ReportCode.ANNUAL) -> bool:
+        return self.conn.execute(
+            "SELECT 1 FROM statement_lines WHERE corp_code = ? AND bsns_year = ? AND reprt_code = ? LIMIT 1",
+            [corp_code, bsns_year, reprt_code.value],
+        ).fetchone() is not None
--- a/src/fin_checkup/service.py
+++ b/src/fin_checkup/service.py
@@ async def load_history(
         start = max(2015, end_year - years + 1)
-        collected: dict[int, Financials] = {}
-        for year in range(start, end_year + 1):
-            fin = await self.get_financials(corp_code, year, allow_fetch=allow_fetch)
-            if fin is not None:
-                collected[year] = fin
-        context = self._cached_reports(corp_code, [*range(start - 2, start), end_year + 1, end_year + 2])
+        span = list(range(start, end_year + 1))
+        context_years = [*range(start - 2, start), end_year + 1, end_year + 2]
+        cached = self.cache.get_statements_years(corp_code, span + context_years)
+        collected: dict[int, Financials] = {}
+        for year in span:
+            if year in cached:
+                collected[year] = normalize_statements(cached[year])
+            elif allow_fetch and (fin := await self.get_financials(corp_code, year)) is not None:
+                collected[year] = fin
+        context = {y: normalize_statements(cached[y]) for y in context_years if y in cached}
         marked = mark_unit_suspects({**context, **collected})
@@ async def run(
-        had_cache = self.cache.get_statements(corp.corp_code, end_year) is not None
+        had_cache = self.cache.has_statements(corp.corp_code, end_year)
```
Test: parametrised fixture (CFS-only, OFS-only, mixed years, missing years) asserting
`get_statements_years(c, ys)[y] == get_statements(c, y)` for every y.

### B-4 [Medium] `backfill_metric_values` does one SELECT + DELETE + INSERT per company, in autocommit
`src/fin_checkup/service.py:424-442`; `storage/db.py:416` (`get_company`), `:501-510` (`save_metric_values`).
Runs on **every Pages deploy and every collect** (`pages.yml:74`, `collect.yml:122`: `cli backfill --years 5`), over
`list_with_statements(listed_only=False)` (all companies with statements). ≈ 3k companies × 5 years × 3 statements
≈ 45k statements, ~30k of them single-row write transactions (WAL commit each). Batch per chunk of 300:

```diff
--- a/src/fin_checkup/storage/db.py
+++ b/src/fin_checkup/storage/db.py
@@
+    def get_companies(self, corp_codes: list[str]) -> dict[str, Company]:
+        """`get_company` 를 여러 곳에 — 한 쿼리로. (행 → Company 변환은 get_company 와 같은 helper 로 뽑는다.)"""
+        rows = self.conn.execute(
+            "SELECT corp_code, corp_name, stock_code, market, industry_code, ceo_name, established_date, "
+            "fiscal_month, homepage FROM companies WHERE corp_code IN (SELECT unnest(?::VARCHAR[]))",
+            [list(corp_codes)],
+        ).fetchall()
+        return {r[0]: _company_from_row(r) for r in rows}
+
+    def replace_metric_values(self, bsns_year: int, values_by_corp: dict[str, dict[str, float]]) -> None:
+        """여러 회사의 그해 지표 값을 한 트랜잭션으로 갈아끼운다 (`save_metric_values` 를 회사마다 부른 것과 같다)."""
+        codes = list(values_by_corp)
+        if not codes:
+            return
+        self.conn.execute("BEGIN TRANSACTION")
+        try:
+            self.conn.execute(
+                "DELETE FROM metric_values WHERE bsns_year = ? AND corp_code IN (SELECT unnest(?::VARCHAR[]))",
+                [bsns_year, codes],
+            )
+            self._bulk_insert(
+                "metric_values",
+                [(c, bsns_year, k, v) for c, vals in values_by_corp.items() for k, v in vals.items()],
+                columns=4,
+            )
+            self.conn.execute("COMMIT")
+        except Exception:
+            self.conn.execute("ROLLBACK")
+            raise
--- a/src/fin_checkup/service.py
+++ b/src/fin_checkup/service.py
@@ def backfill_metric_values(
             next_statements = self.cache.get_statements_bulk(chunk, bsns_year + 1)
+            companies = self.cache.get_companies(list(statements))
+            batch_values: dict[str, dict[str, float]] = {}
             for code, raw in statements.items():
-                company = self.cache.get_company(code)
+                company = companies.get(code)
@@
                 # 값이 하나도 없어도 저장한다 — 지난 계산의 행을 지워야 한다(단위 오류 의심 연도는 전부 ⚫).
-                self.cache.save_metric_values(code, bsns_year, values)
+                batch_values[code] = values
                 if values:
                     done += 1
+            self.cache.replace_metric_values(bsns_year, batch_values)
         return done
```
(`_peer_values` in B-1 and `_collect_peer_values` `:403` have the same `get_company`-per-peer N+1 on the
non-backfilled fallback path — `get_companies` fixes that too.)

### B-5 [Medium] Trend charts recompute a full 17-metric `checkup()` inside the per-metric × per-year loop
`src/fin_checkup/site/charts.py:204-207`. For each of the 6 `RATIO_SERIES` × each year, `checkup(later_fin, ...)`
re-evaluates all 17 metrics of the *same* next-year comparative. That's up to 24 full checkups per call where 4
suffice, and `trend_series` runs twice per company (`pages/company_charts.py:14` via `trend_panels`, and
`pages/api.py:101` via `restated_values`). On top of that, the per-year `yearly` dict is rebuilt in `trend_series`
(×2), `signal_heatmap` (`charts.py:975`) and `feeds.year_results` (`pages/feeds.py:95`). ≈ 70 `checkup()` calls per
company vs ~10 needed → ~150k+ per build, all CPU in the render phase.

```diff
--- a/src/fin_checkup/site/charts.py
+++ b/src/fin_checkup/site/charts.py
@@
-from fin_checkup.metrics.engine import METRIC_DEFS, MONEY, Metric, checkup
+from fin_checkup.metrics.engine import METRIC_DEFS, MONEY, CheckupResult, Metric, checkup
@@ def trend_series(data: Checkup, years: int = 5) -> list[TrendSeries]:
     yearly = {year: checkup(fin, by_year.get(year - 1), sector=sector) for year, fin in by_year.items()}
+    # 다음 해 보고서 전기 열로 다시 잰 결과 — 연도마다 한 번 (지표마다 다시 계산하지 않는다).
+    restated: dict[int, CheckupResult | None] = {}
+
+    def restated_result(year: int) -> CheckupResult | None:
+        if year not in restated:
+            later_fin = _following_comparative(by_year, year)
+            restated[year] = checkup(later_fin, sector=sector) if later_fin is not None else None
+        return restated[year]
+
     for key in RATIO_SERIES:
@@
             else:
-                later_fin = _following_comparative(by_year, year)
-                later = (
-                    checkup(later_fin, sector=sector).by_key(key) if later_fin is not None else None
-                )
+                later_result = restated_result(year)
+                later = later_result.by_key(key) if later_result is not None else None
```
Optional follow-up: memoise `trend_series(data)` per `Checkup` for the build (e.g. a dict keyed by `id(data)` held
on `Site`) so the API JSON and the company page share one result.

### B-6 [Medium] `async def /checkup` runs blocking DuckDB + CPU work on the event loop
`src/fin_checkup/api/app.py:221-240`. `state.service.search` and `state.service.run` do dozens of synchronous DuckDB
queries (B-3), the peer distribution work (B-1, incl. the market-wide fallback) and the metric engine on the loop
thread. In `serve` the alert scheduler runs on the **same loop** (`app.py:93`), so one slow checkup stalls every other
request and the worker; the loop thread can also block on the Cache RLock while thread-pool endpoints hold it.

```diff
--- a/src/fin_checkup/api/app.py
+++ b/src/fin_checkup/api/app.py
@@ async def checkup(
-        matches = state.service.search(query)
+        matches = await asyncio.to_thread(state.service.search, query)
@@
-        data = await state.service.run(matches[0], end_year=end_year, years=years)
+        # service.run 은 동기 DuckDB·지표 계산을 수십 번 한다 — 같은 루프의 알림 워커를 막지 않게 워커 스레드의
+        # 새 루프에서 돌린다 (DartClient 는 그 루프 안에서 만들어진다 — B-2 의 공유 http 를 여기 넘기지 않는다).
+        data = await asyncio.to_thread(
+            asyncio.run, state.service.run(matches[0], end_year=end_year, years=years)
+        )
```
(`mcp/live.py:183-188, 239-262` has the same pattern but serves a single stdio client — lower impact.)

### B-7 [Low] Streamlit recomputes the whole checkup on every rerun
`src/fin_checkup/app.py:392`. Any widget interaction reruns the script and calls `service.run` again (all DB reads,
peer distributions, engine). Cache the result by primitive keys (`Checkup` is picklable — the build cache pickles it):

```diff
--- a/src/fin_checkup/app.py
+++ b/src/fin_checkup/app.py
@@
+@st.cache_data(ttl=600, show_spinner=False)
+def _checkup_cached(corp_code: str, corp_name: str, stock_code: str, year: int, years: int):
+    service = get_service()
+    if service is None:
+        return None
+    corp = CorpCode(corp_code=corp_code, corp_name=corp_name, stock_code=stock_code)
+    return asyncio.run(service.run(corp, end_year=year, years=years))
@@
     with st.spinner(f"{corp.corp_name} 재무제표를 불러오는 중…"):
-        data = asyncio.run(service.run(corp, end_year=int(year), years=int(years)))
+        data = _checkup_cached(corp.corp_code, corp.corp_name, corp.stock_code, int(year), int(years))
```

### B-8 [Low] Snapshot secret scan re-reads each parquet file once per secret and scans it once per (column × secret)
`src/fin_checkup/snapshot.py:88` — the generator calls `path.read_bytes()` for **every** secret (the
`statement_lines` parquet is the big one); `:95-102` — one full `read_parquet` scan per VARCHAR column per secret.

```diff
-    if any(secret.encode() in path.read_bytes() for secret in secrets):
+    data = path.read_bytes()
+    if any(secret.encode() in data for secret in secrets):
         return True
@@
-    for column in columns:
-        for secret in secrets:
-            found = conn.execute(
-                f'SELECT count(*) FROM read_parquet(?) WHERE contains("{column}", ?)',
-                [str(path), secret],
-            ).fetchone()[0]
-            if found:
-                return True
-    return False
+    if not columns or not secrets:
+        return False
+    cond = " OR ".join(f'contains("{c}", ?)' for c in columns for _ in secrets)
+    params = [s for _ in columns for s in secrets]
+    return bool(conn.execute(f"SELECT count(*) FROM read_parquet(?) WHERE {cond}", [str(path), *params]).fetchone()[0])
```

### B-9 [Low] Small build-time waste (one item, three spots)
- `src/fin_checkup/site/build.py:293,314` — `pages_written(out)` walks the whole output tree (tens of thousands of
  files) after writing it, although every written path passes through `_write`. Count `.html` outputs in the write
  loop instead:
  ```diff
  -        for output in builder(site):
  -            _write(out, output)
  +        for output in builder(site):
  +            _write(out, output)
  +            html_pages += output.path.endswith(".html")
  @@
  -    counts = {"companies": len(entries), "skipped": skipped, "pages": pages_written(out), "files": files}
  +    counts = {"companies": len(entries), "skipped": skipped, "pages": html_pages, "files": files}
  ```
  (sitemap outputs at `:288-290` are not `.html`, so the count is the same.)
- `src/fin_checkup/site/render.py:87` — `Environment(...)` keeps Jinja's default `auto_reload=True`, so every
  `get_template`/`{% include %}` (~15 partials × ~2,700 company pages) does an `os.stat` up-to-date check. A one-shot
  build doesn't need it: add `auto_reload=False`.
- `src/fin_checkup/site/render.py:51` — `rest = escaped[m.end():]` copies the remainder of the string for every
  signal glyph (quadratic in text length). Use `escaped.startswith(" " + signal.label, m.end())`.

### B-10 [Low] `record_dart_call` uses 3 statements per DART call
`src/fin_checkup/storage/db.py:849-859` — SELECT + DELETE + INSERT for each of up to 12,000 daily calls (each a write
transaction, under the global lock). One upsert does it:
```diff
-        current = self.conn.execute(
-            "SELECT count FROM dart_call_log WHERE day = ? AND endpoint = ?", [day, endpoint]
-        ).fetchone()
-        total = (int(current[0]) if current else 0) + count
-        self.conn.execute(
-            "DELETE FROM dart_call_log WHERE day = ? AND endpoint = ?", [day, endpoint]
-        )
-        self.conn.execute("INSERT INTO dart_call_log VALUES (?, ?, ?)", [day, endpoint, total])
-        return total
+        row = self.conn.execute(
+            "INSERT INTO dart_call_log VALUES (?, ?, ?) ON CONFLICT (day, endpoint) "
+            "DO UPDATE SET count = dart_call_log.count + excluded.count RETURNING count",
+            [day, endpoint, count],
+        ).fetchone()
+        return int(row[0])
```
(Check the installed DuckDB supports `ON CONFLICT … RETURNING` — ≥0.9.)

Not findings (checked): `site/groups.peer_groups` and `site/examples.by_revenue` are already memoised per `Site`;
`DartClient` in `alerts/worker.py` is reused across a poll; `SiteSource` (MCP) reuses one `httpx.AsyncClient`;
`get_statements_bulk`/`_bulk_insert` are already batched; `incremental.code_version` is `@cache`d.

---

## Dead code & dependencies

All items below: zero references outside their own definition in `src/` (incl. templates), `tests/`, `scripts/`,
`.github/`, `plugins/`, `mcpb/`, `pyproject.toml` unless stated. Run `uv run ruff check src tests scripts` after
removal — some imports become unused (noted).

### B-11 [Low] `run_sync` — unused wrapper
`src/fin_checkup/service.py:474-478`. Streamlit (`app.py:392`) and CLI call `asyncio.run` directly. Removing it
also makes `import asyncio` (`service.py:9`) unused.
```diff
-import asyncio
 import logging
@@
-
-
-# ── Streamlit 등 동기 호출자를 위한 얇은 래퍼 ─────────────────────────
-
-
-def run_sync(coro):
-    return asyncio.run(coro)
```
(If B-1 is applied, keep the module's new `bisect` import only.)

### B-12 [Low] `SecClient.fetch_financials` — superseded by `fetch_history`
`src/fin_checkup/sec/client.py:131-135`. Every caller (`cli.py cmd_us`) uses `fetch_history`, which fetches
companyfacts once for all years.
```diff
-    async def fetch_financials(self, cik: str, fiscal_year: int) -> Financials | None:
-        facts = await self.fetch_company_facts(cik)
-        if facts is None:
-            return None
-        return normalize_company_facts(facts, fiscal_year, cik=cik)
-
```

### B-13 [Low] `market_og_pngs` — unused (og_image page draws via `draw_market_og` + memo)
`src/fin_checkup/site/images/market.py:290-295`; `pages/og_image.py:68` calls `draw_market_og` directly.
```diff
-def market_og_pngs(deck: MarketDeck, fonts: FontSet, site_label: str = "") -> list[tuple[str, bytes]]:
-    """(출력 경로, PNG) — `market_og_specs` 순서."""
-    return [
-        (path, draw_market_og(deck, metric, fonts, kicker, site_label).png())
-        for path, metric, kicker in market_og_specs(deck)
-    ]
```

### B-14 [Low] `paragraph_height` and `Canvas.bounds` — unused image-layout helpers
`src/fin_checkup/site/images/layout.py:357-367` (`paragraph_height`), `:139-141` (`Canvas.bounds` property; no
`.bounds` in Python or templates).
```diff
-    @property
-    def bounds(self) -> Box:
-        return Box(0, 0, self.width, self.height)
-
@@
-def paragraph_height(
-    text: str,
-    font: ImageFont.FreeTypeFont,
-    size: int,
-    max_width: float,
-    leading: float = 1.45,
-    max_lines: int | None = None,
-) -> int:
-    lines = wrap_text(text, font, max_width)
-    if max_lines is not None:
-        lines = lines[:max_lines]
-    return len(lines) * line_height(size, leading)
```

### B-15 [Low] `reading_for` — unused lookup
`src/fin_checkup/explain/sector_reading.py:146-147` (pages iterate `READINGS` directly).
```diff
-def reading_for(sector: Sector) -> SectorReading:
-    return next(r for r in READINGS if r.sector is sector)
```

### B-16 [Low] `auth.Account` dataclass — unused (Cache returns tuples)
`src/fin_checkup/auth.py:32-36`. Removing it makes `from datetime import datetime` (`auth.py:18`) unused.
```diff
-from datetime import datetime
@@
-@dataclass(frozen=True)
-class Account:
-    user_id: str
-    email: str
-    created_at: datetime | None = None
-
-
```

### B-17 [Low] `models.SjDiv` enum — unused (`AccountLine.sj_div` is a plain `str`)
`src/fin_checkup/models.py:33-40`. Either delete or type `AccountLine.sj_div` with it; today it is documentation only.
```diff
-class SjDiv(str, Enum):
-    """재무제표 종류 (sj_div)."""
-
-    BS = "BS"  # 재무상태표
-    IS = "IS"  # 손익계산서
-    CIS = "CIS"  # 포괄손익계산서
-    CF = "CF"  # 현금흐름표
-    SCE = "SCE"  # 자본변동표
-
-
```

### B-18 [Low] `dart.retry.FATAL_STATUSES` — never consulted
`src/fin_checkup/dart/retry.py:28-33`. Retry logic only checks `RETRYABLE_STATUSES`; the comment (why 020 isn't
retried) carries real knowledge. Prefer turning it into a guard rather than deleting:
```diff
--- a/tests/test_retry.py   (or wherever retry is tested)
+def test_fatal_and_retryable_statuses_are_disjoint():
+    from fin_checkup.dart.retry import FATAL_STATUSES, RETRYABLE_STATUSES
+    assert not FATAL_STATUSES & RETRYABLE_STATUSES
+    assert "020" in FATAL_STATUSES  # 일별 한도는 재시도해도 풀리지 않는다 (CLAUDE.md)
```
(or delete the constant and move the comment next to `RETRYABLE_STATUSES`).

### B-19 [Low] Production code referenced **only by tests**
Production-unused (prod-tree count = definition only), but exercised in tests. Keep the ones that are deliberate test
hooks; the rest are candidates:

| Name | Where | Test refs | Recommendation |
|---|---|---|---|
| `CorpCode.is_listed` | `models.py:70-72` | `tests/test_client.py` | **Misleading** — returns `bool(stock_code)`, while `storage/db.py:381,584` explicitly says a stock code does *not* mean listed (delisted codes linger). Remove or rename `has_stock_code` before someone uses it as a listing filter. |
| `DartClient.fetch_statements_with_fallback` | `dart/client.py:450-464` | `tests/test_client.py` | Duplicates `CheckupService.get_financials` minus miss-recording/TTL; remove with its test. |
| `format_digest` | `alerts/message.py:79` | `tests/test_alerts.py` | Worker sends one message per disclosure; digest never sent. Remove or wire up. |
| `verify_key`, `Cache.revoke_api_key`, `Cache.list_api_keys` | `auth.py:91`, `storage/db.py:813,824` | `tests/test_auth.py`, `tests/test_api.py` | No API/CLI route revokes or lists keys. Keep only if a revoke route is planned. |
| `SecTicker.cik_padded` | `sec/client.py:39-41` | `tests/test_sec.py` | Remove (client pads elsewhere). |
| `MAX_MESSAGE_LENGTH` | `alerts/telegram.py:19` | `tests/test_alerts.py` | Documentary constant asserted by tests — keep. |
| `Canvas.collisions`, `fonts.missing_glyphs`, `banned_in`, `matched_phrases`, `worked.recompute` | `images/layout.py:280`, `images/fonts.py:175`, `mcp/core.py:829`, `explain/disclosures.py:47`, `explain/worked.py:188` | image / MCP / explain tests | Intentional invariant hooks used by tests — keep. |

### B-20 [Low] Dependencies
Every declared dependency is imported somewhere: core `httpx`, `duckdb`, `pydantic`, `pydantic_settings`, `jinja2`,
`PIL` (src); `tzdata` is the zoneinfo data backend for `clock.py` on Windows/minimal images (keep); `api` →
`fastapi`/`uvicorn` (api/app.py, cli serve); `ui` → `streamlit`/`plotly`/`pandas` (app.py); `mcp` → `mcp`;
dev → `respx`, `jsonschema`, `yaml` (tests), `playwright` (scripts/brand_images.py, scripts/record_demo.py,
tests/site_browser.py), `pytest-asyncio` (no import, used by `asyncio_mode = "auto"`). Only nit: `httpx>=0.27.0` is
repeated in the `dev` extra although it is already a core dependency.
```diff
 dev = [
     "pytest>=8.0",
     "pytest-asyncio>=0.24.0",
     "respx>=0.21.0",
     "ruff>=0.6.0",
-    "httpx>=0.27.0",
```
Unused imports inside files were not hunted separately: CI runs `ruff check` with `F` selected (F401), so they cannot
land; removals above note the imports they orphan.

### B-21 [—] Billing leftovers: none to remove
`src/fin_checkup/billing/` does not exist in this worktree (`ls` fails; `git ls-files | grep -i billing` is empty).
Remaining mentions are `"subscriptions"`/`"usage_daily"` in `snapshot.SENSITIVE_TABLES` (`snapshot.py:47-56`,
asserted in `tests/test_snapshot.py:36`) — a deliberate guard so an old/forked DB can't leak those tables into a public
snapshot. **Keep.** No tier/plan/payment code remains.

Not dead (looked dead by name count, verified live): all `site/pages/*` builders/contexts (loaded by
`registry.load_pages` via `pkgutil`), `cmd_*` (argparse `set_defaults`), FastAPI/MCP handlers (decorators),
`handle_startendtag` (HTMLParser override), template-only attributes (`Distribution.enough`, `TrendSeries.has_restated`/
`has_unit_suspect`, `SeasonView.pending_due` — used in `site/templates/**`).

---

### C-1 [Medium] 알림 워커의 DART 호출이 호출 기록에서 빠진다 (Sub-Agent C 관찰, 통합 단계에서 확인)

`src/fin_checkup/alerts/worker.py:133` 은 `DartClient(settings=self.settings)` 로 만든다. `CheckupService._client` (`service.py:70-73`)와 달리 `on_call` 을 넘기지 않는다. 그래서 `poll`·`bot`·`serve` 워커의 호출은 `dart_call_log` 에 남지 않는다. `cli budget`·`/health`·`collect --budget` 이 오늘 쓴 양을 실제보다 적게 본다.

```diff
-        async with DartClient(settings=self.settings) as client:
+        async with DartClient(
+            settings=self.settings,
+            on_call=lambda endpoint: self.cache.record_dart_call(endpoint, today_key()),  # storage.db.today_key
+        ) as client:
```

테스트: list.json 을 모킹해 `poll` 을 한 번 돌린 뒤 `dart_call_log` 의 오늘 합계가 요청 수와 같은지 본다.
