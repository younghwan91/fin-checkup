"""업종 구분.

같은 공식을 모든 업종에 들이대면 거짓말이 된다. 은행은 예금이 부채라 부채비율이
1,000%를 넘는 게 정상이고, 재고자산이나 유동자산 구분 자체가 없다. 실제로 KB금융을
일반 기업 기준으로 재보니 🔴가 4개 나왔다 — 국내에서 가장 건전한 금융지주 중 하나인데도.

그래서 업종을 먼저 가르고, 적용할 수 없는 지표는 억지로 판정하지 않는다.
"""

from __future__ import annotations

from enum import Enum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fin_checkup.models import Financials

#: DART induty_code는 통계청 표준산업분류(KSIC)다. 5자리(64992)와 3자리(264)가 섞여 있어
#: 앞 두 자리로 가른다.
FINANCIAL_PREFIXES = frozenset({"64", "65", "66"})
REAL_ESTATE_PREFIXES = frozenset({"68"})
#: 금융업 안에서 '매출' 이 없는 업종 — 은행·저축은행(KSIC 641), 증권·선물 중개업(6612).
#: 은행은 매출 줄 자체가 없고(2023~2025 은행 15 회사-연도 중 12), 증권사가 적는 '영업수익' 은
#: 금융상품 평가·처분이익을 손실과 따로 총액으로 담는다(미래에셋증권 2024: 22.2조 중 63%).
BANKING_PREFIXES = ("641", "6612")
#: 세 자리 661(금융 지원 서비스업)은 증권사(다올투자증권)도 PG사·기업인수목적회사도 쓴다.
SECURITIES_THREE_DIGIT_CODE = "661"


class Sector(str, Enum):
    """판정 기준을 가르는 업종 구분 — 일반·금융업·은행/증권/금융지주·부동산업."""

    GENERAL = "general"
    #: 보험·카드·캐피탈·신탁·투자 등 (KSIC 64~66 중 아래 BANKING 을 뺀 곳)
    FINANCIAL = "financial"
    #: 은행·증권·금융지주 — 금융업 규칙에 더해 매출 기반 지표(이익률·매출 증가율)도 판정하지 않는다.
    BANKING = "banking"
    #: 부동산업 (KSIC 68) — 재고자산이 분양용 토지·건물이라 회전율 해석이 다르다.
    REAL_ESTATE = "real_estate"

    @property
    def label(self) -> str:
        """업종 구분의 한국어 이름.

        Returns:
            "일반"·"금융업" 같은 이름.
        """
        return {
            "general": "일반",
            "financial": "금융업",
            "banking": "은행·증권·금융지주",
            "real_estate": "부동산업",
        }[self.value]

    @property
    def is_financial(self) -> bool:
        """금융업 규칙(부채비율 ⊘·금융 ROA 밴드·좀비 판정 제외)을 받는 업종인가.

        Returns:
            금융업·은행 업종이면 True.
        """
        return self in (Sector.FINANCIAL, Sector.BANKING)


#: 업종 비교를 묶는 단위. KSIC 앞 두 자리(중분류)를 쓴다.
#:
#: 5자리 원본 코드로 묶으면 상장사 912곳이 업종 318개로 쪼개져 절반이 표본 5개사를
#: 못 채운다. 두 자리로 묶으면 57개 업종에 94.7%가 비교 가능해진다. 비교가 안 뜨는
#: 것보다 조금 굵게 묶어서라도 견줄 대상을 주는 편이 낫다.
PEER_GROUP_DIGITS = 2

