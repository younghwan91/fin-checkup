"""첫 화면 = 도구 그 자체 (viz R4, `radical2/REPORT.md` §2) — 검색 → 한 줄 → 고정 예시 회사의 실제 보드와 주석
①~⑤(영업이익률 상세를 펼쳐 둠) → 같은 칸 두 해 → 문 3개 → 이번 주(데이터 기준일·시장 전체 공시) → 면책.

예시 회사는 고정(삼성전자 005930) — 크기·순위 말("매출액이 가장 큰")을 쓰지 않는다(PLAN "2차 시안 결정").
보드는 회사 페이지 보드 partial 그대로다. 주석 숫자는 데이터에서 나온다.
데이터가 모자라면 빈칸 대신 빌드가 실패한다.
"""

from __future__ import annotations

import html
import json
import re
from datetime import date

import pytest
from hub_seed import seed_site_cache

from fin_checkup.site import home_example
from fin_checkup.site.build import build_site
from fin_checkup.site.guard import check_home_example
from fin_checkup.storage import Cache


@pytest.fixture(scope="module")
async def out(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("landing")
    with Cache(tmp / "site.duckdb") as cache:
        seed_site_cache(cache)
        target = tmp / "out"
        await build_site(cache, target, 2024, built_on=date(2026, 11, 21))
    return target


def landing(out) -> str:
    return html.unescape((out / "index.html").read_text(encoding="utf-8"))


def company(out) -> str:
    return html.unescape((out / "c" / "005930" / "index.html").read_text(encoding="utf-8"))


def example(text: str) -> str:
    match = re.search(r'<section class="fc-example".*?</aside>\s*</div>\s*</section>', text, re.S)
    assert match, "첫 화면에 결과 예시가 없다"
    return match.group(0)


def notes(text: str) -> str:
    return re.search(r'<aside class="fc-home-notes".*?</aside>', text, re.S).group(0)


def plain(fragment: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", fragment))


def tiles(fragment: str) -> list[tuple[str, str, str]]:
    """(신호, 링크 끝 #m-key, 값) — 타일마다."""
    return re.findall(
        r'<a class="fc-tile sig-(\w+)[^"]*" href="[^"#]*(#[\w-]+)"[^>]*>'
        r'.*?<span class="fc-t-val[^"]*">([^<]*)<',
        fragment,
    )


def test_order_is_h1_search_line_example_doors_week(out):
    text = landing(out)
    marks = [
        "<h1",
        'type="search"',
        'class="fc-home-line"',
        'id="example-title"',
        'class="fc-doors"',
        'id="week-title"',
        'class="fc-disclaimer"',
    ]
    found = [text.index(m) for m in marks]
    assert found == sorted(found), dict(zip(marks, found, strict=True))
    assert "회사 이름을 넣으면 재무비율 17개가 신호로 나옵니다" in text
    assert '<button class="fc-search-go" type="submit">찾기</button>' in text
    line = plain(re.search(r'<p class="fc-home-line">.*?</p>', text, re.S).group(0))
    assert "DART" in line and "점수" in line


def test_example_board_is_the_company_pages_own_board(out):
    """같은 패널·같은 타일(신호·값·순서) — 꾸민 예시가 아니다. 타일은 그 회사 페이지의 같은 칸으로 간다."""
    pattern = r'<div class="fc-board" id="metrics">.*?</section>\s*</div>'
    board = re.search(pattern, example(landing(out)), re.S).group(0)
    real = re.search(pattern, company(out), re.S).group(0)
    assert tiles(board) == tiles(real) and len(tiles(board)) >= 10
    question = r'<h2 id="q-\w+">([^<]+)</h2>'
    assert re.findall(question, board) == re.findall(question, real)
    hrefs = re.findall(r'<a class="fc-tile[^"]*" href="([^"]+)"', board)
    assert hrefs and all(h.startswith("./c/005930/#") for h in hrefs)


def test_only_the_operating_margin_detail_is_open_with_annotations(out):
    ex = example(landing(out))
    opened = re.findall(r'<details class="fc-mdet[^"]*" data-k="(\w+)"( open)?>', ex)
    assert opened == [("operating_margin", " open")]
    focus = re.search(r'<a class="fc-tile[^"]*has-notes[^"]*" href="([^"]+)".*?</a>', ex, re.S)
    assert focus and focus.group(1) == "./c/005930/#m-operating_margin"
    assert re.findall(r'<i class="fc-anno" aria-hidden="true">(.)</i>', focus.group(0)) == ["③", "①", "②"]
    # 판정 칸의 계산식·경계값은 펼친 상세에 그대로 있다.
    detail = re.search(r'<div class="fc-det sig-\w+" id="m-operating_margin">.*?</details>', ex, re.S)
    detail = detail.group(0)
    assert "계산식" in detail and "경계값" in detail and "정상 7% 이상" in detail


def test_reading_notes_come_from_the_build_data(out):
    api = json.loads((out / "api" / "c" / "005930.json").read_text(encoding="utf-8"))
    om = next(m for m in api["metrics"] if m["key"] == "operating_margin")
    box = plain(notes(landing(out)))
    assert f"2024 사업연도 영업이익률 {om['value_text']}" in box
    assert "정상 7% 이상" in box  # 경계값 문장
    assert "7%↑ = 7% 이상" in box  # 화살표 뜻 — 펼친 칸의 첫 경계로
    for label in ("정상", "주의", "위험", "측정값", "해당 없음", "데이터 없음"):
        assert label in box, label  # 여섯 상태 범례


def test_same_cell_two_years_are_real_tiles(out):
    """앞 해(2022)는 그해 재무로 엔진을 다시 돌린 값. 시드: 영업이익 180 ÷ 매출 1,100 = 16.36%.
    2022 영업이익 증가율은 2021 재무가 없어 ⚫ — 0 이 아니라 '값 없음'."""
    box = notes(landing(out))
    pattern = r'<div class="fc-pair" role="group" aria-label="([^"]+)">(.*?)</div>\s*</div>'
    pairs = re.findall(pattern, box, re.S)
    assert [label for label, _ in pairs] == ["영업이익률 2022 → 2024", "영업이익 증가율 2022 → 2024"]
    om_before, om_after = tiles(pairs[0][1])
    assert om_before[2] == "16.36%" and om_before[1] == "#m-operating_margin"
    real = dict((k, (s, v)) for s, k, v in tiles(company(out)))
    assert (om_after[0], om_after[2]) == real["#m-operating_margin"]
    growth_before, growth_after = tiles(pairs[1][1])
    assert growth_before[0] == "unknown" and growth_before[2] == "값 없음"
    assert (growth_after[0], growth_after[2]) == real["#m-operating_income_growth"]


def test_example_company_is_named_as_fixed_without_size_or_rank_words(out):
    text = landing(out)
    assert "예시 회사는 고정: 삼성전자" in text
    for word in ("가장 큰", "매출액이 가장", "최대", "순위", "인기", "많이 본", "TOP", "상위", "추천"):
        assert word not in text, word


def test_three_doors_and_old_ids(out):
    text = landing(out)
    doors = re.search(r'<nav class="fc-doors".*?</nav>', text, re.S).group(0)
    assert re.findall(r'href="\./([^"]*)"', doors) == ["learn/first-read/", "market/", "agents/"]
    for ident in ("example-title", "fc-resume", "fc-q-home", "fc-r-home"):
        assert f'id="{ident}"' in text, ident


def test_guard_sees_the_example_and_catches_a_blank_one(out, tmp_path):
    assert check_home_example(out) == []
    broken = tmp_path / "broken"
    (broken / "c" / "005930").mkdir(parents=True)
    (broken / "c" / "005930" / "index.html").write_text("<html></html>", encoding="utf-8")
    (broken / "index.html").write_text(landing(out).replace('class="fc-pair"', 'class="x"'), encoding="utf-8")
    got = check_home_example(broken)
    assert len(got) == 1 and got[0].rule == "home" and "같은 칸 두 해" in str(got[0])


async def test_missing_example_data_fails_the_build_instead_of_a_blank(tmp_path, monkeypatch):
    """앞 해 재무가 없으면(여기서는 5년 앞을 요구) 조용히 빈칸을 그리지 않고 빌드가 멈춘다."""
    monkeypatch.setattr(home_example, "PAIR_GAP", 5)
    with Cache(tmp_path / "site.duckdb") as cache:
        seed_site_cache(cache)
        with pytest.raises(home_example.ExampleMissing, match="2019"):
            await build_site(cache, tmp_path / "out", 2024, built_on=date(2026, 11, 21))


def test_as_of_is_one_line_with_details_one_tap_away(out):
    text = landing(out)
    box = re.search(r'<aside class="fc-season[^"]*".*?</aside>', text, re.S).group(0)
    summary = re.search(r"<summary>(.*?)</summary>", box, re.S)
    assert summary, "기준일 상자는 접혀 있어야 한다"
    line = re.sub(r"<[^>]+>", "", summary.group(1))
    assert "2024 사업연도 사업보고서" in line and "상장사 3곳" in line and "2026-11-21" in line
    # 반영 전인 사업연도는 접힌 한 줄에서도 밝힌다.
    assert "2025 사업연도" in line
    assert "<details" in box and "<details open" not in box
    # 첫 화면에 기준일을 두 번 쓰지 않는다.
    assert text.count("데이터 기준: 2024 사업연도 사업보고서") == 1


def test_company_page_keeps_the_full_season_box(out):
    box = re.search(r'<aside class="fc-season[^"]*".*?</aside>', company(out), re.S).group(0)
    assert "<details" not in box and "보통 이때 새 숫자가 나옵니다" in box
