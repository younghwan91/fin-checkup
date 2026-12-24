"""업종 위치는 "가운데 50% 위·안·아래" 한 가지 말로 — 화면·JSON `peer`·MCP·Streamlit 이 같은 말을 쓴다.

"상위 N%" 는 순위로 읽힌다(KB금융 ROA 는 중앙값 아래인데 "상위 69%" 로 나왔다, 2026-12-14 분석).
사이트 분포 띠는 처음부터 위·안·아래만 썼고 JSON·MCP·Streamlit 만 백분위 문장을 썼다. 기계용 숫자
`percentile` 은 외부 사용자 호환을 위해 JSON 에 남긴다 — 문장에서만 뺀다.
"""

from __future__ import annotations

import ast
import copy
import re
from pathlib import Path
from types import SimpleNamespace

from jsonschema import Draft202012Validator

from fin_checkup.explain.why import why_color
from fin_checkup.metrics.engine import checkup
from fin_checkup.metrics.peers import PeerStat, peer_position, peer_stats
from fin_checkup.models import Financials, FsDiv, ReportCode
from fin_checkup.site.pages.api import _peer
from fin_checkup.site.pages.openapi import schemas

ROOT = Path(__file__).resolve().parents[1]
#: 순위로 읽히는 업종 위치 표현. f-string 의 자리 표시는 0 으로 채워 본다 ("상위 {top:.0f}%" → "상위 0%").
RANK = re.compile(r"상위\s*\d+\s*%|하위\s*\d+\s*%|최상위|최하위")


def metric(key: str, **kwargs):
    result = checkup(
        Financials(corp_code="1", bsns_year=2024, reprt_code=ReportCode.ANNUAL, fs_div=FsDiv.CFS, **kwargs)
    )
    m = result.by_key(key)
    assert m is not None
    return m


def test_peer_position_edges_are_inclusive_like_the_site_strip():
    """사이트 신호 자(`charts.signal_ruler_svg`)와 같은 경계 — q1·q3 위의 값은 '안'."""
    assert peer_position(2.0, 2.0, 4.0).value == "within"
    assert peer_position(4.0, 2.0, 4.0).value == "within"
    assert peer_position(4.01, 2.0, 4.0).value == "above"
    assert peer_position(1.99, 2.0, 4.0).value == "below"
    assert peer_position(None, 2.0, 4.0) is None
    assert peer_position(3.0, None, 4.0) is None


def test_json_peer_adds_the_distribution_and_position_and_keeps_old_fields():
    """정적 JSON 은 더하기만 한다 — 옛 필드(percentile 포함)는 그대로, p10·q1·q3·p90·position 이 붙는다."""
    m = metric("operating_margin", revenue=1000, operating_income=100)  # 10%
    stat = peer_stats(m, [2.0, 4.0, 6.0, 8.0, 20.0] * 2)
    doc = _peer(stat)
    old = {"scope", "scope_label", "sample_size", "median", "median_text", "percentile", "summary"}
    assert set(doc) == old | {"p10", "q1", "q3", "p90", "position"}
    assert doc["percentile"] == 80.0
    assert (doc["q1"], doc["median"], doc["q3"]) == (4.0, 6.0, 8.0)
    assert doc["p10"] <= doc["q1"] and doc["q3"] <= doc["p90"]
    assert doc["position"] == "above"
    assert not RANK.search(doc["summary"])


def test_json_peer_matches_the_published_openapi_schema_strictly():
    """시드 사이트에는 대조군이 없어 `test_site_openapi` 가 Peer 를 실제 값으로 못 재 본다 — 여기서 잰다."""
    components = copy.deepcopy(schemas())

    def strict(node):
        if isinstance(node, dict):
            node = {k: strict(v) for k, v in node.items()}
            if node.get("type") == "object" and "properties" in node:
                node.setdefault("additionalProperties", False)
            return node
        return [strict(v) for v in node] if isinstance(node, list) else node

    schema = {"$ref": "#/components/schemas/Peer", "components": {"schemas": strict(components)}}
    validator = Draft202012Validator(schema)
    for income in (-300, 30, 100, 500):
        m = metric("operating_margin", revenue=1000, operating_income=income)
        stat = peer_stats(m, [2.0, 4.0, 6.0, 8.0, 20.0] * 2)
        errors = list(validator.iter_errors(_peer(stat)))
        assert not errors, [e.message for e in errors]
    # 옛 JSON 에서 되살린 통계(분포 없음)도 같은 스키마에 맞는다 — 없는 값은 null.
    bare = PeerStat("operating_margin", median=6.0, sample_size=5, percentile=80.0, unit="%")
    assert not list(validator.iter_errors(_peer(bare)))


def test_why_sentence_uses_the_position_not_a_rank():
    m = metric("operating_margin", revenue=1000, operating_income=150)  # 15%
    stat = peer_stats(m, [1.0, 2.0, 3.0, 4.0, 5.0] * 2)
    text = why_color(m, stat)
    assert "가운데 50% 위" in text
    assert not RANK.search(text), text


def test_streamlit_summary_line_counts_positions_not_quartile_ranks():
    from fin_checkup.app import summary_verdict

    peers = [1.0, 2.0, 3.0, 4.0, 5.0] * 2
    stats = {
        key: peer_stats(metric(key, revenue=1000, operating_income=income, net_income=income), peers)
        for key, income in (("operating_margin", 500), ("net_margin", 30))
    }
    stats["roe"] = PeerStat("roe", median=3.0, sample_size=10, q1=2.0, q3=4.0, value=1.0)
    line = summary_verdict(SimpleNamespace(peers=stats))
    assert line == (
        "동종업계 10개사와 비교 · 견줄 수 있는 3개 지표 중 가운데 50% 위 1개 · 안 1개 · 아래 1개"
    )
    assert not RANK.search(line)


