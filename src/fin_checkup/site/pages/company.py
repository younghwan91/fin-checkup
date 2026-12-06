"""회사 페이지 `/c/<종목코드>/`.

템플릿은 `templates/company/index.html` 이 섹션 부분 템플릿(`_summary.html` …)을 include 한다.
섹션을 더하려면 부분 템플릿 하나 + include 한 줄, 데이터가 더 필요하면
`@company_context("이름")` 함수 하나(registry.py 참고).
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from fin_checkup.site.context import CompanyEntry, Site
from fin_checkup.site.registry import COMPANY_CONTEXTS, Output, page
from fin_checkup.site.view import company_view


def company_page_context(entry: CompanyEntry, site: Site) -> dict[str, Any]:
    """회사 템플릿 컨텍스트 — 기본 값에 등록된 `@company_context` 공급자의 값을 합친다.

    Args:
        entry: 페이지를 만들 회사.
        site: 빌드 중인 사이트.

    Returns:
        템플릿에 넘길 이름 → 값.

    Raises:
        ValueError: 공급자가 이미 있는 키를 다시 내놓을 때.
    """
    context: dict[str, Any] = {"entry": entry, "c": company_view(entry.checkup)}
    for name, provider in COMPANY_CONTEXTS.items():
        extra = provider(entry, site)
        clash = set(extra) & set(context)
        if clash:
            raise ValueError(f"company_context '{name}' 가 이미 있는 키를 덮는다: {sorted(clash)}")
        context.update(extra)
    return context


@page("company")
def company_pages(site: Site) -> Iterator[Output]:
    """회사마다 `/c/<종목코드>/` 페이지를 만든다.

    Args:
        site: 빌드 중인 사이트.

    Yields:
        회사마다 `c/<종목코드>/index.html`.

    Raises:
        ValueError: 회사 컨텍스트 공급자끼리 키가 겹칠 때 (`company_page_context`).
    """
    for entry in site.companies:
        yield site.render(
            "company/index.html", entry.path + "index.html", **company_page_context(entry, site)
        )
