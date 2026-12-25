"""화면 공통 표시 규칙 — Streamlit 과 정적 사이트가 같은 문장을 쓴다."""

from __future__ import annotations

import pytest
from hub_seed import HLB, KB, SAMSUNG, seed_site_cache

from fin_checkup.config import Settings
from fin_checkup.metrics.engine import Category
from fin_checkup.metrics.signals import Signal
from fin_checkup.models import FsDiv
from fin_checkup.presentation import band_text, metrics_by_category, recent_changes, summary_chips
from fin_checkup.service import CheckupService
from fin_checkup.storage import Cache


async def _run(tmp_path, corp):
    with Cache(tmp_path / "p.duckdb") as cache:
        seed_site_cache(cache)
        service = CheckupService(cache, settings=Settings(_env_file=None, dart_api_key=""))
        return await service.run(corp, end_year=2024, allow_fetch=False)


async def test_not_applicable_band_text_points_to_the_alternative(tmp_path):
    data = await _run(tmp_path, KB)
    debt = data.result.by_key("debt_ratio")
    assert debt.signal is Signal.NOT_APPLICABLE
    assert "대신 볼 것" in band_text(debt)
    general = await _run(tmp_path / "s", SAMSUNG)
    assert "절대 기준 없음" in band_text(general.result.by_key("asset_turnover"))


async def test_recent_changes_needs_only_two_years(tmp_path):
    """사업연도 둘이면 급변을 볼 수 있다. 셋을 요구하면 2023·2024 캐시로는 아무도 못 본다."""
    data = await _run(tmp_path, KB)
    window = recent_changes(data)
    assert window is not None and (window.prior_year, window.latest_year) == (2023, 2024)
    assert recent_changes(await _run(tmp_path / "h", HLB)) is None


async def test_recent_changes_judges_the_prior_year_with_the_same_sector(tmp_path):
    data = await _run(tmp_path, KB)
    keys = {c.key for c in recent_changes(data).changes}
    assert not keys & {"debt_ratio", "current_ratio", "equity_ratio"}


async def test_chips_always_show_primary_and_only_present_secondary(tmp_path):
    data = await _run(tmp_path, SAMSUNG)
    shown = [s for s, _ in summary_chips(data.result)]
    assert shown[:3] == [Signal.RED, Signal.YELLOW, Signal.GREEN]
    assert Signal.NOT_APPLICABLE not in shown or data.result.counts[Signal.NOT_APPLICABLE]


async def test_metrics_are_grouped_and_worst_first(tmp_path):
    from fin_checkup.metrics.signals import SEVERITY

    data = await _run(tmp_path, SAMSUNG)
    for _category, metrics in metrics_by_category(data.result):
        severities = [SEVERITY[m.signal] for m in metrics]
        assert severities == sorted(severities, reverse=True)


def test_band_text_without_a_caution_band_does_not_invent_one():
    # 영업활동현금흐름·FCF 는 good == warn == 0 — 🟡 구간이 없다.
    # "주의 0 이상" 이라고 쓰면 있는 것처럼 읽힌다.
    from fin_checkup.metrics.engine import Category, Metric
    from fin_checkup.metrics.signals import Band, Signal

    def metric(band):
        return Metric(
            key="fcf", label="잉여현금흐름", category=Category.EARNINGS_QUALITY, value=1.0, unit="money",
            description="", formula="", band=band, signal=Signal.GREEN,
        )

    up = band_text(metric(Band(good=0, warn=0)))
    assert "주의" not in up.replace("주의 구간 없음", "")
    assert up == "정상 0 이상 · 그 미만은 위험 (주의 구간 없음)"
    down = band_text(metric(Band(good=5, warn=5, higher_is_better=False)))
    assert down == "정상 5 이하 · 그 초과는 위험 (주의 구간 없음)"
    normal = band_text(metric(Band(good=7, warn=0)))
    assert normal == "정상 7 이상 · 주의 0 이상 · 그 미만은 위험"


async def test_recent_changes_use_the_same_prior_year_as_the_yearly_comparison(tmp_path):
    """급변과 '작년 대비' 가 같은 작년을 봐야 한다. 작년 보고서의 당기 값을 쓰면 재작성·연결 전환이 있던
    회사에서 한쪽은 '내려갔다', 다른 쪽은 '좋아진 쪽' 이라고 말한다."""
    data = await _run(tmp_path, SAMSUNG)
    latest = data.history[-1]
    restated = latest.model_copy(update={"bsns_year": 2023, "comparative": None, "net_income": 1.0})
    data.history[-1] = latest.model_copy(update={"comparative": restated})
    assert latest.net_income and latest.net_income > 0
    assert "net_margin" not in {c.key for c in recent_changes(data).changes}, "거의 0 에서 올랐다"

    better = restated.model_copy(update={"net_income": latest.net_income * 3})
    data.history[-1] = latest.model_copy(update={"comparative": better})
    change = next(c for c in recent_changes(data).changes if c.key == "net_margin")
    assert change.prior_value == pytest.approx(change.current_value * 3)


async def test_recent_changes_drop_growth_when_consolidation_changed(tmp_path):
    data = await _run(tmp_path, SAMSUNG)
    growth = {m.key for m in data.result.by_category(Category.GROWTH)}
    data.history[-1] = data.history[-1].model_copy(update={"fs_div": FsDiv.OFS})
    assert not growth & {c.key for c in recent_changes(data).changes}


def test_a_zero_denominator_is_not_blamed_on_the_sector():
    from fin_checkup.metrics.engine import checkup
    from fin_checkup.models import Financials, FsDiv, ReportCode
    from fin_checkup.presentation import band_short, band_text

    fin = Financials(
        corp_code="1", bsns_year=2025, reprt_code=ReportCode.ANNUAL, fs_div=FsDiv.CFS,
        revenue=1000.0, cost_of_sales=500.0, inventories=0.0,
    )
    m = checkup(fin).by_key("inventory_turnover")
    assert m.signal.value == "not_applicable" and "0 으로 공시" in m.note
    assert "업종에는" not in band_text(m) and "업종엔" not in band_short(m)
