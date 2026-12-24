"""증분 수집 — 상장사 중 아직 재무가 없는 (회사, 사업연도)만 DART 에서 받는다.

GitHub Actions(`collect.yml`)가 매일 돌린다. 한 번에 전부 받는 게 아니라 "빈 곳만, 정한 호출
수 안에서" 받는다 — DART 인증키 하나의 일별 허용량(20,000건)을 로컬 사용·Pages 의 공시 수집과
나눠 쓰기 때문이다.

1. corp_code 매핑이 오래됐으면 갱신 (`CheckupService.ensure_corp_codes`, 1건).
2. 종목코드는 있는데 기업개황이 없는 회사(새 상장사)는 개황부터 받는다 — 시장 구분을 봐야
   상장사인지 안다(상장폐지 회사의 옛 종목코드가 corpCode.xml 에 남는다).
3. 최근 분기 주요계정(`quarter.interim_targets` — 끝난 분기 중 최근 둘)이 없는 상장사를 100곳씩
   묶어 다중회사 주요계정으로 묻는다. 분기 하나에 ~28회. 빈 응답을 따로 기록하지 않는다 — 아직 안 낸
   회사는 다음 날 같은 묶음에 다시 들어간다(그래도 하루 ~56회 안).
4. 상장사 × 대상 연도(기본 `fiscal.collect_years` — 새 보고서가 들어올 해와 그 전 해) 중 재무가
   없는 조합만 묻는다. 빈 응답 기록이 TTL(`fiscal.miss_ttl_days`, 시즌엔 짧다) 안이면 건너뛴다.

멈추는 경우 (전부 받은 데까지는 캐시에 남는다):
- 예산 — 다음 조합에 필요한 최대 호출 수가 남은 예산보다 크면 시작하지 않는다. 그래도 넘치는 요청
  (재시도 등)은 `CheckupService.call_limit` 이 보내기 전에 막는다.
- 020 (일별 허용량 초과) — 오늘은 풀리지 않는다. 재시도하지 않는다.
- 시간 — `max_seconds` 를 넘으면 (Actions 작업 시간 제한에 잘려 저장을 못 하는 일이 없게).
- 오류 — 인증키 문제(010·011·012·101)는 바로, 그 밖의 오류는 연달아 `MAX_ERRORS_IN_ROW` 번이면.

메시지에 인증키를 담지 않는다(DART 약관 제19조) — 예외 문구도 `_safe` 로 가린 뒤 찍는다.
"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable, Iterable, Iterator
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from functools import partial
from typing import Any, TypeVar

import httpx

from fin_checkup.clock import kst_today
from fin_checkup.config import Settings
from fin_checkup.dart.client import MULTI_ACCOUNT_BATCH, DartError, RateLimitExceeded
from fin_checkup.fiscal import collect_years
from fin_checkup.models import LISTED_MARKETS, CorpCode, FsDiv, ReportCode
from fin_checkup.quarter import interim_targets
from fin_checkup.redact import redact
from fin_checkup.service import CallBudgetExhausted, CheckupService
from fin_checkup.storage import Cache, today_key

STOP_BUDGET = "budget"
STOP_QUOTA = "quota"
STOP_TIME = "time"
STOP_ERRORS = "errors"

#: 인증키·접근 문제. 몇 번을 다시 해도 같다 — 첫 번째에서 멈춘다.
KEY_STATUSES = frozenset({"010", "011", "012", "101"})
#: 그 밖의 오류가 연달아 이만큼이면 DART 장애로 보고 멈춘다.
MAX_ERRORS_IN_ROW = 5

_LISTED = frozenset(m.value for m in LISTED_MARKETS)


@dataclass
class CollectSummary:
    """수집 결과. `to_dict()` 가 워크플로가 읽는 JSON 이다 (키 이름을 바꾸면 collect.yml 도 고친다).

    필드마다의 뜻은 각 필드 위 주석에 있다.
    """

    years: list[int]
    #: 이번 실행에 쓸 수 있었던 호출 수 (요청 예산과 오늘 남은 일별 허용량 중 작은 쪽).
    budget: int
    miss_ttl_days: int
    corp_codes_refreshed: int = 0
    #: 상장사 수 (시장 구분이 KOSPI·KOSDAQ·KONEX).
    listed: int = 0
    #: 시작할 때 재무가 없던 (상장사, 연도) 조합.
    missing: int = 0
    #: 새로 받은 재무.
    fetched: int = 0
    #: 물어봤지만 없었다 (빈 응답으로 기록).
    empty: int = 0
    #: 빈 응답 기록이 TTL 안이라 묻지 않았다.
    skipped: int = 0
    failed: int = 0
    #: 새로 받은 기업개황 (새 상장사).
    companies: int = 0
    #: 멈춰서 이번엔 보지 못한 조합.
    remaining: int = 0
    #: 최근 분기 주요계정을 물어본 보고서 (`2026-11014` 꼴).
    quarter_reports: list[str] = field(default_factory=list)
    #: 새로 받은 (회사, 분기보고서) 주요계정.
    quarter_fetched: int = 0
    calls: int = 0
    stopped: str | None = None
    errors: list[str] = field(default_factory=list)

    @property
    def new_data(self) -> bool:
        """사이트에 보이는 데이터가 늘었나 (재무·기업개황).

        Returns:
            재무·기업개황·분기 주요계정 중 하나라도 새로 받았으면 True.
        """
        return bool(self.fetched or self.companies or self.quarter_fetched)

    @property
    def changed(self) -> bool:
        """스냅샷으로 남길 게 있나. 빈 응답 기록도 넣는다 — 안 남기면 다음 실행이 같은 회사를 또 묻는다.

        Returns:
            새 데이터나 빈 응답 기록이 있으면 True.
        """
        return self.new_data or bool(self.empty)

    def to_dict(self) -> dict[str, Any]:
        """워크플로가 읽는 JSON 형태로 바꾼다.

        Returns:
            모든 필드에 `new_data`·`changed` 를 더한 dict. `errors` 는 앞 20개만 남긴다.
        """
        data = asdict(self)
        data["errors"] = data["errors"][:20]
        data["new_data"] = self.new_data
        data["changed"] = self.changed
        return data


def _safe(message: str, settings: Settings) -> str:
    """메시지에서 DART 인증키를 가린다.

    Args:
        message: 찍을 메시지.
        settings: 가릴 인증키를 담은 설정.

    Returns:
        인증키 원문과 URL 의 `crtfc_key=` 값을 `***` 로 바꾼 메시지.
    """
    key = settings.dart_api_key.strip()
    if key:
        message = message.replace(key, "***")
    return redact(message)


T = TypeVar("T")

#: `_Run.attempt` 가 예산이 모자라 부르지 않았거나 실패를 세고 넘어갔다는 표시.
#: None 은 '없음' 이라는 정상 결과라 따로 둔다.
_NO_RESULT: Any = object()


@dataclass
class _Run:
    """수집 한 번의 멈춤 규약 — 예산·시간·오류를 한곳에서 본다. 개황·분기·연간 단계가 같이 쓴다.

    단계마다 따로 적으면 한 단계에서만 빠진다(시간 제한을 연간 루프에서만 보던 #186).
    """

    service: CheckupService
    summary: CollectSummary
    progress: Callable[[str], None]
    clock: Callable[[], float]
    #: 이 시각(`clock` 기준)을 넘으면 멈춘다. None 이면 시간 제한 없음.
    deadline: float | None
    #: 연달아 난 오류 수. 호출 하나가 성공하면 0 으로 돌아간다 (단계가 바뀌어도 이어 센다).
    errors_in_row: int = 0
    #: 연간 재무 단계에서 실패한 조합 수. `summary.failed` 는 개황·분기 실패도 세서 '남음' 계산에 못 쓴다.
    annual_failed: int = 0

    def fits(self, calls: int) -> bool:
        """호출을 이만큼 더 해도 예산 안인지 본다.

        Args:
            calls: 더 할 호출 수.

        Returns:
            예산 안이면 True.
        """
        return self.service.calls_made + calls <= self.summary.budget

    def out_of_time(self) -> bool:
        """시간 제한을 넘었으면 `STOP_TIME` 을 적고 True.

        Returns:
            시간이 다 됐으면 True.
        """
        if self.deadline is not None and self.clock() >= self.deadline:
            self.summary.stopped = STOP_TIME
            return True
        return False

    def each(self, items: Iterable[T], *, timed: bool = True) -> Iterator[T]:
        """항목을 하나씩 내주다가, 이미 멈췄거나 시간이 다 되면 그친다. 단계의 루프는 이것으로 돈다.

        시간을 항목마다 여기서 보므로, 새 단계가 시간 확인을 빠뜨릴 수 없다.

        Args:
            items: 차례로 볼 항목.
            timed: False 면 멈췄는지만 본다 (호출을 직접 하지 않는 바깥 루프 — 시계를 더 읽지 않게).

        Yields:
            아직 멈추지 않았을 때의 다음 항목.
        """
        for item in items:
            if self.summary.stopped or (timed and self.out_of_time()):
                return
            yield item

    async def attempt(self, label: str, work: Callable[[], Awaitable[T]], calls: int = 1) -> T:
        """DART 호출 하나를 예산 안에서 기다린다. 못 했으면 `_NO_RESULT` — 다음 `each` 가 멈출지 정한다.

        Args:
            label: 오류 메시지 앞에 붙일 대상 이름.
            work: 부를 `CheckupService` 호출.
            calls: 이 호출이 쓸 수 있는 DART 호출 수 (예산 확인용).

        Returns:
            호출의 결과. 예산이 모자랐으면(`STOP_BUDGET`) 부르지 않고 `_NO_RESULT`. DART·HTTP 오류였으면
            세고 `_NO_RESULT` (인증키 문제이거나 오류가 연달아 한도에 닿았으면 `STOP_ERRORS`).

        Raises:
            RateLimitExceeded: status 020 — 세지 않고 그대로 올린다.
            CallBudgetExhausted: 예산을 넘는 요청 — 세지 않고 그대로 올린다.
        """
        if not self.fits(calls):
            self.summary.stopped = STOP_BUDGET
            return _NO_RESULT
        try:
            result = await work()
        except (RateLimitExceeded, CallBudgetExhausted):
            raise
        except (DartError, httpx.HTTPError) as exc:
            self.summary.failed += 1
            self.errors_in_row += 1
            line = f"{label}: {type(exc).__name__} {_safe(str(exc), self.service.settings)}"
            self.summary.errors.append(line)
            self.progress(f"  !! {line}")
            if getattr(exc, "status", "") in KEY_STATUSES or self.errors_in_row >= MAX_ERRORS_IN_ROW:
                self.summary.stopped = STOP_ERRORS
            return _NO_RESULT
        self.errors_in_row = 0
        return result


async def _listed_companies(run: _Run, limit: int) -> list[CorpCode]:
    """상장사 목록. 시장 구분을 모르는 회사(새 상장사)는 기업개황부터 받아 상장사인지 본다.

    Args:
        run: 이번 수집의 멈춤 규약.
        limit: 0 이 아니면 앞에서부터 이만큼만.

    Returns:
        종목코드 순 상장사. 멈췄으면 그때까지 확인한 데까지.
    """
    stock = run.service.cache.list_stock_corp_codes()
    listed: list[CorpCode] = [corp for corp, market in stock if market in _LISTED]
    for corp in run.each(corp for corp, market in stock if market is None):
        company = await run.attempt(
            f"{corp.corp_name} 기업개황", partial(run.service.ensure_company, corp.corp_code)
        )
        if company is _NO_RESULT:
            continue
        if company is not None:
            run.summary.companies += 1
            if company.market is not None and company.market.value in _LISTED:
                listed.append(corp)
    listed.sort(key=lambda c: (c.stock_code, c.corp_code))
    return listed[:limit] if limit else listed


async def _collect_quarters(run: _Run, listed: list[CorpCode], today: date) -> None:
    """최근 분기 주요계정이 없는 상장사를 `MULTI_ACCOUNT_BATCH` 곳씩 묶어 묻는다.

    100곳에 1회라 분기 하나에 ~28회. 연간 수집이 예산을 다 쓰기 전에 먼저 한다.

    Args:
        run: 이번 수집의 멈춤 규약.
        listed: 상장사.
        today: 기준 날짜 (어느 분기를 볼지 정한다).
    """
    cache, summary = run.service.cache, run.summary
    # 바깥 루프는 멈췄는지만 본다 — 멈춘 뒤엔 다음 분기를 `quarter_reports` 에 올리지 않는다.
    for q_year, q_code in run.each(interim_targets(today), timed=False):
        have = cache.corp_codes_with_key_accounts(q_year, q_code)
        ask = [c.corp_code for c in listed if c.corp_code not in have]
        summary.quarter_reports.append(f"{q_year}-{q_code.value}")
        for start in run.each(range(0, len(ask), MULTI_ACCOUNT_BATCH)):
            batch = ask[start : start + MULTI_ACCOUNT_BATCH]
            rows = await run.attempt(
                f"분기 주요계정 {q_year} {q_code.label}",
                partial(run.service.fetch_key_accounts, batch, q_year, q_code),
            )
            if rows is _NO_RESULT:
                continue
            summary.quarter_fetched += cache.save_key_accounts(rows)
    if summary.quarter_reports:
        reports = ", ".join(summary.quarter_reports)
        run.progress(f"최근 분기 주요계정 {reports} — 새로 받은 회사 {summary.quarter_fetched:,}곳")


async def _collect_annual(run: _Run, pairs: list[tuple[CorpCode, int]], ttl: timedelta) -> None:
    """재무가 없는 (상장사, 연도) 조합을 차례로 묻는다. 빈 응답 기록이 TTL 안이면 건너뛴다.

    Args:
        run: 이번 수집의 멈춤 규약.
        pairs: 재무가 없는 (상장사, 사업연도) 조합.
        ttl: 빈 응답 기록을 믿는 기간.
    """
    cache, summary = run.service.cache, run.summary
    for i, (corp, year) in run.each(enumerate(pairs, start=1)):
        ask = [
            fs
            for fs in (FsDiv.CFS, FsDiv.OFS)
            if not cache.is_known_miss(corp.corp_code, year, ReportCode.ANNUAL, fs, ttl=ttl)
        ]
        if not ask:
            summary.skipped += 1
            continue
        failed_before = summary.failed
        fin = await run.attempt(
            f"{corp.corp_name} {year}",
            partial(run.service.get_financials, corp.corp_code, year, miss_ttl=ttl),
            calls=len(ask),
        )
        run.annual_failed += summary.failed - failed_before
        if fin is _NO_RESULT:
            continue
        if fin is None:
            summary.empty += 1
        else:
            summary.fetched += 1
        if i % 100 == 0:
            run.progress(
                f"[{i:,}/{len(pairs):,}] 수집 {summary.fetched} · 없음 {summary.empty} · "
                f"건너뜀 {summary.skipped} · 실패 {summary.failed} · 호출 {run.service.calls_made:,}"
            )


async def collect(
    cache: Cache,
    settings: Settings,
    budget: int,
    years: list[int] | None = None,
    today: date | None = None,
    max_seconds: float | None = None,
    limit: int = 0,
    progress: Callable[[str], None] = print,
    clock: Callable[[], float] = time.monotonic,
) -> CollectSummary:
    """예산 안에서 빈 곳을 채운다. 예외로 끝나지 않는다 — 멈춘 이유는 `summary.stopped`.

    Args:
        cache: 읽고 쓸 캐시.
        settings: DART 인증키·일별 허용량·타임아웃 설정.
        budget: 이번 실행에 쓸 최대 호출 수. 오늘 남은 일별 허용량이 더 작으면 그쪽을 쓴다.
        years: 수집할 사업연도. 없으면 `fiscal.collect_years` 기본값.
        today: 기준 날짜. 없으면 오늘(KST).
        max_seconds: 이 시간을 넘으면 멈춘다. 없거나 0 이면 시간 제한 없음.
        limit: 0 이 아니면 상장사를 앞에서부터 이만큼만 본다.
        progress: 진행 상황을 받을 함수.
        clock: 경과 시간을 잴 단조 시계.

    Returns:
        수집 결과와 멈춘 이유.
    """
    today = today or kst_today()
    years = list(years) if years else collect_years(today)
    service = CheckupService(cache, settings)
    used_today = cache.dart_calls_today(today_key(today))
    allowed = max(0, min(budget, settings.dart_daily_quota - used_today))
    service.call_limit = allowed
    ttl = service.miss_ttl(today)
    summary = CollectSummary(years=years, budget=allowed, miss_ttl_days=ttl.days)
    run = _Run(service, summary, progress, clock, deadline=clock() + max_seconds if max_seconds else None)
    # 회사·연도마다 새 연결(TCP·TLS)을 맺지 않도록 이번 수집 내내 연결 풀 하나를 같이 쓴다. 닫는 건 finally.
    http = httpx.AsyncClient(timeout=settings.dart_timeout)
    service.http = http

    try:
        if run.fits(1):
            refreshed = await run.attempt("corp_code 갱신", service.ensure_corp_codes)
            if refreshed is not _NO_RESULT:
                summary.corp_codes_refreshed = refreshed
            elif summary.stopped:
                return summary
            # 매핑 갱신이 실패해도 가진 목록으로 계속한다 (새 상장사만 하루 늦어진다).

        listed = await _listed_companies(run, limit)
        summary.listed = len(listed)
        # 앞 단계에서 멈췄으면 아래 단계는 `run.each` 가 첫 항목에서 그친다.
        await _collect_quarters(run, listed, today)

        pairs = [
            (corp, year)
            for year in years
            for have in [cache.corp_codes_with_statements(year)]
            for corp in listed
            if corp.corp_code not in have
        ]
        summary.missing = len(pairs)
        progress(
            f"상장사 {len(listed):,}곳 · {', '.join(map(str, years))}년 중 재무 없는 조합 "
            f"{len(pairs):,}건 · 예산 {allowed:,}건 · 빈 응답 {ttl.days}일 믿음"
        )
        # 앞에서 멈췄어도 `missing` 은 센다 — 세지 않으면 요약이 "남음 0" 으로 읽힌다.
        await _collect_annual(run, pairs, ttl)
    except RateLimitExceeded:
        summary.stopped = STOP_QUOTA
    except CallBudgetExhausted:
        summary.stopped = STOP_BUDGET
    finally:
        await http.aclose()
        summary.calls = service.calls_made
        done = summary.fetched + summary.empty + summary.skipped + run.annual_failed
        summary.remaining = max(0, summary.missing - done)
    return summary
