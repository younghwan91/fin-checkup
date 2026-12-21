"""검색 — 이름·종목코드·초성. 인덱스는 빌드 때 만들고, 브라우저는 작은 JS 로 거른다."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from datetime import date
from importlib.resources import files

import pytest
from hub_seed import seed_site_cache

from fin_checkup.site.build import build_site
from fin_checkup.site.hangul import chosung, normalize_name
from fin_checkup.storage import Cache

SEARCH_JS = files("fin_checkup.site") / "static" / "search.js"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("삼성전자", "ㅅㅅㅈㅈ"),
        ("SK하이닉스", "skㅎㅇㄴㅅ"),
        ("KB금융", "kbㄱㅇ"),
        ("까뮤이앤씨", "ㄲㅁㅇㅇㅆ"),  # 쌍자음
        ("삼성 전자", "ㅅㅅㅈㅈ"),  # 띄어쓰기는 검색에 방해만 된다
        ("(주)LG", "lg"),
        ("CJ ENM", "cjenm"),
        ("HLB글로벌", "hlbㄱㄹㅂ"),
        ("", ""),
    ],
)
def test_chosung_extracts_initial_consonants(text, expected):
    assert chosung(normalize_name(text)) == expected


def test_chosung_uses_the_jamo_people_type():
    """키보드로 치는 ㅅ 은 호환 자모(U+3145)다. 첫소리 자모(U+1109)로 만들면 아무것도 안 걸린다."""
    assert chosung("삼") == "ㅅ"


@pytest.fixture
async def out(tmp_path):
    with Cache(tmp_path / "site.duckdb") as cache:
        seed_site_cache(cache)
        target = tmp_path / "out"
        await build_site(cache, target, 2024, built_on=date(2026, 11, 21))
    return target


async def test_search_index_lists_every_company_page(out):
    index = json.loads((out / "search-index.json").read_text(encoding="utf-8"))
    assert index["year"] == 2024
    companies = index["companies"]
    assert [c["code"] for c in companies] == ["105560", "005930", "028300"], "이름순 (가나다)"
    samsung = next(c for c in companies if c["code"] == "005930")
    assert samsung == {
        "name": "삼성전자",
        "code": "005930",
        "market": "KOSPI",
        "sector": "일반",
        "chosung": "ㅅㅅㅈㅈ",
        "aliases": ["삼전"],
        "eng": "SAMSUNG ELECTRONICS CO,.LTD",
    }
    kb = next(c for c in companies if c["code"] == "105560")
    assert kb["aliases"] == ["케이비금융"], "로마자 약어는 표 없이 한글로 읽는다"
    assert kb["eng"] == "", "캐시에 영문명이 없으면 빈 값 — 지어내지 않는다"
    for c in companies:
        assert (out / "c" / c["code"] / "index.html").exists()


async def test_search_index_holds_no_metric_values(out):
    """검색 인덱스는 찾기용이다. 지표 값을 넣으면 순위표로 쓰이기 쉽다."""
    raw = (out / "search-index.json").read_text(encoding="utf-8")
    for word in ("signal", "value", "metric", "score"):
        assert word not in raw


async def test_every_page_loads_the_search_script_relatively(out):
    assert 'src="./assets/search.js"' in (out / "index.html").read_text(encoding="utf-8")
    company = (out / "c" / "005930" / "index.html").read_text(encoding="utf-8")
    assert 'src="../../assets/search.js"' in company
    assert 'data-root="../../"' in company, "JS 는 이 값으로 인덱스·회사 링크를 찾는다 (하위 경로 배포)"
    assert (out / "assets" / "search.js").exists()


# ── JS 매칭 (node 가 있으면 실제로 돌린다) ────────────────────────

ITEMS = [
    {"name": "삼성전자", "code": "005930", "chosung": "ㅅㅅㅈㅈ"},
    {"name": "삼성전자우", "code": "005935", "chosung": "ㅅㅅㅈㅈㅇ"},
    {"name": "삼성SDI", "code": "006400", "chosung": "ㅅㅅsdi"},
    {"name": "SK하이닉스", "code": "000660", "chosung": "skㅎㅇㄴㅅ"},
    {"name": "대한전선", "code": "001440", "chosung": "ㄷㅎㅈㅅ"},
]


def run_search(query: str) -> list[str]:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node 가 없다")
    script = (
        f"const s = require({json.dumps(str(SEARCH_JS))});"
        f"const r = s.search({json.dumps(ITEMS)}, {json.dumps(query)}, 10);"
        "process.stdout.write(JSON.stringify(r.map(x => x.code)));"
    )
    done = subprocess.run([node, "-e", script], capture_output=True, text=True, check=True, timeout=30)
    return json.loads(done.stdout)


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("ㅅㅅㅈㅈ", ["005930", "005935"]),
        ("삼성전자", ["005930", "005935"]),  # 정확히 같은 이름이 먼저
        ("005930", ["005930"]),
        ("0059", ["005930", "005935"]),
        ("하이닉스", ["000660"]),
        ("sk하이", ["000660"]),
        ("SK 하이닉스", ["000660"]),
        ("ㅈㅅ", ["001440"]),
        ("", []),
        ("   ", []),
        ("없는회사", []),
    ],
)
def test_js_search_matches_name_code_and_chosung(query, expected):
    assert run_search(query) == expected


def test_js_search_orders_by_match_then_name_not_by_any_metric():
    # '삼성' 은 셋 다 앞에서 맞는다 → 짧은 이름(삼성전자) → 이름순(삼성SDI < 삼성전자우). MCP _search 와 같다.
    assert run_search("삼성") == ["005930", "006400", "005935"]


# ── 조합 중·별칭·빈 결과·잘림·Enter (UX C12~C15) ──────────────────
# 이름은 라이브 색인(2026-12-14)에서 — "삼성" 21곳이 다 있어야 잘림 안내를 시험할 수 있다.

SAMSUNG = [
    ("삼성E&A", "028050"), ("삼성FN리츠", "448730"), ("삼성SDI", "006400"), ("삼성공조", "006660"),
    ("삼성물산", "028260"), ("삼성바이오로직스", "207940"), ("삼성생명", "032830"),
    ("삼성스팩10호", "000010"), ("삼성스팩11호", "000011"), ("삼성스팩12호", "000012"),
    ("삼성스팩13호", "000013"), ("삼성에스디에스", "018260"), ("삼성에피스홀딩스", "000014"),
    ("삼성전기", "009150"), ("삼성전자", "005930"), ("삼성제약", "001360"), ("삼성중공업", "010140"),
    ("삼성증권", "016360"), ("삼성출판사", "068290"), ("삼성카드", "029780"), ("삼성화재해상보험", "000810"),
]  # fmt: skip
OTHERS = [
    ("현대자동차", "005380"), ("현대차증권", "001500"), ("현대건설", "000720"), ("현대모비스", "012330"),
    ("카카오", "035720"), ("카카오뱅크", "323410"), ("카카오페이", "377300"), ("NAVER", "035420"),
    ("LG전자", "066570"), ("LG에너지솔루션", "373220"), ("KB금융", "105560"), ("한국전력공사", "015760"),
    ("한국전력기술", "052690"), ("POSCO홀딩스", "005490"), ("포스코퓨처엠", "003670"), ("케이티", "030200"),
    ("SK하이닉스", "000660"), ("대한전선", "001440"),
]  # fmt: skip


#: DART corpCode.xml 의 영문명(일부만 — 없는 회사는 빈 값).
ENG = {
    "005930": "SAMSUNG ELECTRONICS CO,.LTD", "006400": "SAMSUNG SDI CO.,LTD.",
    "009150": "SAMSUNG ELECTRO-MECHANICS CO.,LTD", "005380": "HYUNDAI MOTOR CO",
    "035420": "NAVER Corporation", "030200": "KT Corporation",
}  # fmt: skip


def _items() -> list[dict]:
    from fin_checkup.site.aliases import search_fields

    pairs = sorted(SAMSUNG + OTHERS)
    return [
        {"name": n, "code": c, "market": "KOSPI", **search_fields(c, n, ENG.get(c, ""))} for n, c in pairs
    ]


def node_eval(expr: str, items: list[dict] | None = None):
    """search.js 를 불러 `expr` 을 계산한다 (`s` = 모듈, `items` = 색인 항목)."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("node 가 없다")
    script = (
        f"const s = require({json.dumps(str(SEARCH_JS))});"
        f"const items = {json.dumps(items if items is not None else _items(), ensure_ascii=False)};"
        f"process.stdout.write(JSON.stringify({expr}));"
    )
    done = subprocess.run([node, "-e", script], capture_output=True, text=True, check=True, timeout=30)
    return json.loads(done.stdout)


