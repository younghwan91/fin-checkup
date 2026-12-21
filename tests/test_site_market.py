"""시장 전체 분포 `/market/` — 지표마다 분포·신호 비율·계산식·경계값·해설 링크, 회사 이름 없음."""

from __future__ import annotations

import html
import json
import re
import statistics
from datetime import date
from types import SimpleNamespace

import pytest
from site_text import unmark
from test_site_sector import EXTRA_26, HOLDING, seed_group

from fin_checkup.explain import banned
from fin_checkup.metrics import engine
from fin_checkup.metrics.engine import CheckupResult, Metric
from fin_checkup.metrics.sector import Sector
from fin_checkup.metrics.signals import Signal
from fin_checkup.site.build import build_site
from fin_checkup.site.groups import distribution
from fin_checkup.site.pages.sector import threshold_lines
from fin_checkup.storage import Cache

#: 시드의 페이지가 생기는 회사: 삼성·KB·에이치엘비·가나지주 + EXTRA_26 다섯.
TOTAL = 4 + len(EXTRA_26)


@pytest.fixture
async def out(tmp_path):
    with Cache(tmp_path / "site.duckdb") as cache:
        seed_group(cache)
        target = tmp_path / "out"
        await build_site(cache, target, 2024, built_on=date(2026, 11, 21))
    return target


@pytest.fixture
def page(out):
    return unmark(html.unescape((out / "market" / "index.html").read_text(encoding="utf-8")))


def card(text: str, key: str) -> str:
    """지표 패널 하나 — `<details class="fc-mp">` 안의 `#d-<key>` 본문."""
    match = re.search(rf'<div class="fc-mp-body" id="d-{key}">.*?\n      </div>\n    </details>', text, re.S)
    assert match, key
    return match.group(0)


def market_json(out, key: str) -> dict:
    return json.loads((out / "api" / "market" / f"{key}.json").read_text(encoding="utf-8"))


async def test_every_metric_has_formula_thresholds_histogram_and_explainer_link(page):
    for spec in engine.METRIC_DEFS:
        block = card(page, spec.key)
        assert spec.formula in block, spec.key
        assert "경계값" in block
        assert f'href="../m/{spec.key}/"' in block
        assert 'class="fc-mp-hl"' in block, "머리 문장"
        assert "(0곳)" not in block and " 0곳" not in block, "0곳 범주는 적지 않는다"
    legend = re.search(r'<ul class="fc-shares" aria-label="신호 기호">.*?</ul>', page, re.S).group(0)
    for emoji in "🟢🟡🔴⚪⊘⚫":
        assert emoji in legend, emoji


async def test_one_metric_at_a_time_works_without_js(page):
    """지표 칩은 #d-<key> 앵커, 패널은 <details>(첫째만 열림) — JS 는 고른 하나만 보이게 할 뿐이다."""
    keys = [spec.key for spec in engine.METRIC_DEFS]
    chips = re.findall(r'<nav class="fc-mpick".*?</nav>', page, re.S)[0]
    assert re.findall(r'href="#d-(\w+)"', chips) == keys, "엔진 순서 그대로, 정렬 없음"
    assert page.count('<details class="fc-mp"') == len(keys)
    assert page.count('<details class="fc-mp" open>') == 1
    assert '<details class="fc-mp" open>\n      <summary><h3>영업이익률 <small>' in page
    for key in keys:
        assert page.count(f'id="d-{key}"') == 1, "회사 페이지의 /market/#d-<key> 앵커 그대로"
    for old in ('id="distribution"', 'id="dist-title"', 'id="read-title"'):
        assert old in page
    assert '<script src="../assets/market.js" defer></script>' in page
    assert re.search(r"<script(?![^>]*\ssrc=)", page) is None, "인라인 스크립트 없음(CSP)"
    assert ' style="' not in page.split("<main")[1], "인라인 style 없음(CSP)"


async def test_market_js_is_small_and_sends_nothing(out):
    js = (out / "assets" / "market.js").read_text(encoding="utf-8")
    code = [ln for ln in js.splitlines() if ln.strip() and not ln.strip().startswith(("/*", "*"))]
    assert len(code) <= 20
    for word in ("fetch", "XMLHttpRequest", "localStorage", "sendBeacon", "cookie", "http"):
        assert word not in js, word


async def test_shares_use_judged_companies_as_the_denominator(out, page):
    """🔴 몫의 분모는 판정된 회사(🟢🟡🔴) — 회사 페이지 T6 문장과 같다(PLAN §3)."""
    block = card(page, "operating_margin")
    doc = market_json(out, "operating_margin")
    judged = sum(doc["signals"][k] for k in ("green", "yellow", "red"))
    assert doc["judged"] == judged and judged < doc["total"], "KB금융 ⊘ 는 분모에 없다"
    assert f"판정된 {judged}곳 = 100%" in block
    red = doc["signals"]["red"]
    assert f"위험 구간인 상장사는 판정된 {judged}곳 중 {red}곳({red / judged * 100:.1f}%)" in block
    shares = re.findall(r"[🟢🟡🔴] (정상|주의|위험) <b>(\d+)곳</b> ([\d.]+)%", block)
    assert sum(int(n) for _, n, _ in shares) == judged
    assert "해당 없음 1곳" in block, "⊘ 는 따로 센다"


