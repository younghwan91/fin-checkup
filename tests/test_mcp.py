"""MCP 서버 — 출처(사이트 JSON·캐시·로컬 DB), 도구 결과, MCP 배선, 넘지 않는 선.

HTTP 는 respx 로 막고 실제 사이트에서 복사한 JSON(`tests/fixtures/mcp/`)을 돌려준다 — 삼성전자(일반, 🟢·⚪),
KB금융(은행·금융지주, ⊘). 2026-12-21 판 — 두 회사에 ⚫ 가 없어 ⚫ 는 엔진·정적 JSON 생성기로 만들어 끼운다.
네트워크 없이 돈다.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest
import respx
from hub_seed import seed_site_cache
from mcp import Client, StdioServerParameters

from fin_checkup.disclaimer import DISCLAIMER
from fin_checkup.explain import banned
from fin_checkup.mcp import core
from fin_checkup.mcp.client import LocalSource, NotFound, SiteSource, SourceError, source_from_env
from fin_checkup.mcp.server import build_server
from fin_checkup.metrics import engine
from fin_checkup.storage import Cache

FIXTURES = Path(__file__).parent / "fixtures" / "mcp"
#: diagnose_company 결과 크기 상한(UTF-8 바이트) — `test_diagnose_result_stays_small`.
#: 19,500 → 25,000 (viz R8) → 26,100 (R8 후속): 픽스처를 2026-12-21 공개 사이트 JSON
#: (q1·q3·summary_ko 가 있는)으로 새로 뜨고 headline 을 lead·template 로 줄인 뒤 최대 25,648 바이트(105560).
#: 여유 ~0.45KB.
MCP_DIAGNOSE_MAX_BYTES = 26_100
BASE = "https://fin.example.test/fin-checkup/"
ROUTES = {
    "search-index.json": "search-index.json",
    "build.json": "build.json",
    "data/disclosures.json": "disclosures.json",
    "api/c/005930.json": "api_c_005930.json",
    "api/c/105560.json": "api_c_105560.json",
}
TOOLS = {
    "search_companies",
    "diagnose_company",
    "explain_metric",
    "compare_companies",
    "recent_risk_disclosures",
    "data_status",
    "setup_status",
    "setup_guide",
}


def fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


@pytest.fixture
def site():
    """사이트 전체를 흉내 내는 respx 라우터. 없는 경로는 404."""
    with respx.mock(base_url=BASE, assert_all_called=False) as router:
        for path, name in ROUTES.items():
            router.get(path, name=path).mock(
                return_value=httpx.Response(200, json=fixture(name), headers={"ETag": f'"{name}"'})
            )
        router.get(url__regex=r".*").mock(return_value=httpx.Response(404))
        yield router


@pytest.fixture
async def source(site, tmp_path):
    src = SiteSource(BASE, cache_dir=tmp_path / "cache")
    yield src
    await src.aclose()


def proper_nouns() -> list[str]:
    """데이터(회사 이름·공시 제목)는 우리가 쓴 문장이 아니다 — 금지 표현 검사에서 걷어낸다."""
    names = [c["name"] for c in fixture("search-index.json")["companies"]]
    titles = [i["report_nm"] for i in fixture("disclosures.json")["items"]]
    corp = [i["corp_name"] for i in fixture("disclosures.json")["items"]]
    return names + titles + corp


# ── 출처: 캐시·ETag·장애 ───────────────────────────────────────────


class Clock:
    def __init__(self) -> None:
        self.now = 1_000_000.0

    def __call__(self) -> float:
        return self.now


async def test_site_source_caches_in_memory_then_revalidates_with_etag(tmp_path):
    clock = Clock()
    with respx.mock(base_url=BASE) as router:
        route = router.get("build.json").mock(
            side_effect=[
                httpx.Response(200, json={"fiscal_year": 2025}, headers={"ETag": '"v1"'}),
                httpx.Response(304),
            ]
        )
        src = SiteSource(BASE, cache_dir=None, ttl=600, clock=clock)
        first = await src.build_info()
        again = await src.build_info()
        assert route.call_count == 1 and again.data == first.data == {"fiscal_year": 2025}

        clock.now += 601
        revalidated = await src.build_info()
        assert route.call_count == 2
        assert route.calls.last.request.headers["If-None-Match"] == '"v1"'
        assert revalidated.data == {"fiscal_year": 2025} and not revalidated.stale
        await src.aclose()


async def test_site_source_disk_cache_survives_a_restart(tmp_path):
    with respx.mock(base_url=BASE) as router:
        route = router.get("build.json").mock(return_value=httpx.Response(200, json={"a": 1}))
        first = SiteSource(BASE, cache_dir=tmp_path)
        await first.build_info()
        await first.aclose()
        second = SiteSource(BASE, cache_dir=tmp_path)
        assert (await second.build_info()).data == {"a": 1}
        assert route.call_count == 1
        await second.aclose()


async def test_network_failure_uses_stale_copy_and_says_so(tmp_path):
    clock = Clock()
    with respx.mock(base_url=BASE) as router:
        router.get("build.json").mock(
            side_effect=[httpx.Response(200, json={"a": 1}), httpx.ConnectError("down")]
        )
        src = SiteSource(BASE, cache_dir=None, ttl=10, clock=clock)
        await src.build_info()
        clock.now += 11
        stale = await src.build_info()
        assert stale.stale and stale.data == {"a": 1}
        await src.aclose()


async def test_network_failure_without_cache_is_a_clear_error_not_a_guess():
    with respx.mock(base_url=BASE) as router:
        router.get("build.json").mock(side_effect=httpx.ConnectError("down"))
        src = SiteSource(BASE, cache_dir=None)
        with pytest.raises(SourceError, match="받지 못했습니다") as err:
            await src.build_info()
        assert "추정해 채우지 않습니다" in str(err.value)
        await src.aclose()


async def test_missing_company_file_is_not_found_not_network_error(source):
    with pytest.raises(NotFound):
        await source.company("999999")


def test_source_from_env_defaults_to_the_live_site_and_local_on_request(tmp_path):
    from fin_checkup.config import Settings

    no_key = Settings(_env_file=None, dart_api_key="")
    site = source_from_env({"FIN_CHECKUP_MCP_CACHE_DIR": str(tmp_path)}, settings=no_key)
    assert site.mode == "site" and site.base_url == "https://younghwan91.github.io/fin-checkup/"
    local = source_from_env(
        {"FIN_CHECKUP_MCP_SOURCE": "local", "FIN_CHECKUP_DB_PATH": str(tmp_path / "x.duckdb")}
    )
    assert local.mode == "local"
    off = source_from_env({"FIN_CHECKUP_MCP_CACHE_DIR": "off"}, settings=no_key)
    assert off.cache_dir is None


# ── 회사 찾기 ─────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("query", "code"),
    [("삼성전자", "005930"), ("005930", "005930"), ("ㅅㅅㅈㅈ", "005930"), ("kb금융", "105560")],
)
async def test_search_by_name_code_and_initials(source, query, code):
    out = await core.search_companies(source, query)
    assert out["results"][0]["stock_code"] == code
    assert out["results"][0]["page_url"] == f"{BASE}c/{code}/"
    assert out["disclaimer"] == DISCLAIMER


async def test_search_orders_by_match_then_length_then_name_not_by_metric(source):
    out = await core.search_companies(source, "삼성", limit=50)
    names = [r["name"] for r in out["results"]]
    # 전부 접두 일치(같은 순위) → 짧은 이름(검색어가 더 많이 덮는 이름) → 이름순. 지표로 줄 세우지 않는다.
    assert names == sorted(names, key=lambda n: (len(n), n))
    assert "지표" in out["note"]


async def test_search_finds_an_alias_and_a_composing_name_and_says_which_alias(tmp_path):
    """별칭(현대차)은 그 회사를 앞에 두고 어떤 별칭으로 맞았는지 알린다. 조합 중인 글자(현댖)도 찾는다."""

    def row(name, code, aliases):
        brief = {"name": name, "code": code, "market": "KOSPI", "sector": ""}
        return {**brief, "chosung": "", "aliases": aliases}

    hyundai = [row("현대자동차", "005380", ["현대차"]), row("현대차증권", "001500", [])]
    index = {"year": 2025, "companies": hyundai}
    with respx.mock(base_url=BASE, assert_all_called=False) as router:
        router.get("search-index.json").mock(return_value=httpx.Response(200, json=index))
        src = SiteSource(BASE, cache_dir=None)
        try:
            out = await core.search_companies(src, "현대차")
            composing = await core.search_companies(src, "현댖")
            found, candidates, total = await core.resolve_company(src, "현대차")
        finally:
            await src.aclose()
    hits = [(r["stock_code"], r["matched_alias"]) for r in out["results"]]
    assert hits == [("005380", "현대차"), ("001500", None)]
    assert [r["stock_code"] for r in composing["results"]] == ["005380"]
    assert found is not None and found["code"] == "005380", "별칭이 그대로 같으면 그 회사"
    assert candidates == [] and total == 1


async def test_search_finds_a_dart_english_name(tmp_path):
    """"Samsung" 0건이던 것 — DART 영문명으로 찾고, 맞은 영문명을 matched_alias 로 알린다."""
    eng = "SAMSUNG ELECTRONICS CO,.LTD"
    base = {"market": "KOSPI", "sector": ""}
    rows = [
        {**base, "name": "삼성전자", "code": "005930", "chosung": "ㅅㅅㅈㅈ", "eng": eng},
        {**base, "name": "삼성물산", "code": "028260", "chosung": "ㅅㅅㅁㅅ", "eng": ""},
    ]
    with respx.mock(base_url=BASE, assert_all_called=False) as router:
        router.get("search-index.json").mock(return_value=httpx.Response(200, json={"companies": rows}))
        src = SiteSource(BASE, cache_dir=None)
        try:
            out = await core.search_companies(src, "Samsung")
            found, _, _ = await core.resolve_company(src, "samsung electronics co.,ltd")
        finally:
            await src.aclose()
    assert [(r["stock_code"], r["matched_alias"]) for r in out["results"]] == [("005930", eng)]
    assert found is not None and found["code"] == "005930"


async def test_search_reads_an_old_index_without_aliases(source):
    """별칭이 생기기 전의 사이트 색인(aliases 없음)도 그대로 읽는다."""
    out = await core.search_companies(source, "KB금융")
    assert out["results"][0]["stock_code"] == "105560"
    assert out["results"][0]["matched_alias"] is None


async def test_search_says_how_many_matched_and_how_many_were_left_out(source):
    """'삼성' 은 21곳에 걸린다. 10곳만 보여 주면서 그 사실을 말하지 않으면 삼성전자가 없다고 오해한다."""
    out = await core.search_companies(source, "삼성")
    assert out["count"] == 10 and out["total"] == 21
    assert "005930" in [r["stock_code"] for r in out["results"]]  # 접두 일치 중 짧은 이름 먼저
    assert "21곳 중 10곳" in out["note"] and "외 11곳" in out["note"]


async def test_search_note_has_no_left_out_count_when_everything_fits(source):
    out = await core.search_companies(source, "삼성", limit=50)
    assert out["count"] == out["total"] == 21 and "외 " not in out["note"]


async def test_exact_and_prefix_matches_come_before_names_that_only_contain_the_query(source):
    out = await core.search_companies(source, "성", limit=50)
    names = [r["name"] for r in out["results"]]
    # 앞부분 일치가 이름 안 일치(삼성…)보다 먼저. 이름 길이는 같은 순위 안에서만 본다
    assert names[0] == "성원에너텍"
    assert all("성" in n for n in names[1:]) and len(names) == out["total"]
    out = await core.search_companies(source, "kb금융")
    assert out["results"][0]["name"] == "KB금융" and out["total"] == 1


async def test_empty_search_is_an_input_error(source):
    with pytest.raises(core.ToolInputError):
        await core.search_companies(source, "  ")


# ── 진단 ─────────────────────────────────────────────────────────


async def test_diagnose_samsung_returns_every_metric_with_formula_threshold_and_why(source):
    out = await core.diagnose_company(source, "삼성전자")
    assert out["status"] == "ok"
    assert out["company"]["stock_code"] == "005930"
    assert out["company"]["page_url"] == f"{BASE}c/005930/"
    assert [m["key"] for m in out["metrics"]] == [d.key for d in engine.METRIC_DEFS]
    for m in out["metrics"]:
        assert m["formula"] and m["threshold_text"] and m["signal"]
        assert m["why"], m["key"]
        assert m["explain_url"] == f"{BASE}m/{m['key']}/"
    op = next(m for m in out["metrics"] if m["key"] == "operating_margin")
    raw = next(m for m in fixture("api_c_005930.json")["metrics"] if m["key"] == "operating_margin")
    assert op["value"] == raw["value"] and op["value_text"] == raw["value_text"]
    assert op["signal"] == raw["signal"] == {"key": "green", "emoji": "🟢", "label": "정상"}
    assert op["peer"]["median_text"] == raw["peer"]["median_text"] and op["peer"]["scope"] == "industry"
    assert op["delta"] == {k: raw["delta"][k] for k in ("previous", "improved", "summary")}
    assert op["value"] == raw["delta"]["current"]  # delta.current 는 value 와 같아 MCP 에서는 뺀다
    assert "7% 이상" in op["why"]  # 경계값 구간이 이유 문장에 그대로
    assert out["disclaimer"] == DISCLAIMER
    assert "disclaimer" in out["presentation_guidance"]
    assert any("opendart" in s["url"] for s in out["sources"])
    assert out["summary"][0].startswith("삼성전자(005930, KOSPI) 2025 사업연도")


async def test_diagnose_includes_the_companys_recent_risk_disclosures_as_facts(source):
    out = await core.diagnose_company(source, "005930")
    items = out["recent_risk_disclosures"]
    assert len(items) == 1
    assert items[0]["dart_url"].startswith("https://dart.fss.or.kr/dsaf001/main.do?rcpNo=")
    assert items[0]["category_label"] and items[0]["what_this_type_is"]
    assert out["disclosure_window"] == {"begin": "2026-11-16", "end": "2026-11-22"}


def _missing_metric_json(key: str) -> dict:
    """계정이 하나도 없는 공시로 엔진이 낸 ⚫ 를 정적 JSON 생성기(`site.pages.api`)에 그대로 통과시킨 칸.

    2026-12-21 사이트 JSON 의 두 회사에는 ⚫ 가 없다(KB금융 매출 지표는 은행·금융지주 분류가 생겨 ⊘ 가 됐다).
    """
    from fin_checkup.metrics.engine import checkup
    from fin_checkup.metrics.signals import Signal
    from fin_checkup.models import Financials, FsDiv, ReportCode
    from fin_checkup.site.pages import api

    base = dict(corp_code="1", bsns_year=2025, reprt_code=ReportCode.ANNUAL, fs_div=FsDiv.CFS)
    metric = checkup(Financials(**base)).by_key(key)
    assert metric is not None and metric.signal is Signal.UNKNOWN
    return api._metric(metric, None, None, "KRW")


async def test_diagnose_keeps_missing_as_none_and_not_applicable_with_alternative(site, source):
    doc = fixture("api_c_005930.json")
    doc["metrics"] = [
        _missing_metric_json(m["key"]) if m["key"] == "operating_margin" else m for m in doc["metrics"]
    ]
    site.routes["api/c/005930.json"].mock(return_value=httpx.Response(200, json=doc))
    samsung = await core.diagnose_company(source, "005930")
    missing = next(m for m in samsung["metrics"] if m["key"] == "operating_margin")
    assert missing["signal"]["key"] == "unknown" and missing["value"] is None
    assert missing["value_text"] == "데이터 없음"
    assert "데이터 없음" in missing["why"] and "0으로 채우지" in missing["why"]
    assert missing["note"] == ""
    assert any("⚫ 데이터 없음:" in f for f in samsung["summary"])

    out = await core.diagnose_company(source, "KB금융")
    by_key = {m["key"]: m for m in out["metrics"]}
    na = by_key["current_ratio"]
    assert na["signal"]["key"] == "not_applicable" and "thresholds" not in na
    assert "대신 볼 것" in na["why"]
    # ⊘·⚫ 의 note 는 why 가 다시 말한다(사유 + 대신 볼 것) — 같은 말을 두 번 싣지 않는다.
    assert na["note"] == ""
    assert by_key["roe"]["note"] == next(
        m["note"] for m in fixture("api_c_105560.json")["metrics"] if m["key"] == "roe"
    )


RANK = re.compile(r"상위\s*\d+\s*%|하위\s*\d+\s*%|최상위|최하위")


@pytest.mark.parametrize("code", ["005930", "105560"])
async def test_diagnose_never_ranks_even_from_an_older_site_json(source, code):
    """픽스처는 옛 사이트 JSON("…중 상위 10%")이다 — MCP 는 그 문장을 옮기지 않고 다시 쓴다."""
    out = await core.diagnose_company(source, code)
    text = json.dumps(out, ensure_ascii=False)
    assert not RANK.search(text), RANK.search(text).group(0)
    peers = [m["peer"] for m in out["metrics"] if m["peer"]]
    assert peers and all(p["summary"].startswith("동종업계 ") and "중앙값" in p["summary"] for p in peers)


async def test_diagnose_places_the_value_when_the_site_json_has_the_distribution(site):
    """새 사이트 JSON(q1·q3 가 있는)이면 사이트 분포 띠와 같은 자리 말이 MCP 에도 나온다."""
    doc = fixture("api_c_005930.json")
    op = next(m for m in doc["metrics"] if m["key"] == "operating_margin")
    op["peer"].update(p10=-5.0, q1=0.5, q3=5.0, p90=9.0, position="above")
    site.routes["api/c/005930.json"].mock(return_value=httpx.Response(200, json=doc))
    src = SiteSource(BASE, cache_dir=None)
    try:
        out = await core.diagnose_company(src, "005930")
    finally:
        await src.aclose()
    peer = next(m for m in out["metrics"] if m["key"] == "operating_margin")["peer"]
    assert peer["position"] == "above"
    assert peer["summary"] == "동종업계 294개사 중앙값 2.00% · 이 회사는 가운데 50%(0.50% ~ 5.00%) 위"


def _schemas():
    from fin_checkup.site.pages.openapi import schemas

    def strict(node):
        if isinstance(node, dict):
            node = {k: strict(v) for k, v in node.items()}
            if node.get("type") == "object" and "properties" in node:
                node.setdefault("additionalProperties", False)
                node.pop("required", None)  # MCP 는 되풀이하는 기계용 숫자를 뺀다 — 이름·모양만 잰다
            return node
        return [strict(v) for v in node] if isinstance(node, list) else node

    return strict(schemas())


def _validator(components, name):
    from jsonschema import Draft202012Validator

    schema = {"$ref": f"#/components/schemas/{name}", "components": {"schemas": components}}
    return Draft202012Validator(schema)


#: MCP 지표 칸에만 있는 필드 — 정적 JSON 에는 없다(이유 문장·해설 링크).
MCP_ONLY = {"why", "headline", "explain_url"}


@pytest.mark.parametrize("code", ["005930", "105560"])
async def test_mcp_metric_has_the_static_json_metric_schema(source, code):
    """MCP 결과와 정적 JSON 은 한 스키마 — `signal`·`peer`·`delta`·scope 이름과 모양이 같다(MCP 는 부분집합).

    스킬 문서(`signal.emoji`, `peer.summary`, `delta.summary`)가 두 경로에 똑같이 맞는다.
    예전엔 signal 이 문자열, delta 가 last_year, peer.scope 가 "동종업계" 였다.
    """
    components = _schemas()
    metric = _validator(components, "Metric")
    signal = _validator(components, "Signal")
    out = await core.diagnose_company(source, code)
    assert set(out["metrics"][0]["signal"]) == {"key", "emoji", "label"}
    for m in out["metrics"]:
        assert MCP_ONLY <= set(m), m["key"]
        shared = {k: v for k, v in m.items() if k not in MCP_ONLY}
        errors = [e.message for e in metric.iter_errors(shared)]
        assert not errors, (m["key"], errors)
    compared = await core.compare_companies(source, ["005930", "105560"])
    for row in compared["metrics"]:
        for value in row["values"]:
            assert not [e.message for e in signal.iter_errors(value["signal"])], value


@pytest.mark.parametrize("code", ["005930", "105560"])
async def test_diagnose_result_stays_small(source, code):
    """에이전트가 매번 읽는 결과다. 중복(why 의 업종·작년 괄호, ⊘ note, site_*)을 다시 붙이면 여기서 막힌다.

    2026-12-21 픽스처 실측(UTF-8): 005930 20,518 → 18,970 바이트, 105560 20,665 → 18,906 바이트.
    지금 사이트 JSON 에는 summary_ko·agent_guidance 가 더 있어 예전 MCP 는 약 1KB 를 더 되풀이했다.
    viz R8(질문 묶음 groups + 지표마다 headline): 005930 19,097 → 24,563, 105560 19,033 → 23,499 바이트.
    그 픽스처는 2026-11-22 판이라 peer 에 q1·q3 가 없어 크기를 덜 쟀다. 2026-12-21 공개 사이트 JSON 으로
    새로 뜬 픽스처에서 R8 그대로면 005930 28,153 · 105560 26,080 바이트, headline 을 lead·template 로 줄여
    005930 24,775 · 105560 25,648 바이트. 사이트 부제(작년·업종 문장)는 같은 칸 delta·peer 의 summary 가,
    계산식·경계값·경계값 근거는 같은 칸 formula·threshold_text 와 legend 가 말한다
    — headline 에 다시 싣지 않는다.
    """
    out = await core.diagnose_company(source, code)
    size = len(json.dumps(out, ensure_ascii=False).encode("utf-8"))
    assert size <= MCP_DIAGNOSE_MAX_BYTES, size
    assert not {"site_summary_ko", "site_agent_guidance"} & set(out)
    assert all(set(m["headline"]) == HEADLINE_KEYS for m in out["metrics"])


# ── 질문 묶음(groups)과 머리 문장(headline) — 회사 페이지 보드와 같은 구조 (viz R8) ──

#: 머리 문장에 오면 순위로 읽히는 말 — `tests/test_site_board.py` 의 RANK_WORDS 와 같다.
RANK_WORDS = re.compile(r"상위|하위|최상위|최하위|순위|등수|\d+\s*위(?!험)|\btop\s*-?\d+", re.IGNORECASE)
#: 묶음 하나에 붙으면 판정·합산이 되는 필드.
VERDICT_FIELDS = {
    "signal", "signals", "count", "counts", "verdict", "score", "grade", "color", "colour", "summary",
}


#: MCP 머리 문장의 칸 — 굵은 한 줄과 그 틀 이름. 부제(details)·계산식·경계값·근거는 싣지 않는다.
HEADLINE_KEYS = {"template", "lead"}


def _headline_texts(out):
    return [m["headline"]["lead"] for m in out["metrics"]]


@pytest.mark.parametrize("code", ["005930", "105560"])
async def test_groups_are_the_five_board_questions_covering_every_metric_once_in_category_order(source, code):
    """사이트 보드 패널과 같은 질문·같은 순서(엔진 `Category`). 지표 17개가 한 번씩, 받은 지표 순서 그대로."""
    from fin_checkup.site.board import PANELS

    out = await core.diagnose_company(source, code)
    groups = out["groups"]
    assert [g["key"] for g in groups] == [c.value for c in engine.Category]
    assert [g["question"] for g in groups] == [PANELS[c][1] for c in engine.Category]
    flat = [k for g in groups for k in g["metrics"]]
    assert flat == [m["key"] for m in out["metrics"]]
    assert sorted(flat) == sorted(d.key for d in engine.METRIC_DEFS) and len(flat) == len(set(flat)) == 17
    category = {m["key"]: m["category"] for m in out["metrics"]}
    for g in groups:
        assert g["metrics"] and all(category[k] == g["key"] for k in g["metrics"])


def test_guidance_policy_and_skill_say_how_to_present_groups_and_headlines():
    """보여 주는 법·넘지 않는 선·스킬 문서가 새 필드를 같은 말로 안내한다. 스킬 문서의 질문은 상수와 같다."""
    from fin_checkup.presentation import CATEGORY_QUESTIONS

    for text in (core.PRESENTATION_GUIDANCE, core.POLICY):
        assert "groups" in text and "headline" in text
        assert "판정·신호 개수·점수" in text
        assert "details" not in text  # MCP 머리 문장에는 부제가 없다 — 없는 칸을 옮기라고 하지 않는다.
    skill_md = Path(__file__).parents[1] / "plugins/fin-checkup/skills/diagnose/SKILL.md"
    skill = skill_md.read_text(encoding="utf-8")
    assert "·".join(CATEGORY_QUESTIONS.values()) in skill.replace("·\n  ", "·")
    assert "headline" in skill and "groups" in skill
    assert "`details`" not in skill


@pytest.mark.parametrize("code", ["005930", "105560"])
async def test_groups_carry_no_verdict_count_colour_or_score(source, code):
    out = await core.diagnose_company(source, code)
    for g in out["groups"]:
        assert set(g) == {"key", "question", "metrics"}, g
        assert not VERDICT_FIELDS & set(g)
        assert not re.search("[🟢🟡🔴⚪⊘⚫]|[0-9]", g["question"]), g["question"]


@pytest.mark.parametrize("code", ["005930", "105560"])
async def test_every_metric_has_a_headline_without_ranking_words(source, code):
    """머리 문장은 lead 한 줄과 그 틀(template). 순위 말·금지 표현이 없다.

    옛 JSON 의 '상위 N%' 도 옮기지 않는다.
    """
    from fin_checkup.presentation import T_JUDGED, T_MISSING, T_NEUTRAL, T_NOT_APPLICABLE, T_ZONE

    out = await core.diagnose_company(source, code)
    for m in out["metrics"]:
        h = m["headline"]
        assert set(h) == HEADLINE_KEYS, m["key"]
        assert isinstance(h["lead"], str) and h["lead"], m["key"]
        assert h["template"] in {T_MISSING, T_NOT_APPLICABLE, T_JUDGED, T_ZONE, T_NEUTRAL}, m["key"]
    texts = _headline_texts(out)
    assert not [t for t in texts if RANK_WORDS.search(t)]
    assert core.banned_in(texts, proper_nouns()) == []
    # ⚫ 은 0 이 아니라고, ⊘ 는 판정하지 않는다고 그대로 말한다.
    for m in out["metrics"]:
        if m["signal"]["key"] == "unknown":
            assert "값이 없습니다(0이 아닙니다)" in m["headline"]["lead"]
        if m["signal"]["key"] == "not_applicable":
            assert "판정하지 않습니다" in m["headline"]["lead"]


async def test_times_metrics_headline_names_the_side_of_the_line_not_a_multiple(source):
    """배·회 지표는 "3배보다 89.82배 높습니다" 처럼 곱셈으로 읽히는 차이를 쓰지 않는다(사이트와 같은 규칙)."""
    out = await core.diagnose_company(source, "005930")
    ic = next(m for m in out["metrics"] if m["key"] == "interest_coverage")
    assert ic["signal"]["key"] == "green" and ic["unit"] == "배"
    assert re.search(r"정상 경계 \S+배 이상입니다\.$", ic["headline"]["lead"]), ic["headline"]["lead"]
    assert "배 높" not in ic["headline"]["lead"]


@pytest.mark.parametrize("code", ["005930", "105560"])
async def test_headline_does_not_repeat_what_the_metric_already_says(source, code):
    """사이트 부제(작년·업종 문장)는 같은 칸 delta.summary·peer.summary 가, 계산식·경계값은
    formula·threshold_text 가 이미 말한다 — MCP 머리 문장에는 lead 와 틀만 싣는다
    (결과 크기의 대부분이 이 되풀이였다).
    """
    out = await core.diagnose_company(source, code)
    for m in out["metrics"]:
        repeated = {"details", "detail_templates", "formula", "threshold", "basis"}
        assert not repeated & set(m["headline"]), m["key"]
        for said in (m["formula"], m["threshold_text"]):
            assert not said or said not in m["headline"]["lead"], m["key"]


async def test_mcp_headline_is_the_site_boards_headline_for_the_same_company(tmp_path):
    """같은 진단에서 회사 페이지 보드(`site.board`)의 굵은 한 줄(lead)·틀과 MCP 의 머리 문장이 글자까지 같다.

    보드는 부제(작년·업종·시장 문장)까지 다 보여 준다. MCP 는 lead 만 — 부제는 같은 칸 delta·peer 의
    summary 가 말한다.
    """
    from fin_checkup.explain.sectors import headline_peer_group
    from fin_checkup.metrics.sector import peer_group_for
    from fin_checkup.site.board import BoardInputs, board

    with Cache(tmp_path / "local.duckdb") as cache:
        seed_site_cache(cache)
        src = LocalSource(tmp_path / "local.duckdb", base_url=BASE, cache=cache)
        src._year = 2024
        compared = 0
        for code in ("005930", "105560"):
            out = await core.diagnose_company(src, code)
            corp = cache.find_by_stock_code(code)
            data = await src._service().run(corp, end_year=2024, years=5, allow_fetch=False)
            group = headline_peer_group(peer_group_for(data.company.industry_code if data.company else None))
            details = []
            for panel in board(data, BoardInputs(peer_group=group)):
                details += panel.details
                if panel.na_group is not None:
                    details += [d for r in panel.na_group.reasons for d in r.items]
            site_headlines = {d.key: d.headline for d in details}
            assert set(site_headlines) == {m["key"] for m in out["metrics"]}
            for m in out["metrics"]:
                expected = site_headlines[m["key"]]
                assert m["headline"] == {"template": expected.template, "lead": expected.lead}, m["key"]
                compared += 1
        assert compared == 34


async def test_ambiguous_name_returns_candidates_not_a_guess(source):
    out = await core.diagnose_company(source, "삼성")
    assert out["status"] == "ambiguous"
    assert len(out["candidates"]) > 1 and "metrics" not in out


async def test_ambiguous_name_says_how_many_matched_and_keeps_the_closest(source):
    out = await core.diagnose_company(source, "삼성")
    assert out["total_matches"] == 21 and len(out["candidates"]) == 10
    assert "005930" in [c["stock_code"] for c in out["candidates"]]
    assert "21곳" in out["message"] and "외 11곳" in out["message"]


async def test_unknown_company_returns_not_found(source):
    out = await core.diagnose_company(source, "없는회사이름")
    assert out["status"] == "not_found" and out["candidates"] == []


async def test_a_year_the_site_does_not_carry_is_unavailable_not_invented(source):
    out = await core.diagnose_company(source, "삼성전자", year=2019)
    assert out["status"] == "year_unavailable"
    assert out["available_fiscal_year"] == 2025 and "metrics" not in out


async def test_diagnose_survives_a_missing_disclosure_feed(site, tmp_path):
    site.routes["data/disclosures.json"].mock(return_value=httpx.Response(404))
    src = SiteSource(BASE, cache_dir=None)
    out = await core.diagnose_company(src, "삼성전자")
    assert out["status"] == "ok" and out["recent_risk_disclosures"] is None
    assert "불러오지 못했습니다" in out["disclosures_note"]
    await src.aclose()


# ── 비교·해설·공시·상태 ────────────────────────────────────────────


async def test_compare_puts_companies_side_by_side_in_fixed_metric_order_without_a_winner(source):
    out = await core.compare_companies(source, ["KB금융", "삼성전자"])
    assert [c["stock_code"] for c in out["companies"]] == ["105560", "005930"]  # 입력 순서
    assert [r["key"] for r in out["metrics"]] == [d.key for d in engine.METRIC_DEFS]
    assert all(len(r["values"]) == 2 for r in out["metrics"])
    assert out["metrics"][0]["values"][0]["value"] is None  # KB 영업이익률 ⚫
    assert not {"winner", "best", "rank", "score"} & set(out)
    assert "우열" in out["note"]


@pytest.mark.parametrize("companies", [["삼성전자"], ["a", "b", "c", "d", "e"]])
async def test_compare_needs_two_to_four(source, companies):
    with pytest.raises(core.ToolInputError):
        await core.compare_companies(source, companies)


@pytest.mark.parametrize("query", ["부채비율", "debt_ratio", "부채 비율"])
def test_explain_metric_by_key_or_label(query):
    out = core.explain_metric(SiteSource(BASE, cache_dir=None), query)
    assert out["status"] == "ok" and out["key"] == "debt_ratio"
    assert out["formula"] and out["one_liner"] and out["pitfalls"]
    assert "⊘" in out["thresholds_by_sector"]["금융업"]
    assert out["not_applicable_in"][0]["instead"]
    assert out["page_url"] == f"{BASE}m/debt_ratio/"


def test_unknown_metric_lists_what_exists():
    out = core.explain_metric(SiteSource(BASE, cache_dir=None), "주가수익비율")
    assert out["status"] == "not_found" and len(out["available"]) == len(engine.METRIC_DEFS)


async def test_recent_risk_disclosures_market_wide_and_for_one_company(source):
    market = await core.recent_risk_disclosures(source)
    assert market["status"] == "ok" and market["count"] >= 1
    dates = [i["date"] for i in market["items"]]
    assert dates == sorted(dates, reverse=True)
    one = await core.recent_risk_disclosures(source, "삼성전자", days=7)
    assert one["company"]["stock_code"] == "005930" and one["count"] == 1
    narrow = await core.recent_risk_disclosures(source, "삼성전자", days=1)
    assert narrow["window"]["begin"] == "2026-11-22"


async def test_data_status_reports_build_and_fiscal_years(source):
    out = await core.data_status(source)
    assert out["fiscal_year"] == 2025 and out["fresh"] is True
    assert out["fiscal_years_in_data"] == [2021, 2022, 2023, 2024, 2025]
    assert out["source_mode"] == "site"


async def test_data_status_reports_build_age_in_days_from_an_injected_clock(source):
    from datetime import date

    built_on = date.fromisoformat((await core.data_status(source))["built_on"])
    out = await core.data_status(source, today=date.fromordinal(built_on.toordinal() + 3))
    assert out["build_age_days"] == 3
    assert (await core.data_status(source, today=built_on))["build_age_days"] == 0


# ── 로컬 모드 (DuckDB 캐시, DART 호출 0) ──────────────────────────


async def test_local_source_builds_the_same_schema_from_the_cache(tmp_path):
    with Cache(tmp_path / "local.duckdb") as cache:
        seed_site_cache(cache)
        src = LocalSource(tmp_path / "local.duckdb", base_url=BASE, cache=cache)
        src._year = 2024  # 픽스처는 2022~2024
        found = await core.search_companies(src, "ㅅㅅㅈㅈ")
        assert found["results"][0]["stock_code"] == "005930"
        out = await core.diagnose_company(src, "삼성전자")
        assert out["status"] == "ok" and out["source_mode"] == "local"
        assert out["fiscal_year"] == 2024
        fcf = next(m for m in out["metrics"] if m["key"] == "fcf")
        assert fcf["signal"]["key"] == "unknown" and fcf["value"] is None  # CapEx 가 없다 → 0 이 아니라 ⚫
        assert out["recent_risk_disclosures"] is None and "로컬 모드" in out["disclosures_note"]
        old = await core.diagnose_company(src, "삼성전자", year=2023)
        assert old["fiscal_year"] == 2023
        # 사이트에는 최신 연도만 있다 — 지난 연도 답의 출처로 그 JSON 을 대지 않는다.
        assert [s["name"] for s in old["sources"] if "fin-checkup" in s["name"]] == [
            "fin-checkup 회사 페이지 (최신 사업연도)"
        ]
        assert any(s["name"] == "fin-checkup 회사 JSON" for s in out["sources"])
        status = await core.setup_status(src)
        assert status["site"]["reachable"] is None, "접속해 보지 않은 사이트를 연결됐다고 하지 않는다"
        assert not any("공개 사이트에 연결" in step for step in status["next_steps"])


async def test_local_source_without_a_db_says_where_to_point():
    src = LocalSource("/nonexistent/fin.duckdb")
    with pytest.raises(SourceError, match="FIN_CHECKUP_DB_PATH"):
        await src.search_index()


# ── MCP 배선 (in-process client) ──────────────────────────────────


# Client 는 같은 태스크에서 열고 닫아야 한다(anyio 취소 범위) — async yield 픽스처로 두지 않는다.


async def test_server_lists_its_tools_each_saying_it_is_not_advice(source):
    async with Client(build_server(source)) as client:
        tools = (await client.list_tools()).tools
        assert {t.name for t in tools} == TOOLS
        for t in tools:
            assert "투자권유·추천이 아닙니다." in t.description, t.name
            assert "buy, sell" in t.description, t.name
            assert t.annotations.read_only_hint is True
        assert "disclaimer" in client.instructions


async def test_every_tool_is_callable_over_mcp(source):
    async with Client(build_server(source)) as client:
        calls = {
            "search_companies": {"query": "ㅅㅅㅈㅈ"},
            "diagnose_company": {"company": "삼성전자"},
            "explain_metric": {"key_or_label": "ROE"},
            "compare_companies": {"companies": ["삼성전자", "KB금융"]},
            "recent_risk_disclosures": {"company": "삼성전자"},
            "data_status": {},
            "setup_status": {},
            "setup_guide": {"client": "claude-desktop", "want_key": True},
        }
        assert set(calls) == TOOLS
        for name, args in calls.items():
            result = await client.call_tool(name, args)
            assert not result.is_error, (name, result.content)
            assert result.structured_content["disclaimer"] == DISCLAIMER, name
            assert json.loads(result.content[0].text) == result.structured_content


async def test_bad_input_comes_back_as_a_tool_error(source):
    async with Client(build_server(source)) as c:
        bad = await c.call_tool("compare_companies", {"companies": ["삼성전자", "KB금융", "a", "b", "c"]})
        assert bad.is_error


async def test_network_failure_comes_back_as_a_clear_tool_error():
    with respx.mock(base_url=BASE) as router:
        router.get(url__regex=r".*").mock(side_effect=httpx.ConnectError("down"))
        offline = SiteSource(BASE, cache_dir=None)
        async with Client(build_server(offline)) as c:
            result = await c.call_tool("diagnose_company", {"company": "삼성전자"})
        assert result.is_error
        assert "받지 못했습니다" in result.content[0].text
        await offline.aclose()


async def test_diagnose_prompt_and_resources(source):
    async with Client(build_server(source)) as client:
        prompts = (await client.list_prompts()).prompts
        assert [p.name for p in prompts] == ["diagnose"]
        got = await client.get_prompt("diagnose", {"company": "삼성전자"})
        text = got.messages[0].content.text
        assert text.startswith("삼성전자 재무 진단") and "diagnose_company" in text and "disclaimer" in text
        uris = {str(r.uri) for r in (await client.list_resources()).resources}
        assert uris == {"fin-checkup://legend", "fin-checkup://policy", "fin-checkup://metrics"}
        legend = (await client.read_resource("fin-checkup://legend")).contents[0].text
        assert all(sym in legend for sym in "🟢🟡🔴⚪⊘⚫") and DISCLAIMER in legend
        policy = (await client.read_resource("fin-checkup://policy")).contents[0].text
        assert DISCLAIMER in policy


# ── 넘지 않는 선: 금지 표현 ───────────────────────────────────────


async def test_no_banned_phrase_in_descriptions_prompts_resources_or_outputs(source):
    async with Client(build_server(source)) as client:
        texts: list[object] = [client.instructions]
        for t in (await client.list_tools()).tools:
            texts += [t.title, t.description, json.dumps(t.input_schema, ensure_ascii=False)]
        for p in (await client.list_prompts()).prompts:
            texts += [p.title, p.description]
        texts.append((await client.get_prompt("diagnose", {"company": "삼성전자"})).messages[0].content.text)
        for r in (await client.list_resources()).resources:
            texts += [r.title, r.description, (await client.read_resource(str(r.uri))).contents[0].text]
        outputs = [
            await core.search_companies(source, "삼성", limit=50),
            await core.diagnose_company(source, "삼성전자"),
            await core.diagnose_company(source, "KB금융"),
            await core.diagnose_company(source, "삼성"),
            await core.diagnose_company(source, "삼성전자", year=2019),
            await core.compare_companies(source, ["삼성전자", "KB금융"]),
            await core.recent_risk_disclosures(source),
            await core.data_status(source),
            await core.setup_status(source),
            *[core.explain_metric(source, d.key) for d in engine.METRIC_DEFS],
        ]
        assert core.banned_in(texts) == []
        assert core.banned_in(outputs, proper_nouns()) == []
        assert banned.find_outside_allowed(core.PRESENTATION_GUIDANCE) == []


# ── 실제 stdio 로 (로컬 HTTP 서버가 사이트 흉내) ────────────────────


@pytest.fixture
def local_site(tmp_path):
    root = tmp_path / "site"
    for path, name in ROUTES.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((FIXTURES / name).read_bytes())

    class Quiet(SimpleHTTPRequestHandler):
        def log_message(self, *args):  # stderr 를 어지럽히지 않게
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(root)))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}/"
    httpd.shutdown()


async def test_console_script_speaks_mcp_over_stdio(local_site, tmp_path):
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "fin_checkup.mcp.server"],
        env={**os.environ, "FIN_CHECKUP_MCP_BASE_URL": local_site, "FIN_CHECKUP_MCP_CACHE_DIR": "off"},
    )
    async with Client(params) as c:
        result = await c.call_tool("diagnose_company", {"company": "삼성전자"})
    assert not result.is_error
    assert result.structured_content["company"]["stock_code"] == "005930"
    assert len(result.structured_content["metrics"]) == len(engine.METRIC_DEFS)


def test_console_script_is_declared():
    text = (Path(__file__).parents[1] / "pyproject.toml").read_text(encoding="utf-8")
    assert 'fin-checkup-mcp = "fin_checkup.mcp.server:main"' in text
    out = subprocess.run(
        [sys.executable, "-m", "fin_checkup.mcp.server", "--help"], capture_output=True, text=True, check=True
    )
    assert "fin-checkup-mcp" in out.stdout and "투자권유·추천이 아닙니다." in out.stdout
