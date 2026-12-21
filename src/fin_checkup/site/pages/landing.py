"""첫 화면 `/` — 도구 그 자체(viz R4, `radical2/REPORT.md` §2).

순서: h1 + 검색 → 한 줄(DART 공시·추천·줄 세우기·점수 없음) → 고정 예시 회사(삼성전자)의 실제 보드와
읽는 법 주석 ①~⑤, 영업이익률 상세를 펼쳐 둠 → "같은 칸, 두 해" → 문 3개 → 이번 주(시장 전체 공시·
데이터 기준일) → 면책.

예시는 `site/home_example.py` 가 회사 페이지 보드를 그대로 만들어 넘긴다. 순위·인기 목록을 만들지 않는다.
"""

from __future__ import annotations

from collections.abc import Iterator

from fin_checkup.metrics.engine import METRIC_DEFS
from fin_checkup.site.context import Site
from fin_checkup.site.home_example import home_example
from fin_checkup.site.pages.disclosures import market_disclosures
from fin_checkup.site.registry import Output, page


@page("landing")
def landing_page(site: Site) -> Iterator[Output]:
    """첫 화면 `/` 을 만든다.

    Args:
        site: 빌드 중인 사이트.

    Yields:
        `index.html` 하나.

    Raises:
        ExampleMissing: 예시 회사는 있는데 예시 데이터가 모자랄 때 (`home_example`).
    """
    example = home_example(site)
    yield site.render(
        "index.html",
        "index.html",
        market_disclosures=market_disclosures(site),
        example=example,
        metric_count=len(METRIC_DEFS),
        **(example.context if example is not None else {}),
    )
