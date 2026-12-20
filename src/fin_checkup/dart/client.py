"""DART Open API 클라이언트.

약관 준수 메모:
- 제19조: 인증키는 서버가 보관하고 절대 응답에 싣지 않는다.
- 제10조: 일별 호출 허용량 제한 → 호출 간 최소 대기 + 상위 레이어 캐싱으로 대응.
- 제23조: 금감원은 데이터 정확성에 책임지지 않는다 → 값 누락을 조용히 메우지 않는다.
"""

from __future__ import annotations

import asyncio
import io
import json
import logging
import re
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Callable
from types import TracebackType
from typing import Any

import httpx

from fin_checkup.config import Settings
from fin_checkup.config import settings as default_settings
from fin_checkup.dart.retry import RetryPolicy, with_retry
from fin_checkup.models import (
    CORP_CLS_TO_MARKET,
    AccountLine,
    Company,
    CorpCode,
    Disclosure,
    FsDiv,
    PblntfTy,
    RawStatements,
    ReportCode,
)
from fin_checkup.quarter import KeyAccountRow

logger = logging.getLogger(__name__)

#: 다중회사 주요계정(`fnlttMultiAcnt`) 한 번에 넣을 수 있는 회사 수 (DART 개발가이드).
MULTI_ACCOUNT_BATCH = 100


class DartError(RuntimeError):
    """DART가 정상(000) 이외의 status를 반환했을 때.

    Attributes:
        status: DART status 코드(예: "010", "800").
        message: DART 가 준 오류 메시지.
    """

    def __init__(self, status: str, message: str, context: str = "") -> None:
        """오류를 만든다. 메시지에 인증키를 넣지 않는다(약관 제19조).

        Args:
            status: DART status 코드.
            message: DART 오류 메시지.
            context: 어떤 호출이었는지(로그·메시지 끝에 괄호로 붙는다).
        """
        self.status = status
        self.message = message
        super().__init__(f"[{status}] {message}" + (f" ({context})" if context else ""))


class RateLimitExceeded(DartError):
    """일별 호출 허용량(status=020)을 넘었다. 재시도해도 오늘은 풀리지 않는다."""

    def __init__(self, message: str = "일별 호출 허용량 초과", context: str = "") -> None:
        """status 020 오류를 만든다.

        Args:
            message: DART 오류 메시지.
            context: 어떤 호출이었는지.
        """
        super().__init__("020", message, context)


#: DART status 코드 중 "데이터 없음"에 해당하는 것. 오류가 아니라 빈 결과로 다룬다.
NO_DATA_STATUSES = frozenset({"013"})
#: 일별 호출 허용량 초과.
QUOTA_STATUS = "020"

_KEY_IN_URL = re.compile(r"(crtfc_key=)[^&\s'\"]+")


