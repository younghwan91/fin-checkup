"""로그와 오류 문구에서 비밀값을 가린다.

DART 인증키는 쿼리(`crtfc_key=`)에, 텔레그램 봇 토큰은 경로(`/bot<토큰>/`)에 실린다. httpx 는 INFO
레벨로 요청 URL 전체를 남기므로, 로깅 레벨을 올리는 순간 호출마다 비밀값이 로그에 찍힌다(DART 약관 제19조).
"""

from __future__ import annotations

import logging
import re

_DART_KEY = re.compile(r"(crtfc_key=)[^&\s'\"]+")
#: 봇 토큰은 `<숫자>:<문자열>` 이다. 호스트를 붙여 두어 다른 URL 의 `/bot…` 경로는 건드리지 않는다.
_TELEGRAM_TOKEN = re.compile(r"(api\.telegram\.org/bot)[^/\s'\"]+")


def redact(text: str) -> str:
    """DART 인증키와 텔레그램 봇 토큰을 `***` 로 바꾼다.

    Args:
        text: 로그 메시지나 예외 문구.

    Returns:
        가린 문자열. 비밀값이 없으면 그대로.
    """
    return _TELEGRAM_TOKEN.sub(r"\1***", _DART_KEY.sub(r"\1***", text))


class RedactFilter(logging.Filter):
    """로그 레코드의 비밀값을 가린다. httpx·httpcore 로거에 달면 어떤 핸들러로 가든 가려진 채 나간다."""

    def filter(self, record: logging.LogRecord) -> bool:
        """레코드 메시지의 비밀값을 가린다.

        Args:
            record: 로그 레코드. 비밀값이 있으면 `msg`·`args` 를 가린 메시지로 바꿔 둔다.

        Returns:
            항상 True — 레코드를 버리지 않고 가린 채 내보낸다.
        """
        message = record.getMessage()
        masked = redact(message)
        if masked != message:
            record.msg = masked
            record.args = ()
        return True


def install_http_redaction() -> None:
    """httpx·httpcore 로거에 `RedactFilter` 를 한 번만 단다. 비밀값을 URL 에 싣는 모듈이 import 때 부른다."""
    for name in ("httpx", "httpcore"):
        target = logging.getLogger(name)
        if not any(isinstance(f, RedactFilter) for f in target.filters):
            target.addFilter(RedactFilter())
