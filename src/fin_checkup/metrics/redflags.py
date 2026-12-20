"""위험 신호(Red Flag) 탐지 — 재무제표로 판정 가능한 것만.

계획서 4절 ⑥ 중 감사의견·CB/BW·최대주주 지분 변화는 공시(DS002/DS004/DS005)가 있어야
판정할 수 있어 Phase 1.5로 미뤄져 있다. 여기서는 재무제표만으로 확정되는 항목을 다룬다.

각 항목은 '사실'만 진술한다. 상장폐지·관리종목 지정은 거래소가 여러 요건을 종합해
결정하므로, 여기서 하는 말은 "이 요건에 해당하는 수치가 관측됐다"까지다.
"""

from __future__ import annotations

from dataclasses import dataclass

from fin_checkup.format import format_money
from fin_checkup.metrics.sector import Sector
from fin_checkup.models import Financials, Market

#: 판정 경계. 해설(explain.redflags)이 이 값을 그대로 문장에 옮긴다 — 여기만 고치면 된다.
#: 자본잠식률이 이 % 이상이면 부분 자본잠식 신호.
IMPAIRMENT_RATE_MIN = 50
#: 영업손실이 이 해 수 이상 이어지면 신호.
LOSS_STREAK_MIN = 3
#: 영업이익 ÷ 이자비용이 이 값 미만인 해가 ZOMBIE_STREAK_MIN 해 이상 이어지면 신호.
ZOMBIE_COVERAGE_MAX = 1
ZOMBIE_STREAK_MIN = 3


#: 관련 규정 안내 — 신호 키 → 상장 시장 → 문장. 그 회사가 상장된 시장의 규정만 적는다(#45).
#: 유가증권·코스닥이 아닌 회사(코넥스는 규정이 따로 있고, `cli us` 의 미국 기업은 한국거래소와 무관)에는
#: 안내를 붙이지 않는다 — 신호(사실)는 그대로 둔다.
#:
#: 2026-12-06 원문과 대조했다. 조문 번호는 호까지 확인한 것만 호까지 적는다. 출처(kind.krx.co.kr):
#: - 코스닥 「상장규정 일부개정규정」 제2440호(2026-05-13; 반기 자본전액잠식 조항은 2026-06-01 시행 뒤
#:   처음 오는 반기말부터) /external/dst/notice/11762/
#: - 「2025 코스닥시장 공시·상장관리 해설서」 /external/dst/notice/11498/
#: - 「코스닥상장법인 정기결산 관련 투자유의사항」(2026-02) /external/notice/dst/20260202/kosdaq_2.pdf
#: - 「유가증권시장 상장규정 일부개정규정안」(2025, 제48조제1항제3호 원문) /external/dst/notice/11337/
#: - 「유가증권시장 상장법인 정기결산 관련 투자유의사항」(2026-02) /external/notice/dst/20260202/kospi_1.pdf
#: - 유가증권 2026-05-13 개정(제48조제2항제1호의2 반기 자본전액잠식 실질심사)은 자본시장연구원 2026-06
#:   요약으로 확인했다.
#: 규정이 바뀌면 이 표와 explain.redflags 의 why_matters 를 함께 고친다.
REFERENCES: dict[str, dict[Market, str]] = {
    "full_capital_impairment": {
        Market.KOSPI: (
            "유가증권시장 상장규정상 사업연도말 자본금 전액잠식은 상장폐지 사유다(제48조제1항제3호). "
            "2026년 5월 개정으로 반기말 자본금 전액잠식도 상장적격성 실질심사 사유가 됐다"
            "(제48조제2항제1호의2)."
        ),
        Market.KOSDAQ: (
            "코스닥시장 상장규정상 사업연도말 자본전액잠식은 상장폐지 사유다(제54조제1항제6호). "
            "2026년 6월 시행된 개정으로 반기말 자본전액잠식도 상장적격성 실질심사 사유가 됐다"
            "(제56조제1항제17호의2)."
        ),
    },
    "partial_capital_impairment": {
        Market.KOSPI: (
            "유가증권시장 상장규정상 사업연도말 자본잠식률 50% 이상은 관리종목 지정 사유이고(제47조제1항), "
            "다음 사업연도말에도 50% 이상이면 상장적격성 실질심사 사유다(제48조제2항)."
        ),
        Market.KOSDAQ: (
            "코스닥시장 상장규정상 사업연도말 자본잠식률 50% 이상은 관리종목 지정 사유이고(제53조제1항), "
            "2년 연속이면 상장적격성 실질심사 사유다(제56조제1항제17호). "
            "반기말 50% 이상은 투자주의환기종목 지정 사유다(제52조제1항제2호아목)."
        ),
    },
    "consecutive_operating_loss": {
        Market.KOSPI: "유가증권시장 상장규정에는 영업손실이 이어진 햇수에 따른 지정 요건이 없다.",
        Market.KOSDAQ: (
            "코스닥시장 상장규정상 최근 5사업연도 연속 영업손실은 투자주의환기종목 지정 사유다"
            "(제52조제1항제2호사목, 별도재무제표 기준·지주회사는 연결, 기술성장기업 예외)."
        ),
    },
}


