"""이상값 가드 — 전년 대비 10³·10⁶ 배 점프, 연도별 통화 전환, 6개월 결산 기간.

(주)소프트센 2022 사업보고서는 당기·전기 열을 모두 ×10⁶ 으로 적었다(매출액 73,373.1조원). 다음 해 보고서와의
1,000배 대조(`unit_suspects`)는 ×10⁶ 을 모른다. 같은 보고서 안의 비율은 그대로라 ⚫ 로 지우지 않고
"단위 확인 필요" 비고만 단다 — 값은 공시 그대로 둔다.
"""

from __future__ import annotations

from datetime import date

import pytest

from fin_checkup.metrics.engine import MONEY, Category, checkup
from fin_checkup.metrics.signals import Signal
from fin_checkup.metrics.units import (
    PRIOR_UNIT_CHECK_NOTE,
    UNIT_CHECK_MARKER,
    mark_unit_suspects,
    scale_jump,
    unit_checks,
)
from fin_checkup.models import Financials, FsDiv, ReportCode

TRUE = {2021: 101.7e9, 2022: 122.1e9, 2023: 102.6e9, 2024: 96.9e9, 2025: 93.4e9}


def report(
    year: int, scale: float = 1.0, with_prior_column: bool = True, currency: str = "KRW"
) -> Financials:
    """그해 사업보고서. scale 은 그 보고서가 당기·전기 열을 함께 잘못 적은 배수."""

    def values(y: int) -> dict:
        assets = TRUE[y] * scale
        return dict(
            total_assets=assets,
            total_equity=assets * 0.65,
            total_liabilities=assets * 0.35,
            revenue=assets * 0.6,
            operating_income=assets * 0.02,
            net_income=assets * 0.01,
            operating_cash_flow=assets * 0.03,
            capex=assets * 0.01,
        )

    base = dict(reprt_code=ReportCode.ANNUAL, fs_div=FsDiv.CFS, corp_code="00204226", currency=currency)
    comparative = None
    if with_prior_column and year - 1 in TRUE:
        comparative = Financials(bsns_year=year - 1, **base, **values(year - 1))
    return Financials(bsns_year=year, **base, **values(year), comparative=comparative)


def reports(**scales: float) -> dict[int, Financials]:
    return {y: report(y, scales.get(f"y{y}", 1.0)) for y in TRUE}


# ── 전년 대비 점프 ────────────────────────────────────────────────


@pytest.mark.parametrize("scale", [1e3, 1e6, 1e-3, 1e-6])
def test_jump_of_a_thousand_or_a_million_is_caught(scale):
    assert scale_jump(report(2021), report(2022, scale)) == scale


def test_ordinary_growth_and_restatement_are_not_jumps():
    assert scale_jump(report(2021), report(2022)) is None
    grown = report(2022).model_copy(update={"total_assets": TRUE[2022] * 900})
    assert scale_jump(report(2021), grown) is None, "기준 계정 하나만 뛰면 사업이 바뀐 것일 수 있다"


def test_different_currency_is_not_a_unit_jump():
    """두산밥캣 2022 KRW → 2023 USD — 자산이 약 1/1,267 이지만 단위 오류가 아니라 통화가 바뀐 것이다."""
    usd = report(2022, scale=1e-3, currency="USD")
    assert scale_jump(report(2021), usd) is None


def test_softsen_2022_is_noted_and_its_neighbours_are_not():
    """2022 만 ×10⁶ — 2023 은 2022 가 아니라 마지막 멀쩡한 해(2021)와 견준다."""
    found = unit_checks(reports(y2022=1e6))
    assert list(found) == [2022]
    assert "1,000,000배" in found[2022] and UNIT_CHECK_MARKER in found[2022]


def test_pair_check_keeps_the_thousandfold_year_and_jump_does_not_double_mark():
    """대산에프앤비형(×1000, 앞뒤 보고서로 가를 수 있음)은 기존대로 ⚫ — 점프 비고를 겹쳐 달지 않는다."""
    marked = mark_unit_suspects(reports(y2023=1000.0))
    assert marked[2023].unit_suspect and not marked[2023].unit_check
    assert not any(f.unit_check for f in marked.values())


