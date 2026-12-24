"""회사 페이지 보드(viz R2) 가드.

질문 패널은 답하지 않고, 타일은 경계값을 감추지 않고, ⊘·⚫ 는 분포에 오르지 않는다.

`docs/REGULATORY.md` 의 선을 빌드 산출물에서 직접 본다:
- 패널 제목 줄에는 질문과 "<분류> · 지표 N개" 뿐 — 신호 기호·개수·색·점수·등급 없음.
- 판정 타일(🟢🟡🔴)마다 경계값 숫자. ⚫ 타일 값 칸에는 숫자가 없다(0 이 아니다). ⊘ 상세에는 자·5년 선이 없다.
- 지표 앵커 17개 `#m-<key>` 와 옛 섹션 id 13개가 그대로 있다(밖에서 건 링크가 산다).
- 위험 공시 배너는 중대한 유형(RiskKind.severity >= HIGH)만, 사실만, DART 원문 링크가 늘 있다.
- 외부 JS·CSS 없음. `:has` 가 없어도 동작한다(연 타일 테두리만 빠진다).
"""

from __future__ import annotations

import json
import re
from datetime import date
from html.parser import HTMLParser

import pytest
from hub_seed import seed_site_cache
from site_browser import chromium, serve

from fin_checkup.alerts.classify import RiskKind, Severity
from fin_checkup.disclosures import FORMAT_VERSION
from fin_checkup.explain import banned
from fin_checkup.metrics.engine import METRIC_DEFS
from fin_checkup.site.build import build_site
from fin_checkup.site.disclosures import load_disclosures
from fin_checkup.storage import Cache

CODES = ("005930", "105560", "028300")
OLD_IDS = (
    "summary", "glance", "metrics", "actions", "quarter", "trend", "disclosures", "red-flags", "changes",
    "same-sector", "season", "embed", "footnote",
)
SIGNAL_EMOJI = re.compile("[🟢🟡🔴⚪⊘⚫]")
#: 패널 제목 줄에 오면 판정·합산으로 읽히는 말.
VERDICT_WORDS = re.compile(
    r"정상|주의|위험|측정값|해당 없음|데이터 없음|점수|등급|합계|평균|양호|우수|미흡|[0-9]+\s*점"
)
#: 배너에 오면 해석이 되는 말(금지 표현 `explain.banned` 에 더해).
INTERPRETIVE = re.compile(
    r"우려|악재|호재|심각|경고|주의하|조심|확인하세요|위험합|불안|좋지 않|나쁜|부정적|긍정적"
)
RANK_WORDS = re.compile(r"상위|하위|최상위|최하위|순위|등수|\d+\s*위(?!험)|\btop\s*-?\d+", re.IGNORECASE)


# ── 마크업 조각 꺼내기 ────────────────────────────────────────────────


class _Blocks(HTMLParser):
    """class 가 맞는 요소마다 (태그, 속성, 안쪽 HTML, 안쪽 글자). Jinja 산출물은 태그를 닫는다."""

    VOID = frozenset("area base br col embed hr img input link meta source track wbr".split())

    def __init__(self, want):
        super().__init__(convert_charrefs=True)
        self.want = want
        self.found = []
        self.open = []  # [tag, attrs, depth, html parts, text parts]
        self.depth = 0

    def _raw(self):
        return self.get_starttag_text() or ""

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        for o in self.open:
            o[3].append(self._raw())
        if tag in self.VOID:
            return
        self.depth += 1
        if self.want(tag, a):
            self.open.append([tag, a, self.depth, [], []])

    def handle_endtag(self, tag):
        if tag in self.VOID:
            return
        for o in list(self.open):
            if o[2] == self.depth:
                self.found.append((o[0], o[1], "".join(o[3]), "".join(o[4])))
                self.open.remove(o)
        for o in self.open:
            o[3].append(f"</{tag}>")
        self.depth -= 1

    def handle_data(self, data):
        for o in self.open:
            o[3].append(data)
            o[4].append(data)


def blocks(html, cls=None, tag=None, **attrs):
    def want(t, a):
        classes = a.get("class", "").split()
        return ((cls is None or cls in classes) and (tag is None or t == tag)
                and all(a.get(k) == v for k, v in attrs.items()))

    p = _Blocks(want)
    p.feed(html)
    p.close()
    return p.found


def classes(block):
    return set(block[1].get("class", "").split())