class _MaskApiKey(logging.Filter):
    """로그 한 줄에 crtfc_key 가 섞여 있으면 가린다.

    httpx 는 INFO 레벨로 요청 URL 전체를 남긴다. 디버깅하려고 로깅 레벨을 올리는
    순간 모든 호출마다 인증키가 로그에 찍힌다(약관 제19조). httpx·httpcore 로거에
    달아 두면 어떤 핸들러로 가든 가려진 채 나간다.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        """레코드 메시지의 `crtfc_key=` 값을 `***` 로 바꾼다.

        Args:
            record: 로그 레코드. 키가 있으면 `msg`·`args` 를 가린 메시지로 바꿔 둔다.

        Returns:
            항상 True — 레코드를 버리지 않고 가린 채 내보낸다.
        """
        message = record.getMessage()
        masked = _KEY_IN_URL.sub(r"\1***", message)
        if masked != message:
            record.msg = masked
            record.args = ()
        return True


def _install_key_mask() -> None:
    """httpx·httpcore 로거에 `_MaskApiKey` 필터를 한 번만 단다."""
    for name in ("httpx", "httpcore"):
        target = logging.getLogger(name)
        if not any(isinstance(f, _MaskApiKey) for f in target.filters):
            target.addFilter(_MaskApiKey())


_install_key_mask()


def _error_status(content: bytes) -> tuple[str, str]:
    """ZIP 이 와야 할 자리에 온 오류 응답(XML 또는 JSON)에서 (status, message).

    Args:
        content: 응답 본문 바이트.

    Returns:
        (status, message). JSON 도 XML 도 아니면 ("", "").
    """
    text = content.decode("utf-8", errors="replace").strip()
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            return str(data.get("status") or ""), str(data.get("message") or "")
    except ValueError:
        pass
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return "", ""
    return (root.findtext("status") or "").strip(), (root.findtext("message") or "").strip()


def _amount(value: str | None) -> float | None:
    """DART 금액 문자열(쉼표 포함)을 숫자로. 비었거나 "-" 이면 None — 0 으로 메우지 않는다.

    Args:
        value: DART 응답의 금액 필드.

    Returns:
        금액. 없거나 숫자가 아니면 None.
    """
    if value is None:
        return None
    text = value.replace(",", "").strip()
    if text in ("", "-"):
        return None
    try:
        return float(text)
    except ValueError:
        return None


#: 200 인데 본문이 JSON 객체가 아닐 때(점검 안내 HTML·잘린 응답·배열)의 내부 status. DART 코드와
#: 겹치지 않고 `RETRYABLE_STATUSES` 에도 없다 — 점검 페이지는 몇 초 안에 안 풀려 재시도가 호출만 쓴다.
NON_JSON_STATUS = "non-json"


def _json_object(resp: httpx.Response, context: str) -> dict[str, Any]:
    """응답 본문을 JSON 객체로 읽는다.

    Args:
        resp: HTTP 오류가 아닌 응답.
        context: 오류 메시지에 붙일 호출 설명.

    Returns:
        JSON 객체.

    Raises:
        DartError: 본문이 JSON 이 아니거나 객체가 아닐 때. 본문·URL 은 넣지 않는다(인증키 노출 방지).
    """
    try:
        data = resp.json()
    except ValueError:
        raise DartError(NON_JSON_STATUS, "JSON 이 아닌 응답", context) from None
    if not isinstance(data, dict):
        raise DartError(NON_JSON_STATUS, "JSON 객체가 아닌 응답", context)
    return data


class DartClient:
    """DART Open API 비동기 클라이언트. `async with`로 쓴다."""

    def __init__(
        self,
        settings: Settings | None = None,
        client: httpx.AsyncClient | None = None,
        retry_policy: RetryPolicy | None = None,
        on_call: Callable[[str], None] | None = None,
    ) -> None:
        """클라이언트를 만든다.

        Args:
            settings: 설정. None 이면 전역 `settings`.
            client: 바깥에서 주는 httpx 클라이언트. None 이면 새로 만들고 `aclose()` 때 닫는다.
            retry_policy: 재시도 설정. None 이면 기본 `RetryPolicy()`.
            on_call: 요청을 보낼 때마다 API 경로로 부르는 콜백(호출량 기록용).

        Raises:
            ValueError: `DART_API_KEY` 가 비어 있을 때.
        """
        self.settings = settings or default_settings
        if not self.settings.has_api_key:
            raise ValueError(
                "DART_API_KEY가 설정되지 않았습니다. "
                "https://opendart.fss.or.kr 에서 인증키를 발급받아 .env에 넣어주세요."
            )
        self._client = client or httpx.AsyncClient(timeout=self.settings.dart_timeout)
        self._owns_client = client is None
        self._throttle = asyncio.Lock()
        self.retry_policy = retry_policy or RetryPolicy()
        #: 이 클라이언트가 실제로 보낸 요청 수. 재시도도 한 건으로 센다.
        self.calls_made = 0
        #: 마지막 search_disclosures 가 max_pages 상한에서 멈췄는지 (뒤 페이지가 남았다).
        self.last_search_truncated = False
        self._on_call = on_call

    async def __aenter__(self) -> DartClient:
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

    # ------------------------------------------------------------------
    # 저수준 호출
    # ------------------------------------------------------------------

    async def _get_once(self, path: str, params: dict[str, str]) -> httpx.Response:
        """한 번만 호출한다. 호출을 직렬화하고, 보낸 건수를 세고, 성공하면 최소 대기만큼 쉰다.

        Args:
            path: API 경로(예: "list.json").
            params: 인증키를 뺀 쿼리 파라미터.

        Returns:
            HTTP 오류가 아닌 응답.

        Raises:
            httpx.HTTPStatusError: HTTP 4xx·5xx. 메시지에 인증키가 든 URL 을 넣지 않는다.
            httpx.TransportError: 연결 실패·타임아웃.
        """
        async with self._throttle:
            url = f"{self.settings.dart_base_url}/{path}"
            # 응답을 받기 전에 센다. 타임아웃된 호출도 DART 쪽에서는 한 건이다.
            self.calls_made += 1
            if self._on_call is not None:
                self._on_call(path)
            resp = await self._client.get(
                url, params={"crtfc_key": self.settings.dart_api_key, **params}
            )
            if resp.is_error:
                # raise_for_status() 의 메시지는 crtfc_key 가 든 URL 전체를 담는다.
                # 같은 예외 타입으로, 키 없는 메시지만 바꿔 올린다(재시도 판정은 그대로).
                raise httpx.HTTPStatusError(
                    f"DART {path} 가 HTTP {resp.status_code} 를 돌려줬다",
                    request=resp.request,
                    response=resp,
                )
            if self.settings.dart_min_delay > 0:
                await asyncio.sleep(self.settings.dart_min_delay)
            return resp

    async def _get(self, path: str, params: dict[str, str]) -> httpx.Response:
        """일시적 실패는 재시도한다. 영구적 실패는 그대로 올린다.

        Args:
            path: API 경로.
            params: 인증키를 뺀 쿼리 파라미터.

        Returns:
            HTTP 오류가 아닌 응답.

        Raises:
            httpx.HTTPError: 재시도 대상이 아니거나 재시도를 다 쓴 HTTP·전송 오류.
        """
        return await with_retry(
            lambda: self._get_once(path, params),
            policy=self.retry_policy,
            context=path,
        )

    async def _get_json(self, path: str, params: dict[str, str], context: str) -> dict[str, Any] | None:
        """정상이면 payload, '데이터 없음'이면 None, 그 외 오류면 DartError.

        상태 판정을 재시도 안쪽에 둬야 status=800(시스템 점검)도 재시도 대상이 된다.
        바깥에 두면 HTTP 200이라 재시도 없이 그냥 실패한다. 020(일별 한도)은 반대로
        RateLimitExceeded 로 즉시 올려 더 때리지 않는다.

        Args:
            path: API 경로.
            params: 인증키를 뺀 쿼리 파라미터.
            context: 로그·오류 메시지에 붙일 호출 설명.

        Returns:
            status 000 의 JSON payload. '데이터 없음'(013)이면 None.

        Raises:
            RateLimitExceeded: status 020(일별 호출 허용량 초과).
            DartError: 그 밖의 비정상 status(재시도 대상이면 재시도를 다 쓴 뒤).
            httpx.HTTPError: HTTP·전송 오류.
        """

        async def attempt() -> dict[str, Any] | None:
            """한 번 호출해 status 를 판정한다.

            Returns:
                status 000 이면 payload, '데이터 없음'이면 None.

            Raises:
                RateLimitExceeded: status 020.
                DartError: 그 밖의 비정상 status, 또는 JSON 객체가 아닌 본문(`NON_JSON_STATUS`).
            """
            resp = await self._get_once(path, params)
            data = _json_object(resp, context)
            status = data.get("status", "")
            if status == "000":
                return data
            if status in NO_DATA_STATUSES:
                logger.info("[dart] no data — %s (status=%s)", context, status)
                return None
            if status == QUOTA_STATUS:
                raise RateLimitExceeded(data.get("message", "요청 제한 초과"), context)
            raise DartError(status, data.get("message", "unknown error"), context)

        return await with_retry(attempt, policy=self.retry_policy, context=context)

    # ------------------------------------------------------------------
    # DS001 공시정보
    # ------------------------------------------------------------------

    async def fetch_corp_codes(self) -> list[CorpCode]:
        """고유번호 전체 목록(corpCode.xml ZIP)을 내려받아 파싱.

        Returns:
            corp_code 가 있는 모든 회사의 고유번호 목록.

        Raises:
            RateLimitExceeded: ZIP 대신 status 020 오류 응답이 왔을 때.
            DartError: ZIP 대신 그 밖의 오류 응답이 왔을 때.
            httpx.HTTPError: HTTP·전송 오류.
        """
        resp = await self._get("corpCode.xml", {})
        if not zipfile.is_zipfile(io.BytesIO(resp.content)):
            # 키가 틀렸거나 한도를 넘으면 ZIP 대신 status 가 든 XML(또는 JSON)이 온다.
            # 그대로 열면 BadZipFile 로 죽어 "키가 틀렸다" 는 사실이 묻힌다.
            status, message = _error_status(resp.content)
            if status == QUOTA_STATUS:
                raise RateLimitExceeded(message or "요청 제한 초과", "corpCode.xml")
            raise DartError(status or "?", message or "고유번호 목록이 ZIP 이 아니다", "corpCode.xml")
        with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
            xml_bytes = zf.read(zf.namelist()[0])

        results: list[CorpCode] = []
        for item in ET.fromstring(xml_bytes).iter("list"):
            corp_code = (item.findtext("corp_code") or "").strip()
            if not corp_code:
                continue
            results.append(
                CorpCode(
                    corp_code=corp_code,
                    corp_name=(item.findtext("corp_name") or "").strip(),
                    stock_code=(item.findtext("stock_code") or "").strip(),
                    modify_date=(item.findtext("modify_date") or "").strip(),
                    corp_eng_name=(item.findtext("corp_eng_name") or "").strip(),
                )
            )
        logger.info("[dart] corp_code %d건 수신", len(results))
        return results

    async def fetch_company(self, corp_code: str) -> Company | None:
        """기업개황.

        Args:
            corp_code: DART 고유번호(8자리).

        Returns:
            기업개황. '데이터 없음'이면 None.

        Raises:
            RateLimitExceeded: status 020.
            DartError: 그 밖의 비정상 status.
            httpx.HTTPError: HTTP·전송 오류.
        """
        data = await self._get_json(
            "company.json", {"corp_code": corp_code}, f"company({corp_code})"
        )
        if data is None:
            return None
        try:
            fiscal_month = int(data.get("acc_mt") or 12)
        except ValueError:
            fiscal_month = 12
        return Company(
            corp_code=corp_code,
            corp_name=data.get("corp_name", ""),
            stock_code=(data.get("stock_code") or "").strip(),
            market=CORP_CLS_TO_MARKET.get(data.get("corp_cls", "")),
            industry_code=data.get("induty_code", ""),
            ceo_name=data.get("ceo_nm", ""),
            established_date=data.get("est_dt", ""),
            fiscal_month=fiscal_month,
            homepage=data.get("hm_url", ""),
        )

    async def search_disclosures(
        self,
        corp_code: str | None = None,
        bgn_de: str | None = None,
        end_de: str | None = None,
        pblntf_ty: PblntfTy | None = None,
        corp_cls: str | None = None,
        page_count: int = 100,
        max_pages: int = 10,
    ) -> list[Disclosure]:
        """공시검색(list.json). 페이지를 끝까지 따라간다.

        corp_code 없이 조회하면 기간이 3개월로 제한된다(DART 규칙).
        max_pages는 폭주 방지용 상한 — 도달하면 경고를 남긴다.

        Args:
            corp_code: DART 고유번호. None 이면 전체 회사.
            bgn_de: 시작일(YYYYMMDD).
            end_de: 종료일(YYYYMMDD).
            pblntf_ty: 공시유형.
            corp_cls: 법인구분(Y 유가·K 코스닥·N 코넥스·E 기타).
            page_count: 페이지당 건수(최대 100).
            max_pages: 따라갈 최대 페이지 수. 걸리면 `last_search_truncated` 가 True 가 된다.

        Returns:
            접수일 내림차순 공시 목록. '데이터 없음'이면 빈 목록.

        Raises:
            RateLimitExceeded: status 020.
            DartError: 그 밖의 비정상 status.
            httpx.HTTPError: HTTP·전송 오류.
        """
        params: dict[str, str] = {
            "page_count": str(min(page_count, 100)),
            "sort": "date",
            "sort_mth": "desc",
        }
        if corp_code:
            params["corp_code"] = corp_code
        if bgn_de:
            params["bgn_de"] = bgn_de
        if end_de:
            params["end_de"] = end_de
        if pblntf_ty:
            params["pblntf_ty"] = pblntf_ty.value
        if corp_cls:
            params["corp_cls"] = corp_cls

        results: list[Disclosure] = []
        self.last_search_truncated = False
        page = 1
        while page <= max_pages:
            data = await self._get_json(
                "list.json", {**params, "page_no": str(page)}, f"list(page={page})"
            )
            if data is None:
                break
            for item in data.get("list", []):
                results.append(
                    Disclosure(
                        rcept_no=(item.get("rcept_no") or "").strip(),
                        corp_code=(item.get("corp_code") or "").strip(),
                        corp_name=(item.get("corp_name") or "").strip(),
                        stock_code=(item.get("stock_code") or "").strip(),
                        report_nm=(item.get("report_nm") or "").strip(),
                        flr_nm=(item.get("flr_nm") or "").strip(),
                        rcept_dt=(item.get("rcept_dt") or "").strip(),
                        corp_cls=(item.get("corp_cls") or "").strip(),
                    )
                )
            try:
                total_page = int(data.get("total_page") or 1)
            except (TypeError, ValueError):
                total_page = 1
            if page >= total_page:
                break
            page += 1
        else:
            self.last_search_truncated = True
            logger.warning(
                "[dart] 공시검색이 %d페이지 상한에 걸렸다 — 기간을 좁혀 다시 조회할 것", max_pages
            )
        return results

    # ------------------------------------------------------------------
    # DS003 상장기업 재무정보
    # ------------------------------------------------------------------

    async def fetch_statements(
        self,
        corp_code: str,
        bsns_year: int,
        reprt_code: ReportCode = ReportCode.ANNUAL,
        fs_div: FsDiv = FsDiv.CFS,
    ) -> RawStatements | None:
        """단일회사 전체 재무제표 (BS/IS/CIS/CF/SCE 전 계정).

        2015 사업연도부터 제공된다.

        Args:
            corp_code: DART 고유번호.
            bsns_year: 사업연도.
            reprt_code: 보고서 코드(기본 사업보고서).
            fs_div: 연결(CFS)·개별(OFS) 구분.

        Returns:
            원본 계정 줄 묶음. '데이터 없음'이거나 계정 줄이 없으면 None.

        Raises:
            RateLimitExceeded: status 020.
            DartError: 그 밖의 비정상 status.
            httpx.HTTPError: HTTP·전송 오류.
        """
        context = f"statements({corp_code},{bsns_year},{reprt_code.value},{fs_div.value})"
        data = await self._get_json(
            "fnlttSinglAcntAll.json",
            {
                "corp_code": corp_code,
                "bsns_year": str(bsns_year),
                "reprt_code": reprt_code.value,
                "fs_div": fs_div.value,
            },
            context,
        )
        if data is None:
            return None

        lines: list[AccountLine] = []
        for item in data.get("list", []):
            try:
                order = int(item.get("ord") or 0)
            except ValueError:
                order = 0
            lines.append(
                AccountLine(
                    sj_div=(item.get("sj_div") or "").strip(),
                    account_id=(item.get("account_id") or "").strip(),
                    account_nm=(item.get("account_nm") or "").strip(),
                    thstrm_amount=_amount(item.get("thstrm_amount")),
                    frmtrm_amount=_amount(item.get("frmtrm_amount")),
                    bfefrmtrm_amount=_amount(item.get("bfefrmtrm_amount")),
                    currency=(item.get("currency") or "KRW").strip(),
                    ord=order,
                )
            )
        if not lines:
            return None
        return RawStatements(
            corp_code=corp_code,
            bsns_year=bsns_year,
            reprt_code=reprt_code,
            fs_div=fs_div,
            lines=lines,
        )

    async def fetch_key_accounts(
        self, corp_codes: list[str], bsns_year: int, reprt_code: ReportCode
    ) -> list[KeyAccountRow]:
        """다중회사 주요계정 — 회사 최대 100곳의 주요계정(자산·부채·자본·매출·영업이익·순이익)을 한 번에.

        데이터가 없는 회사는 응답에서 빠질 뿐이다. 손익 금액은 그 분기 석 달 값이다(`quarter` 모듈 설명).

        Args:
            corp_codes: DART 고유번호 목록(최대 `MULTI_ACCOUNT_BATCH` 곳).
            bsns_year: 사업연도.
            reprt_code: 보고서 코드.

        Returns:
            요청한 회사의 주요계정 줄. 목록이 비었거나 '데이터 없음'이면 빈 목록.

        Raises:
            ValueError: 회사가 `MULTI_ACCOUNT_BATCH` 곳보다 많을 때.
            RateLimitExceeded: status 020.
            DartError: 그 밖의 비정상 status.
            httpx.HTTPError: HTTP·전송 오류.
        """
        if not corp_codes:
            return []
        if len(corp_codes) > MULTI_ACCOUNT_BATCH:
            raise ValueError(f"fnlttMultiAcnt 는 한 번에 {MULTI_ACCOUNT_BATCH}곳까지 받는다")
        context = f"key_accounts({len(corp_codes)}곳,{bsns_year},{reprt_code.value})"
        data = await self._get_json(
            "fnlttMultiAcnt.json",
            {"corp_code": ",".join(corp_codes), "bsns_year": str(bsns_year), "reprt_code": reprt_code.value},
            context,
        )
        if data is None:
            return []
        wanted = set(corp_codes)
        rows: list[KeyAccountRow] = []
        for item in data.get("list", []):
            corp = (item.get("corp_code") or "").strip()
            if corp not in wanted:
                continue
            try:
                order = int(item.get("ord") or 0)
            except ValueError:
                order = 0
            rows.append(
                KeyAccountRow(
                    corp_code=corp,
                    bsns_year=bsns_year,
                    reprt_code=reprt_code.value,
                    fs_div=(item.get("fs_div") or "").strip(),
                    sj_div=(item.get("sj_div") or "").strip(),
                    account_nm=(item.get("account_nm") or "").strip(),
                    ord=order,
                    thstrm_dt=(item.get("thstrm_dt") or "").strip(),
                    thstrm_amount=_amount(item.get("thstrm_amount")),
                    frmtrm_dt=(item.get("frmtrm_dt") or "").strip(),
                    frmtrm_amount=_amount(item.get("frmtrm_amount")),
                    currency=(item.get("currency") or "KRW").strip(),
                    rcept_no=(item.get("rcept_no") or "").strip(),
                )
            )
        return rows

    async def fetch_statements_with_fallback(
        self,
        corp_code: str,
        bsns_year: int,
        reprt_code: ReportCode = ReportCode.ANNUAL,
    ) -> RawStatements | None:
        """연결(CFS) 우선, 없으면 개별(OFS).

        연결재무제표를 작성하지 않는 기업(종속회사 없음)은 CFS 조회가 비어 온다.

        Args:
            corp_code: DART 고유번호.
            bsns_year: 사업연도.
            reprt_code: 보고서 코드(기본 사업보고서).

        Returns:
            처음 찾은 원본 계정 줄 묶음. 둘 다 없으면 None.

        Raises:
            RateLimitExceeded: status 020.
            DartError: 그 밖의 비정상 status.
            httpx.HTTPError: HTTP·전송 오류.
        """
        for fs_div in (FsDiv.CFS, FsDiv.OFS):
            raw = await self.fetch_statements(corp_code, bsns_year, reprt_code, fs_div)
            if raw is not None:
                return raw
        return None
