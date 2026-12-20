from __future__ import annotations

import re

from fin_checkup.metrics.redflags import detect_red_flags
from fin_checkup.models import Financials, FsDiv, Market, ReportCode


def fin(year: int, **kwargs) -> Financials:
    return Financials(
        corp_code="00126380", bsns_year=year,
        reprt_code=ReportCode.ANNUAL, fs_div=FsDiv.CFS, **kwargs
    )


def keys(flags) -> set[str]:
    return {f.key for f in flags}


def test_no_history_no_flags():
    assert detect_red_flags([]) == []


def test_healthy_company_has_no_flags():
    history = [
        fin(y, total_equity=1000, capital_stock=500, operating_income=100,
            net_income=80, operating_cash_flow=120, interest_expense=10)
        for y in (2022, 2023, 2024)
    ]
    assert detect_red_flags(history) == []


def test_full_capital_impairment():
    flags = detect_red_flags([fin(2024, total_equity=-100, capital_stock=500)])
    assert "full_capital_impairment" in keys(flags)


def test_partial_capital_impairment_over_50pct():
    # 자본금 1000, 자기자본 400 → 잠식률 60%
    flags = detect_red_flags([fin(2024, total_equity=400, capital_stock=1000)])
    assert "partial_capital_impairment" in keys(flags)


def test_no_impairment_flag_when_equity_exceeds_capital():
    flags = detect_red_flags([fin(2024, total_equity=1500, capital_stock=1000)])
    assert not keys(flags) & {"full_capital_impairment", "partial_capital_impairment"}


def test_impairment_is_silent_without_capital_stock():
    # 자본금을 못 찾으면 잠식률을 추정하지 않는다.
    flags = detect_red_flags([fin(2024, total_equity=400)])
    assert "partial_capital_impairment" not in keys(flags)


def test_impairment_uses_equity_excluding_noncontrolling_interest():
    """거래소는 연결 기준이면 비지배지분을 뺀 자본으로 잠식을 본다(#45).

    자본총계가 0 이하여도 지배기업 소유주지분이 양수면 자본전액잠식이 아니다. 대신 잠식률은
    그 소유주지분으로 잰다 — (500 − 50) ÷ 500 = 90%.
    """
    flags = {f.key: f for f in detect_red_flags(
        [fin(2024, total_equity=-100, owners_equity=50, capital_stock=500)]
    )}
    assert "full_capital_impairment" not in flags
    assert "90.0%" in flags["partial_capital_impairment"].detail
    assert "비지배지분" in flags["partial_capital_impairment"].detail


def test_full_impairment_when_only_owners_equity_is_negative():
    # 비지배지분이 커서 자본총계는 양수지만 지배기업 소유주지분이 음수인 회사.
    flags = {f.key: f for f in detect_red_flags(
        [fin(2024, total_equity=100, owners_equity=-20, capital_stock=500)]
    )}
    detail = flags["full_capital_impairment"].detail
    assert "지배기업 소유주지분" in detail
    assert "-20" in detail


def test_partial_impairment_measured_on_owners_equity():
    # 자본총계 기준 40% 지만 소유주지분 기준 60% → 신호.
    flags = detect_red_flags([fin(2024, total_equity=600, owners_equity=400, capital_stock=1000)])
    assert "partial_capital_impairment" in keys(flags)


def test_impairment_falls_back_to_total_equity_without_owners_line():
    # 별도재무제표만 내는 회사에는 소유주지분 줄이 없다 — 자본총계가 곧 소유주 몫이다.
    flag = next(
        f for f in detect_red_flags([fin(2024, total_equity=-100, capital_stock=500)])
        if f.key == "full_capital_impairment"
    )
    assert "자기자본" in flag.detail
    assert "비지배지분" not in flag.detail


def test_three_consecutive_operating_losses():
    history = [fin(y, operating_income=-10) for y in (2022, 2023, 2024)]
    flags = detect_red_flags(history)
    assert "consecutive_operating_loss" in keys(flags)


def test_two_losses_are_not_flagged_yet():
    history = [fin(2022, operating_income=50), fin(2023, operating_income=-10),
               fin(2024, operating_income=-10)]
    assert "consecutive_operating_loss" not in keys(detect_red_flags(history))


def test_streak_must_be_trailing():
    # 과거에 3년 연속 적자였어도 최근에 흑자로 돌아섰으면 해당 없음.
    history = [fin(y, operating_income=-10) for y in (2020, 2021, 2022)]
    history.append(fin(2023, operating_income=100))
    assert "consecutive_operating_loss" not in keys(detect_red_flags(history))


def test_profit_without_cash():
    flags = detect_red_flags([fin(2024, net_income=100, operating_cash_flow=-30)])
    assert "profit_without_cash" in keys(flags)


