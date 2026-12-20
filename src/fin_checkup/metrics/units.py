"""보고서 금액 단위 오류(×1000) 의심.

(주)대산에프앤비 2023 사업보고서는 모든 줄이 1,000배로 공시됐다(자산 56.7조 — 2024 보고서의 전기 열은
564억). 그대로 쓰면 그해 금액 지표·추이·시장 분포가 자릿수째 틀린다. 같은 사업연도는 두 보고서에 나온다 —
그해 보고서의 당기 열과 다음 해 보고서의 전기 열. 둘이 기준 계정(자산총계·자본총계·매출액) 두 개 이상에서
정확히 1,000배(±2%) 차이 나면 한쪽이 단위를 잘못 적은 것이다.

어느 쪽인지는 이웃 보고서로 가른다. 단위를 잘못 적은 보고서는 당기·전기 열이 함께 1,000배라 **앞뒤 두 쌍
모두**와 어긋나고, 멀쩡한 보고서는 다른 이웃과 맞는다. 그래서 "1,000배 쌍의 앞 해" 를 기계적으로 의심하면
대산에프앤비 2022(멀쩡하다 — 2023 보고서의 전기 열이 1,000배)가 함께 걸린다. 이웃이 없어 가를 수 없으면
앞 해(그해 보고서)를 의심한다.

자동으로 1,000 으로 나누지 않는다 — 어느 숫자가 맞는지는 원문을 본 사람이 정한다. 의심 연도는 지표를 ⚫ 로
두고 대조군·작년 대비·위험 신호·추이 값에서 뺀다.

**전년 대비 점프(`unit_checks`)** 는 그보다 약한 두 번째 그물이다. (주)소프트센 2022 사업보고서는
당기·전기 열을 모두 ×10⁶ 으로 적었다(매출액 73,373.1조원) — 위 대조는 1,000배만 보고, 전기 열이 없는
최신 보고서도 가르지 못한다. 그래서 그해 보고서의 자산총계와 기준 계정 하나 이상이 바로 앞 해 보고서의
10³·10⁶ 배(또는 그 역수, 실제 성장을 감안해 절반~두 배)면 "단위 확인 필요" 비고(`unit_check`)를 단다.
⚫ 로 지우지 않는다 — 같은 보고서 안의 비율은 분자·분모가 함께 틀려 그대로고, 값은 공시 그대로 둔다.
금액 지표와 추이에만 비고를 붙이고, 추이 그림의 축에서는 뺀다.
"""

from __future__ import annotations

from collections.abc import Mapping

from fin_checkup.models import Financials

#: 같은 사업연도를 두 보고서로 견줄 기준 계정 — 재작성이 드물고 0 이 아닌 큰 금액.
ANCHORS: tuple[str, ...] = ("total_assets", "total_equity", "revenue")
SCALES: tuple[float, ...] = (1000.0, 0.001)
TOLERANCE = 0.02
#: 기준 계정 중 이만큼이 1,000배여야 한다. 매출은 재작성으로 함께 움직이기도 한다
#: (대산에프앤비 2023 매출 1,097배).
MIN_ANCHORS = 2

UNIT_SUSPECT_NOTE = "보고서 금액 단위 오류 의심 — 다음 해 보고서의 같은 해 값과 1,000배 차이"
#: 다음 해 보고서가 없어 앞 해 보고서로 알아챈 경우(최신 연도).
UNIT_SUSPECT_PREVIOUS_NOTE = "보고서 금액 단위 오류 의심 — 앞 해 보고서와 겹치는 해의 값이 1,000배 차이"
#: 그해 지표·작년 대비를 ⚫ 로 둘 때 메모에서 이 사유를 알아보는 표시.
UNIT_SUSPECT_MARKER = "보고서 금액 단위 오류 의심"
PRIOR_UNIT_SUSPECT_NOTE = (
    "작년 보고서 금액 단위 오류 의심 — 작년과 견줄 수 없다(올해 보고서에 전기 열이 없다)."
)


#: 전년 대비 점프로 볼 배수 — 천원·백만원 단위를 원으로(또는 그 반대로) 잘못 적은 경우.
JUMP_SCALES: tuple[float, ...] = (1e3, 1e6, 1e-3, 1e-6)
#: 두 해 사이엔 실제 성장도 섞이므로 배수의 절반~두 배를 그 배수로 본다(소프트센 2022 자산 ×1.2·10⁶).
#: 자산총계가 반드시 그 안에 있어야 한다 — 자본·매출은 0 근처에서 실제로 수백 배 뛰기도 한다.
JUMP_FACTOR = 2.0
#: 점프 비고(`unit_check`)를 알아보는 표시.
UNIT_CHECK_MARKER = "단위 확인 필요"
#: 성장성 지표가 점프를 가로질러 작년 보고서와 견줬을 때(올해 보고서에 전기 열이 없을 때).
PRIOR_UNIT_CHECK_NOTE = (
    "단위 확인 필요 — 작년과 올해 보고서의 금액 단위가 서로 달라 보입니다. "
    "증가율은 공시 값 그대로 계산했습니다."
)


def _scale_text(scale: float) -> str:
    """배수를 읽는 글자로. 1e6 → '1,000,000배', 1e-3 → '1/1,000'.

    Args:
        scale: `JUMP_SCALES` 의 배수.

    Returns:
        배수 글자.
    """
    return f"{scale:,.0f}배" if scale >= 1 else f"1/{1 / scale:,.0f}"


