"""DART 인증키 없는 터미널 `checkup` — 공개 사이트 JSON 으로 (MCP 와 같은 길·같은 판정).

키가 없다고 멈추면 처음 온 사람은 키 발급부터 해야 한다. MCP 는 이미 키 없이 사이트 JSON 을 읽는다.
터미널도 같은 길을 쓰고, 출처가 '공개 사이트 (기준일 …)' 라는 것을 화면에 적는다.
"""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
import respx

from fin_checkup.cli import main
from fin_checkup.config import settings

FIXTURES = Path(__file__).parent / "fixtures" / "mcp"
BASE = "https://fin.example.test/fin-checkup/"
ROUTES = {
    "search-index.json": "search-index.json",
    "build.json": "build.json",
    "data/disclosures.json": "disclosures.json",
    "api/c/005930.json": "api_c_005930.json",
    "api/c/105560.json": "api_c_105560.json",
}


def fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


@pytest.fixture
def no_key(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "dart_api_key", "")
    monkeypatch.setattr(settings, "fin_checkup_db_path", tmp_path / "cache.duckdb")
    monkeypatch.setenv("FIN_CHECKUP_MCP_BASE_URL", BASE)
    monkeypatch.setenv("FIN_CHECKUP_MCP_CACHE_DIR", str(tmp_path / "site-cache"))


@pytest.fixture
def site(no_key):
    """사이트를 흉내 내는 라우터. 사이트 밖(DART 등)으로 나가는 요청은 respx 가 막는다."""
    with respx.mock(assert_all_called=False) as router:
        for path, name in ROUTES.items():
            router.get(BASE + path).mock(return_value=httpx.Response(200, json=fixture(name)))
        router.get(url__startswith=BASE).mock(return_value=httpx.Response(404))
        yield router


def test_checkup_without_a_key_reads_the_public_site(site, capsys):
    assert main(["checkup", "005930"]) == 0
    out = capsys.readouterr().out
    assert "삼성전자 (005930) — 2025년" in out
    assert "사업보고서 · 연결재무제표 기준" in out
    # 출처와 기준일을 숨기지 않는다 — DART 에서 방금 받은 값이 아니다.
    assert "공개 사이트" in out and fixture("api_c_005930.json")["built_on"] in out
    assert "🟢 영업이익률" in out and "13.07%" in out
    assert "면책" in out or "투자권유" in out


def test_keyless_checkup_keeps_not_applicable_and_missing_as_they_are(site, capsys):
    assert main(["checkup", "KB금융"]) == 0
    out = capsys.readouterr().out
    assert "⊘" in out and "⚫" in out
    assert "⊘" in out.split("요약:")[1] and "⚫" in out.split("요약:")[1]


def test_keyless_checkup_lists_candidates_for_an_ambiguous_name(site, capsys):
    assert main(["checkup", "삼성"]) == 1
    out = capsys.readouterr().out
    # 후보는 맞은 정도 → 이름 길이 → 이름순(지표로 줄 세우지 않는다)
    assert "여럿" in out and "006400  삼성SDI" in out
    assert "005930  삼성전자" in out
    assert "21곳 중 10곳" in out and "외 11곳" in out


def test_keyless_checkup_unknown_company(site, capsys):
    assert main(["checkup", "없는회사이름"]) == 1
    assert "찾지 못했습니다" in capsys.readouterr().out


def test_keyless_checkup_does_not_invent_another_year(site, capsys):
    assert main(["checkup", "005930", "--year", "2019"]) == 1
    out = capsys.readouterr().out
    assert "2025" in out and "2019" in out
    assert "setup" in out  # 다른 연도는 키를 넣으면 DART 에서 받는다


def test_keyless_checkup_says_clearly_when_the_site_is_down(no_key, capsys):
    with respx.mock(assert_all_called=False) as router:
        router.get(url__startswith=BASE).mock(return_value=httpx.Response(503))
        assert main(["checkup", "005930"]) == 1
    out = capsys.readouterr().out
    assert "공개 사이트" in out and "setup" in out
    assert "🟢" not in out


def test_every_metric_line_shows_its_formula_and_thresholds(site, capsys):
    """신호등은 계산식·경계값과 함께 나간다(docs/REGULATORY.md) — 터미널도 같다."""
    from fin_checkup.metrics.engine import METRIC_DEFS
    from fin_checkup.metrics.sector import Sector
    from fin_checkup.presentation import band_phrase

    defs = {d.key: d for d in METRIC_DEFS}
    for code in ("005930", "105560"):
        assert main(["checkup", code]) == 0
        out = capsys.readouterr().out
        doc = fixture(f"api_c_{code}.json")
        sector = Sector(doc["company"]["sector"])
        for raw in doc["metrics"]:
            assert f"계산식: {raw['formula']}" in out, raw["key"]
            band = defs[raw["key"]].band_for(sector)
            if raw["signal"]["key"] != "not_applicable" and band is not None:
                # 사이트(엔진 경계값)와 같은 문장 — JSON 의 8 을 8.0 으로 옮기면 '주의 0.0%' 가 된다.
                assert f"기준: {band_phrase(band, raw['unit'])}" in out, raw["key"]
