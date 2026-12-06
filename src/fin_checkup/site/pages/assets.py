"""정적 자원 `/assets/…` — `site/static/` 의 파일을 그대로 복사한다 (CSS·JS)."""

from __future__ import annotations

from collections.abc import Iterator
from importlib.resources import files
from importlib.resources.abc import Traversable

from fin_checkup.site.context import Site
from fin_checkup.site.registry import Output, page

STATIC = files("fin_checkup.site") / "static"


def _walk(node: Traversable, prefix: str) -> Iterator[tuple[str, Traversable]]:
    """폴더를 이름순으로 돈다. '.'·'_' 로 시작하는 것은 건너뛴다.

    Args:
        node: 돌 폴더.
        prefix: 출력 경로 앞에 붙일 것.

    Yields:
        (출력 경로, 파일).
    """
    for child in sorted(node.iterdir(), key=lambda c: c.name):
        if child.name.startswith((".", "_")):
            continue
        if child.is_dir():
            yield from _walk(child, f"{prefix}{child.name}/")
        else:
            yield f"{prefix}{child.name}", child


@page("assets")
def asset_files(site: Site) -> Iterator[Output]:
    """`site/static/` 의 파일을 `assets/` 아래로 그대로.

    Args:
        site: 이번 빌드 (쓰지 않는다 — 페이지 빌더 모양을 맞춘다).

    Yields:
        정적 파일 출력.
    """
    for path, resource in _walk(STATIC, "assets/"):
        yield Output(path, resource.read_bytes())
