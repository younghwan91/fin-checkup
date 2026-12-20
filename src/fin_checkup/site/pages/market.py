"""시장 전체 분포 `/market/` — 지표마다 전 상장사의 분포와 신호 비율.

모집단은 업종 페이지와 같이 기준 사업연도 숫자로 페이지가 생기는 회사(`site.current_companies`), 계산도 같은
`site.groups.distribution` 이다 (⚫·⊘·비원화 금액은 분포에서 빼고 이유별로 센다). 신호 비율은 회사마다
**자기 업종 기준**으로 판정된 결과를 센 것이라, 경계값을 기준(일반·금융업·부동산업)마다 한 줄씩 적는다.

같은 분포에서 시장 집계 이력 `api/market/history.json` 의 오늘 줄도 만든다(`site/history.py`) — 화면 숫자와
이력 숫자가 따로 계산되지 않게 한 빌더에서 낸다.

회사 이름은 싣지 않는다 — 시장 전체 페이지에 회사 목록이 붙으면 "값 좋은 회사 모음" 이 되기 쉽다.
"""

from __future__ import annotations

from collections.abc import Iterator

from fin_checkup.metrics.peers import MIN_PEERS
from fin_checkup.metrics.signals import SIGNAL_ORDER
from fin_checkup.site.buildinfo import git_sha
from fin_checkup.site.charts import signal_overview_svg
from fin_checkup.site.context import Site
from fin_checkup.site.history import HISTORY_PATH, append_row, dump, history_row
from fin_checkup.site.images.market import MARKET_OG_PATH
from fin_checkup.site.pages.sector import member_sectors, metric_blocks
from fin_checkup.site.registry import Output, page
from fin_checkup.site.view import SignalView

PATH = "market/index.html"


@page("market")
def market_page(site: Site) -> Iterator[Output]:
    """시장 전체 분포 페이지 `/market/` 과, 같은 분포로 시장 집계 이력을 만든다.

    Args:
        site: 빌드 중인 사이트.

    Yields:
        `market/index.html` 과 `api/market/history.json`.
    """
    sectors = member_sectors(site.current_companies)
    blocks = metric_blocks(site.current_companies, sectors)
    overview = signal_overview_svg(
        [
            (
                b.dist.key,
                b.dist.spec.label,
                [(s.signal.value, s.signal.label, s.count) for s in b.dist.signals],
            )
            for b in blocks
        ],
        "market-overview",
    )
    yield site.render(
        "market/index.html",
        PATH,
        total=len(site.current_companies),
        sectors=sectors,
        blocks=blocks,
        signal_overview=overview,
        legend=[SignalView.of(s) for s in SIGNAL_ORDER],
        min_peers=MIN_PEERS,
        og_image=site.image_url(MARKET_OG_PATH),
    )
    row = history_row(site, [b.dist for b in blocks], git_sha())
    yield Output(HISTORY_PATH, dump(append_row(site.market_history, row)))
