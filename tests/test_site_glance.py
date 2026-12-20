"""회사 페이지 "한눈에 보기" — 지표 17개를 한 표로: 값·신호·계산식·경계값·업종 위치·작년 값·연도별 신호.

휴대폰에서 지표 카드 17장은 10화면이 넘는다. 예전 첫 화면은 신호와 값만 있는 칩 목록(980px)이었고, 연도별
신호 히트맵(724px)은 그 아래 따로 있었다 — 경계값도 작년 값도 없이 둘을 합쳐 1,700px 남짓. 그래서 둘을 한 표로
합치고, "계산식·경계값 늘 함께" 선을 이 표에도 적용한다(2026-12-14 분석 보고 1·2). 새 점수·순위·백분위 숫자는
만들지 않는다. 값 칸에 "—" 를 쓰지 않는다 — 국내 재무제표에서 "-" 는 0 으로 읽힌다.
"""

from __future__ import annotations

import html
import json
import re
from datetime import date
from types import SimpleNamespace

import pytest
from hub_seed import HLB, KB, SAMSUNG, seed_site_cache
from test_site_sector import seed_group

from fin_checkup.metrics.redflags import RedFlag
from fin_checkup.site.build import build_site
from fin_checkup.site.guard import check_site
from fin_checkup.site.render import make_env
from fin_checkup.storage import Cache

CODES = [SAMSUNG.stock_code, KB.stock_code, HLB.stock_code]
#: 예전 한눈에 보기 + 히트맵(시드 회사 390px 에서 1,703~1,815px)보다 작아야 한다. 계산식 줄을 더하고도.
MAX_SUMMARY_HEIGHT = 1_750


@pytest.fixture
async def out(tmp_path):
    with Cache(tmp_path / "site.duckdb") as cache:
        seed_site_cache(cache)
        target = tmp_path / "out"
        await build_site(cache, target, 2024, built_on=date(2026, 11, 21))
    return target


@pytest.fixture
async def peers_out(tmp_path):
    """같은 업종 회사가 있어 업종 중앙값·위치 글자가 붙는 사이트."""
    with Cache(tmp_path / "g.duckdb") as cache:
        seed_group(cache)
        target = tmp_path / "out"
        await build_site(cache, target, 2024, built_on=date(2026, 11, 21))
    return target


def page(out, code: str) -> str:
    return html.unescape((out / "c" / code / "index.html").read_text(encoding="utf-8"))


def section(text: str, ident: str) -> str:
    match = re.search(rf'<section[^>]*id="{ident}".*?</section>', text, re.S)
    assert match, f"#{ident} 절이 없다"
    return match.group(0)


def summary_rows(text: str) -> list[tuple[str, str, str, str]]:
    """(신호, 지표 key, 윗줄 html, 아랫줄 html) — 요약표의 지표 줄마다."""
    glance = section(text, "glance")
    return re.findall(
        r'<tr class="fc-sum-top sig-(\w+)" data-key="(\w+)">(.*?)</tr>\s*<tr class="fc-sum-sub">(.*?)</tr>',
        glance,
        re.S,
    )


@pytest.mark.parametrize("code", CODES)
def test_glance_comes_first_before_actions_and_metric_cards(out, code):
    text = page(out, code)
    assert text.index('id="glance"') < text.index('id="actions"') < text.index('id="metrics"')


@pytest.mark.parametrize("code", CODES)
def test_summary_lists_every_metric_card_in_card_order_with_its_signal(out, code):
    text = page(out, code)
    cards = re.findall(r'<li class="fc-metric sig-(\w+)" id="m-(\w+)"', text)
    assert cards, "지표 카드가 없다"
    rows = [(sig, key) for sig, key, *_ in summary_rows(text)]
    assert rows == cards, "요약표는 카드와 같은 지표·같은 신호·같은 순서여야 한다"
    for _sig, key, top, _sub in summary_rows(text):
        assert f'href="#m-{key}"' in top


@pytest.mark.parametrize("code", CODES)
def test_every_row_carries_its_formula_and_band(out, code):
    """'계산식·경계값 늘 함께' — 17줄 모두, 지표 이름 바로 아래 줄에."""
    doc = json.loads((out / "api" / "c" / f"{code}.json").read_text(encoding="utf-8"))
    formulas = {m["key"]: m["formula"] for m in doc["metrics"]}
    rows = summary_rows(page(out, code))
    assert len(rows) == len(formulas) == 17
    for _sig, key, _top, sub in rows:
        assert f'<span class="fc-sum-formula">{formulas[key]}</span>' in sub, key
        assert re.search(r'<span class="fc-sum-band">경계값 \S', sub), key


@pytest.mark.parametrize("code", CODES)
def test_value_cells_never_show_a_dash(out, code):
    """⚫ 는 데이터 없음, ⊘ 는 판정 안 함, 값 없이 판정된 신호는 사유 — "—" 는 0 으로 읽힌다."""
    text = page(out, code)
    cells = re.findall(r'<span class="fc-sum-v[^"]*">([^<]*)</span>', section(text, "glance"))
    cells += re.findall(r'<span class="fc-metric-value[^"]*">([^<]*)</span>', section(text, "metrics"))
    assert len(cells) == 34
    assert all(c.strip() and "—" not in c and c.strip() != "-" for c in cells), cells
    doc = json.loads((out / "api" / "c" / f"{code}.json").read_text(encoding="utf-8"))
    texts = [m["value_text"] for m in doc["metrics"]]
    assert not [t for t in texts if "—" in t], texts