# ── 가드: 소스에 순위 문장이 다시 생기지 않게 ─────────────────────────


def _literals(tree: ast.AST) -> list[tuple[int, str]]:
    """사용자에게 나갈 수 있는 문자열 — 독스트링을 뺀 상수와 f-string(자리 표시는 0).

    Args:
        tree: 모듈 AST.

    Returns:
        (줄 번호, 문자열) 목록.
    """
    docstrings: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                docstrings.add(id(first.value))
    found: list[tuple[int, str]] = []
    inside_fstring: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            parts = []
            for v in node.values:
                inside_fstring.add(id(v))
                parts.append(v.value if isinstance(v, ast.Constant) else "0")
            found.append((node.lineno, "".join(str(p) for p in parts)))
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in docstrings
            and id(node) not in inside_fstring
        ):
            found.append((node.lineno, node.value))
    return found


def test_no_source_string_ranks_a_company_against_its_peers():
    hits = []
    for path in sorted((ROOT / "src" / "fin_checkup").rglob("*.py")):
        for line, text in _literals(ast.parse(path.read_text(encoding="utf-8"))):
            if RANK.search(text):
                hits.append(f"{path.relative_to(ROOT)}:{line}: {text[:80]}")
    texts = ("src/fin_checkup/**/*.html", "src/fin_checkup/**/*.js", "plugins/**/*.md", ".agents/**/*.md")
    for pattern in texts:
        for path in sorted(ROOT.glob(pattern)):
            for n, text in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if RANK.search(text):
                    hits.append(f"{path.relative_to(ROOT)}:{n}: {text[:80]}")
    assert not hits, "\n".join(hits)


#: 머리 문장(`presentation.metric_headline`)에는 RANK 보다 넓게 —
#: 순위·등수로 읽히는 말이 한 번도 나오면 안 된다.
RANK_WORDS = re.compile(r"상위|하위|최상위|최하위|순위|등수|\d+\s*위(?!험)|\btop\s*-?\d+", re.IGNORECASE)


def test_headline_generator_never_ranks_the_company():
    """사이트·MCP 가 같이 쓰는 머리 문장 — 지표 17개 × 신호 × 표본 크기 × 대조군 범위, 순위 말 없음."""
    from fin_checkup.metrics.engine import METRIC_DEFS, Metric
    from fin_checkup.metrics.peers import PeerScope, SelfDelta
    from fin_checkup.metrics.signals import Signal
    from fin_checkup.presentation import company_headline, metric_headline

    sentences: list[str] = []
    for spec in METRIC_DEFS:
        for value, signal in ((15.0, Signal.GREEN), (3.0, Signal.YELLOW), (-40.0, Signal.RED),
                              (None, Signal.RED), (None, Signal.UNKNOWN), (2.0, Signal.NOT_APPLICABLE),
                              (0.7, Signal.NEUTRAL)):
            band = None if signal in (Signal.NEUTRAL, Signal.NOT_APPLICABLE) else spec.band
            m = Metric(spec.key, spec.label, spec.category, value, spec.unit, signal, "", spec.formula,
                       note="적자가 이어지고 손실 폭이 커졌다." if value is None else "", band=band)
            last = SelfDelta(spec.key, 10.0, value, True, spec.unit) if value is not None else None
            for n in (5, 9, 10, 30, 300):
                for scope in PeerScope:
                    peer = peer_stats(m, [float(i) for i in range(-n // 2, n - n // 2)], scope=scope)
                    for previous in (None, Signal.GREEN, Signal.YELLOW, Signal.RED):
                        h = metric_headline(m, delta=last, peer=peer, peer_group="전자부품 제조업",
                                            market_red=(871, 2536), previous_signal=previous)
                        sentences += [*h.sentences, h.basis, h.threshold]
    sentences.append(company_headline(SimpleNamespace(counts={s: 3 for s in Signal})))
    hits = sorted({s for s in sentences if RANK_WORDS.search(s)})
    assert hits == [], hits[:5]


#: 회사 페이지 보드(viz R2) — 패널·타일·상세·배너·더 보기. 문자열 상수뿐 아니라 줄 전체를 넓은 RANK_WORDS 로.
BOARD_SOURCES = (
    "src/fin_checkup/site/templates/company/_board.html",
    "src/fin_checkup/site/templates/company/_tile.html",
    "src/fin_checkup/site/templates/company/_detail.html",
    "src/fin_checkup/site/templates/company/_risk_banner.html",
    "src/fin_checkup/site/templates/company/_summary.html",
    "src/fin_checkup/site/templates/company/_more.html",
    "src/fin_checkup/site/templates/company/_trend.html",
    "src/fin_checkup/site/static/board.js",
)


def test_board_templates_and_strings_never_rank_the_company():
    hits = []
    for rel in BOARD_SOURCES:
        for n, text in enumerate((ROOT / rel).read_text(encoding="utf-8").splitlines(), 1):
            if RANK_WORDS.search(text):
                hits.append(f"{rel}:{n}: {text[:80]}")
    for rel in ("src/fin_checkup/site/board.py", "src/fin_checkup/site/pages/company_board.py"):
        for line, text in _literals(ast.parse((ROOT / rel).read_text(encoding="utf-8"))):
            if RANK_WORDS.search(text):
                hits.append(f"{rel}:{line}: {text[:80]}")
    assert not hits, "\n".join(hits)
