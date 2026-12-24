"""US-GAAP companyfacts → Financials.

두 가지가 까다롭다.

1. 한 번의 10-K 공시(fy=2023)에 **전년도 값이 함께 들어 있다.** Apple의 FY2023
   10-K에는 end=2022-09-24와 end=2023-09-30이 모두 담긴다. 그래서 fy로 고르면
   안 되고 회계연도 종료일(end)로 골라야 한다.

2. 손익·현금흐름 항목에는 분기 값도 섞여 있다. start~end 기간이 1년에 가까운
   것만 연간으로 인정한다.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date
from typing import Any

from fin_checkup.models import (
    CapexSource,
    Financials,
    FsDiv,
    InterestSource,
    ReceivableSource,
    ReportCode,
)

#: 이 일수 이상이어야 연간 값으로 본다. 분기(약 90일)를 걸러내기 위한 것.
MIN_ANNUAL_DAYS = 300
#: 이 일수를 넘으면 연간이 아니라 여러 해 누계다. 53주 결산이 371일이다.
MAX_ANNUAL_DAYS = 380
#: 같은 결산으로 볼 종료일 차이(일). 결산일을 토요일과 월말로 섞어 적는 회사가 있다.
SAME_PERIOD_DAYS = 7


@dataclass(frozen=True)
class TagSpec:
    """`Financials` 필드 하나를 채울 US-GAAP 태그 후보와 읽는 방법.

    Attributes:
        field: 채울 `Financials` 필드 이름.
        tags: 우선순위 순 US-GAAP 태그.
        is_flow: 기간 값(손익·현금흐름)이면 True, 시점 값(재무상태표)이면 False.
        absolute: 절댓값으로 바꿔 쓸지.
    """

    field: str
    #: 우선순위 순서. 앞에 있는 태그가 먼저 잡힌다.
    tags: tuple[str, ...]
    #: 손익·현금흐름처럼 기간 값이면 True, 재무상태표처럼 시점 값이면 False.
    is_flow: bool
    #: 현금 유출이 음수로 잡히는 항목은 절댓값으로.
    absolute: bool = False


TAG_SPECS: tuple[TagSpec, ...] = (
    # 재무상태표 (시점)
    TagSpec("total_assets", ("Assets",), False),
    TagSpec("total_liabilities", ("Liabilities",), False),
    TagSpec(
        "total_equity",
        ("StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"),
        False,
    ),
    TagSpec("current_assets", ("AssetsCurrent",), False),
    TagSpec("current_liabilities", ("LiabilitiesCurrent",), False),
    TagSpec("inventories", ("InventoryNet",), False),
    # 매출채권: AccountsReceivableNetCurrent(순수) → ReceivablesNetCurrent(미수금 포함 합계).
    # 어느 쪽인지 trade_receivables_source 에 남긴다(아래 RECEIVABLE_TAG_SOURCE).
    TagSpec(
        "trade_receivables",
        ("AccountsReceivableNetCurrent", "ReceivablesNetCurrent"),
        False,
    ),
    # 손익계산서 (기간). 매출은 이 순서로 찾은 뒤 normalize_company_facts 가 TOTAL_REVENUE_TAG 와 견준다.
    TagSpec(
        "revenue",
        (
            "RevenueFromContractWithCustomerExcludingAssessedTax",
            "RevenueFromContractWithCustomerIncludingAssessedTax",
            "Revenues",
            "SalesRevenueNet",
        ),
        True,
    ),
    TagSpec("operating_income", ("OperatingIncomeLoss",), True),
    TagSpec("net_income", ("NetIncomeLoss", "ProfitLoss"), True),
    # 이자비용은 총액 태그만 여기서 찾는다. 없을 때의 대체 순서는 _interest_expense 가 맡는다.
    # InterestExpenseNonoperating 은 2024 택소노미부터 InterestExpense 를 대신해 늘었다
    # (frames CY2023 158곳 → CY2024 456곳, 같은 기간 InterestExpense 3,612 → 1,341).
    TagSpec(
        "interest_expense",
        ("InterestExpense", "InterestExpenseNonoperating", "InterestExpenseDebt"),
        True,
        absolute=True,
    ),
    # 현금흐름표 (기간)
    TagSpec(
        "operating_cash_flow",
        (
            "NetCashProvidedByUsedInOperatingActivities",
            "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
        ),
        True,
    ),
    # PaymentsToAcquireProductiveAssets 는 유형자산에 무형자산 등을 더한 '생산적 자산' 취득이다.
    TagSpec(
        "capex",
        (
            "PaymentsToAcquirePropertyPlantAndEquipment",
            "PaymentsToAcquireProductiveAssets",
        ),
        True,
        absolute=True,
    ),
)

#: 총매출. 계약매출(RevenueFromContract…)에는 임대·보험·금융 수익이 빠진다. 둘 다 낸 회사는 큰 쪽을 쓴다 —
#: frames CY2023 에서 둘 다 낸 798곳 중 190곳은 총매출이 10% 넘게 컸고(Berkshire 3,645억 대 2,549억 달러,
#: MetLife 669억 대 22억), 45곳은 거꾸로 이 태그를 일부 매출에 붙였다(BNSF 1억 대 239억, General Mills).
TOTAL_REVENUE_TAG = "Revenues"

#: 자본금(capital_stock)은 채우지 않는다. 한국의 자본잠식률은 상법·거래소 규정에
#: 묶인 개념이라 US-GAAP의 CommonStockValue와 대응하지 않는다. 억지로 맞추면
#: 미국 기업에 엉뚱한 "자본잠식" 딱지가 붙는다.


def _parse_date(value: Any) -> date | None:
    """`YYYY-MM-DD` 문자열을 날짜로. 형식이 다르면 None.

    Args:
        value: companyfacts 항목의 `start`·`end` 값.

    Returns:
        파싱한 날짜. 10자리 문자열이 아니거나 날짜가 아니면 None.
    """
    if not isinstance(value, str) or len(value) != 10:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


#: 현금흐름표 보충 공시의 이자 지급액(자본화 이자 제외). DART 의 '이자의 지급' 에 해당한다.
INTEREST_PAID_TAG = "InterestPaidNet"
#: 순이자(이자수익 − 이자비용). 양수면 순수익, 음수면 순비용이다. 비용 자리에는 음수일 때만
#: 절대값으로 쓰고, 그것도 대체값으로만 둔다 — 이자수익만큼 분모가 작아져 배율이 부풀려진다.
#: frames CY2023 에서 총액과 순액을 함께 낸 135곳 중 순액이 총액의 80% 미만인 곳이 24% 였다.
NET_INTEREST_TAG = "InterestIncomeExpenseNet"


#: 설비투자 태그 → 출처.
CAPEX_TAG_SOURCE = {
    "PaymentsToAcquirePropertyPlantAndEquipment": CapexSource.PPE,
    "PaymentsToAcquireProductiveAssets": CapexSource.PPE_AND_INTANGIBLE,
}
#: 매출채권 태그 → 출처. ReceivablesNetCurrent 는 매출채권 외 채권까지 묶은 합계다.
RECEIVABLE_TAG_SOURCE = {
    "AccountsReceivableNetCurrent": ReceivableSource.TRADE,
    "ReceivablesNetCurrent": ReceivableSource.TRADE_AND_OTHER,
}


def _is_annual_form(entry: dict[str, Any]) -> bool:
    """10-K 계열(10-K·10-K/A 등) 공시에서 온 값인지.

    Args:
        entry: companyfacts `units.USD` 의 항목 하나.

    Returns:
        `form` 이 "10-K" 로 시작하면 True.
    """
    return str(entry.get("form", "")).startswith("10-K")


#: 결산일이 이 날짜 이전의 1월이면 전년도 회계연도로 본다. 52/53주 결산 기업은 토요일에
#: 마감해 12월 31일을 며칠 넘기기도 한다(FY2021 이 2022-01-01 에 끝나는 식).
EARLY_JANUARY_CUTOFF_DAY = 7


def _fiscal_year_of(end: date) -> int:
    """결산일이 속한 회계연도. 1월 초(`EARLY_JANUARY_CUTOFF_DAY` 이하) 결산은 전년도로 본다.

    Args:
        end: 회계기간 종료일.

    Returns:
        회계연도.
    """
    if end.month == 1 and end.day <= EARLY_JANUARY_CUTOFF_DAY:
        return end.year - 1
    return end.year


def _pick(units: list[dict[str, Any]], fiscal_year: int, is_flow: bool) -> float | None:
    """해당 회계연도의 연간 값 하나를 고른다.

    Args:
        units: 한 태그의 `units.USD` 항목들.
        fiscal_year: 고를 회계연도.
        is_flow: 기간 값이면 True — 기간이 `MIN_ANNUAL_DAYS`~`MAX_ANNUAL_DAYS` 일인 것만 연간으로 인정한다.

    Returns:
        조건에 맞는 항목 중 가장 나중에 제출된 값. 없으면 None.
    """
    candidates: list[dict] = []
    for entry in units:
        if not _is_annual_form(entry):
            continue
        end = _parse_date(entry.get("end"))
        if end is None or _fiscal_year_of(end) != fiscal_year:
            continue
        if is_flow:
            start = _parse_date(entry.get("start"))
            if start is None or not MIN_ANNUAL_DAYS <= (end - start).days <= MAX_ANNUAL_DAYS:
                continue
        if not isinstance(entry.get("val"), int | float):
            continue
        candidates.append(entry)

    if not candidates:
        return None

    # 정정 공시가 있으면 나중에 제출된 것을 쓴다.
    candidates.sort(key=lambda e: (str(e.get("filed", "")), str(e.get("end", ""))))
    return float(candidates[-1]["val"])


def _pick_tag(us_gaap: dict[str, Any], tag: str, fiscal_year: int, is_flow: bool) -> float | None:
    """태그 하나의 USD 값 중 해당 회계연도 연간 값을 고른다.

    Args:
        us_gaap: companyfacts 의 `facts.us-gaap` 객체.
        tag: US-GAAP 태그 이름.
        fiscal_year: 고를 회계연도.
        is_flow: 기간 값이면 True.

    Returns:
        고른 값. 태그나 USD 단위가 없거나 맞는 값이 없으면 None.
    """
    units = us_gaap.get(tag, {}).get("units", {}).get("USD")
    return _pick(units, fiscal_year, is_flow) if units else None


def _interest_expense(
    us_gaap: dict[str, Any], fiscal_year: int, gross: float | None
) -> tuple[float | None, InterestSource | None]:
    """이자비용과 그 출처: 총액 태그 → 이자 지급액(InterestPaidNet) → 순이자비용(대체값).

    DART 와 같은 순서다. 지급 0 은 무차입의 증거가 아니라 다음으로 내려가고, 순액 0 은
    '이자비용 = 이자수익' 이라 이자가 없다는 뜻이 아니어서 쓰지 않는다.

    Args:
        us_gaap: companyfacts 의 `facts.us-gaap` 객체.
        fiscal_year: 회계연도.
        gross: `TAG_SPECS` 로 찾은 총액 이자비용(없으면 None).

    Returns:
        (이자비용, 출처). 어느 것도 못 쓰면 (None, None).
    """
    if gross is not None:
        return gross, InterestSource.INCOME_STATEMENT
    paid = _pick_tag(us_gaap, INTEREST_PAID_TAG, fiscal_year, True)
    if paid is not None and paid != 0:
        return abs(paid), InterestSource.CASH_FLOW
    net = _pick_tag(us_gaap, NET_INTEREST_TAG, fiscal_year, True)
    if net is not None and net < 0:
        return -net, InterestSource.NET_INTEREST
    return None, None


#: `Liabilities` 줄 없이 부채및자본총계와 자본만 적는 회사(Walmart 등 — 2024-12 frames 기준 650여 곳)의
#: 총부채를 회계 항등식으로 되살리는 태그. 대체값이 아니라 같은 값이다(#46).
LIABILITIES_AND_EQUITY_TAG = "LiabilitiesAndStockholdersEquity"
EQUITY_WITH_NCI_TAG = "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"
PARENT_EQUITY_TAG = "StockholdersEquity"
NCI_TAG = "MinorityInterest"
#: 임시자본(메자닌). 합계 태그가 있으면 그것만, 없으면 지배주주 몫과 상환가능 비지배지분을 더한다.
TEMPORARY_EQUITY_TOTAL_TAG = (
    "TemporaryEquityCarryingAmountIncludingPortionAttributableToNoncontrollingInterests"
)
TEMPORARY_EQUITY_PART_TAGS = (
    "TemporaryEquityCarryingAmountAttributableToParent",
    "RedeemableNoncontrollingInterestEquityCarryingAmount",
)


def _derived_liabilities(us_gaap: dict[str, Any], fiscal_year: int) -> float | None:
    """부채및자본총계 − 자본(비지배지분 포함) − 임시자본.

    비지배지분 포함 자본 태그가 없으면 지배주주 몫 자본은 비지배지분이 없을 때만 쓴다 — 아니면 빼는 자본이
    모자라 부채가 부풀려진다. 그럴 땐 추정하지 않는다(⚫).

    Args:
        us_gaap: companyfacts 의 `facts.us-gaap` 객체.
        fiscal_year: 회계연도.

    Returns:
        회계 항등식으로 되살린 총부채. 필요한 태그가 없으면 None.
    """
    total = _pick_tag(us_gaap, LIABILITIES_AND_EQUITY_TAG, fiscal_year, False)
    if total is None:
        return None
    equity = _pick_tag(us_gaap, EQUITY_WITH_NCI_TAG, fiscal_year, False)
    if equity is None:
        if _pick_tag(us_gaap, NCI_TAG, fiscal_year, False):
            return None
        equity = _pick_tag(us_gaap, PARENT_EQUITY_TAG, fiscal_year, False)
        if equity is None:
            return None
    temporary = _pick_tag(us_gaap, TEMPORARY_EQUITY_TOTAL_TAG, fiscal_year, False)
    if temporary is None:
        temporary = sum(
            v for tag in TEMPORARY_EQUITY_PART_TAGS
            if (v := _pick_tag(us_gaap, tag, fiscal_year, False)) is not None
        )
    return total - equity - temporary


def latest_fiscal_year(facts: dict[str, Any]) -> int | None:
    """그 회사가 낸 가장 최근 10-K 의 회계연도. 10-K 가 없으면 None.

    회계연도가 12월에 끝나지 않는 회사(AAPL 9월·MSFT 6월·WMT 1월)는 달력으로 정한 기본값보다
    한 해 앞선 10-K 를 이미 냈을 수 있다(#46). 지표에 쓰는 태그의 10-K 기간 끝만 본다.

    Args:
        facts: companyfacts JSON 원본.

    Returns:
        가장 최근 10-K 회계연도. 없으면 None.
    """
    us_gaap = facts.get("facts", {}).get("us-gaap", {})
    years = [
        _fiscal_year_of(end)
        for spec in TAG_SPECS
        for tag in spec.tags
        for entry in us_gaap.get(tag, {}).get("units", {}).get("USD", [])
        if _is_annual_form(entry) and (end := _parse_date(entry.get("end"))) is not None
    ]
    return max(years, default=None)


def _one_period(us_gaap: dict[str, Any], fiscal_year: int) -> dict[str, Any]:
    """그 회계연도의 결산일 하나에 맞는 항목만 남긴 us-gaap 객체.

    결산월을 바꾼 해에는 같은 해에 끝나는 결산이 둘이다(6월 결산 → 12월 전환보고 10-KT). 태그마다 따로
    고르면 12월 말 자산에 6월까지의 순이익을 나눈다. 연간 손익·현금흐름이 가장 많이 끝나는 날을 그 해의
    결산일로 정하고, 모든 태그를 그 날에 맞춘다. 연간 기간 값이 없으면 거르지 않는다.

    Args:
        us_gaap: companyfacts 의 `facts.us-gaap` 객체.
        fiscal_year: 회계연도.

    Returns:
        USD 항목을 결산일로 거른 사본.
    """
    ends: Counter[date] = Counter()
    for spec in TAG_SPECS:
        if not spec.is_flow:
            continue
        for tag in spec.tags:
            found = set()
            for entry in us_gaap.get(tag, {}).get("units", {}).get("USD", []):
                start, end = _parse_date(entry.get("start")), _parse_date(entry.get("end"))
                if start is None or end is None or not _is_annual_form(entry):
                    continue
                annual = MIN_ANNUAL_DAYS <= (end - start).days <= MAX_ANNUAL_DAYS
                if annual and _fiscal_year_of(end) == fiscal_year:
                    found.add(end)
            ends.update(found)
    if not ends:
        return us_gaap
    closing = max(ends, key=lambda end: (ends[end], end))
    return {
        tag: {
            "units": {
                "USD": [
                    entry
                    for entry in body.get("units", {}).get("USD", [])
                    if (end := _parse_date(entry.get("end"))) is not None
                    and abs((end - closing).days) <= SAME_PERIOD_DAYS
                ]
            }
        }
        for tag, body in us_gaap.items()
    }


def normalize_company_facts(
    facts: dict[str, Any],
    fiscal_year: int,
    cik: str = "",
) -> Financials | None:
    """companyfacts 응답에서 한 회계연도를 뽑아 Financials로.

    필요한 계정을 하나도 못 찾으면 None (그 해 10-K가 없다는 뜻).

    Args:
        facts: companyfacts JSON 원본.
        fiscal_year: 뽑을 회계연도.
        cik: `corp_code` 자리에 넣을 CIK. 비우면 `facts["cik"]`.

    Returns:
        그 해 재무제표. us-gaap 객체가 없거나 계정을 하나도 못 찾으면 None.
    """
    us_gaap = facts.get("facts", {}).get("us-gaap", {})
    if not us_gaap:
        return None
    us_gaap = _one_period(us_gaap, fiscal_year)

    values: dict[str, float | None] = {}
    matched: dict[str, str] = {}
    for spec in TAG_SPECS:
        picked: float | None = None
        for tag in spec.tags:
            if (picked := _pick_tag(us_gaap, tag, fiscal_year, spec.is_flow)) is not None:
                matched[spec.field] = tag
                break
        values[spec.field] = abs(picked) if (picked is not None and spec.absolute) else picked
    total_revenue = _pick_tag(us_gaap, TOTAL_REVENUE_TAG, fiscal_year, True)
    if values["revenue"] is not None and total_revenue is not None:
        values["revenue"] = max(values["revenue"], total_revenue)
    values["interest_expense"], source = _interest_expense(us_gaap, fiscal_year, values["interest_expense"])
    if values["total_liabilities"] is None:
        values["total_liabilities"] = _derived_liabilities(us_gaap, fiscal_year)

    if all(v is None for v in values.values()):
        return None

    return Financials(
        corp_code=cik or str(facts.get("cik", "")),
        bsns_year=fiscal_year,
        # 미장에는 DART의 보고서 코드·연결구분 개념이 없다. 10-K는 연간·연결이라
        # 가장 가까운 값으로 채운다.
        reprt_code=ReportCode.ANNUAL,
        fs_div=FsDiv.CFS,
        currency="USD",
        interest_expense_source=source,
        trade_receivables_source=RECEIVABLE_TAG_SOURCE.get(matched.get("trade_receivables", "")),
        capex_source=CAPEX_TAG_SOURCE.get(matched.get("capex", "")),
        **values,
    )
