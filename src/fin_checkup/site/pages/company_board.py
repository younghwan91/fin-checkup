"""회사 페이지 보드 — 질문 패널 5개·타일·상세(`site/board.py`)와 맨 위 T8 한 줄·범례."""

from __future__ import annotations

from typing import Any

from fin_checkup.explain.sectors import peer_group_info
from fin_checkup.metrics.sector import SPLIT_PEER_GROUPS
from fin_checkup.metrics.signals import SIGNAL_ORDER, Signal
from fin_checkup.presentation import PRIMARY_SIGNALS, company_headline
from fin_checkup.site.board import BoardInputs, board
from fin_checkup.site.context import CompanyEntry, Site
from fin_checkup.site.groups import market_distributions, peer_group_of
from fin_checkup.site.registry import company_context
from fin_checkup.site.view import SignalView

#: 범례 줄 — 여섯 상태 모두, 0 개여도.
LEGEND = tuple(SignalView.of(s) for s in SIGNAL_ORDER)

_RED_MEMO: tuple[Site, dict[str, tuple[int, int]]] | None = None


def market_red(site: Site) -> dict[str, tuple[int, int]]:
    """지표마다 (🔴 곳 수, 판정된 곳 수) — `/market/` 과 같은 수. 분모는 판정된 회사(🟢🟡🔴)뿐이다(PLAN §3).

    빌드(같은 Site) 한 번에 한 번만 센다.

    Args:
        site: 빌드 중인 사이트.

    Returns:
        지표 key → (🔴, 판정된 곳).
    """
    global _RED_MEMO
    if _RED_MEMO is not None and _RED_MEMO[0] is site:
        return _RED_MEMO[1]
    out: dict[str, tuple[int, int]] = {}
    for key, dist in market_distributions(site).items():
        counts = {s.signal: s.count for s in dist.signals}
        out[key] = (counts.get(Signal.RED, 0), sum(counts.get(s, 0) for s in PRIMARY_SIGNALS))
    _RED_MEMO = (site, out)
    return out


@company_context("board")
def board_context(entry: CompanyEntry, site: Site) -> dict[str, Any]:
    """보드 값 — 업종 값 목록은 빌드가 한 번 읽은 것(`site.peer_values`)에서 이 회사 몫만 자른다.

    Args:
        entry: 페이지를 만들 회사.
        site: 빌드 중인 사이트.

    Returns:
        `board`·`company_headline_text`·`legend` 키.
    """
    data = entry.checkup
    code = peer_group_of(entry)
    group = peer_group_info(code).name if code and code not in SPLIT_PEER_GROUPS else ""
    inputs = BoardInputs(
        peer_values=site.peer_values.for_company(data) if site.peer_values is not None else {},
        market_red=market_red(site),
        peer_group=group,
    )
    return {
        "board": board(data, inputs),
        "company_headline_text": company_headline(data.result),
        "legend": LEGEND,
    }
