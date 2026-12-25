"""SEC EDGAR 클라이언트.

SEC는 인증키를 요구하지 않는 대신 **연락처가 담긴 User-Agent를 요구한다.**
없으면 403으로 막힌다. 초당 10회 제한도 있어 호출 간 간격을 둔다.
"""

from __future__ import annotations

import asyncio
import logging
from types import TracebackType
from typing import Any

import httpx

from fin_checkup.config import Settings
from fin_checkup.config import settings as default_settings
from fin_checkup.models import Financials
from fin_checkup.sec.normalize import latest_fiscal_year, normalize_company_facts

logger = logging.getLogger(__name__)

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
#: SEC 권고는 초당 10회. 여유를 두고 0.15초 간격.
MIN_DELAY = 0.15


class SecError(RuntimeError):
    """SEC EDGAR 가 예상하지 못한 HTTP 상태나 본문으로 응답했을 때."""

    pass


def _json(resp: httpx.Response, context: str) -> Any:
    """200 응답의 JSON. 점검 안내 HTML 처럼 JSON 이 아니면 `SecError`.

    Args:
        resp: SEC 응답.
        context: 오류 문구에 넣을 요청 이름.

    Returns:
        파싱한 JSON.

    Raises:
        SecError: 본문이 JSON 이 아닐 때.
    """
    try:
        return resp.json()
    except ValueError:
        raise SecError(f"{context}: 응답이 JSON 이 아니다") from None


class SecTicker:
    """SEC 티커 목록의 한 줄 — 티커와 CIK·회사명.

    Attributes:
        cik: 앞자리 0 을 뺀 CIK 문자열.
        ticker: 거래 티커(예: AAPL).
        title: 회사명.
    """

    __slots__ = ("cik", "ticker", "title")

    def __init__(self, cik: str, ticker: str, title: str) -> None:
        """티커 한 줄을 만든다.

        Args:
            cik: CIK 문자열.
            ticker: 거래 티커.
            title: 회사명.
        """
        self.cik = cik
        self.ticker = ticker
        self.title = title

    @property
    def cik_padded(self) -> str:
        """EDGAR URL 에 쓰는 10자리 CIK.

        Returns:
            앞을 0 으로 채운 10자리 CIK.
        """
        return self.cik.zfill(10)

    def __repr__(self) -> str:
        """디버깅용 표현.

        Returns:
            `SecTicker(티커, 회사명)` 꼴 문자열.
        """
        return f"SecTicker({self.ticker}, {self.title})"


