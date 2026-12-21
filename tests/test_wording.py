"""문구 정정(T1, 2026-12-14 퀀트 감사)이 되돌아가지 않게 — 경계값·판정은 그대로, 말만 사실에 맞춘다.

감사가 찾은 것: 경계값 전부가 '시장 분위수' 라는 문장(실제로는 수익성 4개 지표의 🟢 선뿐), ⚫ 를 모두
'계정을 찾지 못함' 이라 부르기(매출 0·첫 사업연도·자본잠식 201칸), ⊘ 를 모두 '업종에 맞지 않아'
(적자 사유 1,010칸), '등급이 바뀐 지표 N개'(552곳은 등급 변화 0), 상대 변화율로 적은 증가율 변화,
손으로 적은 낡은 모집단 숫자, 이모지 뒤 조사 오류, 데이터에 붙은 MIT 라이선스.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from fin_checkup.metrics.engine import (
    IMPAIRED_ROE_NOTE,
    LOSS_RATIO_NOTE,
    NO_PRIOR_YEAR_NOTE,
    Category,
    checkup,
)
from fin_checkup.metrics.sector import Sector
from fin_checkup.metrics.signals import Signal
from fin_checkup.models import Financials, FsDiv, ReportCode

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "fin_checkup"


def fin(year: int = 2024, **kwargs) -> Financials:
    base = dict(corp_code="00000001", bsns_year=year, reprt_code=ReportCode.ANNUAL, fs_div=FsDiv.CFS)
    return Financials(**{**base, **kwargs})


def _texts(*, docs: bool = True) -> list[tuple[Path, str]]:
    """사람·에이전트가 읽는 글이 사는 파일들. README·docs/guide 는 다른 레인(L3)이 고친다."""
    paths = [p for p in SRC.rglob("*") if p.suffix in {".py", ".html", ".js", ".md", ".txt"}]
    paths += [ROOT / name for name in ("CLAUDE.md", "AGENTS.md", "GEMINI.md", "scripts/analyze_universe.py")]
    paths += [*(ROOT / "plugins").rglob("*.md"), *(ROOT / ".agents").rglob("*.md")]
    paths.append(ROOT / "docs" / "agents.md")
    if docs:
        paths += [p for p in (ROOT / "docs").glob("*.md") if not p.name.startswith("guide")]
    return [(p, p.read_text(encoding="utf-8")) for p in dict.fromkeys(paths) if p.exists()]


# ── 낡은 숫자 ────────────────────────────────────────────────────────

#: 손으로 적었다가 낡은 모집단 숫자. 숫자가 필요하면 빌드 값에서 만든다.
STALE_NUMBERS = (r"880\s?(곳|사|개사)", r"약 6%", r"4% 남짓", r"117/2,759", r"상장사 94%")
#: 2026-08 경계값을 잡을 때의 실측 기록(날짜가 붙은 근거 주석)만 남긴다.
STALE_ALLOWED = {SRC / "metrics" / "engine.py"}


@pytest.mark.parametrize("pattern", STALE_NUMBERS)
def test_no_stale_hand_written_population_numbers(pattern):
    hits = [
        f"{p.relative_to(ROOT)}: {m.group(0)}"
        for p, text in _texts()
        if p not in STALE_ALLOWED
        for m in re.finditer(pattern, text)
    ]
    assert hits == []


# ── 경계값의 근거 ────────────────────────────────────────────────────

#: '경계 전부가 시장 분포에서 왔다' 로 읽히는 문장. 근거 문장은 `metrics/basis.py` 하나에서 만든다.
OVERCLAIMS = (
    "실제 시장 분위수",
    "실제 분포에 맞춘 것",
    "real market percentiles",
    "calibrated to actual",
    "calibrated to real market",
    "통용되는 기준을 옮겨",
)


@pytest.mark.parametrize("phrase", OVERCLAIMS)
def test_threshold_basis_is_not_overclaimed(phrase):
    hits = [str(p.relative_to(ROOT)) for p, text in _texts() if phrase.lower() in text.lower()]
    assert hits == []


def test_basis_sentence_names_exactly_the_profitability_metrics():
    from fin_checkup.metrics.basis import CALIBRATED, THRESHOLD_BASIS_EN, THRESHOLD_BASIS_KO
    from fin_checkup.metrics.engine import METRIC_DEFS

    profit = [d for d in METRIC_DEFS if d.category is Category.PROFITABILITY]
    assert [d.key for d in CALIBRATED] == [d.key for d in profit]
    assert f"수익성 지표 {len(profit)}개" in THRESHOLD_BASIS_KO
    assert all(d.label in THRESHOLD_BASIS_KO and d.key in THRESHOLD_BASIS_EN for d in profit)
    assert "절대 기준" in THRESHOLD_BASIS_KO and "absolute" in THRESHOLD_BASIS_EN


#: 고친 뒤 src/ 어디에도(engine.py 의 날짜 붙은 실측 주석까지 포함해) 다시 나오면 안 되는 문구.
#: '실제 상장사 분포에 맞췄어요' 는 `/m/<key>/` 에 남아 있던 옛 근거 문장, '880곳' 은 손으로 적은 낡은 모집단.
SRC_BANNED = (r"실제\s*상장사\s*분포에\s*맞췄", r"880\s?곳")


@pytest.mark.parametrize("pattern", SRC_BANNED)
def test_stale_basis_wording_is_gone_from_all_of_src(pattern):
    hits = [
        f"{p.relative_to(ROOT)}: {m.group(0)}"
        for p in SRC.rglob("*")
        if p.is_file() and p.suffix in {".py", ".html", ".js", ".md", ".txt", ".json"}
        for m in re.finditer(pattern, p.read_text(encoding="utf-8"))
    ]
    assert hits == []


def test_profit_metric_pages_use_the_one_basis_sentence():
    """`/m/<수익성 지표>/` 의 경계값 근거는 `metrics/basis.py` 문장 그대로 — 회사 카드·MCP 와 같은 원천."""
    from fin_checkup.explain.metrics import get_explainer
    from fin_checkup.metrics.basis import CALIBRATED, THRESHOLD_BASIS_KO

    for spec in CALIBRATED:
        assert THRESHOLD_BASIS_KO in get_explainer(spec.key).basis, spec.key


def test_agents_get_the_same_basis_sentence():
    from fin_checkup.mcp.core import SIGNAL_LEGEND
    from fin_checkup.metrics.basis import THRESHOLD_BASIS_EN, THRESHOLD_BASIS_KO
    from fin_checkup.site.pages.llms import _signals

    assert THRESHOLD_BASIS_KO in SIGNAL_LEGEND and THRESHOLD_BASIS_EN in SIGNAL_LEGEND
    assert any(THRESHOLD_BASIS_EN in line for line in _signals())


# ── ⚫·⊘ 의 정의와 이유 ─────────────────────────────────────────────

#: ⚫ 를 모두 '계정을 못 찾음', ⊘ 를 모두 '업종에 맞지 않음' 이라 부르던 일반 정의.
GENERIC_DEFINITIONS = (
    "공시에서 계정을 찾지 못한 지표",
    "공시에서 계정을 찾지 못한 회사",
    "계정을 찾지 못했다는 뜻",
    "업종 특성상 판정하지 않는",
    "공시에서 계정을 찾지 못한 것",
    "공시에 이 값이 없습니다",
    "업종에 맞지 않아 판정하지 않음",
    "the account needed was not found",
    "the data was not found in the filing",
    "does not fit this sector, so",
)


@pytest.mark.parametrize("phrase", GENERIC_DEFINITIONS)
def test_no_one_size_fits_all_missing_or_not_applicable_definition(phrase):
    hits = [str(p.relative_to(ROOT)) for p, text in _texts(docs=False) if phrase in text]
    assert hits == []


def test_first_year_growth_says_no_prior_year_not_missing_account():
    from fin_checkup.explain.why import short_reason, why_color

    m = checkup(fin(revenue=100, operating_income=10, net_income=5)).by_key("revenue_growth")
    assert m.signal is Signal.UNKNOWN and m.value is None
    assert m.note == NO_PRIOR_YEAR_NOTE
    assert short_reason(m) == "견줄 작년 재무 없음"
    assert "작년 재무가 없어" in why_color(m)


def _data(result, history_year: int = 2024):
    latest = fin(history_year)
    return SimpleNamespace(
        history=[latest],
        result=result,
        company=None,
        corp=SimpleNamespace(corp_name="가나다", stock_code="000001"),
        red_flags=[],
        deltas={},
    )


def test_summary_gives_each_not_applicable_and_missing_metric_its_own_reason():
    """적자로 ⊘ 가 된 현금흐름 비율에 '일반 업종에 맞지 않아' 라고 쓰지 않는다(에코프로 summary_ko)."""
    from fin_checkup.explain.summary import facts_summary

    loss = fin(
        revenue=1000, operating_income=-50, net_income=-80, operating_cash_flow=30,
        total_assets=2000, total_liabilities=2100, total_equity=-100,
    )
    text = facts_summary(_data(checkup(loss)))
    assert "업종에 맞지 않" not in text
    assert "현금흐름 / 순이익(적자라 비율이 뜻을 잃음)" in text
    assert "ROE (자기자본이익률)(자본잠식)" in text
    assert "견줄 작년 재무 없음" in text
    assert "계정을 찾지 못함" not in text or "(계정을 찾지 못함)" in text

    bank = checkup(
        fin(revenue=1000, net_income=50, total_assets=10000, total_equity=800), sector=Sector.FINANCIAL
    )
    assert "금융업 업종에 맞지 않음" in facts_summary(_data(bank))


def test_loss_ratio_note_is_not_a_sector_reason():
    from fin_checkup.explain.why import short_reason

    m = checkup(fin(net_income=-1, operating_cash_flow=5)).by_key("ocf_to_net_income")
    assert m.signal is Signal.NOT_APPLICABLE and m.note == LOSS_RATIO_NOTE
    assert short_reason(m) == "적자라 비율이 뜻을 잃음"
    roe = checkup(fin(net_income=-1, total_equity=-5)).by_key("roe")
    assert roe.note == IMPAIRED_ROE_NOTE and short_reason(roe) == "자본잠식"


def test_glance_counts_not_applicable_and_missing_without_a_sector_excuse():
    from fin_checkup.site.view import _glance_points

    result = checkup(fin(net_income=-1, operating_cash_flow=5))
    text = " ".join(_glance_points(_data(result), None))
    assert "업종 특성상" not in text and "계정을 찾지 못한" not in text
    assert "판정하지 않는 지표(해당 없음)" in text and "값을 낼 수 없는 지표(데이터 없음)" in text


# ── 작년보다 나빠진 지표 ─────────────────────────────────────────────


def _row(label: str, downgraded: bool):
    from fin_checkup.site.view import ChangeRow, SignalView

    return ChangeRow(
        label=label, summary="", prior=SignalView.of(Signal.GREEN), current=SignalView.of(Signal.GREEN),
        downgraded=downgraded,
    )


def test_glance_does_not_call_same_grade_moves_grade_changes():
    """등급이 그대로인 큰 움직임만 있는 회사에 '등급이 바뀐 지표 N개' 라고 쓰지 않는다(552곳)."""
    from fin_checkup.site.view import ChangesView, _glance_points

    result = checkup(fin(revenue=1000, operating_income=100, net_income=80))
    moved = ChangesView(prior_year=2023, latest_year=2024, rows=[_row("영업이익 증가율", False)])
    text = " ".join(_glance_points(_data(result), moved))
    assert "등급이 바뀐" not in text and "등급이 내려간" not in text
    assert "작년보다 나쁜 방향으로 움직인 지표 1개" in text and "같은 등급 안에서 크게 움직인 것 1개" in text

    mixed = ChangesView(
        prior_year=2023, latest_year=2024, rows=[_row("부채비율", True), _row("영업이익 증가율", False)]
    )
    text = " ".join(_glance_points(_data(result), mixed))
    assert "등급이 내려간 것 1개" in text and "같은 등급 안에서 크게 움직인 것 1개" in text


def test_ratio_moves_are_written_in_percentage_points_and_particles_fit():
    from fin_checkup.metrics.changes import Change

    def change(prior, current, unit="%", downgraded=False, move=92.0, before=Signal.GREEN, after=None):
        after = after or before
        return Change(
            key="k", label="l", prior_value=prior, current_value=current, prior_signal=before,
            current_signal=after, unit=unit, downgraded=downgraded, move_pct=move,
        )

    # 삼성전자 영업이익 증가율 398.3% → 33.2%(🟢→🟢) 를 "92% 나쁜 방향" 으로 적었다.
    text = change(398.3, 33.2).summary
    assert "365.10%p" in text and "92%" not in text
    assert "338%" not in change(-1.94, -8.49, move=337.6).summary
    assert change(5.0, 2.0, unit="배", move=60.0).summary == "전기 대비 60% 나쁜 방향으로 움직였다."
    down = change(1, 2, downgraded=True, before=Signal.YELLOW, after=Signal.RED)
    assert down.summary.endswith("위험으로 내려갔다.")
    assert change(1, 2, downgraded=True, after=Signal.YELLOW).summary.endswith("주의로 내려갔다.")


# ── 용어집·라이선스 ─────────────────────────────────────────────────


def test_interest_expense_glossary_matches_the_engine_rule():
    from fin_checkup.explain.glossary import get_term

    term = get_term("interest-expense")
    assert "이자 지급액" in term.definition and "색은 매기지 않습니다" in term.definition
    assert "금융원가로 대신 계산합니다" not in term.definition


def test_openapi_license_is_the_data_terms_not_mit():
    """docs/api-static.md: 라이선스 칸에는 원천 데이터 이용 조건 — 데이터에 MIT 를 붙이지 않는다."""
    from fin_checkup.site.pages.openapi import openapi_doc
    from fin_checkup.site.structured import DART_TERMS

    site = SimpleNamespace(
        base_url="https://example.invalid/", has_absolute_base=True, built_on=date(2026, 12, 20)
    )
    lic = openapi_doc(site)["info"]["license"]
    assert lic["url"] == DART_TERMS and "identifier" not in lic
    assert "OpenDART" in lic["name"]


# ── 이모지 뒤 조사 ───────────────────────────────────────────────────


def test_particles_after_signal_emoji_fit_the_signal_name_in_source():
    """'🟡과 🔴는' 은 화면에서 숨긴 이름이 끼어 '주의과 위험는' 이 됐다. 렌더가 고치지만 글자만 있는 곳
    (llms-full·마크다운·JSON)은 원문 그대로 나가므로 원문부터 이름(정상·주의·위험·…)에 맞춘다."""
    from fin_checkup.explain._korean import fix_particle
    from fin_checkup.site.render import _BY_GLYPH, _GLYPHS

    bad = [
        f"{p.relative_to(ROOT)}: {m.group(0)}"
        for p, text in _texts(docs=False)
        if p.name != "render.py"
        for m in _GLYPHS.finditer(text)
        if m.group(2) and fix_particle(_BY_GLYPH[m.group(1)].label, m.group(2)) != m.group(2)
    ]
    assert bad == []