# 두벌식으로 칠 때 입력칸이 거치는 값(조합 중에도 input 이벤트가 난다) — UX J2 의 29개 상태.
IME = {
    "005930": ["ㅅ", "사", "삼", "삼ㅅ", "삼서", "삼성", "삼성ㅈ", "삼성저", "삼성전", "삼성전ㅈ",
               "삼성전자"],
    "035720": ["ㅋ", "카", "캌", "카카", "카캉", "카카오"],
    "005380": ["ㅎ", "혀", "현", "현ㄷ", "현대", "현댖", "현대자", "현대잗", "현대자도", "현대자동",
               "현대자동ㅊ", "현대자동차"],
}  # fmt: skip


@pytest.mark.parametrize(("code", "state"), [(c, s) for c, seq in IME.items() for s in seq])
def test_js_search_keeps_the_company_while_hangul_is_composing(code, state):
    """조합 중인 글자("삼성ㅈ"·"현댖")에서도 목록이 비지 않고 찾는 회사가 들어 있다."""
    codes = node_eval(f"s.matchAll(items, {json.dumps(state)}).map(h => h.item.code)")
    assert code in codes, f"{state!r}: {codes[:5]}"


@pytest.mark.parametrize(
    ("query", "code", "via"),
    [
        ("현대차", "005380", "현대차"),  # KRX 종목 약명 — 현대차증권보다 먼저
        ("한국전력", "015760", "한국전력"),  # 한국전력기술보다 먼저
        ("한전", "015760", "한전"),
        ("네이버", "035420", "네이버"),
        ("naver", "035420", ""),
        ("엘지전자", "066570", "엘지전자"),  # 로마자 약어 읽기
        ("lg전자", "066570", ""),
        ("엘지엔솔", "373220", "엘지엔솔"),
        ("케이비금융", "105560", "케이비금융"),
        ("kt", "030200", "KT"),
        ("삼전", "005930", "삼전"),
        ("삼바", "207940", "삼바"),
        ("카뱅", "323410", "카뱅"),
        ("포스코홀딩스", "005490", "포스코홀딩스"),
        ("삼성전자", "005930", ""),
        ("ㅅㅅㅈㅈ", "005930", ""),
    ],
)
def test_js_search_puts_the_common_name_first_and_says_why(query, code, via):
    first = node_eval(f"(h => [h.item.code, h.via])(s.matchAll(items, {json.dumps(query)})[0])")
    assert first == [code, via]


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("Samsung Electronics", [["005930", 2, "SAMSUNG ELECTRONICS CO,.LTD"]]),
        ("samsung electronics co.,ltd", [["005930", 0, "SAMSUNG ELECTRONICS CO,.LTD"]]),
        ("hyundai", [["005380", 2, "HYUNDAI MOTOR CO"]]),
        ("electronics", [["005930", 3, "SAMSUNG ELECTRONICS CO,.LTD"]]),
    ],
)
def test_js_search_finds_dart_english_names(query, expected):
    """DART 영문명으로 찾는다 — "Samsung" 0건이던 것. 맞은 영문명을 결과에 보인다."""
    got = node_eval(f"s.matchAll(items, {json.dumps(query)}).map(h => [h.item.code, h.rank, h.via])")
    assert got == expected