# ── 빌드 ─────────────────────────────────────────────────────────────


def disclosure(
    rcept_no, report_nm, category, stock_code="005930", corp_name="삼성전자", corp_code="00126380"
):
    return {
        "corp_code": corp_code, "stock_code": stock_code, "corp_name": corp_name, "report_nm": report_nm,
        "rcept_dt": rcept_no[:8], "rcept_no": rcept_no, "category": category,
        "category_label": RiskKind(category).label, "severity": RiskKind(category).severity.value,
        "is_correction": False, "url": f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={rcept_no}",
    }


def payload(items):
    return {
        "format_version": FORMAT_VERSION, "generated_at": "2026-11-21T07:00:00+09:00",
        "source": "DART 공시검색(list.json) · opendart.fss.or.kr", "scope": "유가증권·코스닥·코넥스 상장사",
        "bgn_de": "20261115", "end_de": "20261121", "days": 7, "truncated_types": [],
        "count": len(items), "items": items,
    }


#: 삼성전자: HIGH(유상증자) 1건 + MEDIUM(임원 소유) 1건. KB금융: MEDIUM(대량보유)만.
ITEMS = [
    disclosure("20261120000001", "주요사항보고서(유상증자결정)", "capital_raise"),
    disclosure("20261118000002", "임원ㆍ주요주주특정증권등소유상황보고서", "insider_trading"),
    disclosure("20261119000003", "주식등의대량보유상황보고서(일반)", "major_shareholder",
               stock_code="105560", corp_name="KB금융", corp_code="00688996"),
]


async def _build(tmp_path, items, name):
    feed = None
    if items is not None:
        path = tmp_path / f"{name}.json"
        path.write_text(json.dumps(payload(items), ensure_ascii=False), encoding="utf-8")
        feed = load_disclosures(path)
    with Cache(tmp_path / f"{name}.duckdb") as cache:
        seed_site_cache(cache)
        out = tmp_path / name
        await build_site(cache, out, 2024, built_on=date(2026, 11, 21), disclosures=feed, images=False)
    return out


@pytest.fixture(scope="module")
def out(tmp_path_factory):
    import asyncio

    return asyncio.run(_build(tmp_path_factory.mktemp("board"), ITEMS, "site"))


def page(out, code):
    return (out / "c" / code / "index.html").read_text(encoding="utf-8")


# ── 패널: 질문만, 답 없음 ──────────────────────────────────────────────


@pytest.mark.parametrize("code", CODES)
def test_panel_heading_has_the_question_and_count_of_metrics_only(out, code):
    html = page(out, code)
    panels = blocks(html, "fc-pnl", tag="section")
    order = ["p-prof", "p-stab", "p-grow", "p-qual", "p-eff"]
    assert [p[1]["id"] for p in panels] == order, "엔진 Category 순서"
    questions = ["돈을 버나", "빚을 감당하나", "크고 있나", "현금이 도나", "얼마나 빨리 돌리나"]
    for panel, question in zip(panels, questions, strict=True):
        assert not {c for c in classes(panel) if c.startswith("sig-")}, "패널에 색이 없다"
        assert "style=" not in panel[2].split('class="fc-tiles"')[0]
        (head,) = blocks(panel[2], "fc-pq")
        text = " ".join(head[3].split())
        assert re.fullmatch(rf"{question} ?(수익성|안정성|성장성|이익의 질|효율성) · 지표 \d+개", text), text
        assert not SIGNAL_EMOJI.search(head[2]) and "fc-mark" not in head[2] and "sig-" not in head[2]
        assert not VERDICT_WORDS.search(text), text


def test_panel_counts_match_the_engine_categories(out):
    html = page(out, "005930")
    counts = [int(re.search(r"지표 (\d+)개", b[3])[1]) for b in blocks(html, "fc-pc")]
    assert sum(counts) == len(METRIC_DEFS) == 17


# ── 타일 ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("code", CODES)
def test_every_judged_tile_shows_threshold_numbers(out, code):
    tiles = blocks(page(out, code), "fc-tile", tag="a")
    judged = [t for t in tiles if classes(t) & {"sig-green", "sig-yellow", "sig-red"}]
    assert judged, "판정 타일이 하나는 있다"
    for t in judged:
        (th,) = blocks(t[2], "fc-t-th")
        assert re.search(r"\d", th[3]), f"{t[1]['href']} 경계값 숫자가 없다: {th[3]}"
        assert re.search(r"정상 [-\d.,]+\S*[↑↓]", th[3]), th[3]
        assert re.fullmatch(r"#m-[a-z_]+", t[1]["href"])


