"""임베드 배지 `/badge/<종목코드>.svg` 와 회사 페이지의 '블로그에 붙이기' 코드.

배지는 신호 개수와 사업연도만 싣는다 — 종합 점수·등급이 아니다 (`charts.badge_svg`).
붙이는 코드는 늘 회사 페이지로 돌아오는 링크를 감싼다: 배지만 보고는 계산식·경계값을 알 수 없으니까.
"""

from __future__ import annotations

from collections.abc import Iterator
from html import escape
from typing import Any

from fin_checkup.site.charts import badge_svg
from fin_checkup.site.context import CompanyEntry, Site
from fin_checkup.site.registry import Output, company_context, page


def badge_path(entry: CompanyEntry) -> str:
    """배지의 사이트 안 경로.

    Args:
        entry: 회사 한 곳.

    Returns:
        `badge/<종목코드>.svg`.
    """
    return f"badge/{entry.stock_code}.svg"


def _svg(entry: CompanyEntry) -> str:
    """회사 한 곳의 배지 SVG — 신호 개수와 사업연도.

    Args:
        entry: 회사 한 곳.

    Returns:
        SVG 문서.
    """
    result = entry.checkup.result
    return badge_svg(dict(result.counts), result.bsns_year, company=entry.name)


@page("badge")
def badge_files(site: Site) -> Iterator[Output]:
    """회사마다 배지 SVG.

    Args:
        site: 이번 빌드.

    Yields:
        배지 출력.
    """
    for entry in site.companies:
        yield Output(badge_path(entry), _svg(entry))


def _markdown_text(text: str) -> str:
    """마크다운 링크 글자에서 뜻이 있는 문자를 역슬래시로 막는다.

    Args:
        text: 링크 글자.

    Returns:
        `[]()\\*_` 와 백틱 앞에 역슬래시를 붙인 글자.
    """
    return "".join("\\" + ch if ch in "[]()\\*_`" else ch for ch in text)


@company_context("embed")
def embed_context(entry: CompanyEntry, site: Site) -> dict[str, Any]:
    """회사 페이지의 '블로그에 붙이기' 코드 — 배지를 회사 페이지 링크로 감싼다.

    Args:
        entry: 회사 한 곳.
        site: 이번 빌드 (절대주소).

    Returns:
        템플릿 값: 배지 경로·대체 글자·마크다운·HTML 코드.
    """
    year = entry.checkup.result.bsns_year
    alt = f"fin-checkup {entry.name} {year} 재무 신호등"
    page_url = site.absolute_url(entry.path)
    image_url = site.absolute_url(badge_path(entry))
    return {
        "badge_path": badge_path(entry),
        "badge_alt": alt,
        "embed_markdown": f"[![{_markdown_text(alt)}]({image_url})]({page_url})",
        "embed_html": (
            f'<a href="{escape(page_url)}"><img src="{escape(image_url)}" alt="{escape(alt)}"></a>'
        ),
    }
