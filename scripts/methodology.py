"""`docs/METHODOLOGY.md` 를 만든다 — 숫자는 손으로 적지 않고 스냅샷에서 다시 잰다.

경계값 표는 `metrics.engine.METRIC_DEFS` 에서, 검증 수치는 공개 데이터 스냅샷(data-* 릴리스)을 엔진으로
다시 돌려 얻는다. 잰 값은 `docs/methodology.json` 에 남기고, 문서는 그 JSON 과 코드로만 그린다 — 경계값이나
문장을 바꾸고 다시 그리지 않으면 `tests/test_methodology.py` 가 실패한다.

    scripts/fetch_snapshot.sh ~/snap                                    # 공개 스냅샷을 받는다(DART 키 불필요)
    uv run python scripts/methodology.py measure ~/snap/fin_checkup.duckdb --tag data-YYYYMMDD
    uv run python scripts/methodology.py render                         # JSON + 코드 → docs/METHODOLOGY.md
    uv run python scripts/methodology.py check                          # 문서가 묵었으면 1

`measure` 는 DB 를 읽기 전용으로 연다. `fin_checkup.config` 를 import 하지 않는다(.env 를 읽지 않는다).
DART 를 부르지 않는다. 표는 지표·연도·코드 순으로 고정한다 — 값으로 정렬하면 순위표가 된다.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fin_checkup.metrics.engine import METRIC_DEFS, MONEY  # noqa: E402
from fin_checkup.metrics.sector import Sector  # noqa: E402

DOC = ROOT / "docs" / "METHODOLOGY.md"
EVIDENCE = ROOT / "docs" / "methodology.json"

#: 수익성 🟢 선을 맞춘 사업연도(`metrics/engine.py` 의 경계값 근거 주석).
CALIBRATION_YEAR = 2024
PROFITABILITY = ("operating_margin", "net_margin", "roe", "roa")
#: 대차 항등식·두 보고서 대조의 허용 오차.
IDENTITY_TOLERANCE = 0.001
MATCH_TOLERANCE = 0.01

#: 경계값의 종류 — 지표마다 손으로 정한다(코드에 없는 판단). 새 지표가 생기면 테스트가 여기를 요구한다.
KIND: dict[str, str] = {
    "operating_margin": "분위수",
    "net_margin": "분위수",
    "roe": "분위수",
    "roa": "분위수",
    "debt_ratio": "통용 절대 기준",
    "current_ratio": "통용 절대 기준",
    "interest_coverage": "통용 절대 기준",
    "equity_ratio": "통용 절대 기준",
    "revenue_growth": "편의상 둔 기준",
    "operating_income_growth": "편의상 둔 기준",
    "net_income_growth": "편의상 둔 기준",
    "operating_cash_flow": "0 선",
    "ocf_to_net_income": "편의상 둔 기준",
    "fcf": "0 선",
}
KIND_NOTE = {
    "분위수": f"🟢 선을 {CALIBRATION_YEAR} 사업연도 일반 업종 상장사의 상위 25%(p75) 근처에 두었다. 🟡/🔴 경계 0 은 흑자/적자다.",
    "통용 절대 기준": '"갚을 수 있는가" 라는 절대적 뜻이 있어 시장 분포에 맞추지 않았다.',
    "0 선": "현금이 들어왔는가(0 초과)만 본다.",
    "편의상 둔 기준": "분포나 문헌에서 온 선이 아니다. 근거를 찾으면 여기에 적는다.",
}


# ── 재기 ──────────────────────────────────────────────────────────


def _rel(a: float, b: float) -> float:
    scale = max(abs(a), abs(b))
    return abs(a - b) / scale if scale else 0.0


def _pct(part: int, whole: int) -> float:
    return round(part / whole * 100, 1) if whole else 0.0


def _quantile(values: list[float], q: int) -> float:
    return round(statistics.quantiles(values, n=100, method="inclusive")[q - 1], 2)


def measure(db_path: str, tag: str) -> dict[str, Any]:
    """스냅샷 DB 를 엔진으로 다시 돌려 문서에 실을 수치를 잰다.

    Args:
        db_path: 캐시 DB (스냅샷을 들여온 사본). 읽기 전용으로 연다.
        tag: 스냅샷 릴리스 태그(문서에 재현 정보로 적는다).

    Returns:
        `docs/methodology.json` 에 쓸 dict.
    """
    from fin_checkup.dart.normalize import normalize_statements
    from fin_checkup.metrics.engine import checkup
    from fin_checkup.metrics.sector import sector_for
    from fin_checkup.metrics.signals import Signal
    from fin_checkup.metrics.units import mark_unit_suspects
    from fin_checkup.models import InterestSource
    from fin_checkup.quarter import annual_period_months, latest_quarters
    from fin_checkup.storage import Cache

    with Cache(db_path, read_only=True) as cache:
        companies = {
            r[0]: r
            for r in cache.conn.execute(
                "SELECT corp_code, corp_name, coalesce(industry_code, ''), fiscal_month FROM companies"
            ).fetchall()
        }
        listed: dict[int, list[str]] = {}
        unlisted: dict[int, int] = {}
        for year in range(2015, 2031):
            codes = cache.list_with_statements(year, listed_only=True)
            if codes:
                listed[year] = codes
                unlisted[year] = len(cache.list_with_statements(year, listed_only=False)) - len(codes)
        # 사업보고서가 상장사 절반 넘게 들어온 해만 본다 — 막 시작한 해는 모집단이 아니다.
        biggest = max(len(c) for c in listed.values())
        years = [y for y, c in sorted(listed.items()) if len(c) * 2 >= biggest and y >= 2021]
        latest = years[-1]
        reports: dict[str, dict[int, Any]] = {}
        for year in [years[0] - 1, *years, latest + 1]:
            codes = listed.get(year, [])
            for start in range(0, len(codes), 400):
                for code, raw in cache.get_statements_bulk(codes[start : start + 400], year).items():
                    reports.setdefault(code, {})[year] = normalize_statements(raw)
        quarters = latest_quarters(cache.key_account_rows(listed[latest]))

    band_keys = [d.key for d in METRIC_DEFS if d.band is not None]
    shares: dict[str, dict[str, dict[str, float]]] = {k: {} for k in band_keys}
    calibration: dict[str, dict[str, float]] = {}
    above_green: dict[str, dict[str, float]] = {k: {} for k in PROFITABILITY}
    cells: Counter[str] = Counter()
    identity = Counter()
    restated = Counter()
    unit = Counter()
    interest = Counter()
    by_year_signals: dict[int, dict[str, Counter[str]]] = {
        y: {k: Counter() for k in band_keys} for y in years
    }
    general_values: dict[int, dict[str, list[float]]] = {y: {k: [] for k in PROFITABILITY} for y in years}

    for code, by_year in reports.items():
        marked = mark_unit_suspects(by_year)
        info = companies.get(code)
        name, industry = (info[1], info[2]) if info else ("", "")
        for year in years:
            fin = marked.get(year)
            if fin is None:
                continue
            unit["suspect"] += bool(fin.unit_suspect)
            unit["check"] += bool(fin.unit_check)
            parts = (fin.total_assets, fin.total_liabilities, fin.total_equity)
            if any(p is None for p in parts) or not fin.total_assets:
                identity["missing"] += 1
            elif _rel(fin.total_assets, fin.total_liabilities + fin.total_equity) <= IDENTITY_TOLERANCE:
                identity["holds"] += 1
            else:
                identity["violated"] += 1
            following = marked.get(year + 1)
            later = following.comparative if following is not None else None
            if (
                later is not None
                and following.fs_div == fin.fs_div
                and fin.total_assets
                and later.total_assets
            ):
                restated["pairs"] += 1
                restated["within"] += _rel(fin.total_assets, later.total_assets) <= MATCH_TOLERANCE

            sector = sector_for(industry or None, name or None, fin)
            result = checkup(fin, marked.get(year - 1), sector=sector)
            for m in result.metrics:
                if m.key in by_year_signals[year]:
                    by_year_signals[year][m.key][m.signal.value] += 1
                if year == latest:
                    cells[m.signal.value] += 1
                if (
                    sector is Sector.GENERAL
                    and m.key in PROFITABILITY
                    and m.value is not None
                    and m.signal in (Signal.GREEN, Signal.YELLOW, Signal.RED)
                ):
                    general_values[year][m.key].append(m.value)
                if (
                    year == latest
                    and m.key == "interest_coverage"
                    and m.signal
                    in (
                        Signal.GREEN,
                        Signal.YELLOW,
                        Signal.RED,
                    )
                ):
                    source = fin.interest_expense_source
                    interest[source.value if source else "none"] += 1

    population = {str(y): sum(1 for c in listed[y] if c in reports and y in reports[c]) for y in years}
    for key in band_keys:
        for year in years:
            n = population[str(year)]
            counts = by_year_signals[year][key]
            shares[key][str(year)] = {
                "green": _pct(counts[Signal.GREEN.value], n),
                "red": _pct(counts[Signal.RED.value], n),
            }
    for key in PROFITABILITY:
        values = general_values[CALIBRATION_YEAR][key]
        calibration[key] = {
            "n": len(values),
            "p25": _quantile(values, 25),
            "p50": _quantile(values, 50),
            "p75": _quantile(values, 75),
        }
        good = next(d for d in METRIC_DEFS if d.key == key).band.good
        for year in years:
            vals = general_values[year][key]
            above_green[key][str(year)] = _pct(sum(v >= good for v in vals), len(vals))

    # 사업보고서(전체 재무제표 API) 합계 vs 그 뒤 분기보고서(주요계정 API)가 적은 직전 사업연도 말 값.
    cross = {k: Counter() for k in ("total_assets", "total_liabilities", "total_equity")}
    fiscal = Counter()
    for code in listed[latest]:
        fin = reports.get(code, {}).get(latest)
        if fin is None:
            continue
        info = companies.get(code)
        month = info[3] if info else None
        q = quarters.get(code)
        months = annual_period_months(q)
        fiscal["population"] += 1
        fiscal["non_december"] += month not in (None, 12)
        fiscal["six_month"] += months == 6
        if q is None or q.bsns_year != latest + 1 or month != 12 or months != 12:
            continue
        if q.fs_div != fin.fs_div.value or q.currency != fin.currency:
            continue
        for key, counter in cross.items():
            mine, theirs = getattr(fin, key), q.line(key).prior
            if mine is None or theirs is None:
                counter["missing"] += 1
                continue
            counter["compared"] += 1
            rel = _rel(mine, theirs)
            counter["exact"] += rel <= 1e-6
            counter["within"] += rel <= MATCH_TOLERANCE

    return {
        "snapshot": tag,
        "years": years,
        "latest_year": latest,
        "population": population,
        "not_listed_now": {str(y): unlisted[y] for y in years},
        "calibration_year": CALIBRATION_YEAR,
        "calibration": calibration,
        "above_green": above_green,
        "shares": shares,
        "cells": {s: cells[s] for s in sorted(cells)},
        "identity": dict(sorted(identity.items())),
        "restated": dict(sorted(restated.items())),
        "quarter_cross_check": {k: dict(sorted(v.items())) for k, v in cross.items()},
        "fiscal": dict(sorted(fiscal.items())),
        "unit": dict(sorted(unit.items())),
        "interest_sources": {s.value: interest[s.value] for s in InterestSource},
    }


# ── 그리기 ────────────────────────────────────────────────────────


def _n(value: float | int) -> str:
    return f"{value:,}" if isinstance(value, int) else f"{value:,.1f}"


def _band_text(key: str) -> tuple[str, str, str]:
    spec = next(d for d in METRIC_DEFS if d.key == key)
    band = spec.band
    unit = "" if spec.unit == MONEY else spec.unit
    if band.higher_is_better:
        green, yellow = f"≥ {band.good:g}{unit}", f"≥ {band.warn:g}{unit}"
    else:
        green, yellow = f"≤ {band.good:g}{unit}", f"≤ {band.warn:g}{unit}"
    if band.good == band.warn:
        yellow = "—"
    sectors = ""
    if spec.sector_bands:
        sectors = ", ".join(
            f"{s.label} {b.good:g}/{b.warn:g}{unit}"
            for s, b in sorted(spec.sector_bands.items(), key=lambda i: i[0].value)
        )
    return green, yellow, sectors


def render(ev: dict[str, Any]) -> str:
    """잰 값(JSON)과 코드(`METRIC_DEFS`)로 문서를 그린다. 같은 입력이면 같은 글자다.

    Args:
        ev: `measure` 가 만든 dict.

    Returns:
        `docs/METHODOLOGY.md` 내용.
    """
    years = [str(y) for y in ev["years"]]
    latest = str(ev["latest_year"])
    pop = ev["population"]
    out: list[str] = []
    w = out.append
    w("# 방법론과 알려진 한계")
    w("")
    w(
        "<!-- scripts/methodology.py 가 만든 파일이다. 손으로 고치지 말고 스크립트의 글이나 docs/methodology.json 을 고친 뒤 다시 그린다. -->"
    )
    w("")
    w(
        "fin-checkup 의 신호등은 공시된 재무제표를 공개된 공식으로 계산해 **고정된 선**과 견준 측정 결과다. "
        "예측이 아니며, 주가 수익률·부도·상장폐지와의 관계로 검증하지 않았고 앞으로도 하지 않는다"
        "(`docs/REGULATORY.md`). 이 문서의 숫자는 전부 공개 스냅샷을 엔진으로 다시 돌려 얻은 값이다."
    )
    w("")
    w(f"- 스냅샷: `{ev['snapshot']}` (GitHub 릴리스, `scripts/fetch_snapshot.sh` 로 받는다)")
    w(f"- 사업연도: FY{years[0]}–FY{latest}, 사업보고서(연간)만. 연결재무제표가 있으면 연결, 없으면 개별")
    w("")
    w("## 1. 모집단")
    w("")
    w(
        "지금 KOSPI·KOSDAQ·KONEX 에 상장된 회사 중 그해 사업보고서가 캐시에 있는 곳이다. "
        "그 사이 상장폐지된 회사는 과거 연도에서도 빠진다."
    )
    w("")
    w("| 사업연도 | " + " | ".join(f"FY{y}" for y in years) + " |")
    w("|---|" + "---|" * len(years))
    w("| 회사 수 | " + " | ".join(_n(pop[y]) for y in years) + " |")
    w(
        "| 캐시에 있으나 지금 상장돼 있지 않아 빠진 곳 | "
        + " | ".join(_n(ev["not_listed_now"][y]) for y in years)
        + " |"
    )
    w("")
    w("## 2. 경계값의 종류")
    w("")
    w(
        "경계값은 하나의 원리에서 오지 않았다. 분위수에서 온 것은 수익성 지표 4개의 🟢 선뿐이다. "
        "값은 `src/fin_checkup/metrics/engine.py` 의 `METRIC_DEFS` 에서 그대로 옮긴다."
    )
    w("")
    w("| 지표 | 묶음 | 🟢 | 🟡 | 업종별 기준 | 종류 |")
    w("|---|---|---|---|---|---|")
    for spec in METRIC_DEFS:
        if spec.band is None:
            continue
        green, yellow, sectors = _band_text(spec.key)
        w(
            f"| {spec.label} | {spec.category.value} | {green} | {yellow} | {sectors or '—'} | {KIND[spec.key]} |"
        )
    w("")
    unbanded = [d.label for d in METRIC_DEFS if d.band is None]
    w(f"경계값이 없는 지표({', '.join(unbanded)})는 ⚪ 측정값으로만 보여 준다.")
    w("")
    for kind, note in KIND_NOTE.items():
        w(f"- **{kind}**: {note}")
    w(
        "- 업종별 기준(금융업 ROA 1/0.5%)은 은행처럼 자산이 큰 업종에 일반 기준(5%)을 대지 않으려고 둔 선이다. "
        "업계 통념에서 가져왔고, 인용할 출처는 아직 적지 못했다."
    )
    w("")
    w("## 3. 수익성 🟢 선의 재현")
    w("")
    w(
        f"FY{ev['calibration_year']} 일반 업종(금융·부동산 등 섹터 기준을 쓰는 회사 제외), 값이 있고 ⚫·⊘ 가 아닌 회사의 분위수:"
    )
    w("")
    w("| 지표 | n | p25 | p50 | p75 | 🟢 선 |")
    w("|---|---|---|---|---|---|")
    for key in PROFITABILITY:
        c = ev["calibration"][key]
        spec = next(d for d in METRIC_DEFS if d.key == key)
        w(
            f"| {spec.label} | {_n(c['n'])} | {c['p25']:.2f} | {c['p50']:.2f} | {c['p75']:.2f} | {spec.band.good:g} |"
        )
    w("")
    w("선은 해마다 다시 맞추지 않는다. 그래서 🟢 선 이상인 회사의 비율은 경기를 따라 움직인다(일반 업종, %):")
    w("")
    w("| 지표 | " + " | ".join(f"FY{y}" for y in years) + " |")
    w("|---|" + "---|" * len(years))
    for key in PROFITABILITY:
        spec = next(d for d in METRIC_DEFS if d.key == key)
        w(f"| {spec.label} | " + " | ".join(_n(ev["above_green"][key][y]) for y in years) + " |")
    w("")
    w("## 4. 연도별 신호 비율")
    w("")
    w("모집단 전체(자기 섹터 기준) 대비 🟢 / 🔴 비율(%). 나머지는 🟡·⊘·⚫ 다. 과거 빈도이며 예측이 아니다.")
    w("")
    w("| 지표 | " + " | ".join(f"FY{y}" for y in years) + " |")
    w("|---|" + "---|" * len(years))
    for spec in METRIC_DEFS:
        if spec.key not in ev["shares"]:
            continue
        row = ev["shares"][spec.key]
        w(
            f"| {spec.label} | "
            + " | ".join(f"{_n(row[y]['green'])} / {_n(row[y]['red'])}" for y in years)
            + " |"
        )
    w("")
    cells = ev["cells"]
    total = sum(cells.values())
    order = [
        ("green", "🟢"),
        ("yellow", "🟡"),
        ("red", "🔴"),
        ("neutral", "⚪"),
        ("not_applicable", "⊘"),
        ("unknown", "⚫"),
    ]
    w(
        f"FY{latest} 전체 칸(회사 × 지표 {len(METRIC_DEFS)}개 = {_n(total)}칸): "
        + ", ".join(f"{mark} {_n(_pct(cells.get(k, 0), total))}%" for k, mark in order)
        + ". "
        "⚫ 는 0 이 아니라 값을 낼 수 없다는 뜻이다(계정을 찾지 못했거나, 매출 0·첫 사업연도·자본잠식처럼 나눌 수 없는 경우)."
    )
    w("")
    w("## 5. 데이터 점검")
    w("")
    ident = ev["identity"]
    checked = ident.get("holds", 0) + ident.get("violated", 0)
    rest = ev["restated"]
    w("| 점검 | 결과 |")
    w("|---|---|")
    w(
        f"| 자산총계 = 부채총계 + 자본총계 (오차 {IDENTITY_TOLERANCE:.1%} 이내), FY{years[0]}–FY{latest} 회사-연도 | "
        f"{_n(checked)}건 중 {_n(ident.get('holds', 0))}건 성립, 위반 {_n(ident.get('violated', 0))}건, "
        f"세 줄 중 하나가 없음 {_n(ident.get('missing', 0))}건 |"
    )
    for key, label in (
        ("total_assets", "자산총계"),
        ("total_liabilities", "부채총계"),
        ("total_equity", "자본총계"),
    ):
        c = ev["quarter_cross_check"][key]
        w(
            f"| FY{latest} 사업보고서 {label} vs 그 뒤 분기보고서가 적은 직전 사업연도 말 값 (12월 결산·같은 연결/개별·같은 통화) | "
            f"{_n(c.get('compared', 0))}곳 중 원 단위까지 같음 {_n(c.get('exact', 0))}곳, "
            f"{MATCH_TOLERANCE:.0%} 이내 {_n(c.get('within', 0))}곳 |"
        )
    w(
        f"| 그해 보고서 자산총계 vs 다음 해 보고서의 전기 열 (같은 연결/개별) | "
        f"{_n(rest.get('pairs', 0))}쌍 중 {MATCH_TOLERANCE:.0%} 이내 {_n(rest.get('within', 0))}쌍 — 나머지는 재작성·합병·단위 오류 |"
    )
    unit = ev["unit"]
    w(
        f"| 보고서 금액 단위 | 앞뒤 보고서와 1,000배 차이(⚫ 로 비움) {_n(unit.get('suspect', 0))}건, "
        f'전년 대비 1,000배·1,000,000배 점프("단위 확인 필요" 비고) {_n(unit.get("check", 0))}건 |'
    )
    w("")
    w(
        "분기보고서 쪽 값은 DART 주요계정 API(`fnlttMultiAcnt`), 사업보고서 쪽은 전체 재무제표 API(`fnlttSinglAcntAll`)를 "
        "정규화한 값이다 — 서로 다른 API 가 같은 숫자를 내는지로 계정 매핑을 점검한다."
    )
    w("")
    w("## 6. 알려진 한계")
    w("")
    fiscal = ev["fiscal"]
    src = ev["interest_sources"]
    judged = sum(src.values())
    limits = [
        f"지금 상장된 회사만 본다. 과거 연도에서 해마다 {min(ev['not_listed_now'].values()):,}~"
        f"{max(ev['not_listed_now'].values()):,}곳이 빠진다(생존 편향).",
        '정정공시는 자동으로 다시 받지 않는다. 다음 해 보고서가 같은 해를 다르게 적으면 추이에 "재작성" 으로 표시한다.',
        "판정은 사업보고서로 1년에 한 번이다. 결산 뒤 3~15개월 된 숫자일 수 있다. 분기보고서는 주요계정만 판정 없이 보여 준다.",
        f"12월 외 결산 회사가 {fiscal.get('non_december', 0):,}곳({_n(_pct(fiscal.get('non_december', 0), fiscal.get('population', 0)))}%), "
        f"그중 6개월마다 결산하는 회사(주로 리츠)가 {fiscal.get('six_month', 0):,}곳이다. 6개월 결산은 회사 페이지 머리말에 "
        '"회계기간 6개월" 로 적지만, 경계값은 1년 기준 그대로 적용한다.',
        f"이자보상배율의 분모는 손익계산서 이자비용 줄이 없으면 현금흐름표의 이자 지급액을 쓴다 — FY{latest} 판정된 "
        f"{judged:,}곳 중 {_n(_pct(src.get('cash_flow', 0), judged))}%가 이자 지급액 기준이다.",
        "동종업계 비교는 KSIC 앞 2자리로 묶는다. 묶음이 넓거나(수백 곳) 성격이 다른 회사가 섞일 수 있고, 6곳 미만이면 전체 상장사와 견준다. "
        "KSIC 64(금융업)만은 은행·보험·금융지주 등 금융회사와 비금융 지주를 나눠 같은 쪽끼리 견준다(업종 페이지는 묶음 전체).",
        "성장성 신호는 해마다 절반 가까이 바뀌고, 적자 회사는 손실이 줄어도 🔴 다.",
        "🔴 개수는 점수가 아니다. 순손실 하나가 순이익률·ROE·ROA 세 칸을 함께 🔴 로 만든다.",
        "금액 단위가 틀린 공시가 있다. 1,000배는 앞뒤 보고서로 가려 ⚫ 로 비우고, 전년 대비 1,000배·1,000,000배 점프는 "
        '값을 고치지 않고 "단위 확인 필요" 비고만 단다. 보고서가 하나뿐인 첫 해는 가릴 수 없다.',
        "ROE·ROA·회전율은 평균이 아니라 기말 잔액 기준이다.",
        "경계값은 수익률·부도·상장폐지와의 관계로 검증하지 않았고, 하지 않는다.",
    ]
    for i, line in enumerate(limits, 1):
        w(f"{i}. {line}")
    w("")
    w("## 7. 재현")
    w("")
    w("DART 키 없이 공개 스냅샷만으로 이 문서의 숫자를 다시 만든다.")
    w("")
    w("```bash")
    w("scripts/fetch_snapshot.sh ~/snap " + ev["snapshot"])
    w("uv run python scripts/methodology.py measure ~/snap/fin_checkup.duckdb --tag " + ev["snapshot"])
    w("uv run python scripts/methodology.py render")
    w("```")
    w("")
    w(
        "`tests/test_methodology.py` 는 `docs/methodology.json` 과 지금 코드로 다시 그린 문서가 이 파일과 같은지 본다 — "
        "경계값을 바꾸고 문서를 다시 그리지 않으면 검사가 실패한다."
    )
    w("")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    m = sub.add_parser("measure", help="스냅샷 DB 를 다시 재서 docs/methodology.json 을 쓴다")
    m.add_argument("db")
    m.add_argument("--tag", required=True, help="스냅샷 릴리스 태그 (data-YYYYMMDD)")
    sub.add_parser("render", help="JSON + 코드로 docs/METHODOLOGY.md 를 그린다")
    sub.add_parser("check", help="문서가 JSON·코드와 어긋나면 1")
    args = parser.parse_args(argv)

    if args.command == "measure":
        evidence = measure(args.db, args.tag)
        EVIDENCE.write_text(json.dumps(evidence, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"wrote {EVIDENCE.relative_to(ROOT)}")
        return 0
    expected = render(json.loads(EVIDENCE.read_text(encoding="utf-8")))
    if args.command == "render":
        DOC.write_text(expected, encoding="utf-8")
        print(f"wrote {DOC.relative_to(ROOT)}")
        return 0
    if DOC.read_text(encoding="utf-8") != expected:
        print("docs/METHODOLOGY.md 가 묵었다 — uv run python scripts/methodology.py render", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