def test_latest_year_without_prior_column_is_noted_not_blanked():
    """최신 해가 ×1000 인데 전기 열이 없으면 앞뒤 보고서로 가를 수 없다 — 점프 비고만 단다."""
    by_year = {**reports(), 2025: report(2025, 1000.0, with_prior_column=False)}
    marked = mark_unit_suspects(by_year)
    assert not marked[2025].unit_suspect
    assert "1,000배" in marked[2025].unit_check


def test_gap_year_resets_the_comparison():
    by_year = {y: r for y, r in reports(y2023=1e6).items() if y != 2022}
    assert 2023 not in unit_checks(by_year), "2021 과 2023 은 이어진 해가 아니다"


# ── 엔진: ⚫ 가 아니라 비고 ────────────────────────────────────────


def test_noted_year_keeps_values_and_signals_and_notes_money_metrics():
    marked = mark_unit_suspects(reports(y2022=1e6))
    result = checkup(marked[2022], marked[2021])
    plain = checkup(report(2022), report(2021))
    for got, want in zip(result.metrics, plain.metrics, strict=True):
        assert got.signal is want.signal, "판정은 그대로 — ⚫ 로 바꾸지 않는다"
        if got.unit == MONEY:
            assert got.value == pytest.approx(want.value * 1e6), "값은 공시 그대로(고쳐 쓰지 않는다)"
            assert UNIT_CHECK_MARKER in got.note
        else:
            assert got.value == pytest.approx(want.value), "같은 보고서 안의 비율은 단위와 무관하다"
            assert UNIT_CHECK_MARKER not in (got.note or "")
    assert marked[2022].revenue == pytest.approx(TRUE[2022] * 0.6 * 1e6)


def test_growth_across_a_jump_without_prior_column_is_noted():
    marked = mark_unit_suspects({**reports(y2022=1e6), 2023: report(2023, with_prior_column=False)})
    result = checkup(marked[2023], marked[2022])
    for m in result.metrics:
        if m.category is Category.GROWTH and m.value is not None:
            assert m.note == PRIOR_UNIT_CHECK_NOTE or PRIOR_UNIT_CHECK_NOTE in m.note
    assert result.by_key("revenue_growth").signal is not Signal.UNKNOWN


def test_growth_with_its_own_prior_column_is_not_noted():
    marked = mark_unit_suspects(reports(y2022=1e6))
    growth = checkup(marked[2023], marked[2022]).by_key("revenue_growth")
    assert UNIT_CHECK_MARKER not in (growth.note or "")


# ── 추이: 점프한 해·다른 통화의 해는 같은 축에 그리지 않는다 ──────────


def _checkup_data(history: list[Financials]):
    from fin_checkup.models import CorpCode
    from fin_checkup.service import Checkup

    latest = history[-1]
    return Checkup(
        company=None,
        corp=CorpCode(corp_code=latest.corp_code, corp_name="테스트", stock_code="032680"),
        result=checkup(latest, history[-2] if len(history) > 1 else None),
        red_flags=[],
        history=history,
    )


def test_trend_takes_the_jump_year_off_the_axis_but_keeps_the_reported_text():
    from fin_checkup.site.charts import Gap, amount_strip, trend_series

    marked = mark_unit_suspects(reports(y2022=1e6))
    data = _checkup_data([marked[y] for y in sorted(marked)])
    revenue = next(s for s in trend_series(data) if s.key == "revenue")
    points = {p.year: p for p in revenue.points}
    assert points[2022].gap is Gap.UNIT_CHECK and points[2022].value is None
    assert "73,260" in points[2022].text and "단위 확인" in points[2022].text
    assert points[2021].restated is None, "×10⁶ 보고서의 전기 열은 재작성이 아니다"
    assert revenue.has_unit_check
    svg = next(row for row in amount_strip(data) if row.key == "revenue").svg
    assert svg.count("fc-amt-gap") >= 1 and "단위 확인" in svg, "×10⁶ 해는 막대 대신 빈 칸과 이유"
    margin = next(s for s in trend_series(data) if s.key == "operating_margin")
    assert {p.year: p.gap for p in margin.points}[2022] is None, "비율 추이는 그대로 그린다"


def test_trend_does_not_label_old_currency_amounts_with_the_new_currency():
    """두산밥캣: 2021~2022 KRW, 2023~ USD. 옛 해 금액에 달러 기호를 붙이지 않는다."""
    from fin_checkup.site.charts import Gap, trend_series

    history = [report(y, currency="KRW") for y in (2021, 2022)] + [
        report(y, scale=1 / 1300, currency="USD") for y in (2023, 2024, 2025)
    ]
    data = _checkup_data(history)
    revenue = next(s for s in trend_series(data) if s.key == "revenue")
    points = {p.year: p for p in revenue.points}
    assert points[2022].gap is Gap.OTHER_CURRENCY and points[2022].value is None
    assert "원" in points[2022].text and "$" not in points[2022].text
    assert points[2023].gap is None and "$" in points[2023].text
    assert revenue.has_other_currency