#: 묶음 안에서 금융회사와 비금융 회사를 다시 나누는 중분류. KSIC 64 에는 은행·금융지주·캐피탈과 비금융
#: 지주((주)LG·효성 등)가 함께 있다 — 2025 상장 120곳 중 96곳이 일반 기준으로 판정된다. 한 대조군으로 두면
#: KB금융 ROA 를 비금융 지주와 견준다(묶음 중앙값 2.14%, 은행·금융지주끼리 0.61%). 그래서 이 묶음의
#: 대조군은 판정 업종이 같은 쪽(`Sector.is_financial`)만 쓴다. 경계값은 바꾸지 않는다 — 견줄 집단의 정의다.
#: 65(보험)·66(증권·금융 지원 서비스)은 묶음 전체가 금융업 판정이라 나누지 않는다.
SPLIT_PEER_GROUPS = frozenset({"64"})


def peer_group_for(industry_code: str | None) -> str:
    """업종 비교용 그룹 키. 코드가 없거나 너무 짧으면 빈 문자열.

    Args:
        industry_code: DART 업종코드(KSIC).

    Returns:
        코드 앞 두 자리, 없거나 짧으면 빈 문자열.
    """
    code = (industry_code or "").strip()
    return code[:PEER_GROUP_DIGITS] if len(code) >= PEER_GROUP_DIGITS else ""


#: KSIC 64992 "지주회사". 금융지주(KB·신한·하나…)도, (주)LG·(주)GS·(주)한진칼 같은
#: 비금융 지주도 전부 이 코드다 — 캐시 기준 92개사 중 금융지주는 열 곳이 안 된다.
#: 접두 64 로 전부 금융업 처리하면 비금융 지주사의 부채비율·이자보상배율이 ⊘가 돼
#: 진짜 위험이 "해당 없음"으로 가려진다. 이름으로 금융지주만 골라 올린다.
HOLDING_COMPANY_CODE = "64992"
_FINANCIAL_NAME_HINTS = ("금융", "은행", "증권", "보험", "캐피탈", "카드")
#: 이름에 '금융'이 없는 금융지주.
_FINANCIAL_HOLDINGS = frozenset({"신한지주", "신한금융지주"})


def _bare_name(corp_name: str | None) -> str:
    """회사명에서 공백·(주)·주식회사를 뺀 이름.

    Args:
        corp_name: 회사명.

    Returns:
        정리한 이름(없으면 빈 문자열).
    """
    return "".join((corp_name or "").split()).replace("(주)", "").replace("주식회사", "")


def _is_financial_holding(corp_name: str | None) -> bool:
    """지주회사(64992) 이름이 금융지주인가.

    Args:
        corp_name: 회사명.

    Returns:
        금융지주 이름 목록에 있거나 금융 낱말이 들어 있으면 True.
    """
    name = _bare_name(corp_name)
    if not name:
        return False
    return name in _FINANCIAL_HOLDINGS or any(hint in name for hint in _FINANCIAL_NAME_HINTS)


#: 재무제표로 금융업 여부를 가르는 접두. KSIC 64 의 '기타 금융업'(세 자리 649·64999)에는 비금융 지주
#: ((주)효성·에이치디씨·오리온홀딩스 등 2025 상장 10곳)가 창업투자·캐피탈·기업인수목적회사와 함께 있다.
#: 이름으로는 못 가른다 — 지주회사라는 말이 이름에 없는 곳(효성·해성산업)이 있고, '인베스트'(경동인베스트)는
#: 창업투자사도 쓴다. 65(보험)·66(증권·금융 지원 서비스)은 접두 그대로 둔다.
STATEMENT_CHECKED_PREFIX = "64"


def has_financial_statements(fin: Financials) -> bool:
    """재무제표가 금융회사의 모양인가.

    금융회사는 재무상태표를 유동·비유동으로 나누지 않고 유동성 순서로 적는다(K-IFRS 1001 문단 60) —
    유동자산·유동부채 줄이 둘 다 없다. 나눠 적었어도 부채의 절반 이상이 고객 돈(예수부채·보험계약부채·
    투자계약부채)이면 부채비율이 빚이 아니라 맡은 돈을 재므로 금융회사다. 비금융 지주의 연결재무제표는
    유동·비유동으로 나뉘고 부채가 차입금·매입채무라 둘 다 아니다.

    Args:
        fin: 판정할 재무.

    Returns:
        금융회사 모양이면 True.
    """
    if fin.current_assets is None and fin.current_liabilities is None:
        return True
    funds = fin.customer_fund_liabilities
    if not funds:
        return False
    if not fin.total_liabilities:
        return True
    return funds * 2 >= abs(fin.total_liabilities)


