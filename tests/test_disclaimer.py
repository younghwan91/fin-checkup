"""면책 문구를 정의하는 곳은 `disclaimer.py` 하나다 (#180).

표면마다 문장을 따로 두면 정본을 고쳐도 API·화면에 옛 문장이 남는다.
"""

from __future__ import annotations

import re
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "fin_checkup"
CANONICAL = SRC / "disclaimer.py"
# 이미지처럼 전문이 안 들어가는 곳의 짧은 문구 — 정본을 대신하지 않는다.
ALLOWED = {"SHORT_DISCLAIMER"}
DEFINITION = re.compile(r"^\s*([A-Z_]*DISCLAIMER)\s*(?::[^=]+)?=", re.MULTILINE)


def test_disclaimer_is_defined_only_in_disclaimer_py():
    offenders = []
    for path in SRC.rglob("*.py"):
        if path == CANONICAL:
            continue
        for name in DEFINITION.findall(path.read_text(encoding="utf-8")):
            if name not in ALLOWED:
                offenders.append(f"{path.relative_to(SRC)}: {name}")
    assert offenders == []


def test_api_schema_uses_the_canonical_text():
    from fin_checkup.api.schemas import CheckupOut
    from fin_checkup.disclaimer import DISCLAIMER

    assert CheckupOut.model_fields["disclaimer"].default == DISCLAIMER
