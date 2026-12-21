"""첫 화면의 예시 — 고정 회사(삼성전자 005930) 하나의 실제 보드, 읽는 법 주석 ①~⑤, "같은 칸, 두 해" (viz R4).

`radical2/REPORT.md` §2: 홈은 소개 대신 도구 그 자체다. 회사 페이지 보드(`site/board.py`,
`company/_board.html`)를 그대로 쓰고 — 고쳐 만든 사본이 아니다 — 타일 링크만 그 회사 페이지의
같은 지표로 돌린다.

고정한 것은 회사 코드 하나(`EXAMPLE_CODE`)와 어떤 칸을 펼칠지(`FOCUS_KEY`)·어떤 칸을 두 해로 놓을지
(`PAIR_KEYS`)뿐이다. 주석 글의 숫자(연도·값·경계값·업종 곳 수·가운데 50%·5년 범위)는 모두
이번 빌드 데이터에서 만든다.
손으로 쓴 숫자는 낡는다(PLAN §1-2).

예시 회사는 색·값·규모로 고르지 않는다 — 화면에는 "예시 회사는 고정: 삼성전자" 만 적는다(PLAN "2차 시안 결정":
"매출액이 가장 큰 회사" 같은 크기·순위 말을 쓰지 않는다).

데이터가 모자라면 조용히 빈칸을 그리지 않고 `ExampleMissing` 을 던진다 — 그 회사가 이번 빌드에 아예 없을 때만
(작은 시험 빌드) None 이고, 그때도 실제 빌드에서는 가드(`guard.check_home_example`)가 막는다.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from typing import Any

from fin_checkup.format import format_value
from fin_checkup.metrics.engine import checkup
from fin_checkup.metrics.peers import PeerScope
from fin_checkup.metrics.signals import SIGNAL_ORDER, Signal
from fin_checkup.presentation import band_marks, band_text, short_label, value_text
from fin_checkup.site.board import Detail, Panel, Tile, tile_for
from fin_checkup.site.context import CompanyEntry, Site
from fin_checkup.site.view import SignalView

#: 예시 회사 — 고정. 화면에 이름과 함께 "고정" 이라고 밝힌다.
EXAMPLE_CODE = "005930"
#: 주석을 달고 상세를 펼쳐 두는 칸.
FOCUS_KEY = "operating_margin"
#: "같은 칸, 두 해" 로 놓는 칸 — 🟡·🔴 가 나올 수 있는 칸을 둘(값으로 고른 것이 아니라 칸을 고정).
PAIR_KEYS = ("operating_margin", "operating_income_growth")
#: 두 해 중 앞 해 = 최근 사업연도에서 이만큼 앞.
PAIR_GAP = 2
#: 주석 번호.
NUMS = ("①", "②", "③", "④", "⑤")


class ExampleMissing(RuntimeError):
    """예시 회사는 있는데 예시에 쓸 데이터(펼칠 칸·두 해 칸·작년 이전 재무)가 없다 — 빈칸을 그리지 않는다."""


@dataclass(frozen=True)
class Note:
    """"이 칸 읽는 법" 한 줄 — 번호, 굵은 머리말, 데이터로 만든 설명."""

    num: str
    title: str
    text: str
    #: 여섯 상태 범례·화살표 뜻을 이 줄 아래에 붙일지(③ 모양·색).
    legend: bool = False


@dataclass(frozen=True)
class TilePair:
    """같은 칸 두 해 — 앞 해 타일 → 최근 해 타일. 경계는 같은 업종 기준 그대로다."""

    key: str
    label: str
    before_year: int
    before: Tile
    after_year: int
    after: Tile


@dataclass(frozen=True)
class HomeExample:
    """첫 화면 예시 한 벌."""

    entry: CompanyEntry
    year: int
    #: 회사 페이지와 같은 보드 — 타일 링크만 회사 페이지로.
    board: tuple[Panel, ...]
    #: 펼쳐 둘 칸 key (`company/_board.html` 의 `board_open`).
    focus_key: str
    focus: Detail
    #: 타일 위 번호 — {"val": "①", "th": "②", "sig": "③"}.
    tile_notes: dict[str, str]
    #: 상세 그림 위 번호 — {"ruler": "④", "spark": "⑤"} (그림이 없으면 그 번호는 없다).
    detail_notes: dict[str, str]
    notes: tuple[Note, ...]
    legend: tuple[SignalView, ...]
    #: 화살표 뜻 한 줄 — "7%↑ = 7% 이상" 꼴(펼친 칸의 첫 경계로).
    arrow_text: str
    pairs: tuple[TilePair, ...]
    #: 회사 페이지가 쓰는 나머지 값(`metric_dist`) — 상세의 분포 링크.
    context: dict[str, Any]


def find_entry(site: Site) -> CompanyEntry | None:
    """예시 회사 — 기준 사업연도 숫자로 그린 회사 중 `EXAMPLE_CODE`.

    Args:
        site: 빌드 공유 상태.

    Returns:
        회사. 이번 빌드에 없으면 None.
    """
    return next((e for e in site.current_companies if e.stock_code == EXAMPLE_CODE), None)


def _link(entry: CompanyEntry, tile: Tile) -> Tile:
    """타일 링크를 회사 페이지의 같은 칸으로 — 첫 화면은 사이트 맨 위라 `./c/<code>/#m-<key>`.

    Args:
        entry: 예시 회사.
        tile: 회사 페이지 보드의 타일(`#m-<key>`).

    Returns:
        링크만 바꾼 타일.
    """
    return dataclasses.replace(tile, href=f"./{entry.path}{tile.href}")


def _arrow_text(marks: tuple[str, ...]) -> str:
    """화살표 뜻 — 경계 숫자 하나를 풀어 쓴다("정상 7%↑" → "7%↑ = 7% 이상").

    Args:
        marks: 펼친 칸의 경계 숫자(`band_marks`).

    Returns:
        한 줄. 경계가 없으면 화살표 일반 뜻.
    """
    for mark in marks:
        number = mark.split(" ", 1)[-1]
        if number.endswith("↑"):
            return f"{number} = {number[:-1]} 이상"
        if number.endswith("↓"):
            return f"{number} = {number[:-1]} 이하"
    return "↑ = 이상 · ↓ = 이하"


def _pairs(entry: CompanyEntry, year: int) -> tuple[TilePair, ...]:
    """같은 칸 두 해 — 앞 해는 그해 재무 + 그 전해 재무로 엔진을 다시 돌린다(`zone_spark_years` 와 같은 판정).

    Args:
        entry: 예시 회사.
        year: 최근 사업연도.

    Returns:
        `PAIR_KEYS` 순서의 쌍.

    Raises:
        ExampleMissing: 앞 해 재무가 없거나 칸이 없을 때.
    """
    data = entry.checkup
    by_year = {f.bsns_year: f for f in data.history}
    before_year = year - PAIR_GAP
    if before_year not in by_year:
        raise ExampleMissing(
            f"{EXAMPLE_CODE}: {before_year} 사업연도 재무가 없다 — '같은 칸, 두 해' 를 그릴 수 없다"
        )
    result = data.result
    before = checkup(by_year[before_year], by_year.get(before_year - 1), sector=result.sector)
    out = []
    for key in PAIR_KEYS:
        old, new = before.by_key(key), result.by_key(key)
        if old is None or new is None:
            raise ExampleMissing(f"{EXAMPLE_CODE}: '{key}' 칸이 없다")
        href = f"#m-{key}"
        out.append(
            TilePair(
                key,
                short_label(new),
                before_year,
                _link(entry, tile_for(old, result.currency, href)),
                year,
                _link(entry, tile_for(new, result.currency, href)),
            )
        )
    return tuple(out)


def _notes(
    entry: CompanyEntry, focus: Detail, year: int, spark_years: tuple[int, int] | None
) -> tuple[Note, ...]:
    """"이 칸 읽는 법" ①~⑤ — 숫자는 모두 이 빌드 데이터에서.

    Args:
        entry: 예시 회사.
        focus: 펼친 칸 상세.
        year: 최근 사업연도.
        spark_years: 5년 선의 (첫 해, 끝 해). 그림이 없으면 None.

    Returns:
        주석 줄.
    """
    data = entry.checkup
    metric = data.result.by_key(FOCUS_KEY)
    assert metric is not None  # home_example 이 먼저 확인한다
    currency = data.result.currency
    label = short_label(metric)
    value = value_text(metric, currency)
    notes = [
        Note(NUMS[0], "값", f"{year} 사업연도 {label} {value} — 사업보고서 숫자로 계산."),
        Note(NUMS[1], "경계값", f"{band_text(metric)} 판정한 칸마다 경계 숫자를 그대로 적습니다."),
        Note(NUMS[2], "모양·색", "값이 경계의 어느 쪽인지. 색을 못 봐도 모양으로 구분합니다.", legend=True),
    ]
    stat = data.peers.get(FOCUS_KEY)
    if focus.ruler is not None:
        if stat is not None and stat.q1 is not None and stat.q3 is not None:
            who = "전체 상장사" if stat.scope is PeerScope.MARKET else "같은 업종"
            low = format_value(stat.q1, metric.unit, currency)
            high = format_value(stat.q3, metric.unit, currency)
            text = (
                f"펼친 칸의 자에 {who} {stat.sample_size:,}곳의 가운데 50%({low} ~ {high})를 "
                "이 회사 값과 함께 놓았습니다."
            )
        else:
            text = (
                "펼친 칸의 자에 이 회사 값을 경계값과 함께 놓았습니다. "
                "비교할 회사가 적으면 업종 띠는 그리지 않습니다."
            )
        notes.append(Note(NUMS[3], "업종 비교", text))
    if spark_years is not None:
        notes.append(Note(NUMS[4], "5년", f"{spark_years[0]}~{spark_years[1]} 값과 그해의 모양."))
    return tuple(notes)


def home_example(site: Site) -> HomeExample | None:
    """첫 화면 예시를 만든다.

    Args:
        site: 빌드 공유 상태.

    Returns:
        예시. 예시 회사가 이번 빌드에 없으면 None(작은 시험 빌드).

    Raises:
        ExampleMissing: 회사는 있는데 펼칠 칸·두 해 칸·앞 해 재무가 없을 때.
    """
    entry = find_entry(site)
    if entry is None:
        return None
    # 회사 페이지 보드를 만드는 바로 그 함수 — 같은 입력(업종 값·시장 🔴 수·업종 이름)으로.
    from fin_checkup.site.charts import zone_spark_years
    from fin_checkup.site.pages.company_board import board_context
    from fin_checkup.site.pages.metric import company_metric_dist

    data = entry.checkup
    year = data.history[-1].bsns_year
    metric = data.result.by_key(FOCUS_KEY)
    if metric is None or metric.signal in (Signal.UNKNOWN, Signal.NOT_APPLICABLE):
        raise ExampleMissing(f"{EXAMPLE_CODE}: '{FOCUS_KEY}' 를 판정하지 않았다 — 주석을 달 칸이 없다")
    panels = board_context(entry, site)["board"]
    board = tuple(
        dataclasses.replace(p, tiles=tuple(_link(entry, t) for t in p.tiles)) for p in panels
    )
    focus = next((d for p in board for d in p.details if d.key == FOCUS_KEY), None)
    if focus is None:
        raise ExampleMissing(f"{EXAMPLE_CODE}: 보드에 '{FOCUS_KEY}' 상세가 없다")
    cells = [c.year for c in zone_spark_years(data).get(FOCUS_KEY, ()) if c.value is not None]
    span = (min(cells), max(cells)) if focus.spark is not None and cells else None
    detail_notes = {}
    if focus.ruler is not None:
        detail_notes["ruler"] = NUMS[3]
    if span is not None:
        detail_notes["spark"] = NUMS[4]
    return HomeExample(
        entry=entry,
        year=year,
        board=board,
        focus_key=FOCUS_KEY,
        focus=focus,
        tile_notes={"val": NUMS[0], "th": NUMS[1], "sig": NUMS[2]},
        detail_notes=detail_notes,
        notes=_notes(entry, focus, year, span),
        legend=tuple(SignalView.of(s) for s in SIGNAL_ORDER),
        arrow_text=_arrow_text(band_marks(metric, data.result.currency)),
        pairs=_pairs(entry, year),
        context=company_metric_dist(entry, site),
    )
