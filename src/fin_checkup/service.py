"""캐시와 DART를 묶어 건강검진 결과를 만드는 조율 계층.

UI(Streamlit)와 향후 FastAPI가 공통으로 쓰는 진입점. 여기까지가 순수 라이브러리라
나중에 SaaS로 감쌀 때 이 아래는 그대로 재사용된다.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

import httpx

from fin_checkup.clock import kst_today
from fin_checkup.config import Settings
from fin_checkup.config import settings as default_settings
from fin_checkup.dart.client import DartClient, DartError
from fin_checkup.dart.normalize import normalize_statements
from fin_checkup.fiscal import miss_ttl_days
from fin_checkup.metrics.engine import MONEY, CheckupResult, Metric, checkup, comparison_base
from fin_checkup.metrics.peers import (
    MIN_PEERS,
    PeerScope,
    PeerStat,
    SelfDelta,
    peer_stats,
    self_delta,
)
from fin_checkup.metrics.redflags import RedFlag, detect_red_flags
from fin_checkup.metrics.sector import SPLIT_PEER_GROUPS, Sector, peer_group_for, sector_for
from fin_checkup.metrics.signals import Signal
from fin_checkup.metrics.units import mark_unit_suspects, pair_scale
from fin_checkup.models import Company, CorpCode, Financials, FsDiv, Market, RawStatements, ReportCode
from fin_checkup.quarter import KeyAccountRow
from fin_checkup.storage import Cache, today_key

logger = logging.getLogger(__name__)


@dataclass
class Checkup:
    """한 기업의 건강검진 결과 묶음.

    Attributes:
        company: 기업개황. 받지 못했으면 None.
        corp: corp_code 매핑 행.
        result: 최근 사업연도의 지표 판정.
        red_flags: 이력에서 찾은 위험 신호.
        history: 연도 오름차순 재무 이력.
    """

    company: Company | None
    corp: CorpCode
    result: CheckupResult
    red_flags: list[RedFlag]
    history: list[Financials]
    #: 캐시에만 의존해 만들어졌는지 (DART 호출 없이).
    from_cache_only: bool = True
    #: 지표 key → 대조군 분포(동종업계 우선, 없으면 전체 상장사).
    peers: dict[str, PeerStat] = field(default_factory=dict)
    #: 지표 key → 작년의 자기 자신과 견준 결과.
    deltas: dict[str, SelfDelta] = field(default_factory=dict)


#: 이름이 여러 회사에 걸릴 때 보여 줄 후보 수.
CANDIDATE_LIMIT = 10


@dataclass(frozen=True)
class Resolution:
    """검색어 하나를 회사 하나로 정한 결과.

    `corp` 가 있으면 그 회사로 진행한다. 없고 `candidates` 가 있으면 이름이 여러 곳에 걸려
    고르지 않은 것이다 — 첫 번째를 말없이 쓰면 사용자가 원하지 않은 회사가 등록·진단된다(#184).
    둘 다 비면 못 찾았다.
    """

    corp: CorpCode | None
    candidates: list[CorpCode] = field(default_factory=list)
    #: 자르기 전 맞은 회사 수 — 후보는 `CANDIDATE_LIMIT` 곳까지라 '21곳 중 10곳' 을 말하려면 따로 센다.
    total: int = 0


class CallBudgetExhausted(RuntimeError):
    """이번 실행에 허락한 DART 호출 수(`CheckupService.call_limit`)를 다 썼다. 요청은 보내지 않았다."""


def _same_name(name: str, keyword: str) -> bool:
    """회사 이름이 검색어와 글자 그대로 같은가 (대소문자·앞뒤 공백 무시).

    Args:
        name: 회사 이름.
        keyword: 검색어.

    Returns:
        같으면 True.
    """
    return name.strip().casefold() == keyword.strip().casefold()


class CheckupService:
    """캐시와 DART 를 묶어 기업 검색·재무 조회·건강검진을 하는 진입점."""

    def __init__(
        self, cache: Cache, settings: Settings | None = None, http: httpx.AsyncClient | None = None
    ) -> None:
        """서비스를 만든다.

        Args:
            cache: 읽고 쓸 캐시.
            settings: 설정. 없으면 전역 설정.
            http: DART 요청에 같이 쓸 연결 풀. 없으면 조회마다 새 연결을 연다.
        """
        self.cache = cache
        self.settings = settings or default_settings
        #: 주면 DART 요청이 이 연결 풀을 같이 쓴다(닫는 것은 준 쪽). 없으면 조회마다 새 연결을 연다.
        #: 회사·연도마다 TCP·TLS 를 새로 맺지 않으려고 증분 수집(`collect`)이 넘긴다.
        self.http = http
        #: 이 서비스가 보낸 DART 요청 수 (재시도 포함). 증분 수집이 예산을 센다.
        self.calls_made = 0
        #: 정하면 이 수를 넘는 요청은 보내기 전에 `CallBudgetExhausted` 로 멈춘다.
        self.call_limit: int | None = None
        #: (corp_code, 사업연도) → 금융회사로 판정되는가. 나눠 쓰는 묶음(`SPLIT_PEER_GROUPS`)의 대조군을
        #: 고를 때 쓴다 — 사이트 빌드에서 같은 묶음 회사마다 묶음 전체를 다시 정규화하지 않으려고.
        self._financial_side: dict[tuple[str, int], bool] = {}
        #: (회사 목록의 판, 정규화한 별칭 → 회사들). 목록이 바뀌면 다시 만든다.
        self._aliases: tuple[tuple[Any, int], dict[str, list[CorpCode]]] | None = None

    def _client(self) -> DartClient | None:
        """호출 수를 세는 DART 클라이언트를 만든다.

        Returns:
            DART 클라이언트. 인증키가 없으면 None.
        """
        if not self.settings.has_api_key:
            return None
        return DartClient(settings=self.settings, client=self.http, on_call=self._record_call)

    def _record_call(self, endpoint: str) -> None:
        """DART 호출을 세고 캐시에 기록한다. 기록이 실패해도 조회를 막지는 않는다.

        DartClient 가 요청을 보내기 **전에** 부른다 — 여기서 올린 예외는 요청을 막는다.

        Args:
            endpoint: 부를 DART API 이름.

        Raises:
            CallBudgetExhausted: `call_limit` 만큼 이미 호출했을 때.
        """
        if self.call_limit is not None and self.calls_made >= self.call_limit:
            raise CallBudgetExhausted(f"DART 호출 예산 {self.call_limit:,}건을 다 썼다")
        self.calls_made += 1
        try:
            self.cache.record_dart_call(endpoint, today_key())
        except Exception:  # noqa: BLE001
            logger.debug("[service] 호출량 기록 실패", exc_info=True)

    def dart_budget(self) -> tuple[int, int]:
        """(오늘 사용한 호출 수, 일별 허용량). 허용량은 설정값이다.

        Returns:
            오늘 사용한 호출 수와 일별 허용량.
        """
        return self.cache.dart_calls_today(today_key()), self.settings.dart_daily_quota

    def miss_ttl(self, today: date | None = None) -> timedelta:
        """빈 응답 기록을 믿는 기간. 사업보고서 시즌엔 짧다 (`fiscal.miss_ttl_days`).

        Args:
            today: 기준 날짜. 없으면 오늘(KST).

        Returns:
            빈 응답 기록을 믿는 기간.
        """
        days = miss_ttl_days(
            today or kst_today(), self.settings.miss_ttl_days, self.settings.miss_ttl_season_days
        )
        return timedelta(days=days)

    # ------------------------------------------------------------------
    # corp_code
    # ------------------------------------------------------------------

    async def ensure_corp_codes(self, force: bool = False, keep_old: bool = False) -> int:
        """corp_code 매핑이 없거나 오래됐으면 갱신. 갱신한 건수를 반환(0이면 그대로).

        Args:
            force: True 면 오래되지 않았어도 갱신한다.
            keep_old: True 면 받지 못해도 가진 목록이 있으면 경고만 남기고 그것을 쓴다. 회사 하나를 보는 데
                목록 갱신 실패가 이미 받아 둔 재무까지 막지 않게.

        Returns:
            저장한 매핑 건수. 갱신하지 않았거나 인증키가 없으면 0.
        """
        age = self.cache.corp_codes_age()
        ttl = timedelta(days=self.settings.corp_code_ttl_days)
        if not force and age is not None and age < ttl:
            return 0

        client = self._client()
        if client is None:
            logger.warning("[service] DART 인증키가 없어 corp_code를 갱신할 수 없다")
            return 0
        async with client:
            try:
                codes = await client.fetch_corp_codes()
            except (DartError, httpx.HTTPError) as exc:
                if not keep_old or age is None:
                    raise
                # 예외 문구에는 인증키가 든 URL 이 섞일 수 있어 종류만 적는다.
                logger.warning(
                    "회사 목록을 새로 받지 못해(%s) %d일 전 목록을 씁니다", type(exc).__name__, age.days
                )
                return 0
        return self.cache.save_corp_codes(codes)

    def search(self, keyword: str, limit: int = 20) -> list[CorpCode]:
        """회사 이름·별칭이나 6자리 종목코드로 캐시에서 찾는다.

        이름이 글자 그대로 맞는 회사가 없을 때만 별칭(`site.aliases`)이 맞는 회사를 앞에 둔다 — '현대차' 는
        이름에 그 글자가 든 현대차증권이 아니라 현대자동차다. MCP·사이트 검색과 같은 표다.

        Args:
            keyword: 회사 이름 일부·별칭이나 6자리 종목코드.
            limit: 이름 검색 결과의 최대 개수.

        Returns:
            찾은 회사 목록. 빈 검색어면 빈 목록.
        """
        keyword = keyword.strip()
        if not keyword:
            return []
        # 6자리면 종목코드로 먼저 본다. 새로 나오는 코드에는 영문이 섞인다(0126Z0). 숫자만이면 이름일 수 없다.
        if re.fullmatch(r"(?=.*[0-9])[0-9A-Za-z]{6}", keyword):
            found = self.cache.find_by_stock_code(keyword.upper())
            if found or keyword.isdigit():
                return [found] if found else []
        found_by_name = self.cache.search_by_name(keyword, limit)
        if any(_same_name(c.corp_name, keyword) for c in found_by_name):
            return found_by_name
        aliased = self._by_alias(keyword)
        codes = {c.corp_code for c in aliased}
        return [*aliased, *(c for c in found_by_name if c.corp_code not in codes)][:limit]

    def _by_alias(self, keyword: str) -> list[CorpCode]:
        """별칭이 글자 그대로 맞는 회사.

        Args:
            keyword: 검색어.

        Returns:
            맞은 회사들. 같은 별칭이 여럿이면(상장폐지된 옛 이름) 재무가 있는 쪽만 남긴다.
        """
        from fin_checkup.site.aliases import aliases_for
        from fin_checkup.site.hangul import normalize_name

        wanted = normalize_name(keyword)
        if not wanted:
            return []
        # 상장사 4천여 곳의 별칭을 검색마다 만들면 수십 ms 가 더 든다. 목록이 바뀔 때만 다시 만든다.
        stamp = self.cache.corp_codes_stamp()
        if self._aliases is None or self._aliases[0] != stamp:
            index: dict[str, list[CorpCode]] = {}
            for corp in self.cache.listed_corp_codes():
                for alias in {normalize_name(a) for a in aliases_for(corp.stock_code, corp.corp_name)}:
                    index.setdefault(alias, []).append(corp)
            self._aliases = (stamp, index)
        return self._with_statements(self._aliases[1].get(wanted, []))

    def _with_statements(self, corps: list[CorpCode]) -> list[CorpCode]:
        """재무가 캐시에 있는 회사만. corpCode.xml 에는 상장폐지된 같은 이름의 회사가 남아 있다.

        Args:
            corps: 이름이나 별칭이 같은 회사들.

        Returns:
            재무가 있는 회사들. 하나도 없으면 가릴 근거가 없으므로 받은 그대로.
        """
        if len(corps) < 2:
            return corps
        known = self.cache.corps_with_statements([c.corp_code for c in corps])
        return [c for c in corps if c.corp_code in known] or corps

    def resolve(self, keyword: str) -> Resolution:
        """검색어를 회사 하나로 정한다. 모호하면 정하지 않고 후보를 돌려준다.

        6자리 종목코드, 이름이나 별칭이 정확히 같은 회사 하나, 또는 부분일치가 하나뿐일 때만 정한다.
        이름이 같은 회사가 여럿이면(상장폐지된 옛 회사) 재무가 있는 쪽이 하나일 때 그 회사다.

        Args:
            keyword: 회사 이름(일부)·별칭이나 6자리 종목코드.

        Returns:
            정한 회사, 또는 후보 목록(정확 → 앞부분 → 이름 안 일치, 같은 단계는 짧은 이름 먼저 — MCP
            `search_companies` 와 같은 순서, 최대 `CANDIDATE_LIMIT`)과 자르기 전 맞은 수.
        """
        matches = self.search(keyword, limit=CANDIDATE_LIMIT)
        if len(matches) <= 1:
            return Resolution(matches[0] if matches else None, total=len(matches))
        exact = self._with_statements([c for c in matches if _same_name(c.corp_name, keyword)])
        if not exact:
            exact = self._by_alias(keyword)
        if len(exact) == 1:
            return Resolution(exact[0], total=1)
        total = len(matches)
        if total >= CANDIDATE_LIMIT:
            total = max(total, self.cache.count_by_name(keyword))
        return Resolution(None, matches, total)

    # ------------------------------------------------------------------
    # 재무제표
    # ------------------------------------------------------------------

    async def fetch_key_accounts(
        self, corp_codes: list[str], bsns_year: int, reprt_code: ReportCode
    ) -> list[KeyAccountRow]:
        """다중회사 주요계정 한 묶음(최대 100곳)을 DART 에서 받는다. 저장은 부르는 쪽이.

        Args:
            corp_codes: 물어볼 회사의 corp_code 목록.
            bsns_year: 사업연도.
            reprt_code: 보고서 종류.

        Returns:
            받은 주요계정 행. 인증키가 없으면 빈 목록.
        """
        client = self._client()
        if client is None:
            return []
        async with client:
            return await client.fetch_key_accounts(corp_codes, bsns_year, reprt_code)

    async def get_financials(
        self,
        corp_code: str,
        bsns_year: int,
        reprt_code: ReportCode = ReportCode.ANNUAL,
        allow_fetch: bool = True,
        miss_ttl: timedelta | None = None,
    ) -> Financials | None:
        """캐시 우선. 없으면 DART에서 받아 캐시에 넣고 정규화해 반환.

        빈 응답 기록이 `miss_ttl`(기본 `self.miss_ttl()`) 안이면 그 구분(CFS/OFS)은 다시 묻지 않는다.

        Args:
            corp_code: 회사 corp_code.
            bsns_year: 사업연도.
            reprt_code: 보고서 종류.
            allow_fetch: False 면 캐시만 본다.
            miss_ttl: 빈 응답 기록을 믿는 기간. 없으면 `self.miss_ttl()`.

        Returns:
            정규화한 재무. 캐시에도 DART 에도 없으면 None.
        """
        raw = self.cache.get_statements(corp_code, bsns_year, reprt_code)
        if raw is not None:
            return normalize_statements(raw)

        if not allow_fetch:
            return None
        client = self._client()
        if client is None:
            return None

        ttl = miss_ttl if miss_ttl is not None else self.miss_ttl()
        async with client:
            for fs_div in (FsDiv.CFS, FsDiv.OFS):
                if self.cache.is_known_miss(corp_code, bsns_year, reprt_code, fs_div, ttl=ttl):
                    continue
                fetched = await client.fetch_statements(corp_code, bsns_year, reprt_code, fs_div)
                if fetched is None:
                    self.cache.record_miss(corp_code, bsns_year, reprt_code, fs_div)
                    continue
                self.cache.save_statements(fetched)
                return normalize_statements(fetched)
        return None

    async def load_history(
        self,
        corp_code: str,
        end_year: int,
        years: int = 5,
        allow_fetch: bool = True,
    ) -> list[Financials]:
        """최근 N개 사업연도의 재무를 연도 오름차순으로.

        단위 오류(×1000) 의심 연도에는 `unit_suspect` 를 단다(`metrics.units`). 가르려면 앞뒤 보고서가
        필요해 범위 밖 두 해씩을 캐시에서만 더 읽는다 — DART 는 부르지 않는다.

        Args:
            corp_code: 회사 corp_code.
            end_year: 마지막 사업연도.
            years: 볼 연도 수. 2015 이전으로는 가지 않는다.
            allow_fetch: False 면 캐시만 본다.

        Returns:
            찾은 해의 재무. 연도 오름차순.
        """
        # DART 전체 재무제표는 2015 사업연도부터 제공된다.
        start = max(2015, end_year - years + 1)
        collected: dict[int, Financials] = {}
        for year in range(start, end_year + 1):
            fin = await self.get_financials(corp_code, year, allow_fetch=allow_fetch)
            if fin is not None:
                collected[year] = fin
        context = self._cached_reports(corp_code, [*range(start - 2, start), end_year + 1, end_year + 2])
        marked = mark_unit_suspects({**context, **collected})
        return [marked[year] for year in sorted(collected)]

    def _cached_reports(self, corp_code: str, years: list[int]) -> dict[int, Financials]:
        """캐시에 있는 해의 사업보고서만 (DART 호출 없음).

        Args:
            corp_code: 회사 corp_code.
            years: 읽을 사업연도들.

        Returns:
            연도 → 정규화한 재무. 캐시에 없는 해는 빠진다.
        """
        found: dict[int, Financials] = {}
        for year in years:
            raw = self.cache.get_statements(corp_code, year)
            if raw is not None:
                found[year] = normalize_statements(raw)
        return found

    def _marked_year(
        self, corp_code: str, year: int, known: dict[int, Financials]
    ) -> dict[int, Financials]:
        """대조군·백필용: 한 회사의 그해 앞뒤 보고서로 단위 오류 의심을 단다.

        앞뒤 한 해씩은 호출자가 한꺼번에 읽어 온다(`known`). 1,000배 쌍이 보일 때만(드물다 — 실데이터
        12,903 회사-연도 중 2) 어느 쪽인지 가르려고 두 해 밖을 더 읽는다.

        Args:
            corp_code: 회사 corp_code.
            year: 볼 사업연도.
            known: 그해와 앞뒤 해의 재무.

        Returns:
            단위 오류 의심을 단 연도 → 재무. 1,000배 쌍이 없으면 `known` 그대로.
        """
        if not any(
            pair_scale(known.get(y), known.get(y + 1)) not in (None, 1.0) for y in (year - 1, year)
        ):
            return known
        extra = self._cached_reports(corp_code, [y for y in (year - 2, year + 2) if y not in known])
        return mark_unit_suspects({**known, **extra})

    async def ensure_company(self, corp_code: str, allow_fetch: bool = True) -> Company | None:
        """기업개황을 캐시 우선으로 확보한다. 업종 비교에 industry_code가 필요하다.

        Args:
            corp_code: 회사 corp_code.
            allow_fetch: False 면 캐시만 본다.

        Returns:
            기업개황. 캐시에도 DART 에도 없으면 None.
        """
        cached = self.cache.get_company(corp_code)
        if cached is not None or not allow_fetch:
            return cached

        client = self._client()
        if client is None:
            return None
        async with client:
            company = await client.fetch_company(corp_code)
        if company is not None:
            self.cache.save_company(company)
        return company

    # ------------------------------------------------------------------
    # 건강검진
    # ------------------------------------------------------------------

    async def run(
        self,
        corp: CorpCode,
        end_year: int,
        years: int = 5,
        allow_fetch: bool = True,
    ) -> Checkup | None:
        """한 회사의 건강검진 결과를 만든다.

        Args:
            corp: 볼 회사.
            end_year: 마지막 사업연도.
            years: 이력으로 볼 연도 수.
            allow_fetch: False 면 캐시만 본다.

        Returns:
            건강검진 결과. 재무가 한 해도 없으면 None.
        """
        had_cache = self.cache.get_statements(corp.corp_code, end_year) is not None
        history = await self.load_history(
            corp.corp_code, end_year, years, allow_fetch=allow_fetch
        )
        if not history:
            return None

        latest = history[-1]
        prior = comparison_base(
            latest, next((f for f in history if f.bsns_year == latest.bsns_year - 1), None)
        )

        company = await self.ensure_company(corp.corp_code, allow_fetch=allow_fetch)
        sector = sector_for(
            company.industry_code if company else None,
            company.corp_name if company else None,
            latest,
        )

        result = checkup(latest, prior, sector=sector)
        return Checkup(
            company=company,
            corp=corp,
            result=result,
            red_flags=detect_red_flags(
                # DART 회사다 — 시장을 몰라도 국내 회사라 None(미국 기업 표기)이 아니라 OTHER.
                history,
                sector=sector,
                market=company.market if company and company.market is not None else Market.OTHER,
            ),
            history=history,
            from_cache_only=had_cache,
            peers=self.peer_comparison(company, result, latest.bsns_year),
            deltas=self.self_comparison(result, prior, sector),
        )

    def self_comparison(
        self,
        result: CheckupResult,
        prior: Financials | None,
        sector: Sector,
    ) -> dict[str, SelfDelta]:
        """작년의 자기 자신과 견준다.

        대조군만으로는 부족하다 — 업종 전체가 나빠진 해에는 상위 20%여도 작년보다
        나쁠 수 있고, 사용자가 알고 싶은 건 그쪽이다.

        Args:
            result: 올해 지표 판정.
            prior: 작년 재무. 없으면 견주지 않는다.
            sector: 지표를 잴 업종.

        Returns:
            지표 key → 작년과 견준 결과. ⊘·대체 계정 지표는 빠진다.
        """
        if prior is None:
            return {}

        # 대체 계정으로 낸 값(금융원가 이자보상배율)은 견주지 않는다 — 분모가 다른 값끼리다.
        previous = {m.key: m for m in checkup(prior, sector=sector).metrics if not m.proxy}
        deltas: dict[str, SelfDelta] = {}
        for metric in result.metrics:
            # ⊘ 지표에 "개선/악화" 를 붙이면 판정하지 않겠다던 지표를 판정하게 된다.
            if metric.signal is Signal.NOT_APPLICABLE or metric.proxy:
                continue
            before = previous.get(metric.key)
            if before is None:
                continue
            delta = self_delta(
                metric, before.value, currency=result.currency, previous_signal=before.signal
            )
            if delta is not None:
                deltas[metric.key] = delta
        return deltas

    # ------------------------------------------------------------------
    # 업종 비교
    # ------------------------------------------------------------------

    def peer_comparison(
        self,
        company: Company | None,
        result: CheckupResult,
        bsns_year: int,
    ) -> dict[str, PeerStat]:
        """대조군 분포. 동종업계를 먼저 보고, 표본이 모자라면 전체 상장사로 넓힌다.

        "영업이익률 10.88%가 좋은 건가"에 답하려면 견줄 대상이 있어야 한다. 업종
        표본이 없다고 아무것도 안 보여주면 절반의 기업이 답을 못 받는다(실측 49.8%).

        캐시에 있는 기업만 쓴다 — 화면을 여는 동안 수십 개사를 DART에서 새로
        받아오지 않는다. 그건 `cli.py collect`로 미리 채워두는 일이다.

        Args:
            company: 보는 회사의 기업개황. 없으면 비교하지 않는다.
            result: 보는 회사의 지표 판정.
            bsns_year: 견줄 사업연도.

        Returns:
            지표 key → 대조군 분포. 표본이 모자란 지표는 빠진다.
        """
        if company is None:
            return {}

        # 판정한 업종 그대로 — 64 는 재무제표를 봐야 가를 수 있다(`sector_for`).
        sector = result.sector
        stats: dict[str, PeerStat] = {}

        _, members = self.industry_peers(company.industry_code, sector, bsns_year)
        industry_codes = [code for code in members if code != company.corp_code]
        # 대조군 금액은 원화다. 달러로 공시하는 기업의 FCF 를 거기 견주면 자릿수가 다르다.
        comparable = [m for m in result.metrics if _comparable(m, result.currency)]

        if len(industry_codes) >= MIN_PEERS:
            values = self._collect_peer_values(industry_codes, bsns_year, sector)
            for metric in comparable:
                stat = peer_stats(
                    metric, values.get(metric.key, []), currency=result.currency,
                    scope=PeerScope.INDUSTRY,
                )
                if stat is not None:
                    stats[metric.key] = stat

        missing = [m for m in comparable if m.key not in stats]
        if not missing:
            return stats

        # 업종에서 못 채운 지표만 전체 상장사로 넓힌다. 업종 비교가 있으면 그게 낫다.
        market_codes = [
            code
            for code in self.cache.list_with_statements(bsns_year)
            if code != company.corp_code
        ]
        if len(market_codes) < MIN_PEERS:
            return stats

        market_values = self._collect_peer_values(market_codes, bsns_year, sector)
        for metric in missing:
            stat = peer_stats(
                metric, market_values.get(metric.key, []), currency=result.currency,
                scope=PeerScope.MARKET,
            )
            if stat is not None:
                stats[metric.key] = stat
        return stats

    def industry_peers(
        self, industry_code: str | None, sector: Sector, bsns_year: int
    ) -> tuple[str, list[str]]:
        """동종업계 대조군의 묶음 이름과 회원 — `peer_comparison` 과 사이트의 업종 값 목록이 같은 회원을 쓴다.

        회원에는 보는 회사 자신도 들어 있다(쓰는 쪽이 뺀다). 나눠 쓰는 묶음(`SPLIT_PEER_GROUPS`)은
        은행·금융지주는 은행·금융지주끼리, 비금융 지주는 비금융끼리 — 묶음 이름에 그 쪽을 붙인다.

        Args:
            industry_code: 보는 회사의 업종코드.
            sector: 보는 회사의 판정 업종.
            bsns_year: 사업연도(금융회사 판정에 그해 재무를 본다).

        Returns:
            (묶음 이름, 상장 corp_code 목록). 업종코드가 없으면 ("", []).
        """
        group = peer_group_for(industry_code)
        codes = self.cache.list_by_industry(group)
        if group in SPLIT_PEER_GROUPS:
            sides = self._financial_sides(codes, bsns_year)
            codes = [code for code in codes if sides.get(code) is sector.is_financial]
            group = f"{group}:{'financial' if sector.is_financial else 'other'}"
        return group, codes

    def _financial_sides(self, corp_codes: list[str], bsns_year: int) -> dict[str, bool]:
        """회사마다 그해 재무로 금융회사 판정을 받는가(`sector_for(...).is_financial`).

        그해 사업보고서가 캐시에 없는 회사는 빠진다 — 대조군 값도 없다.

        Args:
            corp_codes: 볼 회사들.
            bsns_year: 사업연도.

        Returns:
            corp_code → 금융회사면 True.
        """
        missing = [code for code in corp_codes if (code, bsns_year) not in self._financial_side]
        if missing:
            for code, raw in self.cache.get_statements_bulk(missing, bsns_year).items():
                peer = self.cache.get_company(code)
                sector = sector_for(
                    peer.industry_code if peer else None,
                    peer.corp_name if peer else None,
                    normalize_statements(raw),
                )
                self._financial_side[(code, bsns_year)] = sector.is_financial
        return {
            code: self._financial_side[(code, bsns_year)]
            for code in corp_codes
            if (code, bsns_year) in self._financial_side
        }

    def _collect_peer_values(
        self,
        corp_codes: list[str],
        bsns_year: int,
        sector: Sector,
        exclude: str = "",
    ) -> dict[str, list[float]]:
        """대조군의 지표 값 모음.

        미리 계산해둔 metric_values를 먼저 본다. 원본에서 매번 다시 계산하면
        대조군 한 번에 12만 줄을 파싱하게 되고 실제로 16초가 걸렸다.

        아직 안 채워진 캐시에서도 동작해야 하므로 비어 있으면 원본에서 계산한다
        (`cli.py backfill`로 채우면 그 경로는 안 탄다).

        Args:
            corp_codes: 대조군 회사의 corp_code 목록.
            bsns_year: 사업연도.
            sector: 미리 계산한 값이 없을 때, 업종을 모르는 회사에 쓸 업종.
            exclude: 대조군에서 뺄 corp_code.

        Returns:
            지표 key → 대조군 값 목록.
        """
        precomputed = self.cache.peer_metric_values(corp_codes, bsns_year, exclude=exclude)
        if precomputed:
            return precomputed

        values: dict[str, list[float]] = {}
        before = self.cache.get_statements_bulk(corp_codes, bsns_year - 1)
        after = self.cache.get_statements_bulk(corp_codes, bsns_year + 1)
        for code, raw in self.cache.get_statements_bulk(corp_codes, bsns_year).items():
            if code == exclude:
                continue
            known = _neighbours(code, bsns_year, raw, before, after)
            fin = self._marked_year(code, bsns_year, known)[bsns_year]
            # 대조군 회사는 자기 업종 기준으로 잰다(backfill 과 같다). 보는 회사의 기준을 들이대면
            # 같은 묶음의 증권사 ⊘ 값이 보험사 대조군에 그대로 섞인다.
            peer = self.cache.get_company(code)
            own = sector_for(peer.industry_code, peer.corp_name, fin) if peer else sector
            for metric in checkup(fin, sector=own).metrics:
                if metric.value is not None and _comparable(metric, fin.currency):
                    values.setdefault(metric.key, []).append(metric.value)
        return values

    def backfill_metric_values(self, bsns_year: int, batch: int = 300) -> int:
        """캐시에 있는 재무로 지표 값을 채운다. DART 호출은 하지 않는다.

        전년 재무를 함께 넘긴다 — 안 넘기면 성장성 지표가 통째로 빠져서 대조군에
        나타나지 않는다. 화면에서 성장성 카드만 휑하게 비는 걸로 드러났다.

        Args:
            bsns_year: 채울 사업연도.
            batch: 한 번에 읽을 회사 수.

        Returns:
            값을 하나 이상 저장한 회사 수.
        """
        corp_codes = self.cache.list_with_statements(bsns_year, listed_only=False)
        done = 0
        for start in range(0, len(corp_codes), batch):
            chunk = corp_codes[start : start + batch]
            statements = self.cache.get_statements_bulk(chunk, bsns_year)
            prior_statements = self.cache.get_statements_bulk(chunk, bsns_year - 1)
            # 다음 해 보고서의 전기 열과 견줘 단위 오류(×1000) 의심 연도를 대조군에서 뺀다.
            next_statements = self.cache.get_statements_bulk(chunk, bsns_year + 1)
            chunk_values: dict[str, dict[str, float]] = {}
            for code, raw in statements.items():
                company = self.cache.get_company(code)
                known = self._marked_year(
                    code, bsns_year, _neighbours(code, bsns_year, raw, prior_statements, next_statements)
                )
                fin, prior = known[bsns_year], known.get(bsns_year - 1)
                sector = sector_for(
                    company.industry_code if company else None,
                    company.corp_name if company else None,
                    fin,
                )
                result = checkup(fin, prior, sector=sector)
                values = {
                    m.key: m.value
                    for m in result.metrics
                    if m.value is not None and _comparable(m, fin.currency)
                }
                # 값이 하나도 없어도 저장한다 — 지난 계산의 행을 지워야 한다(단위 오류 의심 연도는 전부 ⚫).
                chunk_values[code] = values
                if values:
                    done += 1
            # 묶음(`batch` 곳)마다 한 번에 쓴다 (`save_metric_values_bulk`).
            self.cache.save_metric_values_bulk(bsns_year, chunk_values)
        return done


def _neighbours(
    code: str,
    year: int,
    raw: RawStatements,
    before: dict[str, RawStatements],
    after: dict[str, RawStatements],
) -> dict[int, Financials]:
    """그해와, 한꺼번에 읽어 둔 앞뒤 해 보고서(있으면)를 정규화한 것.

    Args:
        code: 회사 corp_code.
        year: 그해 사업연도.
        raw: 그해 원본 재무제표.
        before: corp_code → 전년 원본 재무제표.
        after: corp_code → 다음 해 원본 재무제표.

    Returns:
        연도 → 정규화한 재무.
    """
    known = {year: normalize_statements(raw)}
    for other, bulk in ((year - 1, before), (year + 1, after)):
        if code in bulk:
            known[other] = normalize_statements(bulk[code])
    return known


def _comparable(metric: Metric, currency: str) -> bool:
    """비율은 통화와 무관하다. 금액 지표는 대조군(원화)과 같은 통화일 때만 견준다.

    대체 계정으로 낸 값(금융원가 이자보상배율)은 대조군에 넣지도, 대조군에 견주지도 않는다.
    2024 상장사 대부분(96%)이 금융원가로 계산되던 때의 분포는 외환손실 크기의 분포였다.

    ⊘(그 업종엔 뜻이 없는 값)도 같다 — 은행 부채비율 1,000%·증권사 영업이익률(영업수익이 평가·처분이익
    총액)이 같은 묶음(64·66)이나 시장 전체 분포에 섞이면 다른 회사의 대조군이 거짓말을 한다. 사이트의 업종
    분포(`site.groups`)는 처음부터 ⊘ 를 뺐다.

    Args:
        metric: 견줄 지표.
        currency: 그 회사의 공시 통화.

    Returns:
        대조군에 넣거나 견줄 수 있으면 True.
    """
    if metric.proxy or metric.signal is Signal.NOT_APPLICABLE:
        return False
    return metric.unit != MONEY or currency == "KRW"