class SecClient:
    """SEC EDGAR 비동기 클라이언트. 호출을 직렬화하고 호출 사이에 `MIN_DELAY` 만큼 쉰다."""

    def __init__(
        self,
        settings: Settings | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        """클라이언트를 만든다.

        Args:
            settings: 설정. None 이면 전역 `settings`.
            client: 바깥에서 주는 httpx 클라이언트. None 이면 User-Agent 를 단 클라이언트를 만들고
                `aclose()` 때 닫는다.

        Raises:
            ValueError: `SEC_USER_AGENT` 가 비어 있을 때.
        """
        self.settings = settings or default_settings
        if not self.settings.has_sec_user_agent:
            raise ValueError(
                "SEC_USER_AGENT가 설정되지 않았습니다. SEC는 연락처가 담긴 User-Agent를 "
                "요구합니다. 예: 'fin-checkup you@example.com'"
            )
        self._client = client or httpx.AsyncClient(
            timeout=30.0, headers={"User-Agent": self.settings.sec_user_agent}
        )
        self._owns_client = client is None
        self._throttle = asyncio.Lock()

    async def __aenter__(self) -> SecClient:
        """`async with` 진입.

        Returns:
            이 클라이언트 자신.
        """
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        """`async with` 종료 — 직접 만든 httpx 클라이언트를 닫는다.

        Args:
            exc_type: 블록에서 난 예외 타입(없으면 None).
            exc: 블록에서 난 예외(없으면 None).
            tb: 트레이스백(없으면 None).
        """
        await self.aclose()

    async def aclose(self) -> None:
        """직접 만든 httpx 클라이언트만 닫는다. 바깥에서 받은 것은 그대로 둔다."""
        if self._owns_client:
            await self._client.aclose()

    async def _get(self, url: str) -> httpx.Response:
        """한 번에 한 요청만 보내고, 보낸 뒤 `MIN_DELAY` 초 쉰다.

        Args:
            url: 요청할 전체 URL.

        Returns:
            상태 코드를 검사하지 않은 HTTP 응답.

        Raises:
            httpx.HTTPError: 연결 실패·타임아웃 같은 전송 오류.
        """
        async with self._throttle:
            resp = await self._client.get(url)
            await asyncio.sleep(MIN_DELAY)
            return resp

    async def fetch_tickers(self) -> list[SecTicker]:
        """전체 티커 → CIK 매핑.

        Returns:
            티커와 CIK 가 모두 있는 줄만 모은 목록.

        Raises:
            SecError: 응답이 HTTP 200 이 아니거나 티커가 하나도 없을 때.
            httpx.HTTPError: 전송 오류.
        """
        resp = await self._get(TICKERS_URL)
        if resp.status_code != 200:
            raise SecError(f"티커 목록 조회 실패: HTTP {resp.status_code}")

        payload = _json(resp, "티커 목록")
        # {"0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."}, ...}
        rows = payload.values() if isinstance(payload, dict) else payload
        results: list[SecTicker] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            ticker = str(row.get("ticker", "")).strip()
            cik = str(row.get("cik_str", "")).strip()
            if ticker and cik:
                results.append(SecTicker(cik=cik, ticker=ticker, title=str(row.get("title", ""))))
        if not results:
            raise SecError("티커 목록이 비어 있다")
        logger.info("[sec] 티커 %d건 수신", len(results))
        return results

    async def fetch_company_facts(self, cik: str) -> dict[str, Any] | None:
        """companyfacts 원본. 해당 CIK가 없으면 None.

        Args:
            cik: CIK(앞자리 0 은 있어도 없어도 된다).

        Returns:
            companyfacts JSON 원본. HTTP 404 면 None.

        Raises:
            SecError: 404 도 200 도 아닌 HTTP 상태일 때.
            httpx.HTTPError: 전송 오류.
        """
        url = f"{self.settings.sec_base_url}/api/xbrl/companyfacts/CIK{cik.zfill(10)}.json"
        resp = await self._get(url)
        if resp.status_code == 404:
            logger.info("[sec] companyfacts 없음 cik=%s", cik)
            return None
        if resp.status_code != 200:
            raise SecError(f"companyfacts 조회 실패 cik={cik}: HTTP {resp.status_code}")
        return _json(resp, f"companyfacts cik={cik}")

    async def fetch_sic(self, cik: str) -> tuple[str | None, bool]:
        """EDGAR submissions 의 SIC 업종코드. 못 받아도 예외를 올리지 않는다 — 진단은 일반 기준으로 계속한다.

        Args:
            cik: CIK.

        Returns:
            (SIC 코드, 확인했는지). 코드가 없는 회사는 (None, True), 응답을 받지 못했으면 (None, False) —
            둘을 섞으면 장애 때 은행을 일반 기준으로 재면서 "업종 정보 없음" 이라고 말한다.
        """
        url = f"{self.settings.sec_base_url}/submissions/CIK{cik.zfill(10)}.json"
        try:
            resp = await self._get(url)
        except httpx.HTTPError as exc:
            logger.info("[sec] submissions 조회 실패 cik=%s: %s", cik, type(exc).__name__)
            return None, False
        if resp.status_code != 200:
            logger.info("[sec] submissions 없음 cik=%s: HTTP %s", cik, resp.status_code)
            return None, False
        try:
            payload = _json(resp, f"submissions cik={cik}")
        except SecError as exc:
            logger.info("[sec] %s", exc)
            return None, False
        return str(payload.get("sic") or "").strip() or None, True

    async def fetch_history(
        self, cik: str, end_year: int | None, years: int = 5
    ) -> list[Financials]:
        """연도 오름차순. companyfacts를 한 번만 받아 여러 해를 뽑는다.

        `end_year` 가 None 이면 그 회사의 가장 최근 10-K 회계연도까지(`latest_fiscal_year`).

        Args:
            cik: CIK.
            end_year: 마지막 회계연도. None 이면 가장 최근 10-K 연도.
            years: `end_year` 를 포함해 거슬러 올라갈 햇수.

        Returns:
            회계연도 오름차순 재무제표. 데이터가 있는 해만 담고, CIK·10-K 가 없으면 빈 목록.

        Raises:
            SecError: companyfacts 응답이 404 도 200 도 아닐 때.
            httpx.HTTPError: 전송 오류.
        """
        facts = await self.fetch_company_facts(cik)
        if facts is None:
            return []
        if end_year is None and (end_year := latest_fiscal_year(facts)) is None:
            return []
        collected: list[Financials] = []
        for year in range(end_year - years + 1, end_year + 1):
            fin = normalize_company_facts(facts, year, cik=cik)
            if fin is not None:
                collected.append(fin)
        return collected