@pytest.mark.parametrize("code", CODES)
def test_missing_tiles_never_show_a_number_in_the_value_slot(out, code):
    tiles = [t for t in blocks(page(out, code), "fc-tile", tag="a") if "sig-unknown" in classes(t)]
    for t in tiles:
        (val,) = blocks(t[2], "fc-t-val")
        assert not re.search(r"\d", val[3]), val[3]
        assert "0이 아님" in t[3]
    if code == "005930":
        assert tiles, "삼성전자 시드는 FCF·매출채권회전율이 ⚫"


def test_kb_not_applicable_metrics_collapse_per_panel(out):
    html = page(out, "105560")
    groups = [t for t in blocks(html, "fc-tile", tag="a") if "is-group" in classes(t)]
    assert groups, "⊘ 2개 이상인 패널은 타일 하나로 접는다"
    for g in groups:
        assert re.search(r"판정하지 않음 \d+개", g[3]) and "왜?" in g[3]
        assert g[1]["href"].startswith("#na-")
    stab = next(p for p in blocks(html, "fc-pnl", tag="section") if p[1]["id"] == "p-stab")
    assert len(blocks(stab[2], "fc-tile", tag="a")) == 1, "은행 안정성 4개는 ⊘ — 묶음 타일 하나뿐"


# ── 상세 ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("code", CODES)
def test_all_17_metric_anchors_and_old_section_ids_exist(out, code):
    html = page(out, code)
    for spec in METRIC_DEFS:
        assert html.count(f'id="m-{spec.key}"') == 1, spec.key
    for ident in OLD_IDS:
        assert f'id="{ident}"' in html, ident


@pytest.mark.parametrize("code", CODES)
def test_metric_anchor_sits_inside_a_details_so_a_fragment_opens_it(out, code):
    """JS 없이도: 조각 주소의 대상이 닫힌 <details> 안에 있으면 브라우저가 연다."""
    html = page(out, code)
    for spec in METRIC_DEFS:
        opened = [d for d in blocks(html, tag="details") if f'id="m-{spec.key}"' in d[2]]
        assert opened, f"#m-{spec.key} 가 details 밖에 있다"
    for t in blocks(html, "fc-tile", tag="a"):
        target = t[1]["href"][1:]
        assert any(f'id="{target}"' in d[2] for d in blocks(html, tag="details")), target


@pytest.mark.parametrize("code", CODES)
def test_not_applicable_details_have_no_ruler_and_no_spark(out, code):
    html = page(out, code)
    na = [d for d in blocks(html, tag="details") if "sig-not_applicable" in classes(d)]
    if code == "105560":
        assert na
    for d in na:
        assert "<svg" not in d[2], "⊘ 를 자·분포·5년 선에 올리지 않는다"
        assert "fc-ru" not in d[2]


def test_missing_detail_has_no_point_only_the_reason(out):
    html = page(out, "005930")
    (fcf,) = [d for d in blocks(html, tag="details") if d[1].get("data-k") == "fcf"]
    assert "<svg" not in fcf[2]
    assert "0이 아닙니다" in fcf[3] and "공시에서 필요한 계정을 찾지 못했다." in fcf[3]


def test_judged_detail_has_formula_threshold_basis_and_links(out):
    html = page(out, "005930")
    (om,) = [d for d in blocks(html, tag="details") if d[1].get("data-k") == "operating_margin"]
    text = " ".join(om[3].split())
    for term in ("계산식", "경계값", "이 선은 어디서", "뜻"):
        assert term in text
    assert 'href="../../m/operating_margin/"' in om[2] and "market/#d-operating_margin" in om[2]
    assert "fc-ru-full" in om[2] and "fc-ru-spark5" in om[2], "자·5년 선"
    lead = blocks(om[2], "fc-hl")[0][3]
    assert lead.startswith("영업이익률"), "머리 문장이 상세 첫 줄"