def unit_check_note(scale: float) -> str:
    """점프 비고 한 줄.

    Args:
        scale: 바로 앞 해 보고서 대비 배수.

    Returns:
        비고 문장.
    """
    return (
        f"{UNIT_CHECK_MARKER} — 금액이 바로 앞 해 보고서의 약 {_scale_text(scale)}입니다. "
        "값은 공시 그대로이며, 원문에서 금액 단위를 확인하세요."
    )


def scale_jump(previous: Financials | None, current: Financials | None) -> float | None:
    """그해 보고서(current)의 기준 계정이 앞 해 보고서(previous)의 10³·10⁶ 배(또는 역수)면 그 배수.

    통화가 다르면 견주지 않는다(두산밥캣 2022 KRW → 2023 USD 는 단위 오류가 아니다).

    Args:
        previous: 바로 앞 해 사업보고서 재무.
        current: 그해 사업보고서 재무.

    Returns:
        `JUMP_SCALES` 중 하나, 점프가 아니거나 견줄 수 없으면 None.
    """
    if previous is None or current is None or previous.currency != current.currency:
        return None
    ratios = {}
    for name in ANCHORS:
        mine, theirs = getattr(current, name), getattr(previous, name)
        if mine and theirs:
            ratios[name] = mine / theirs
    for scale in JUMP_SCALES:
        near = {name for name, r in ratios.items() if 1 / JUMP_FACTOR <= r / scale <= JUMP_FACTOR}
        if "total_assets" in near and len(near) >= MIN_ANCHORS:
            return scale
    return None


def unit_checks(reports: Mapping[int, Financials], skip: Mapping[int, str] | None = None) -> dict[int, str]:
    """사업연도 → 전년 대비 10³·10⁶ 배 점프한 보고서의 비고.

    점프한 해는 다음 해의 기준이 되지 않는다 — 소프트센 2023 은 2022(×10⁶)가 아니라 2021 과 견준다.
    해가 비면(보고서가 없는 해) 기준을 버린다.

    Args:
        reports: 사업연도 → 그해 사업보고서 재무.
        skip: 이미 1,000배 대조로 ⚫ 가 된 해(`unit_suspects`). 비고를 겹쳐 달지 않고 기준으로도 쓰지 않는다.

    Returns:
        점프한 사업연도 → 비고(`unit_check_note`).
    """
    skip = skip or {}
    found: dict[int, str] = {}
    base: Financials | None = None
    last_year: int | None = None
    for year in sorted(reports):
        if last_year is None or year != last_year + 1:
            base = None
        last_year = year
        fin = reports[year]
        if year in skip:
            continue
        scale = scale_jump(base, fin)
        if scale is not None:
            found[year] = unit_check_note(scale)
            continue
        base = fin
    return found


def pair_scale(own: Financials | None, following: Financials | None) -> float | None:
    """그해 보고서(own)의 당기 값 ÷ 다음 해 보고서(following)의 전기 값이 1,000배 또는 1/1,000 이면 그 배수.

    둘이 맞으면 1.0, 견줄 수 없으면(보고서·전기 열·기준 계정이 없으면) None.

    Args:
        own: 그해 사업보고서 재무.
        following: 다음 해 사업보고서 재무(전기 열을 쓴다).

    Returns:
        1000.0·0.001·1.0 중 하나, 견줄 수 없으면 None.
    """
    comparative = following.comparative if following is not None else None
    if own is None or comparative is None:
        return None
    ratios = []
    for name in ANCHORS:
        mine, theirs = getattr(own, name), getattr(comparative, name)
        if mine and theirs:
            ratios.append(mine / theirs)
    if not ratios:
        return None
    for scale in SCALES:
        if sum(abs(r / scale - 1) <= TOLERANCE for r in ratios) >= MIN_ANCHORS:
            return scale
    return 1.0


def unit_suspects(reports: Mapping[int, Financials]) -> dict[int, str]:
    """사업연도 → 단위 오류가 의심되는 보고서의 메모. 해마다 그해 사업보고서(전기 열 포함)를 넘긴다.

    Args:
        reports: 사업연도 → 그해 사업보고서 재무.

    Returns:
        의심 사업연도 → 메모(`UNIT_SUSPECT_NOTE` 또는 `UNIT_SUSPECT_PREVIOUS_NOTE`).
    """
    found: dict[int, str] = {}
    for year in sorted(reports):
        scale = pair_scale(reports.get(year), reports.get(year + 1))
        if scale is None or scale == 1.0:
            continue
        before = pair_scale(reports.get(year - 1), reports.get(year))
        after = pair_scale(reports.get(year + 1), reports.get(year + 2))
        if before is not None:
            odd = year if before != 1.0 else year + 1
        elif after is not None:
            odd = year + 1 if after != 1.0 else year
        else:
            odd = year
        found[odd] = UNIT_SUSPECT_NOTE if odd == year else UNIT_SUSPECT_PREVIOUS_NOTE
    return found


def mark_unit_suspects(reports: Mapping[int, Financials]) -> dict[int, Financials]:
    """의심 연도의 Financials 에 `unit_suspect`(⚫)·`unit_check`(비고) 메모를 단 사본. 나머지는 그대로.

    Args:
        reports: 사업연도 → 그해 사업보고서 재무.

    Returns:
        사업연도 → 재무(의심 연도만 메모를 채운 사본).
    """
    suspects = unit_suspects(reports)
    checks = unit_checks(reports, skip=suspects)
    marked: dict[int, Financials] = {}
    for year, fin in reports.items():
        update = {}
        if year in suspects:
            update["unit_suspect"] = suspects[year]
        if year in checks:
            update["unit_check"] = checks[year]
        marked[year] = fin.model_copy(update=update) if update else fin
    return marked
