"""경계값이 어디서 왔는지 한 문장으로 — 화면·MCP·llms.txt 가 같은 문장을 쓴다.

`engine.py` 의 경계값 주석이 근거다: 시장 분포(75번째 백분위수)에서 온 것은 **수익성 지표의 🟢 선뿐**이고,
안정성·성장성·현금흐름은 분포와 무관한 절대 기준이다. 예전 문구(경계를 모두 분위수로 맞췄다는 말)는
전부가 그렇다고 읽혀 `engine.py` 주석과 어긋났다(2026-12-14 감사). 지표 이름·개수는 손으로 적지 않고
`METRIC_DEFS` 에서 만든다 — 지표가 바뀌어도 문장이 따라간다.
"""

from __future__ import annotations

from fin_checkup.metrics.engine import METRIC_DEFS, Category

#: 🟢 선을 시장 분포에서 잡은 지표(수익성) — 엔진 순서.
CALIBRATED = tuple(d for d in METRIC_DEFS if d.category is Category.PROFITABILITY)

_NAMES_KO = ", ".join(d.label for d in CALIBRATED)
_KEYS_EN = ", ".join(f"`{d.key}`" for d in CALIBRATED)

#: 경계값 근거 한 문장(합니다체).
THRESHOLD_BASIS_KO = (
    f"시장 분포에서 온 경계는 수익성 지표 {len(CALIBRATED)}개({_NAMES_KO})의 🟢 선뿐입니다 — "
    "2024 사업연도 일반 업종 상장사를 값 순서로 세웠을 때 "
    "위에서 4분의 1 지점(75번째 백분위수) 근처에 두었습니다. "
    "나머지 경계(안정성·성장성·현금흐름 등)는 "
    "분포와 무관한 절대 기준입니다."
)

#: 같은 문장의 짧은 판(카드, 합니다체). 그림 글꼴에 이모지가 없어 글자로 적는다.
THRESHOLD_BASIS_SHORT_KO = (
    f"수익성 지표 {len(CALIBRATED)}개의 ‘정상’ 경계만 상장사 분포(75번째 백분위수 근처)에 맞췄고, "
    "나머지 경계는 절대 기준입니다."
)

#: 영문판.
THRESHOLD_BASIS_EN = (
    f"Only the 🟢 line of the {len(CALIBRATED)} profitability metrics ({_KEYS_EN}) comes from the market"
    " distribution — it sits near the 75th percentile of FY2024 general-sector listed companies. Every other"
    " threshold (stability, growth, cash flow, ...) is a fixed absolute cut-off."
)