@pytest.mark.parametrize("code", CODES)
def test_board_text_never_ranks_the_company(out, code):
    html = page(out, code)
    (board,) = blocks(html, "fc-board")
    text = board[3]
    for basis in blocks(board[2], tag="dd"):
        text = text.replace(basis[3], " ")  # 경계값의 출처 문장(선의 출처)은 회사 자리가 아니다
    assert not RANK_WORDS.search(text), RANK_WORDS.search(text)
    assert banned.find(text) == []


# ── 위험 공시 배너 ─────────────────────────────────────────────────────


def test_banner_shows_a_major_disclosure_as_facts_with_the_dart_link(out):
    html = page(out, "005930")
    (banner,) = blocks(html, "fc-banner")
    text = " ".join(banner[3].split())
    assert "2026-11-20" in text and RiskKind.CAPITAL_RAISE.label in text and "유상증자결정" in text
    assert 'href="https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20261120000001"' in banner[2]
    assert 'href="#disclosures"' in banner[2] and "전체 목록(2건)" in text
    assert "소유상황" not in text, "MEDIUM 은 배너에 오르지 않는다"
    assert banned.find(text) == [] and not INTERPRETIVE.search(text), text
    assert "sig-red" not in banner[2] and "style=" not in banner[2], "빨강이 아니라 중립 테두리"
    # 목록('더 보기')에는 MEDIUM 도 그대로 있다
    (fold,) = [b for b in blocks(html, "fc-fold-b") if b[1].get("id") == "disclosures"]
    assert "소유상황보고서" in fold[3]


def test_banner_never_appears_for_medium_only_disclosures(out):
    html = page(out, "105560")
    assert "fc-banner" not in html
    assert "대량보유상황보고서" in html, "MEDIUM 은 '더 보기' 목록에만"
    medium = (RiskKind.MAJOR_SHAREHOLDER, RiskKind.INSIDER_TRADING)
    assert all(k.severity.rank < Severity.HIGH.rank for k in medium)


@pytest.mark.parametrize("severity_kind", [k for k in RiskKind if k.severity.rank >= Severity.HIGH.rank])
def test_banner_template_always_carries_the_dart_link(severity_kind):
    from fin_checkup.site.disclosures import _item
    from fin_checkup.site.pages.disclosures import risk_banner

    item = _item(disclosure("20261120000009", "제목", severity_kind.value))
    banner = risk_banner([item])
    assert banner is not None and banner.first.url.startswith("https://dart.fss.or.kr/")


async def test_no_banner_without_a_disclosure_feed(tmp_path):
    out = await _build(tmp_path, None, "nofeed")
    assert "fc-banner" not in page(out, "005930")
    assert 'id="disclosures"' in page(out, "005930"), "목록이 없어도 앵커는 남는다"


# ── 자원·JS ──────────────────────────────────────────────────────────


@pytest.mark.parametrize("code", CODES)
def test_no_external_js_css_or_cdn(out, code):
    html = page(out, code)
    for tag in blocks(html, tag="script") + blocks(html, tag="link"):
        src = tag[1].get("src") or (tag[1].get("href") if "stylesheet" in tag[1].get("rel", "") else "")
        assert not re.match(r"^\s*(?:[a-z]+:|//)", src or ""), src
    assert re.search(r'<script src="\.\./\.\./assets/board\.js" defer>', html)
    assert (out / "assets" / "board.js").exists()


def test_without_has_only_the_outline_is_lost():
    """`:has` 규칙은 테두리(outline)만 바꾼다 — 숨기기·열기는 `<details>` 와 board.js 가 한다."""
    from importlib.resources import files

    css = (files("fin_checkup.site") / "static" / "site.css").read_text(encoding="utf-8")
    rules = re.findall(r"([^{}]*:has\([^{}]*)\{([^}]*)\}", css)
    board_rules = [(sel, body) for sel, body in rules if "fc-pnl" in sel]
    assert board_rules
    for _sel, body in board_rules:
        props = {d.split(":")[0].strip() for d in body.split(";") if d.strip()}
        assert props <= {"outline", "outline-offset"}, props
    keys = {spec.key for spec in METRIC_DEFS}
    covered = set(re.findall(r'\[data-k="([a-z_]+)"\]\[open\]', css))
    assert covered == keys, keys ^ covered
    js = (files("fin_checkup.site") / "static" / "board.js").read_text(encoding="utf-8")
    assert "is-open" in js
    assert not re.search(r"querySelector(All)?\([^)]*:has", js), "JS 는 :has 에 기대지 않는다"
    assert ".fc-tile.is-open" in css


