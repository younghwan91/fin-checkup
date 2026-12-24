"""DART 호출 재시도와 호출량 추적.

운영에서 이 계층이 없으면 두 가지로 죽는다. 네트워크가 잠깐 끊겼을 뿐인데 워커
전체가 멈추거나, 일별 허용량을 모르는 채 계속 때려서 하루치를 태워버린다.

재시도 원칙: **일시적 실패만 다시 시도한다.** 인증키가 틀렸거나 없는 데이터를
달라고 한 건 몇 번을 다시 해도 같다. 그런 걸 재시도하면 남은 호출량만 태운다.
"""

from __future__ import annotations

import asyncio
import logging
import random
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TypeVar

import httpx

logger = logging.getLogger(__name__)

T = TypeVar("T")

#: 다시 시도해볼 만한 DART status 코드.
#: 800 시스템점검 · 900/901 정의되지 않은 오류
RETRYABLE_STATUSES = frozenset({"800", "900", "901"})

#: 다시 시도해볼 만한 HTTP 상태.
RETRYABLE_HTTP = frozenset({408, 429, 500, 502, 503, 504})


@dataclass(frozen=True)
class RetryPolicy:
    """재시도 횟수와 지수 백오프 대기 시간 설정.

    Attributes:
        max_attempts: 첫 시도를 포함한 최대 시도 횟수.
        base_delay: 첫 재시도 전 대기(초).
        max_delay: 대기 상한(초).
        jitter: 대기에 더하는 흔들림 비율(±).
    """

    max_attempts: int = 4
    base_delay: float = 1.0
    max_delay: float = 30.0
    #: 여러 워커가 동시에 재시도해 몰리지 않게 흔들어준다.
    jitter: float = 0.3

    def __post_init__(self) -> None:
        """한 번도 부르지 않는 설정을 거부한다.

        Raises:
            ValueError: `max_attempts` 가 1 보다 작을 때.
        """
        if self.max_attempts < 1:
            raise ValueError(f"max_attempts 는 1 이상이어야 한다: {self.max_attempts}")

    def delay_for(self, attempt: int, rng: random.Random | None = None) -> float:
        """attempt는 1부터. 지수 백오프에 지터를 더한다.

        Args:
            attempt: 방금 실패한 시도 번호(1부터).
            rng: 지터용 난수 생성기. None 이면 `random` 모듈 전역 생성기.

        Returns:
            다음 시도 전에 기다릴 초. 0 이상.
        """
        raw = min(self.base_delay * (2 ** (attempt - 1)), self.max_delay)
        spread = raw * self.jitter
        offset = (rng or random).uniform(-spread, spread)
        return max(0.0, raw + offset)


def is_retryable(exc: BaseException) -> bool:
    """다시 시도해볼 만한 일시적 실패인지 판정한다.

    `RETRYABLE_STATUSES` 에 없는 DART status 는 재시도하지 않는다. 키가 틀렸거나(010~014)
    요청 자체가 잘못된 것(021 조회 회사 개수 초과, 100·101)은 다시 해도 같다. 020 은 일별 허용량
    초과(기본 20,000건)라 몇 초 뒤에 다시 해도 풀리지 않는다 — 처음엔 재시도 대상에 넣었는데
    그건 남은 호출량을 더 빨리 태우는 길이었다.

    Args:
        exc: 호출 중에 난 예외.

    Returns:
        재시도할 DART status·HTTP 상태이거나 연결 실패·타임아웃이면 True.
    """
    from fin_checkup.dart.client import DartError

    if isinstance(exc, DartError):
        return exc.status in RETRYABLE_STATUSES
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code in RETRYABLE_HTTP
    # 연결 실패·타임아웃은 거의 항상 일시적이다.
    return isinstance(exc, httpx.TransportError)


async def with_retry(
    operation: Callable[[], Awaitable[T]],
    policy: RetryPolicy | None = None,
    context: str = "",
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    rng: random.Random | None = None,
) -> T:
    """일시적 실패면 지수 백오프로 다시 시도한다.

    Args:
        operation: 매 시도마다 새로 부를 코루틴 팩토리.
        policy: 재시도 설정. None 이면 기본 `RetryPolicy()`.
        context: 로그에 찍을 요청 설명. 비우면 "요청".
        sleep: 대기 함수(테스트가 바꿔 끼운다).
        rng: 지터용 난수 생성기.

    Returns:
        `operation` 이 처음 성공했을 때의 결과.

    Raises:
        Exception: 재시도 대상이 아닌 예외는 바로, 재시도 대상이면 마지막 시도의 예외를 그대로
            다시 던진다.
    """
    policy = policy or RetryPolicy()
    last: BaseException | None = None

    for attempt in range(1, policy.max_attempts + 1):
        try:
            return await operation()
        except Exception as exc:  # noqa: BLE001
            last = exc
            if not is_retryable(exc):
                raise
            if attempt >= policy.max_attempts:
                break
            delay = policy.delay_for(attempt, rng)
            logger.warning(
                "[retry] %s 실패(%s) — %.1f초 후 재시도 %d/%d",
                context or "요청", exc, delay, attempt + 1, policy.max_attempts,
            )
            await sleep(delay)

    assert last is not None
    logger.error("[retry] %s 재시도 %d회 모두 실패", context or "요청", policy.max_attempts)
    raise last