# ── 6개월 결산 ────────────────────────────────────────────────────


def _quarter(code: ReportCode, prior_end: date | None, end: date):
    from fin_checkup.quarter import LatestQuarter

    return LatestQuarter(
        corp_code="1",
        bsns_year=end.year,
        reprt_code=code,
        fs_div="OFS",
        rcept_no="",
        period_end=end,
        prior_year_end=prior_end,
        currency="KRW",
        flows=(),
        stocks=(),
    )


def test_half_year_report_three_months_after_year_end_means_a_six_month_fiscal_period():
    """이리츠코크렙: 2026 반기보고서 기준일 2026-09-30, 직전 사업연도 말 2026-06-30 — 결산이 6개월이다."""
    from fin_checkup.quarter import annual_period_months

    assert annual_period_months(_quarter(ReportCode.HALF, date(2026, 6, 30), date(2026, 9, 30))) == 6
    assert annual_period_months(_quarter(ReportCode.HALF, date(2025, 12, 31), date(2026, 6, 30))) == 12
    assert annual_period_months(_quarter(ReportCode.Q3, date(2025, 12, 31), date(2026, 9, 30))) == 12
    assert annual_period_months(_quarter(ReportCode.HALF, None, date(2026, 6, 30))) is None
    assert annual_period_months(None) is None


@pytest.fixture
async def six_month_site(tmp_path):
    """HLB 를 6개월 결산으로: 2025 반기보고서 기준일 2025-09-30, 직전 사업연도 말 2025-06-30."""
    from hub_seed import HLB, seed_site_cache

    from fin_checkup.quarter import KeyAccountRow
    from fin_checkup.site.build import build_site
    from fin_checkup.storage import Cache

    def row(name: str, sj: str, now: float, before: float, order: int) -> KeyAccountRow:
        bs = sj == "BS"
        return KeyAccountRow(
            corp_code=HLB.corp_code,
            bsns_year=2025,
            reprt_code=ReportCode.HALF.value,
            fs_div="OFS",
            sj_div=sj,
            account_nm=name,
            ord=order,
            thstrm_dt="2025.09.30 현재" if bs else "2025.07.01 ~ 2025.09.30",
            thstrm_amount=now,
            frmtrm_dt="2025.06.30 현재" if bs else "2024.07.01 ~ 2024.09.30",
            frmtrm_amount=before,
            currency="KRW",
            rcept_no="20251114000001",
        )

    with Cache(tmp_path / "six.duckdb") as cache:
        seed_site_cache(cache)
        cache.save_key_accounts(
            [
                row("자산총계", "BS", 900.0, 880.0, 1),
                row("부채총계", "BS", 500.0, 490.0, 2),
                row("자본총계", "BS", 400.0, 390.0, 3),
                row("매출액", "IS", 30.0, 28.0, 4),
            ]
        )
        target = tmp_path / "out"
        await build_site(cache, target, 2024, built_on=date(2026, 11, 21))
    return target


def test_six_month_fiscal_period_is_labelled_on_the_page_and_in_json(six_month_site):
    import html
    import json

    from hub_seed import HLB, SAMSUNG

    from fin_checkup.site.guard import check_site

    page = html.unescape((six_month_site / "c" / HLB.stock_code / "index.html").read_text(encoding="utf-8"))
    assert "(회계기간 6개월)" in page and "6개월 값" in page
    other = html.unescape(
        (six_month_site / "c" / SAMSUNG.stock_code / "index.html").read_text(encoding="utf-8")
    )
    assert "회계기간 6개월" not in other
    doc = json.loads((six_month_site / "api" / "c" / f"{HLB.stock_code}.json").read_text(encoding="utf-8"))
    assert doc["report"]["period_months"] == 6
    samsung = json.loads(
        (six_month_site / "api" / "c" / f"{SAMSUNG.stock_code}.json").read_text(encoding="utf-8")
    )
    assert samsung["report"]["period_months"] is None
    assert check_site(six_month_site) == []