def test_js_english_search_lists_every_samsung_with_an_english_name_in_name_order():
    codes = node_eval('s.matchAll(items, "samsung").map(h => h.item.code)')
    # 삼성전기·삼성전자·삼성SDI — 짧은 이름 → 이름순(MCP _search 와 같다), 영문명 없는 회사는 안 나온다.
    assert codes == ["009150", "005930", "006400"]


def test_js_search_finds_a_code_typed_without_leading_zeros():
    assert "005930" in node_eval('s.search(items, "5930", 10).map(x => x.code)')


def test_js_alias_never_outranks_an_exact_name():
    """별칭은 순위를 올리는 표가 아니다 — 이름이 그대로 같은 회사가 늘 먼저다."""
    assert node_eval('s.matchAll(items, "현대자동차").map(h => [h.item.code, h.rank])')[0] == ["005380", 0]
    # "현대" 는 이름 앞부분(1) 들이 별칭 앞부분(2)보다 먼저, 그 안에서는 이름순.
    ranked = node_eval('s.matchAll(items, "현대").map(h => h.rank)')
    assert ranked == sorted(ranked)


def test_js_status_says_when_nothing_matches():
    text = node_eval('s.statusText("테슬라", 0, 0)', [])
    assert "테슬라" in text and "없습니다" in text and "상장사" in text and "초성" in text
    assert node_eval('s.statusText("  ", 0, 0)', []) == ""