def test_states_get_their_own_words(out):
    """시드: 삼성 FCF·매출채권회전율 ⚫, KB 부채비율 등 ⊘(값 있음), KB 매출액 증가율 ⊘(값 없음)."""
    by_key = {key: top for _s, key, top, _ in summary_rows(page(out, SAMSUNG.stock_code))}
    assert "데이터 없음" in by_key["fcf"]
    kb = {key: (sig, top) for sig, key, top, _ in summary_rows(page(out, KB.stock_code))}
    sig, top = kb["debt_ratio"]
    assert sig == "not_applicable" and "판정 안 함" in top and "is-na" in top and "muted" in top
    na_without_value = [t for s, t in kb.values() if s == "not_applicable" and "%" not in t and "배" not in t]
    assert na_without_value and all("판정 안 함" in t for t in na_without_value)


@pytest.mark.parametrize("code", CODES)
def test_history_replaces_the_heatmap(out, code):
    text = page(out, code)
    assert "fc-hm-table" not in text, "연도별 신호는 요약표 한 줄에 — 따로 된 히트맵은 없다"
    for _sig, key, top, _sub in summary_rows(text):
        hist = re.search(r'class="fc-sum-hist" role="img" aria-label="([^"]+)">(.*?)</span></td>', top, re.S)
        assert hist, key
        assert len(re.findall(r'class="fc-mark mark-\w+"', hist.group(2))) == 5
        assert re.match(r"\d{4}–\d{4} 신호: \d{4} \S+", hist.group(1))


def test_no_rank_or_percentile_numbers_and_no_score_meter(peers_out):
    text = page(peers_out, SAMSUNG.stock_code)
    glance = section(text, "glance")
    assert re.search(r"가운데 50% (위|안|아래)", glance), "시드에 업종 위치 글자가 없다"
    assert "중앙값" in glance
    assert not re.search(r"상위 \d|하위 \d|\d+위\b|백분위", glance)
    # 회사·분포 카드의 신호 비율 막대는 점수 게이지로 읽힌다 — 개수는 칩·비율 목록이 이미 적는다.
    meter = 'class="fc-ch fc-ch-meter"'
    assert meter not in text
    for path in [*(peers_out / "s").rglob("index.html"), peers_out / "market" / "index.html"]:
        assert meter not in path.read_text(encoding="utf-8"), path


@pytest.mark.parametrize("code", CODES)
def test_glance_states_red_flags_as_they_are(out, code):
    text = page(out, code)
    flags = re.findall(r"<b>([^<]+)</b> —", section(text, "red-flags"))
    glance = section(text, "glance")
    assert 'href="#red-flags"' in glance
    if flags:
        for label in flags:
            assert label in glance
    else:
        assert "위험 신호" in glance and "없음" in glance


def test_glance_says_a_signal_is_a_measurement_and_links_how_to_read(out):
    glance = section(page(out, SAMSUNG.stock_code), "glance")
    assert "경계값" in glance
    assert "투자 판단이 아닙니다" in glance
    assert 'learn/#legend"' in glance


def test_glance_passes_the_site_guard(out):
    assert check_site(out) == []


def test_glance_names_each_red_flag_when_there_are_some():
    """시드에는 위험 신호가 있는 회사가 없어 부분 템플릿을 직접 그린다."""
    flags = [
        RedFlag("partial_capital_impairment", "자본잠식률 50% 이상", "2024년 자본잠식률이 62.0%다."),
        RedFlag("consecutive_operating_loss", "4년 연속 영업손실", "2021~2024년 영업이익이 연속 음수다."),
    ]
    c = SimpleNamespace(groups=[], red_flags=flags, glance_points=[], history_years=(), name="x", year=2024)
    out = make_env().get_template("company/_glance.html").render(c=c, root="../../")
    assert out.count('<a class="sig-red" href="#red-flags">') == 2
    for flag in flags:
        assert flag.label in out
    assert ">없음<" not in out


def test_browser_phone_summary_is_shorter_than_glance_plus_heatmap(peers_out):
    from site_browser import chromium, serve

    with serve(peers_out) as base, chromium() as browser:
        for scheme in ("light", "dark"):
            page_ = browser.new_page(viewport={"width": 390, "height": 844}, color_scheme=scheme)
            page_.goto(base + f"c/{SAMSUNG.stock_code}/")
            height = page_.locator("#glance").evaluate("e => e.getBoundingClientRect().height")
            assert height < MAX_SUMMARY_HEIGHT, (scheme, height)
            width = page_.evaluate("document.documentElement.scrollWidth")
            assert width <= 390, f"요약표가 화면 밖으로 넘친다 ({width}px)"
            page_.close()