# ── 브라우저 ─────────────────────────────────────────────────────────


def test_fragment_opens_the_detail_without_js_and_tile_click_opens_with_js(out):
    with serve(out) as base, chromium() as browser:
        nojs = browser.new_context(java_script_enabled=False, viewport={"width": 390, "height": 844})
        p = nojs.new_page()
        p.goto(base + "c/005930/#m-operating_margin")
        p.wait_for_timeout(200)
        assert p.evaluate("document.getElementById('m-operating_margin').closest('details').open")
        nojs.close()
        ctx = browser.new_context(viewport={"width": 390, "height": 844})
        p = ctx.new_page()
        p.goto(base + "c/005930/")
        assert p.evaluate("document.querySelectorAll('.fc-mdet[open]').length") == 0
        assert not p.is_visible("[data-k=roe] > summary"), "JS 가 있으면 닫힌 상세 줄은 숨긴다"
        p.click("a.fc-tile[href='#m-roe']")
        p.wait_for_timeout(100)
        assert p.evaluate("document.getElementById('m-roe').closest('details').open")
        tile = "document.querySelector(\"a.fc-tile[href='#m-roe']\")"
        assert p.evaluate(tile + ".classList.contains('is-open')")
        width = p.evaluate("document.documentElement.scrollWidth")
        assert width <= 390, "390px 에서 가로로 밀리지 않는다"
        ctx.close()


# ── 값 칸·상태 글자 (옛 한눈에 보기 표의 약속을 타일로) ─────────────────────


@pytest.mark.parametrize("code", CODES)
def test_value_slot_never_shows_a_dash(out, code):
    """국내 재무제표에서 "-" 는 0 으로 읽힌다 — ⚫ 는 값 없음, ⊘ 는 판정하지 않음, 값 없는 판정은 사유."""
    for t in blocks(page(out, code), "fc-tile", tag="a"):
        (val,) = blocks(t[2], "fc-t-val")
        text = val[3].strip()
        assert text and text not in {"-", "—", "–"} and not text.startswith(("—", "–")), (t[1]["href"], text)


def test_states_get_their_own_words(out):
    """시드: 삼성 FCF ⚫, KB 안정성 ⊘ 넷(값은 참고로만), KB 매출액 증가율 ⊘(값 없음)."""
    samsung = {t[1]["href"]: t for t in blocks(page(out, "005930"), "fc-tile", tag="a")}
    assert "값 없음" in samsung["#m-fcf"][3] and "0이 아님" in samsung["#m-fcf"][3]
    kb = page(out, "105560")
    (debt,) = [d for d in blocks(kb, "fc-det") if d[1].get("id") == "m-debt_ratio"]
    assert "(참고만)" in debt[3], "⊘ 의 계산값은 판정 없이 참고로만"
    (growth,) = [d for d in blocks(kb, "fc-det") if d[1].get("id") == "m-revenue_growth"]
    assert "fc-ref" not in growth[2] and "해당 없음" in growth[3]


@pytest.mark.parametrize("code", CODES)
def test_tile_value_and_detail_headline_use_one_precision(out, code):
    """타일 13.07% 와 상세 머리 문장 13.1% 처럼 같은 값이 두 모양이면 다른 값으로 읽힌다."""
    html = page(out, code)
    dets = {d[1]["data-k"]: d for d in blocks(html, tag="details") if d[1].get("data-k")}
    checked = 0
    for t in blocks(html, "fc-tile", tag="a"):
        (val,) = blocks(t[2], "fc-t-val")
        if "is-num" not in classes(val):
            continue
        key = t[1]["href"].removeprefix("#m-")
        (lead,) = blocks(dets[key][2], "fc-hl")[:1]
        assert val[3].strip() in lead[3], (key, val[3], lead[3])
        checked += 1
    assert checked


def market_counts(out) -> dict[str, dict[str, int]]:
    """시장 전체 분포 페이지의 지표별 판정된 신호(🟢🟡🔴) 곳 수 — 패널의 판정 몫 목록에서."""
    text = (out / "market" / "index.html").read_text(encoding="utf-8")
    counts = {}
    for chunk in text.split('<div class="fc-mp-body" id="d-')[1:]:
        key, block = chunk.split('"', 1)
        block = block.split("</details>", 1)[0]
        found = re.findall(r'<li class="sig-(green|yellow|red)">.*?<b>([\d,]+)곳</b>', block, re.S)
        counts[key] = {sig: int(n.replace(",", "")) for sig, n in found}
    return counts