def test_js_status_says_when_the_list_is_cut():
    total, shown = node_eval('[s.matchAll(items, "삼성").length, s.search(items, "삼성", 10).length]')
    assert (total, shown) == (21, 10)
    status = node_eval('s.statusText("삼성", 21, 10)', [])
    assert status == "21곳 중 10곳만 보입니다. 이름을 더 입력해 보세요."
    assert node_eval('s.statusText("삼성전자", 1, 1)', []) == ""


@pytest.mark.parametrize(
    ("query", "code"),
    [
        ("현대차", "005380"),  # 별칭이 그대로 같다 — 현대차증권으로 가지 않는다
        ("삼성전자", "005930"),
        ("005930", "005930"),
        ("현대자동", "005380"),  # 후보가 하나뿐
        ("삼성", None),  # 21곳 — 이름순 첫 회사로 가 버리지 않는다
        ("ㅅㅅㅈ", None),
        ("테슬라", None),
    ],
)
def test_js_enter_goes_only_to_a_single_exact_match(query, code):
    pick = node_eval(f"(p => p && p.code)(s.enterPick(s.matchAll(items, {json.dumps(query)})))")
    assert pick == code


def test_js_and_mcp_search_agree():
    """사이트 검색과 MCP search_companies 는 같은 규칙이다 — 한쪽만 고치면 여기서 걸린다."""
    from fin_checkup.mcp.core import _search

    items = _items()
    queries = [s for seq in IME.values() for s in seq] + [
        "현대차", "한전", "네이버", "엘지전자", "kb", "5930", "전자", "ㅈㅅ", "삼성", "포스코",
        "없는회사", "카뱅", "Samsung", "samsung electronics", "electronics", "kt", "naver", "HYUNDAI MOTOR",
    ]  # fmt: skip
    each = "q => s.matchAll(items, q).map(h => [h.item.code, h.rank, h.via])"
    js = node_eval(f"{json.dumps(queries, ensure_ascii=False)}.map({each})", items)
    py = [[[item["code"], rank, via] for rank, via, item in _search(items, q)] for q in queries]
    assert dict(zip(queries, js, strict=True)) == dict(zip(queries, py, strict=True))


def test_alias_is_dropped_when_the_company_name_changed():
    """표를 만들 때와 이름이 다르면(사명 변경·코드 재사용) 옛 별칭을 다른 회사에 붙이지 않는다."""
    from fin_checkup.site.aliases import ALIASES, aliases_for

    assert aliases_for("005380", "현대자동차") == ["현대차"]
    assert aliases_for("005380", "다른회사") == []
    bases = {"KRX 종목 약명", "한글 표기", "줄임말"}
    assert all(a.basis in bases for a in ALIASES), "근거 없는 별칭은 넣지 않는다"


def test_search_box_has_a_status_line_for_screen_readers(out):
    html = (out / "index.html").read_text(encoding="utf-8")
    assert re.search(r'<p class="fc-search-status" role="status" aria-live="polite">', html)
    assert '<button class="fc-search-more" type="button" hidden>' in html


def test_browser_search_box_keeps_results_says_why_and_enters_only_on_exact(out):
    """실제 페이지에서: 조합 중 상태에도 목록, 별칭 표시, 빈 결과 안내, Enter 규칙."""
    from site_browser import chromium, serve

    with serve(out) as base, chromium() as browser:
        page = browser.new_page()
        page.goto(base)
        box = page.locator("#fc-q-home")
        form = page.locator("form.fc-search").filter(has=box)
        items = form.locator(".fc-results li")

        box.fill("삼서")  # 조합 중 — 글자로는 "삼성전자" 의 앞부분이 아니다
        items.first.wait_for()
        assert "삼성전자" in items.first.inner_text()

        box.fill("케이비")  # KB금융의 한글 읽기
        items.first.wait_for()
        assert "(케이비금융)" in items.first.inner_text()

        box.fill("테슬라")
        status = form.locator(".fc-search-status")
        status.wait_for()
        assert "검색 결과가 없습니다" in status.inner_text()
        assert items.count() == 0

        box.fill("케이비금융")
        items.first.wait_for()
        box.press("Enter")
        page.wait_for_url(base + "c/105560/")