def reference_for(key: str, market: Market | None) -> str:
    """그 시장의 관련 규정 안내. 유가증권·코스닥이 아니거나 시장을 모르면 빈 문자열.

    Args:
        key: 위험 신호 key.
        market: 상장 시장.

    Returns:
        `REFERENCES` 의 안내 문장, 없으면 빈 문자열.
    """
    return REFERENCES.get(key, {}).get(market, "") if market is not None else ""


@dataclass(frozen=True)
class RedFlag:
    """재무제표로 확인된 위험 신호 하나 — key·이름·관측된 사실·관련 규정."""

    key: str
    label: str
    #: 관측된 사실. 해석이나 권유를 담지 않는다.
    detail: str
    #: 관련 규정 안내 (교육 목적). 상장 시장의 규정만 — 유가증권·코스닥이 아니면 빈 문자열(REFERENCES).
    reference: str = ""


def detect_red_flags(
    history: list[Financials],
    sector: Sector = Sector.GENERAL,
    market: Market | None = None,
) -> list[RedFlag]:
    """연도 오름차순 재무 이력에서 위험 신호를 찾는다.

    `market` 은 상장 시장 — 관련 규정 안내를 고른다. None 은 국내 상장 시장이 아닌 경우(미국 기업 등)다:
    안내 없이 신호만 내고, 국내 상장규정 용어인 '자본잠식' 대신 사실(자기자본 0 이하 등)을 제목으로 쓴다.
    국내 회사인데 시장을 모르면 호출하는 쪽이 `Market.OTHER` 를 넘긴다.

    금융업에는 이자보상배율 기반 판정을 적용하지 않는다 — 이자비용이 차입 원가가
    아니라 영업의 원가여서 1 미만이 정상이다.

    Args:
        history: 재무 이력(순서는 함수가 맞춘다).
        sector: 업종 구분.
        market: 상장 시장. 모르면 None.

    Returns:
        찾은 위험 신호 목록(없으면 빈 목록).
    """
    if not history:
        return []
    ordered = sorted(history, key=lambda f: f.bsns_year)
    latest = ordered[-1]
    flags: list[RedFlag] = []
    # 보고서 금액 단위 오류 의심(metrics.units)인 해는 판정하지 않는다. 연속 기록도 그 해에서 끊긴다.
    if latest.unit_suspect:
        return flags

    def money(value: float | None) -> str:
        """공시 통화로 쓴 금액(줄이지 않은 모양).

        Args:
            value: 금액.

        Returns:
            금액 문자열.
        """
        # 공시 통화로 적는다. '원'을 박아두면 미국 기업에도 원이 붙는다.
        return format_money(value, latest.currency, compact=False)

    # 자본잠식 — 거래소처럼 비지배지분을 뺀 자본(지배기업 소유주지분)으로 본다(#45). 근거: 유가증권
    # 제48조제1항제3호 원문 "자본총계(비지배지분을 제외한다)", 유가증권 정기결산 투자유의사항(2026-02)
    # "연결재무제표 기준에서의 자본총계는 비지배지분을 제외한 수치로 적용"(50% 판정 포함), 코스닥
    # 해설서(2025) "자기자본에서 비지배지분을 제외". 그 줄이 없으면(별도재무제표 등) 자본총계가 곧
    # 소유주 몫이다. 화면의 자본총계와 값이 달라 보일 수 있어 문장에 기준을 적는다.
    equity = latest.impairment_equity
    owners = latest.owners_equity is not None
    if equity is not None and equity <= 0:
        subject = "지배기업 소유주지분(비지배지분을 뺀 자기자본)" if owners else "자기자본"
        flags.append(
            RedFlag(
                "full_capital_impairment",
                # '완전자본잠식' 은 국내 상장규정(관리종목·상장폐지 요건)에 묶인 말이다 — 미국 기업엔 사실만.
                "완전자본잠식" if market is not None else "자기자본 0 이하",
                f"{latest.bsns_year}년 {subject}이 {money(equity)}으로 0 이하다.",
                reference_for("full_capital_impairment", market),
            )
        )
    elif (rate := latest.capital_impairment_rate) is not None and rate >= IMPAIRMENT_RATE_MIN:
        basis = " 비지배지분을 뺀 자기자본 기준이다." if owners else ""
        if market is not None:
            label = f"자본잠식률 {IMPAIRMENT_RATE_MIN}% 이상"
            detail = f"{latest.bsns_year}년 자본잠식률이 {rate:.1f}%다.{basis}"
        else:
            label = f"자기자본이 자본금보다 {IMPAIRMENT_RATE_MIN}% 이상 적음"
            detail = f"{latest.bsns_year}년 자기자본이 자본금보다 {rate:.1f}% 적다.{basis}"
        flags.append(
            RedFlag(
                "partial_capital_impairment",
                label,
                detail,
                reference_for("partial_capital_impairment", market),
            )
        )

    # 연속 영업손실
    streak = _trailing_loss_streak(ordered)
    if streak >= LOSS_STREAK_MIN:
        flags.append(
            RedFlag(
                "consecutive_operating_loss",
                f"{streak}년 연속 영업손실",
                f"{ordered[-streak].bsns_year}~{latest.bsns_year}년 영업이익이 연속 음수다.",
                reference_for("consecutive_operating_loss", market),
            )
        )

    # 흑자인데 영업현금흐름 유출. 은행·증권은 대출·예금·트레이딩 증감이 영업활동이라
    # 유출이 위험을 뜻하지 않는다(engine.BANK_CASH_FLOW_REASON) — 금융업의 이자보상배율
    # 연속 신호처럼 판정하지 않는다.
    if (
        sector is not Sector.BANKING
        and latest.net_income is not None
        and latest.net_income > 0
        and latest.operating_cash_flow is not None
        and latest.operating_cash_flow < 0
    ):
        flags.append(
            RedFlag(
                "profit_without_cash",
                "흑자인데 영업현금 유출",
                f"{latest.bsns_year}년 당기순이익은 {money(latest.net_income)}이지만 "
                f"영업활동현금흐름은 {money(latest.operating_cash_flow)}이다.",
            )
        )

    # 이자보상배율 1 미만 연속
    zombie = 0 if sector.is_financial else _trailing_zombie_streak(ordered)
    if zombie >= ZOMBIE_STREAK_MIN:
        flags.append(
            RedFlag(
                "zombie_streak",
                f"{zombie}년 연속 이자보상배율 {ZOMBIE_COVERAGE_MAX} 미만",
                f"{ordered[-zombie].bsns_year}~{latest.bsns_year}년 영업이익이 "
                "이자비용에 미치지 못했다.",
            )
        )

    return flags