def test_red_details_say_how_common_red_is_with_the_market_page_numbers(out):
    """T6: 🔴 상세만 "판정된 J곳 중 R곳" — 곳 수는 시장 분포 페이지와 같다.

    분모는 🟢🟡🔴 — ⊘·⚫ 는 판정이 아니다(시장 페이지의 판정 몫과 같은 분모).
    """
    market = market_counts(out)
    seen = 0
    for code in CODES:
        for d in blocks(page(out, code), tag="details"):
            key = d[1].get("data-k", "")
            said = re.search(r"판정된 ([\d,]+)곳 중 ([\d,]+)곳\(([\d.]+)%\)", d[3])
            if "sig-red" not in classes(d):
                assert said is None, key
                continue
            assert said, key
            judged = sum(market[key].get(s, 0) for s in ("green", "yellow", "red"))
            assert (int(said[1]), int(said[2])) == (judged, market[key]["red"]), (key, said[0])
            assert float(said[3]) == pytest.approx(market[key]["red"] / judged * 100, abs=0.05)
            seen += 1
    assert seen, "시드에 위험 상세가 없다"


def test_flag_line_names_each_red_flag_when_there_are_some():
    """시드에는 위험 신호가 있는 회사가 없어 맨 위 부분 템플릿을 직접 그린다 — 이름 그대로, 해석 없이."""
    from types import SimpleNamespace

    from fin_checkup.metrics.redflags import RedFlag
    from fin_checkup.site.render import make_env

    flags = [
        RedFlag("partial_capital_impairment", "자본잠식률 50% 이상", "2024년 자본잠식률이 62.0%다."),
        RedFlag("consecutive_operating_loss", "4년 연속 영업손실", "2021~2024년 영업이익이 연속 음수다."),
    ]
    c = SimpleNamespace(
        name="가나", stock_code="000001", market="", year=2024, report_label="사업보고서",
        statement_label="연결재무제표", sector_label="일반", red_flags=flags, sector_notice="",
    )
    html = make_env().get_template("company/_summary.html").render(
        c=c, root="../../", entry=SimpleNamespace(pending_notice=None), period_months=12,
        company_headline_text="가나 2024 — 지표 17개", legend=[], risk_banner=None, peer_group=None,
    )
    (line,) = blocks(html, "fc-flagline")
    assert "위험 신호 2개" in line[3] and 'href="#red-flags"' in line[2]
    for flag in flags:
        assert flag.label in line[3]
    assert not INTERPRETIVE.search(line[3]) and banned.find(line[3]) == []


async def test_peer_sentences_place_the_company_without_ranking_it(tmp_path):
    """같은 업종이 있으면 '가운데 50%' 위치 문장이 붙는다 — 순위·백분위 숫자는 아니다(휴대폰에선 숨긴다)."""
    from test_site_sector import seed_group

    with Cache(tmp_path / "g.duckdb") as cache:
        seed_group(cache)
        out = tmp_path / "out"
        await build_site(cache, out, 2024, built_on=date(2026, 11, 21), images=False)
    html = page(out, "005930")
    peer = blocks(html, "is-peer")
    assert peer, "시드에 업종 위치 문장이 없다"
    for sentence in peer:
        assert not RANK_WORDS.search(sentence[3]) and "백분위" not in sentence[3], sentence[3]
    assert "fc-ru-q" in html or "가운데 50%" in html, "자에 업종 가운데 50% 구간"


def test_last_years_signal_belongs_to_the_last_years_value_shown():
    """재작성된 회사에서 작년 값은 올해 보고서, 신호는 작년 보고서를 쓰면 "-0.16% … 주의" 가 된다."""
    from fin_checkup.metrics.peers import SelfDelta
    from fin_checkup.metrics.signals import Signal
    from fin_checkup.site.board import previous_signal
    from fin_checkup.site.charts import SparkYear

    points = (SparkYear(2024, Signal.YELLOW, 0.4, "0.40%"),)
    delta = SelfDelta("roa", previous=-0.16, current=-2.27, higher_is_better=True, previous_signal=Signal.RED)
    assert previous_signal(points, 2025, delta) is Signal.RED
    assert previous_signal(points, 2025) is Signal.YELLOW
