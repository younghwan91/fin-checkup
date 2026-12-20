"""터미널 출력 인코딩 — 진입점(`cli.main`·`mcp.server.main`)이 맨 먼저 부른다.

Windows 에서 출력이 파이프·파일로 넘어가거나 `PYTHONIOENCODING` 이 cp949 이면 `sys.stdout` 이 cp949 로
열린다. 그러면 '—'·'🟢'·'⊘' 같은 글자에서 `UnicodeEncodeError` 로 첫 명령이 죽는다. UTF-8 로 바꾸고, 그래도
쓸 수 없는 글자(깨진 서로게이트 등)는 죽지 않게 바꿔 쓴다. 이미 UTF-8 인 스트림(대부분의 터미널, Windows 콘솔
자체)은 건드리지 않는다.
"""

from __future__ import annotations

import codecs
import sys
from typing import Any


def _is_utf8(encoding: str | None) -> bool:
    """인코딩 이름이 UTF-8 을 가리키나.

    Args:
        encoding: 스트림의 `encoding` 값.

    Returns:
        UTF-8 이면 True. 모르는 이름이면 False.
    """
    try:
        return codecs.lookup(encoding or "").name == "utf-8"
    except LookupError:
        return False


def use_utf8_output(*streams: Any) -> None:
    """UTF-8 이 아닌 출력 스트림을 UTF-8(`errors="replace"`)로 바꾼다.

    Args:
        streams: 바꿀 스트림들. 없으면 `sys.stdout`·`sys.stderr`. `reconfigure` 가 없는 대체 스트림
            (테스트 캡처·None)은 그대로 둔다.
    """
    for stream in streams or (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None or _is_utf8(getattr(stream, "encoding", None)):
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (ValueError, OSError):  # 닫혔거나 이미 읽은 스트림 — 원래대로 둔다
            continue