def _skips_a_year(ordered: list[Financials], fin: Financials, streak: int) -> bool:
    """최신 해에서 `streak` 해 거슬러 간 자리에 `fin` 이 있지 않으면 사이에 빠진 해가 있다.

    "N년 연속" 은 그 N년이 모두 있어야 말할 수 있다. 2022년이 없는데 2021·2023·2024년이
    적자라고 "3년 연속 … 2021~2024년" 이라 쓰면 데이터가 없는 해를 적자로 단정하게 된다.

    Args:
        ordered: 연도 오름차순 재무 이력.
        fin: 지금 보는 해의 재무.
        streak: 지금까지 센 연속 햇수.

    Returns:
        사이에 빠진 해가 있으면 True.
    """
    return fin.bsns_year != ordered[-1].bsns_year - streak


def _trailing_loss_streak(ordered: list[Financials]) -> int:
    """최신 해부터 거슬러 센 연속 영업손실 햇수.

    Args:
        ordered: 연도 오름차순 재무 이력.

    Returns:
        연속 햇수(빠진 해·단위 의심 해에서 끊는다).
    """
    streak = 0
    for fin in reversed(ordered):
        if fin.unit_suspect or _skips_a_year(ordered, fin, streak):
            break
        if fin.operating_income is not None and fin.operating_income < 0:
            streak += 1
        else:
            break
    return streak


def _trailing_zombie_streak(ordered: list[Financials]) -> int:
    """최신 해부터 거슬러 센, 이자보상배율이 `ZOMBIE_COVERAGE_MAX` 미만인 연속 햇수.

    Args:
        ordered: 연도 오름차순 재무 이력.

    Returns:
        연속 햇수(빠진 해·단위 의심 해·대체 이자비용에서 끊는다).
    """
    streak = 0
    for fin in reversed(ordered):
        if fin.unit_suspect or _skips_a_year(ordered, fin, streak):
            break
        op, interest = fin.operating_income, fin.interest_expense
        if op is None or interest is None or interest == 0:
            break
        # 대체값(금융원가 — 외환손실 포함, 순이자비용 — 이자수익 차감)으로는 '이자도 못 갚았다'를
        # 단정하지 않는다.
        if fin.interest_expense_source is not None and fin.interest_expense_source.is_proxy:
            break
        if op / interest < ZOMBIE_COVERAGE_MAX:
            streak += 1
        else:
            break
    return streak
