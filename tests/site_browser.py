"""브라우저 스모크 테스트 보조 — 빌드한 정적 사이트를 로컬 HTTP 로 띄우고 Chromium(playwright)으로 연다.

로컬에선 Chromium 이 설치돼 있지 않으면 건너뛴다: `uv run playwright install chromium` 후 돈다.
CI(환경변수 `CI`)에선 건너뛰지 않고 실패한다 — ci.yml 이 Chromium 을 깔지 않던 동안 브라우저 테스트가
전부 조용히 건너뛰어 카드 높이 상한(`MAX_CARD_HEIGHT`) 같은 가드가 한 번도 돌지 않았다.
"""

from __future__ import annotations

import functools
import http.server
import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest


@contextmanager
def serve(root: Path) -> Iterator[str]:
    """`root` 를 임의 포트로 서빙하고 기본 주소(끝 '/')를 준다."""

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *_args) -> None:
            pass

    handler = functools.partial(Quiet, directory=str(root))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/"
    finally:
        server.shutdown()
        server.server_close()


def unavailable(reason: str) -> None:
    """브라우저를 못 쓸 때 — 로컬은 건너뛰고, CI 는 실패한다.

    Args:
        reason: 못 쓰는 이유.
    """
    if os.environ.get("CI"):
        pytest.fail(f"CI 에서 브라우저 테스트를 건너뛸 수 없다 (ci.yml 의 playwright install 단계): {reason}")
    pytest.skip(reason)


@contextmanager
def chromium() -> Iterator[object]:
    try:
        from playwright import sync_api
    except ImportError as exc:
        unavailable(f"playwright 가 없다: {exc}")
    with sync_api.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:  # noqa: BLE001 — 브라우저 미설치는 로컬에선 건너뜀, CI 에선 실패
            unavailable(f"Chromium 을 띄울 수 없다: {exc}")
        try:
            yield browser
        finally:
            browser.close()
