"""텔레그램 봇 전송.

봇 토큰은 @BotFather에서 발급받는다. 무료이고 즉시 된다.
"""

from __future__ import annotations

import asyncio
import html
import logging
import re
from collections.abc import Awaitable, Callable
from types import TracebackType
from typing import Any, Protocol

import httpx

from fin_checkup.redact import install_http_redaction

logger = logging.getLogger(__name__)

# 봇 토큰이 모든 요청 URL 의 경로에 들어간다.
install_http_redaction()

#: 텔레그램 메시지 한 건의 상한. 넘기면 400 "message is too long" 으로 통째로 거절된다.
MAX_MESSAGE_LENGTH = 4096
#: 분할할 때 쓰는 여유 있는 길이.
SPLIT_AT = 4000
#: 429 의 retry_after 가 이보다 길면 기다리지 않고 실패로 돌려 다음 회차에 맡긴다.
MAX_RETRY_AFTER = 60.0


def split_message(text: str, limit: int = SPLIT_AT) -> list[str]:
    """줄 단위로 끊어 limit 이하 조각으로 나눈다. 한 줄이 limit 보다 길면 그 줄을 자른다.

    Args:
        text: 보낼 메시지 전체.
        limit: 조각 하나의 최대 길이(문자 수).

    Returns:
        limit 이하 조각 목록. text 가 limit 이하면 원문 하나짜리 목록.
    """
    if len(text) <= limit:
        return [text]
    chunks: list[str] = []
    current = ""
    for line in text.split("\n"):
        while len(line) > limit:
            if current:
                chunks.append(current)
                current = ""
            chunks.append(line[:limit])
            line = line[limit:]
        candidate = f"{current}\n{line}" if current else line
        if len(candidate) > limit:
            chunks.append(current)
            current = line
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks


class Notifier(Protocol):
    """알림 채널. 텔레그램 외에 카카오 등을 붙일 때 이 모양을 지킨다."""

    async def send(self, chat_id: str, text: str) -> bool:
        """메시지 한 건을 보낸다.

        Args:
            chat_id: 받는 대화방 ID.
            text: 보낼 메시지.

        Returns:
            보냈으면 True.
        """
        ...