async def test_distribution_counts_every_company_with_a_value(out, page):
    # KB금융(매출 3000·영업이익 600)은 은행·증권·금융지주라 영업이익률이 ⊘ — 분포에서 빠진다.
    margins = [op / rev * 100 for _n, _c, rev, op in EXTRA_26] + [
        40 / 900 * 100,
        -50 / 100 * 100,
        50 / 500 * 100,
    ]
    doc = market_json(out, "operating_margin")
    assert doc["n"] == len(margins) and doc["total"] == TOTAL
    assert doc["quantiles"]["median"] == pytest.approx(statistics.median(margins))
    assert f"상장사 {len(margins)}곳의 값 분포" in card(page, "operating_margin")
    assert f"{statistics.median(margins):,.2f}%" in page, "표로 보기에 중앙값"


async def test_thresholds_are_listed_per_sector_rule_in_use(page):
    debt = card(page, "debt_ratio")
    assert "경계값 (일반)" in debt and "경계값 (은행·증권·금융지주)" in debt
    assert "해당 없음 1곳" in debt, "KB금융의 부채비율은 분포에 넣지 않는다"


async def test_no_company_names_or_ranking(out, page):
    main = page.split("<main")[1].split("</main>")[0]
    jsons = "".join(p.read_text(encoding="utf-8") for p in (out / "api" / "market").glob("*.json"))
    for name in ["삼성전자", "KB금융", "에이치엘비", HOLDING.corp_name, *(n for n, *_ in EXTRA_26)]:
        assert name not in main and name not in jsons, name
    for code in ["005930", "105560", "028300", *(c for _n, c, *_ in EXTRA_26)]:
        assert f'"{code}"' not in jsons
    assert 'href="../c/' not in main
    assert banned.find(main) == []
    assert "상위" not in main and "순위" not in main


async def test_market_json_counts_add_up_and_match_the_page(out, page):
    """DE G1·G2 — 모든 회사가 한 칸에 한 번, ⚫ 는 구간에 없다, /market/ 회사 수와 같다."""
    total = int(re.search(r"상장사 (\d+)곳의 2024 사업연도", page).group(1))
    for spec in engine.METRIC_DEFS:
        doc = market_json(out, spec.key)
        assert doc["schema_version"] == 1 and doc["metric"] == spec.key and doc["disclaimer"]
        assert doc["total"] == total, spec.key
        assert doc["n"] + sum(doc["excluded"].values()) == doc["total"], spec.key
        assert sum(doc["signals"].values()) == doc["total"], spec.key
        bins = doc["bins"]
        if bins is None:
            assert doc["n"] < 5, spec.key
            continue
        assert len(bins["edges"]) == len(next(iter(bins["counts"].values()))) + 1
        in_bins = sum(map(sum, bins["counts"].values()))
        assert in_bins + sum(bins["under"].values()) + sum(bins["over"].values()) == doc["n"], spec.key
        assert "unknown" not in bins["counts"] and "not_applicable" not in bins["counts"], "⚫·⊘ 는 분포 밖"
        for t in doc["thresholds"]:
            assert bins["edges"][0] <= t["warn"] <= bins["edges"][-1], "경계값은 늘 축 안"


async def test_history_is_untouched_and_still_written(out):
    doc = json.loads((out / "api" / "market" / "history.json").read_text(encoding="utf-8"))
    assert doc["rows"] and set(doc["rows"][-1]["signals"]) == {s.key for s in engine.METRIC_DEFS}


async def test_metric_explainer_carries_the_same_histogram(out, page):
    """`/m/<key>/` 는 계산식 바로 아래에 `/market/` 과 같은 히스토그램(같은 수) — V4."""
    m = unmark(html.unescape((out / "m" / "operating_margin" / "index.html").read_text(encoding="utf-8")))
    formula = m.index('id="formula"')
    hist = m.index('class="fc-hist"')
    assert formula < hist < m.index('id="why"'), "계산식 섹션 안"
    title = re.search(r"<title id=\"m-h-operating_margin-t\">([^<]+)</title>", m).group(1)
    assert title in card(page, "operating_margin")
    assert 'href="../../market/#d-operating_margin"' in m


def test_threshold_lines_merge_sectors_with_the_same_sentence():
    every = [Sector.GENERAL, Sector.FINANCIAL, Sector.REAL_ESTATE]
    (only,) = threshold_lines("operating_margin", every)
    assert only.sector_label == "", "기준마다 문장이 같으면 한 줄"
    roa = threshold_lines("roa", every)
    assert [t.sector_label for t in roa] == ["일반·부동산업", "금융업"]


def _entry(metric: Metric, currency: str = "KRW"):
    result = CheckupResult(corp_code="x", bsns_year=2024, metrics=[metric], currency=currency)
    return SimpleNamespace(checkup=SimpleNamespace(result=result))


def test_judged_without_value_is_not_called_missing():
    spec = next(d for d in engine.METRIC_DEFS if d.key == "debt_ratio")

    def metric(value, signal):
        return Metric(
            key=spec.key,
            label=spec.label,
            category=spec.category,
            value=value,
            unit=spec.unit,
            signal=signal,
            description="",
            formula=spec.formula,
        )

    entries = [
        _entry(metric(None, Signal.RED)),  # 자본잠식 — 값 없이 🔴
        _entry(metric(None, Signal.UNKNOWN)),
        *[_entry(metric(float(v), Signal.GREEN)) for v in range(5)],
    ]
    dist = distribution(spec, entries)
    assert (dist.count, dist.missing, dist.judged_without_value, dist.total) == (5, 1, 1, 7)
    assert dist.excluded_text == "값이 없는 ⚫ 1곳, 값 없이 판정된 1곳(자본잠식 등)"
    assert dist.median == 2.0