def test_zombie_streak():
    history = [fin(y, operating_income=5, interest_expense=100) for y in (2022, 2023, 2024)]
    assert "zombie_streak" in keys(detect_red_flags(history))


def test_zombie_streak_ignores_debt_free_years():
    history = [fin(y, operating_income=5, interest_expense=0) for y in (2022, 2023, 2024)]
    assert "zombie_streak" not in keys(detect_red_flags(history))


def test_history_order_does_not_matter():
    history = [fin(2024, operating_income=-10), fin(2022, operating_income=-10),
               fin(2023, operating_income=-10)]
    assert "consecutive_operating_loss" in keys(detect_red_flags(history))


def test_flags_state_facts_without_recommendation():
    flags = detect_red_flags([fin(2024, total_equity=-100, capital_stock=500,
                                  net_income=100, operating_cash_flow=-30)])
    assert flags
    for flag in flags:
        text = flag.label + flag.detail + flag.reference
        for word in ("매수", "매도", "추천", "사세요", "파세요"):
            assert word not in text


def test_detail_uses_the_filing_currency():
    """US 경로도 같은 함수를 쓴다. '원'을 박아두면 애플의 순이익이 '96,995,000,000원'으로 나온다."""
    history = [
        fin(2024, currency="USD", total_equity=1000, capital_stock=500, net_income=96_995_000_000,
            operating_cash_flow=-1_000_000),
    ]
    flag = next(f for f in detect_red_flags(history) if f.key == "profit_without_cash")
    assert "원" not in flag.detail
    assert "$" in flag.detail

    krw = [fin(2024, total_equity=-100, capital_stock=500)]
    flag = next(f for f in detect_red_flags(krw) if f.key == "full_capital_impairment")
    assert "원" in flag.detail


def test_zombie_streak_does_not_fire_on_finance_cost_proxy():
    # 금융원가에는 외환손실이 섞인다. 그걸로 '3년 연속 이자도 못 갚음' 을 단정하지 않는다.
    from fin_checkup.models import InterestSource

    history = [
        fin(y, operating_income=5, interest_expense=100,
            interest_expense_source=InterestSource.FINANCE_COSTS)
        for y in (2022, 2023, 2024)
    ]
    assert "zombie_streak" not in keys(detect_red_flags(history))


def test_zombie_streak_does_not_fire_on_net_interest_proxy():
    # 미국 순이자비용(이자비용 − 이자수익)도 대체값이다. 연속 판정을 거기서 멈춘다.
    from fin_checkup.models import InterestSource

    history = [
        fin(y, operating_income=5, interest_expense=100,
            interest_expense_source=InterestSource.NET_INTEREST)
        for y in (2022, 2023, 2024)
    ]
    assert "zombie_streak" not in keys(detect_red_flags(history))


def test_zombie_streak_fires_on_cash_flow_interest_paid():
    from fin_checkup.models import InterestSource

    history = [
        fin(y, operating_income=5, interest_expense=100,
            interest_expense_source=InterestSource.CASH_FLOW)
        for y in (2022, 2023, 2024)
    ]
    assert "zombie_streak" in keys(detect_red_flags(history))


def test_loss_streak_reference_matches_current_kosdaq_rule():
    """코스닥 '4년 연속 영업손실 → 관리종목' 요건은 2022년 말 상장규정 개정으로 없어졌다.

    지금은 최근 5사업연도 연속 영업손실이 투자주의환기종목 지정 사유다 — 코스닥시장 상장규정
    제52조제1항제2호사목(「2025 코스닥시장 공시·상장관리 해설서」). 없어진 규정을 사실처럼 적으면
    신호 하나가 거짓 규제 결과를 말한다.
    """
    history = [fin(y, operating_income=-10) for y in range(2020, 2025)]
    flag = next(
        f for f in detect_red_flags(history, market=Market.KOSDAQ)
        if f.key == "consecutive_operating_loss"
    )
    assert "관리종목" not in flag.reference
    assert "5사업연도 연속 영업손실" in flag.reference and "투자주의환기종목" in flag.reference
    assert "제52조제1항제2호사목" in flag.reference


# ── 관련 규정 안내는 그 회사가 상장된 시장의 규정만 (#45) ─────────────────

#: 세 신호가 다 뜨는 이력 — 완전자본잠식은 부분 잠식과 함께 뜨지 않아 따로 만든다.
LOSSES = [fin(y, operating_income=-10) for y in range(2020, 2024)]
FULL = [*LOSSES, fin(2024, operating_income=-10, total_equity=-100, capital_stock=500)]
PARTIAL = [*LOSSES, fin(2024, operating_income=-10, total_equity=400, capital_stock=1000)]
RULEBOOK = {Market.KOSPI: "유가증권시장 상장규정", Market.KOSDAQ: "코스닥시장 상장규정"}