class TelegramNotifier:
    """텔레그램 Bot API 로 메시지를 보내고 받는 채널."""

    def __init__(
        self,
        bot_token: str,
        client: httpx.AsyncClient | None = None,
        timeout: float = 15.0,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        """텔레그램 채널을 만든다.

        Args:
            bot_token: @BotFather 가 발급한 봇 토큰.
            client: 쓸 HTTP 클라이언트. None 이면 새로 만들고 `aclose` 에서 닫는다.
            timeout: 새로 만드는 클라이언트의 요청 제한 시간(초).
            sleep: 429 재시도 전 대기 함수(테스트에서 바꿔 끼운다).

        Raises:
            ValueError: 봇 토큰이 비어 있을 때.
        """
        if not bot_token.strip():
            raise ValueError(
                "텔레그램 봇 토큰이 없습니다. @BotFather에서 발급받아 "
                ".env의 TELEGRAM_BOT_TOKEN에 넣어주세요."
            )
        self.bot_token = bot_token
        self._client = client or httpx.AsyncClient(timeout=timeout)
        self._owns_client = client is None
        self._sleep = sleep

    async def __aenter__(self) -> TelegramNotifier:
        """비동기 컨텍스트에 들어간다.

        Returns:
            자기 자신.
        """
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        """컨텍스트를 나가며 직접 만든 HTTP 클라이언트를 닫는다.

        Args:
            exc_type: 블록에서 난 예외 종류(없으면 None).
            exc: 블록에서 난 예외(없으면 None).
            tb: 예외 트레이스백(없으면 None).
        """
        await self.aclose()

    async def aclose(self) -> None:
        """직접 만든 HTTP 클라이언트면 닫는다. 넘겨받은 클라이언트는 그대로 둔다."""
        if self._owns_client:
            await self._client.aclose()

    async def get_updates(self, offset: int = 0, timeout: int = 25) -> list[dict] | None:
        """롱폴링으로 들어온 메시지를 받는다. 실패하면 None — 빈 목록과 구분해야 한다.

        webhook이 아니라 롱폴링을 쓰는 이유는 공인 IP도 TLS 인증서도 필요 없어서다.
        검증 단계에서 인프라를 늘릴 이유가 없다.

        실패를 []로 돌려주면 호출한 쪽이 "조용한 하루"로 알고 쉬지 않고 다시 묻는다.
        토큰이 틀렸거나(401) 봇을 두 곳에서 띄웠을 때(409) 초당 수백 번 때리게 된다.

        Args:
            offset: 받을 첫 update_id. 이미 처리한 것 다음 번호.
            timeout: 롱폴링 대기 초.

        Returns:
            update 목록(없으면 빈 목록). 네트워크 오류·200 아닌 응답·`ok` 거짓이면 None.
        """
        url = f"https://api.telegram.org/bot{self.bot_token}/getUpdates"
        try:
            resp = await self._client.get(
                url,
                params={"offset": offset, "timeout": timeout},
                timeout=timeout + 10,
            )
        except httpx.HTTPError:
            logger.warning("[telegram] getUpdates 실패", exc_info=True)
            return None

        if resp.status_code != 200:
            logger.error("[telegram] getUpdates 거절 status=%s", resp.status_code)
            return None
        payload = _payload(resp)
        if not payload.get("ok"):
            return None
        return payload.get("result", [])

    async def me(self) -> dict | None:
        """봇 자신의 정보. username을 채널 안내 문구에 쓴다.

        Returns:
            getMe 의 result 사전. 실패하면 None.
        """
        url = f"https://api.telegram.org/bot{self.bot_token}/getMe"
        try:
            resp = await self._client.get(url)
        except httpx.HTTPError:
            return None
        if resp.status_code != 200:
            return None
        payload = _payload(resp)
        return payload.get("result") if payload.get("ok") else None

    async def send(self, chat_id: str, text: str) -> bool:
        """보냈으면 True. 실패해도 예외를 올리지 않는다 — 알림 하나 때문에
        워커 전체가 멈추면 나머지 종목의 공시를 놓친다.

        4096자를 넘으면 줄 단위로 나눠 여러 건으로 보낸다. 첫 조각이 나갔으면 True 다 —
        뒤 조각이 실패했다고 False 를 돌려주면 호출한 쪽이 '안 보냄'으로 알고 다음 회차에
        첫 조각을 또 보낸다. 잘린 꼬리는 로그에 남긴다.

        Args:
            chat_id: 받는 대화방 ID.
            text: 보낼 HTML 메시지.

        Returns:
            첫 조각이 나갔으면 True, 첫 조각부터 실패하면 False.
        """
        chunks = split_message(text)
        for index, chunk in enumerate(chunks):
            if await self._send_one(chat_id, chunk):
                continue
            if index == 0:
                return False
            logger.error(
                "[telegram] chat_id=%s 분할 전송 %d/%d 조각부터 실패 — 앞 조각은 이미 전달됐다",
                chat_id, index + 1, len(chunks),
            )
            return True
        return True

    async def _send_one(self, chat_id: str, text: str, retried: bool = False) -> bool:
        """조각 하나를 sendMessage 로 보낸다. 429 면 retry_after 만큼 쉬고 한 번만 다시 보낸다.

        Args:
            chat_id: 받는 대화방 ID.
            text: 4096자 이하 HTML 조각.
            retried: 이미 한 번 재시도한 호출인가.

        Returns:
            텔레그램이 `ok` 로 받았으면 True. 네트워크 오류·거절이면 False.
        """
        url = f"https://api.telegram.org/bot{self.bot_token}/sendMessage"
        try:
            resp = await self._client.post(
                url,
                json={
                    "chat_id": chat_id,
                    "text": text,
                    "parse_mode": "HTML",
                    "disable_web_page_preview": True,
                },
            )
        except httpx.HTTPError:
            logger.exception("[telegram] 전송 실패 chat_id=%s", chat_id)
            return False

        if resp.status_code == 429 and not retried:
            # 같은 방에 분당 20건을 넘기면 온다. retry_after 만큼 쉬고 한 번만 다시 보낸다.
            # 무시하고 계속 때리면 텔레그램이 차단 시간을 늘린다.
            retry_after = _retry_after(resp)
            if retry_after is not None and retry_after <= MAX_RETRY_AFTER:
                logger.warning("[telegram] 429 chat_id=%s — %.0f초 후 재시도", chat_id, retry_after)
                await self._sleep(retry_after)
                return await self._send_one(chat_id, text, retried=True)

        if resp.status_code != 200:
            logger.error(
                "[telegram] 전송 거절 chat_id=%s status=%s body=%s",
                chat_id, resp.status_code, resp.text[:200],
            )
            return False
        return bool(_payload(resp).get("ok"))


def _payload(resp: httpx.Response) -> dict[str, Any]:
    """응답 본문의 JSON 객체. 프록시·점검 페이지처럼 JSON 이 아니면 빈 사전 — `ok` 가 없어 실패로 읽힌다.

    Args:
        resp: 텔레그램 응답.

    Returns:
        JSON 객체. 객체가 아니면 빈 사전.
    """
    try:
        data = resp.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _retry_after(resp: httpx.Response) -> float | None:
    """429 응답에서 기다릴 초를 읽는다. 본문 `parameters.retry_after` 가 먼저, 없으면 헤더.

    Args:
        resp: 텔레그램 응답.

    Returns:
        대기 초. 읽을 수 없으면 None.
    """
    try:
        value = _payload(resp).get("parameters", {}).get("retry_after")
    except AttributeError:
        value = None
    if value is None:
        value = resp.headers.get("Retry-After")
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


_LINK = re.compile(r'<a href="([^"]*)">(.*?)</a>', re.S)
_TAG = re.compile(r"</?[a-z]+>")


def plain_text(message: str) -> str:
    """텔레그램 HTML 메시지를 터미널에서 읽을 글로 — 링크는 '글자: 주소', 나머지 태그는 뺀다.

    Args:
        message: 텔레그램 HTML 메시지.

    Returns:
        태그 없는 글.
    """
    return html.unescape(_TAG.sub("", _LINK.sub(r"\2: \1", message)))


class ConsoleNotifier:
    """토큰 없이 워커를 돌려볼 때 쓰는 채널. 터미널에 찍기만 한다."""

    def __init__(self) -> None:
        """보낸 메시지를 `sent` 에 쌓는 빈 채널을 만든다."""
        self.sent: list[tuple[str, str]] = []

    async def send(self, chat_id: str, text: str) -> bool:
        """메시지를 터미널에 찍고 `sent` 에 남긴다.

        Args:
            chat_id: 받는 대화방 ID(표시용).
            text: 메시지.

        Returns:
            언제나 True.
        """
        self.sent.append((chat_id, text))
        print(f"\n─── to {chat_id} ───\n{plain_text(text)}\n")
        return True
