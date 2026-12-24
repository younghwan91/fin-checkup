"""FastAPI 앱.

서버 프로세스 하나가 캐시를 소유하고, 알림 워커는 그 안의 백그라운드 작업으로 돈다
(DuckDB가 단일 writer라 워커를 따로 띄우면 락에서 부딪힌다).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import datetime, time, timedelta

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Query, status
from fastapi import Path as ApiPath
from fastapi.responses import JSONResponse

from fin_checkup import __version__
from fin_checkup.alerts.scheduler import LAST_POLL_KEY, AlertScheduler
from fin_checkup.alerts.telegram import TelegramNotifier
from fin_checkup.alerts.worker import AlertWorker
from fin_checkup.api.schemas import (
    AccountCreate,
    AccountOut,
    CheckupOut,
    HealthOut,
    IssuedKeyOut,
    SearchHit,
    WatchItem,
)
from fin_checkup.auth import generate_key, hash_key, normalize_email, user_id_for
from fin_checkup.clock import KST, kst_now
from fin_checkup.config import Settings
from fin_checkup.config import settings as default_settings
from fin_checkup.dart.client import DartError, RateLimitExceeded
from fin_checkup.fiscal import default_fiscal_year
from fin_checkup.models import CorpCode
from fin_checkup.presentation import year_notice
from fin_checkup.service import CheckupService
from fin_checkup.storage import Cache

logger = logging.getLogger(__name__)


def checkup_worst_calls(years: int) -> int:
    """`/checkup` 하나가 쓸 수 있는 최대 DART 호출 수: 연도마다 연결·개별 2번 + 기업개황 1.

    Args:
        years: 이력으로 볼 연도 수.

    Returns:
        최대 호출 수.
    """
    return years * 2 + 1


@dataclass
class AppState:
    """앱 수명 동안 공유하는 캐시·서비스·설정과 알림 워커 핸들."""

    cache: Cache
    service: CheckupService
    settings: Settings
    scheduler: AlertScheduler | None = None
    worker_task: asyncio.Task | None = None
    #: 지금 도는 `/checkup` 들이 앞으로 쓸 수 있는 DART 호출 수. 한도 가드가 이미 쓴 수에 더해 본다.
    reserved_calls: int = 0


def _resolve_or_raise(state: AppState, query: str) -> CorpCode:
    """검색어를 회사 하나로 정한다. 못 찾으면 404, 여러 곳이면 후보와 함께 409(#184).

    Args:
        state: 앱 상태.
        query: 회사 이름(일부)이나 6자리 종목코드.

    Returns:
        정한 회사.

    Raises:
        HTTPException: 404(없음), 409(모호함, `detail.candidates` 에 후보), 503(회사 목록을 받은 적이 없음).
    """
    found = state.service.resolve(query)
    if found.corp is not None:
        return found.corp
    if not found.candidates:
        if state.cache.count_corp_codes() == 0:
            raise HTTPException(
                status_code=503,
                detail="회사 목록이 아직 없습니다. 운영자가 `fin-checkup sync` 로 먼저 받아야 합니다.",
            )
        raise HTTPException(status_code=404, detail=f"'{query}'에 해당하는 상장기업이 없습니다.")
    raise HTTPException(
        status_code=409,
        detail={
            "message": f"'{query}'로 여러 곳이 검색됐습니다. 종목코드나 정확한 회사명으로 지정해주세요.",
            "candidates": [
                SearchHit(corp_code=c.corp_code, corp_name=c.corp_name, stock_code=c.stock_code).model_dump()
                for c in found.candidates
            ],
        },
    )


def seconds_until_quota_reset(now: datetime | None = None) -> int:
    """DART 일별 한도가 다시 차는 다음 KST 자정까지 남은 초.

    Args:
        now: 기준 시각(시간대가 붙은 것). None 이면 지금.

    Returns:
        1 이상의 초.
    """
    current = kst_now(now)
    midnight = datetime.combine(current.date() + timedelta(days=1), time(), tzinfo=KST)
    return max(1, int((midnight - current).total_seconds()))


def dart_failure(exc: DartError | httpx.HTTPError) -> HTTPException:
    """DART 쪽 실패를 원인별 HTTP 오류로 바꾼다. 그대로 두면 전부 500 이라 우리 버그와 구분되지 않는다.

    예외 문구는 싣지 않는다 — httpx 예외에는 인증키가 든 URL 이 섞일 수 있다(약관 제19조).

    Args:
        exc: 진단 중에 난 DART·HTTP 예외.

    Returns:
        한도 초과 503(+`Retry-After`), DART 오류 502, 응답 없음 504.
    """
    if isinstance(exc, RateLimitExceeded):
        return HTTPException(
            status_code=503,
            detail="오늘 DART 호출 한도를 다 썼습니다. 한도는 자정(KST)에 다시 찹니다.",
            headers={"Retry-After": str(seconds_until_quota_reset())},
        )
    if isinstance(exc, DartError):
        return HTTPException(status_code=502, detail=f"DART 가 오류를 돌려줬습니다 (status {exc.status}).")
    if isinstance(exc, httpx.HTTPStatusError):
        return HTTPException(
            status_code=502, detail=f"DART 가 오류를 돌려줬습니다 (HTTP {exc.response.status_code})."
        )
    return HTTPException(status_code=504, detail="DART 가 응답하지 않습니다. 잠시 뒤 다시 시도해주세요.")


def _report_worker_exit(task: asyncio.Task) -> None:
    """워커 태스크가 끝나면 로그에 남긴다.

    create_task 로 띄운 태스크는 아무도 await 하지 않는다. 예외로 죽어도 서버는 멀쩡히
    돌고 알림만 조용히 멈춘다. 최소한 왜 멈췄는지는 로그에 남아야 한다.

    Args:
        task: 끝난 알림 워커 태스크. 취소로 끝났으면 아무것도 남기지 않는다.
    """
    if task.cancelled():
        return
    exc = task.exception()
    if exc is not None:
        logger.error("[api] 알림 워커가 예외로 멈췄다: %r", exc, exc_info=exc)


def worker_status(state: AppState) -> str:
    """off: 안 띄움 · running: 돌고 있음 · stopped: 띄웠는데 끝남(죽었음).

    Args:
        state: 앱 상태.

    Returns:
        "off"·"running"·"stopped" 중 하나.
    """
    if state.worker_task is None:
        return "off"
    return "stopped" if state.worker_task.done() else "running"


def create_app(
    settings: Settings | None = None,
    cache: Cache | None = None,
    run_worker: bool = True,
) -> FastAPI:
    """FastAPI 앱을 만든다. 캐시를 소유하고, 조건이 맞으면 알림 워커를 백그라운드로 띄운다.

    Args:
        settings: 설정. None 이면 전역 설정.
        cache: 쓸 캐시. None 이면 수명 시작 때 `settings.fin_checkup_db_path` 로 열고 끝날 때 닫는다.
        run_worker: False 면 알림 워커를 띄우지 않는다. 켜도 DART 키·텔레그램 토큰이 모두 있어야 뜬다.

    Returns:
        라우트가 붙은 FastAPI 앱.
    """
    settings = settings or default_settings

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        """앱 수명 동안 캐시·서비스·워커를 준비하고, 끝날 때 워커를 멈추고 자원을 닫는다.

        Args:
            app: 상태(`app.state.ctx`)를 붙일 앱.

        Yields:
            None. 양보한 동안 앱이 요청을 받는다.
        """
        owned = cache is None
        active = cache or Cache(settings.fin_checkup_db_path)
        service = CheckupService(active, settings=settings)
        state = AppState(cache=active, service=service, settings=settings)

        notifier: TelegramNotifier | None = None
        if run_worker and settings.has_api_key:
            if not settings.has_telegram:
                # 서버 안에서 콘솔로 찍는 알림은 아무에게도 가지 않는다. 띄우지 않는다.
                logger.warning("[api] TELEGRAM_BOT_TOKEN 이 없어 알림 워커를 띄우지 않는다")
            else:
                notifier = TelegramNotifier(settings.telegram_bot_token)
                state.scheduler = AlertScheduler(
                    active, AlertWorker(active, notifier, settings=settings)
                )
                state.worker_task = asyncio.create_task(state.scheduler.run_forever())
                state.worker_task.add_done_callback(_report_worker_exit)
                logger.info("[api] 알림 워커를 백그라운드로 시작했다")

        app.state.ctx = state
        try:
            yield
        finally:
            if state.worker_task is not None:
                state.worker_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await state.worker_task
            if notifier is not None:
                await notifier.aclose()
            if owned:
                active.close()

    app = FastAPI(
        title="fin-checkup API",
        description=(
            "DART·SEC 공시 기반 재무 건강검진. 측정 결과만 제공하며 "
            "투자권유·투자자문을 하지 않습니다."
        ),
        version=__version__,
        lifespan=lifespan,
    )

    # ------------------------------------------------------------------
    # 의존성
    # ------------------------------------------------------------------

    def get_state() -> AppState:
        return app.state.ctx

    def get_user_id(
        state: AppState = Depends(get_state),
        authorization: str | None = Header(default=None),
        x_api_key: str | None = Header(default=None),
    ) -> str:
        """API 키로 사용자를 식별한다. 키가 없으면 401."""
        token = x_api_key
        if not token and authorization and authorization.lower().startswith("bearer "):
            token = authorization[7:].strip()
        if not token:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="API 키가 필요합니다. X-API-Key 헤더에 넣어주세요.",
            )
        user_id = state.cache.resolve_api_key(hash_key(token))
        if user_id is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail="유효하지 않은 API 키입니다."
            )
        return user_id

    # ------------------------------------------------------------------
    # 공개 엔드포인트
    # ------------------------------------------------------------------

    @app.get("/health", response_model=HealthOut, tags=["운영"])
    def health(state: AppState = Depends(get_state)) -> HealthOut:
        used, quota = state.service.dart_budget()
        return HealthOut(
            status="ok",
            corp_codes=state.cache.count_corp_codes(),
            dart_calls_today=used,
            dart_daily_quota=quota,
            alerts_last_poll=state.cache.get_meta(LAST_POLL_KEY),
            alerts_worker=worker_status(state),
        )

    def _issue_key(state: AppState, user_id: str) -> IssuedKeyOut:
        """새 API 키를 만들어 해시만 저장하고 원문을 한 번 돌려준다.

        Args:
            state: 앱 상태.
            user_id: 키를 묶을 사용자 ID.

        Returns:
            사용자 ID 와 키 원문.
        """
        issued = generate_key(user_id)
        state.cache.save_api_key(issued.key_hash, user_id, issued.prefix)
        return IssuedKeyOut(user_id=user_id, api_key=issued.plaintext)

    @app.post("/accounts", response_model=IssuedKeyOut, tags=["계정"], status_code=201)
    def create_account(body: AccountCreate, state: AppState = Depends(get_state)):
        """계정을 만들고 API 키를 발급한다. 키는 이 응답에만 나온다.

        이메일 소유를 검증하지 않는다. 그래서 이미 있는 이메일로는 키를 다시 주지
        않는다 — 주면 누구나 남의 user_id 에 묶인 키를 받아 관심종목을 읽고 지울 수 있다.
        추가 키는 기존 키로 인증한 뒤 /me/keys 에서 받는다.
        """
        try:
            normalized = normalize_email(body.email)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        user_id = user_id_for(normalized)
        if not state.cache.create_account(user_id, normalized):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="이미 계정이 있습니다. 추가 키는 기존 키로 인증해 POST /me/keys 로 받으세요.",
            )
        return _issue_key(state, user_id)

    # ------------------------------------------------------------------
    # 인증 필요
    # ------------------------------------------------------------------

    @app.get("/me", response_model=AccountOut, tags=["계정"])
    def me(user_id: str = Depends(get_user_id), state: AppState = Depends(get_state)):
        return AccountOut(
            user_id=user_id,
            watchlist_count=state.cache.count_watch(user_id),
        )

    @app.post("/me/keys", response_model=IssuedKeyOut, tags=["계정"], status_code=201)
    def issue_additional_key(
        user_id: str = Depends(get_user_id), state: AppState = Depends(get_state)
    ):
        """같은 계정의 키를 하나 더 발급한다(기기별 키). 기존 키는 그대로 유효하다."""
        return _issue_key(state, user_id)

    @app.get("/search", response_model=list[SearchHit], tags=["조회"])
    def search(
        q: str = Query(..., min_length=1),
        limit: int = Query(20, ge=1, le=100),
        user_id: str = Depends(get_user_id),
        state: AppState = Depends(get_state),
    ):
        return [
            SearchHit(corp_code=c.corp_code, corp_name=c.corp_name, stock_code=c.stock_code)
            for c in state.service.search(q, limit=limit)
        ]

    def _cache_only_reason(
        service: CheckupService, end_year: int, years: int, reserved: int = 0
    ) -> str | None:
        """이 진단이 DART 를 부르면 안 되는 이유. 불러도 되면 None.

        `/checkup` 은 알림 워커·수집과 같은 일별 한도를 쓴다. 아직 올 수 없는 사업연도는 늘 빈 응답이라
        호출만 쓰고, 한도 근처에서 부르면 같은 프로세스의 알림 워커가 그날 `020` 으로 멈춘다(#183).

        Args:
            service: 오늘 호출량을 읽을 서비스.
            end_year: 마지막 사업연도.
            years: 이력으로 볼 연도 수.
            reserved: 먼저 들어온 진단들이 잡아 둔 호출 수. 빼면 동시 요청이 모두 같은 잔량을 보고 통과한다.

        Returns:
            캐시만 보는 이유(응답·404 문구에 그대로 싣는다), 또는 None.
        """
        if not service.settings.has_api_key:
            return "서버에 DART 인증키가 없어 캐시만 봤습니다."
        latest = default_fiscal_year() + 1
        if end_year > latest:
            return f"{end_year}년 사업보고서는 아직 나올 수 없어 DART 에 묻지 않고 캐시만 봤습니다."
        used, quota = service.dart_budget()
        if used + reserved + checkup_worst_calls(years) > quota:
            return (
                f"오늘 DART 호출을 {used:,}건 써서 일별 한도({quota:,}건)에 가까워 캐시만 봤습니다. "
                "한도는 자정(KST)에 다시 찹니다."
            )
        return None

    @app.get("/checkup/{query}", response_model=CheckupOut, tags=["조회"])
    async def checkup(
        query: str,
        year: int | None = Query(
            None, ge=2015, le=2100, description="기준 사업연도. 비우면 오늘 기준 최신 연도"
        ),
        years: int = Query(5, ge=2, le=10),
        user_id: str = Depends(get_user_id),
        state: AppState = Depends(get_state),
    ):
        corp = _resolve_or_raise(state, query)
        end_year = year if year is not None else default_fiscal_year()
        reason = _cache_only_reason(state.service, end_year, years, state.reserved_calls)
        reserve = checkup_worst_calls(years) if reason is None else 0
        state.reserved_calls += reserve
        try:
            data = await state.service.run(
                corp, end_year=end_year, years=years, allow_fetch=reason is None
            )
        except (DartError, httpx.HTTPError) as exc:
            logger.warning("[api] checkup %s 의 DART 호출 실패: %s", corp.corp_code, type(exc).__name__)
            raise dart_failure(exc) from exc
        finally:
            state.reserved_calls -= reserve
        if data is None:
            detail = f"{corp.corp_name}의 {end_year}년 재무제표가 없습니다."
            if reason:
                detail += f" ({reason})"
            raise HTTPException(status_code=404, detail=detail)
        out = CheckupOut.of(data)
        out.cache_only_reason = reason
        out.year_notice = year_notice(end_year, out.bsns_year)
        return out

    @app.get("/watchlist", response_model=list[WatchItem], tags=["관심종목"])
    def list_watch(user_id: str = Depends(get_user_id), state: AppState = Depends(get_state)):
        return [
            WatchItem(corp_code=c.corp_code, corp_name=c.corp_name, stock_code=c.stock_code)
            for c in state.cache.list_watch(user_id)
        ]

    @app.post("/watchlist/{query}", response_model=list[WatchItem], tags=["관심종목"], status_code=201)
    def add_watch(
        query: str,
        user_id: str = Depends(get_user_id),
        state: AppState = Depends(get_state),
    ):
        state.cache.add_watch(user_id, _resolve_or_raise(state, query))
        return list_watch(user_id, state)

    @app.delete("/watchlist/{code}", tags=["관심종목"])
    def remove_watch(
        code: str = ApiPath(description="corp_code(8자리) 또는 등록할 때 쓴 6자리 종목코드"),
        user_id: str = Depends(get_user_id),
        state: AppState = Depends(get_state),
    ):
        # 등록은 종목코드로 되는데 해제가 corp_code 만 받으면 등록한 회사를 '등록돼 있지 않다' 고 하게 된다.
        corp_code = next(
            (c.corp_code for c in state.cache.list_watch(user_id) if c.stock_code == code.upper()), code
        )
        if not state.cache.remove_watch(user_id, corp_code):
            raise HTTPException(status_code=404, detail="등록돼 있지 않습니다.")
        return JSONResponse({"removed": code})

    return app