def _flags(history, market):
    return {f.key: f for f in detect_red_flags(history, market=market)}


def test_reference_cites_the_listing_market_rule_and_article():
    for market, rulebook in RULEBOOK.items():
        flags = {**_flags(FULL, market), **_flags(PARTIAL, market)}
        assert set(flags) == {
            "full_capital_impairment", "partial_capital_impairment", "consecutive_operating_loss",
        }
        for flag in flags.values():
            assert flag.reference.startswith(rulebook), (market, flag.key, flag.reference)
            other = next(r for m, r in RULEBOOK.items() if m is not market)
            assert other not in flag.reference, (market, flag.key)
            if flag.key != "consecutive_operating_loss" or market is Market.KOSDAQ:
                assert re.search(r"제\d+조", flag.reference), (market, flag.key)


def test_no_krx_reference_outside_kospi_and_kosdaq():
    # 미국 기업(cli us)·코넥스(규정이 따로 있다)·상장 시장을 모르는 회사에 한국거래소 유가증권·코스닥
    # 규정 문장을 붙이면 그 자체로 오정보다. 신호(사실)는 그대로 두고 안내만 뺀다.
    for market in (None, Market.KONEX, Market.OTHER):
        flags = {**_flags(FULL, market), **_flags(PARTIAL, market)}
        assert len(flags) == 3
        assert all(f.reference == "" for f in flags.values()), market


def test_full_impairment_reference_includes_2026_half_year_rule():
    # 2026-05-13 개정(코스닥 제2440호, 유가증권 같은 날): 반기말 자본전액잠식도 상장적격성 실질심사 사유.
    for market in RULEBOOK:
        ref = _flags(FULL, market)["full_capital_impairment"].reference
        assert "상장폐지 사유" in ref and "반기말" in ref and "실질심사" in ref


def test_kospi_has_no_operating_loss_year_rule():
    ref = _flags(FULL, Market.KOSPI)["consecutive_operating_loss"].reference
    assert "투자주의환기종목" not in ref and "관리종목" not in ref
    assert "요건이 없다" in ref


def test_kosdaq_partial_impairment_mentions_half_year_watch_rule():
    ref = _flags(PARTIAL, Market.KOSDAQ)["partial_capital_impairment"].reference
    assert "관리종목" in ref and "제52조제1항제2호아목" in ref


def test_loss_streak_stops_at_a_missing_year():
    """2022년이 없으면 2021·2023·2024년 적자를 "3년 연속" 이라 하지 않는다 — 없는 해를 적자로 단정한다."""
    history = [fin(y, operating_income=-10) for y in (2021, 2023, 2024)]
    assert "consecutive_operating_loss" not in keys(detect_red_flags(history))


def test_loss_streak_counts_only_the_unbroken_tail_after_a_gap():
    history = [fin(y, operating_income=-10) for y in (2019, 2021, 2022, 2023, 2024)]
    flag = next(f for f in detect_red_flags(history) if f.key == "consecutive_operating_loss")
    assert flag.label.startswith("4년 연속")
    assert "2021~2024년" in flag.detail


def test_zombie_streak_stops_at_a_missing_year():
    history = [fin(y, operating_income=5, interest_expense=100) for y in (2021, 2023, 2024)]
    assert "zombie_streak" not in keys(detect_red_flags(history))


# ── 국내 상장 시장이 아니면(미국 기업) 상장규정 용어 대신 사실 (#185) ─────────


def test_negative_equity_without_a_korean_market_is_stated_as_a_fact():
    flags = _flags(FULL, None)
    flag = flags["full_capital_impairment"]
    assert flag.label == "자기자본 0 이하"
    assert "자본잠식" not in flag.label + flag.detail
    assert "-100" in flag.detail


def test_partial_impairment_without_a_korean_market_is_stated_as_a_fact():
    flag = _flags(PARTIAL, None)["partial_capital_impairment"]
    assert "자본잠식" not in flag.label + flag.detail
    assert "60.0%" in flag.detail and "자본금" in flag.detail


def test_korean_markets_keep_the_capital_impairment_terms():
    for market in (Market.KOSPI, Market.KOSDAQ, Market.KONEX, Market.OTHER):
        assert _flags(FULL, market)["full_capital_impairment"].label == "완전자본잠식"
        partial = _flags(PARTIAL, market)["partial_capital_impairment"]
        assert partial.label.startswith("자본잠식률") and "자본잠식률이 60.0%다" in partial.detail
