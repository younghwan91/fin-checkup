"""검색 엔진 소유 확인 파일을 사이트 루트에 싣는다 — 규칙은 `site/verification.py`."""

from __future__ import annotations

from collections.abc import Iterator

from fin_checkup.site.context import Site
from fin_checkup.site.registry import Output, page
from fin_checkup.site.verification import FILES


@page("search-verification")
def search_verification(site: Site) -> Iterator[Output]:
    """검색 엔진 소유 확인 파일들을 싣는다.

    Args:
        site: 빌드 중인 사이트 (쓰지 않는다 — 빌더 형식에 맞춘 인자).

    Yields:
        `site.verification.FILES` 의 파일마다 하나.
    """
    for path, body in FILES.items():
        yield Output(path, body)
