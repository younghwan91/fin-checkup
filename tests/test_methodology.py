"""docs/METHODOLOGY.md 는 scripts/methodology.py 가 코드(METRIC_DEFS)와 docs/methodology.json 으로 그린다.

경계값을 바꾸거나 문장을 고치고 다시 그리지 않으면 여기서 실패한다 — 손으로 적은 숫자가 묵지 않게.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

from fin_checkup.metrics.engine import METRIC_DEFS, Category

ROOT = Path(__file__).resolve().parents[1]


def _script():
    spec = importlib.util.spec_from_file_location("methodology", ROOT / "scripts" / "methodology.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_document_is_rendered_from_the_evidence_and_the_code():
    m = _script()
    evidence = json.loads(m.EVIDENCE.read_text(encoding="utf-8"))
    assert m.DOC.read_text(encoding="utf-8") == m.render(evidence), (
        "docs/METHODOLOGY.md 가 묵었다 — uv run python scripts/methodology.py render"
    )
    assert m.main(["check"]) == 0


def test_every_threshold_has_a_stated_kind():
    m = _script()
    banded = {d.key for d in METRIC_DEFS if d.band is not None}
    assert banded == set(m.KIND), "새 경계값에는 종류(분위수·통용 절대 기준·0 선·편의상 둔 기준)를 적는다"
    assert set(m.KIND.values()) <= set(m.KIND_NOTE)


def test_only_the_profitability_green_lines_claim_a_quantile():
    """'경계는 시장 분위수에 맞췄다' 는 수익성 🟢 선 4개에만 맞는 말이다 — 문서가 그 이상을 주장하지 않게."""
    m = _script()
    quantile = {k for k, v in m.KIND.items() if v == "분위수"}
    assert quantile == set(m.PROFITABILITY)
    assert all(d.category is Category.PROFITABILITY for d in METRIC_DEFS if d.key in quantile)


def test_profitability_green_lines_sit_near_the_measured_p75():
    """선은 바꾸지 않는다 — 다만 문서에 실은 p75 가 선에서 멀어지면(±1.5%p) 근거 문장이 거짓이 된다."""
    m = _script()
    evidence = json.loads(m.EVIDENCE.read_text(encoding="utf-8"))
    for key in m.PROFITABILITY:
        good = next(d for d in METRIC_DEFS if d.key == key).band.good
        assert abs(evidence["calibration"][key]["p75"] - good) <= 1.5, key