def sector_for(
    industry_code: str | None,
    corp_name: str | None = None,
    statements: Financials | None = None,
) -> Sector:
    """DART 업종코드로 업종을 가른다. 코드가 없으면 일반으로 본다.

    64992(지주회사)와 세 자리 661 은 코드로 가를 수 없어 회사명을 함께 본다. 금융지주는 은행·증권과
    같은 기준이다 — 은행 지주는 매출 줄이 없고(KB·신한·하나·우리·BNK·JB·iM), 증권 지주(한국투자·메리츠)의
    영업수익은 평가·처분이익 총액이다.

    그 밖의 64 는 판정할 재무제표(`statements`)가 금융회사의 모양일 때만 금융업이다
    (`has_financial_statements`). 재무제표를 모르면 접두대로 금융업으로 둔다.

    Args:
        industry_code: DART 업종코드(KSIC).
        corp_name: 회사명(지주회사·661 을 가를 때).
        statements: 판정할 재무(KSIC 64 를 가를 때).

    Returns:
        업종 구분.
    """
    code = (industry_code or "").strip()
    if len(code) < 2:
        return Sector.GENERAL
    if code == HOLDING_COMPANY_CODE:
        return Sector.BANKING if _is_financial_holding(corp_name) else Sector.GENERAL
    if code.startswith(BANKING_PREFIXES):
        return Sector.BANKING
    if code == SECURITIES_THREE_DIGIT_CODE and _bare_name(corp_name).endswith("증권"):
        return Sector.BANKING
    prefix = code[:2]
    if (
        prefix == STATEMENT_CHECKED_PREFIX
        and statements is not None
        and not has_financial_statements(statements)
    ):
        return Sector.GENERAL
    if prefix in FINANCIAL_PREFIXES:
        return Sector.FINANCIAL
    if prefix in REAL_ESTATE_PREFIXES:
        return Sector.REAL_ESTATE
    return Sector.GENERAL


#: 미국 SEC 의 SIC 코드(EDGAR submissions 의 `sic`)를 국내와 같은 업종 규칙에 잇는다(#46).
#: 은행·저축기관(602x·603x)과 증권 중개·딜러(6211)는 국내 은행·증권(KSIC 641·6612)처럼 BANKING.
#: 그 밖의 60~64(여신·보험·투자자문 등)는 FINANCIAL, 65xx 부동산과 6798 리츠는 REAL_ESTATE.
#: 67xx(지주·기타 투자회사, 6770 SPAC)는 비금융 지주도 섞여 국내 KSIC 64 처럼 재무제표 모양으로 가른다.
US_BANKING_SICS = frozenset({"6021", "6022", "6029", "6035", "6036", "6211"})
US_REIT_SIC = "6798"


def sector_for_sic(sic: str | None, statements: Financials | None = None) -> Sector:
    """SEC SIC 코드로 업종을 가른다. 코드가 없으면 일반.

    Args:
        sic: SEC SIC 코드(네 자리).
        statements: 판정할 재무(67xx 를 가를 때).

    Returns:
        업종 구분.
    """
    code = (sic or "").strip()
    if len(code) != 4 or not code.isdigit():
        return Sector.GENERAL
    if code in US_BANKING_SICS:
        return Sector.BANKING
    if code == US_REIT_SIC or code.startswith("65"):
        return Sector.REAL_ESTATE
    if code[:2] in {"60", "61", "62", "63", "64"}:
        return Sector.FINANCIAL
    if code.startswith("67"):
        if statements is not None and not has_financial_statements(statements):
            return Sector.GENERAL
        return Sector.FINANCIAL
    return Sector.GENERAL
