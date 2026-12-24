"""공시 제목(report_nm)으로 위험 공시를 분류한다.

DART 공시 제목은 '주요사항보고서(유상증자결정)'처럼 보고서 종류가 이름에 그대로
드러난다. 그래서 본문을 내려받지 않고도 제목만으로 1차 분류가 된다 — 호출 횟수를
아끼면서 놓치는 걸 줄이는 방법이다.

정정공시('[기재정정]')는 같은 종류로 분류하되 정정 여부를 따로 표시한다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum

from fin_checkup.models import Disclosure, PblntfTy

#: 공시검색을 이 유형들로 나눠 호출한다. 정기공시(A)는 위험 공시가 아니라 뺀다.
#: (알림 워커와 공시 피드가 같이 쓴다. 여기 두는 까닭: `alerts.worker` 는 DuckDB 캐시를 싣는다 —
#: 키 없는 MCP 경로가 피드를 읽다가 duckdb 를 끌어오지 않게. `tests/test_lazy_imports.py`.)
WATCH_TYPES: tuple[PblntfTy, ...] = (
    PblntfTy.MAJOR,  # B 주요사항보고 — 유상증자·CB/BW·부도·회생
    PblntfTy.ISSUANCE,  # C 발행공시
    PblntfTy.OWNERSHIP,  # D 지분공시 — 최대주주·대량보유
    PblntfTy.AUDIT,  # F 외부감사 — 감사보고서
    PblntfTy.EXCHANGE,  # I 거래소공시 — 관리종목·상장폐지
)


class Severity(str, Enum):
    """알림 강도. 사용자가 알림을 걸러 받을 수 있게 하기 위한 것."""

    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"

    @property
    def rank(self) -> int:
        """강도 순서값.

        Returns:
            medium 1, high 2, critical 3 — 클수록 강하다.
        """
        return {"medium": 1, "high": 2, "critical": 3}[self.value]

    @property
    def emoji(self) -> str:
        """알림 문구 앞에 붙는 강도 표시.

        Returns:
            강도별 이모지 한 글자.
        """
        return {"critical": "🚨", "high": "🔴", "medium": "🟡"}[self.value]


class RiskKind(str, Enum):
    """위험 공시의 종류. 제목 패턴(`PATTERNS`)이 이 값 중 하나로 분류한다."""

    DISTRESS = "distress"
    LISTING_STATUS = "listing_status"
    AUDIT_OPINION = "audit_opinion"
    CAPITAL_REDUCTION = "capital_reduction"
    CONVERTIBLE_BOND = "convertible_bond"
    CAPITAL_RAISE = "capital_raise"
    MAJOR_SHAREHOLDER = "major_shareholder"
    INSIDER_TRADING = "insider_trading"

    @property
    def label(self) -> str:
        """알림·화면에 보이는 종류 이름.

        Returns:
            한글 종류 이름.
        """
        return {
            "distress": "부도·영업정지·회생·파산",
            "listing_status": "관리종목·상장폐지 관련",
            "audit_opinion": "감사보고서",
            "capital_reduction": "감자 결정",
            "convertible_bond": "CB·BW·EB 발행 결정",
            "capital_raise": "유상증자 결정",
            "major_shareholder": "최대주주·대량보유 변동",
            "insider_trading": "임원·주요주주 소유 변동",
        }[self.value]

    @property
    def why(self) -> str:
        """왜 알림 대상인지에 대한 사실 진술. 행동 지시가 아니다.

        Returns:
            종류별 사실 설명 문장.
        """
        return {
            "distress": "기업의 존속에 직접 영향을 주는 사건이 신고됐다.",
            "listing_status": "상장 지위와 관련된 공시다.",
            "audit_opinion": (
                "감사의견이 적정이 아닌 경우 관리종목·상장폐지 사유가 될 수 있다. "
                "원문에서 의견 종류를 확인할 것."
            ),
            "capital_reduction": (
                "감자는 자본금을 줄이는 결정이다. 무상감자인지 유상감자인지는 원문에서 확인할 것."
            ),
            "convertible_bond": (
                "주식으로 바꿀 권리가 붙은 사채다. 전환사채·신주인수권부사채는 행사 시 기존 주주 지분이 "
                "희석된다. 교환사채는 이미 있는 주식으로 바꿔 준다."
            ),
            "capital_raise": "새로 주식을 발행해 자금을 조달하는 결정이다. 기존 주주 지분이 희석된다.",
            "major_shareholder": "지배구조나 대주주 지분율에 변동이 생겼다.",
            "insider_trading": "임원 또는 주요주주의 보유 주식 수가 변동됐다.",
        }[self.value]

    @property
    def severity(self) -> Severity:
        """이 종류의 알림 강도.

        Returns:
            종류에 고정된 `Severity`.
        """
        return {
            "distress": Severity.CRITICAL,
            "listing_status": Severity.CRITICAL,
            "audit_opinion": Severity.HIGH,
            "capital_reduction": Severity.HIGH,
            "convertible_bond": Severity.HIGH,
            "capital_raise": Severity.HIGH,
            "major_shareholder": Severity.MEDIUM,
            "insider_trading": Severity.MEDIUM,
        }[self.value]


@dataclass(frozen=True)
class RiskDisclosure:
    """위험 공시로 분류된 공시 한 건과 분류 근거."""

    disclosure: Disclosure
    kind: RiskKind
    #: 제목에서 실제로 걸린 표현. 왜 이렇게 분류됐는지 보여주기 위해 남긴다.
    matched: str
    is_correction: bool = False

    @property
    def severity(self) -> Severity:
        """분류된 종류의 알림 강도.

        Returns:
            `kind.severity` 와 같다.
        """
        return self.kind.severity

    @property
    def why(self) -> str:
        """분류된 종류의 사실 설명.

        Returns:
            `kind.why` 와 같다.
        """
        return self.kind.why


#: 위에 있을수록 우선. 구체적인 표현을 앞에 둬서 일반어에 먹히지 않게 한다.
PATTERNS: tuple[tuple[RiskKind, str], ...] = (
    (RiskKind.DISTRESS, r"부도발생"),
    (RiskKind.DISTRESS, r"회생절차"),
    (RiskKind.DISTRESS, r"파산신청"),
    (RiskKind.DISTRESS, r"영업정지"),
    (RiskKind.DISTRESS, r"채권자?은행.{0,4}관리절차"),
    (RiskKind.LISTING_STATUS, r"상장폐지"),
    (RiskKind.LISTING_STATUS, r"관리종목"),
    (RiskKind.LISTING_STATUS, r"매매거래정지"),
    (RiskKind.LISTING_STATUS, r"투자주의환기종목"),
    (RiskKind.AUDIT_OPINION, r"감사보고서"),
    (RiskKind.AUDIT_OPINION, r"감사의견"),
    (RiskKind.CAPITAL_REDUCTION, r"감자결정"),
    (RiskKind.CAPITAL_REDUCTION, r"자본금감소"),
    (RiskKind.CONVERTIBLE_BOND, r"전환사채권?발행"),
    (RiskKind.CONVERTIBLE_BOND, r"신주인수권부사채권?발행"),
    (RiskKind.CONVERTIBLE_BOND, r"교환사채권?발행"),
    (RiskKind.CAPITAL_RAISE, r"유상증자"),
    (RiskKind.MAJOR_SHAREHOLDER, r"최대주주.{0,6}변경"),
    (RiskKind.MAJOR_SHAREHOLDER, r"대량보유상황보고"),
    (RiskKind.INSIDER_TRADING, r"특정증권등소유상황보고"),
)

_COMPILED: tuple[tuple[RiskKind, re.Pattern[str], str], ...] = tuple(
    (kind, re.compile(pattern), pattern) for kind, pattern in PATTERNS
)

_CORRECTION = re.compile(r"\[(기재정정|첨부정정|첨부추가|정정)\]")

#: 상장 지위 패턴은 '해제·해소' 공시에도 걸린다 — '주권매매거래정지해제'는
#: '매매거래정지'를 포함한다. 그건 위험이 풀렸다는 소식이지 위험 공시가 아니다.
#: 걸린 표현 바로 뒤에 붙을 때만 해제로 본다. 제목 어딘가에 '해제'가 있다고 통째로 버리면
#: '매매거래정지해제및관리종목지정'처럼 해제와 신규 지정이 함께 온 공시를 놓친다.
_RELEASE_SUFFIX = re.compile(r"(지정|사유)?(해제|해소)")


def _squash(text: str) -> str:
    """공백을 없애 '유상증자 결정' 같은 표기 흔들림을 흡수한다.

    Args:
        text: 공시 제목 등 원문 문자열.

    Returns:
        모든 공백을 뺀 문자열.
    """
    return "".join(text.split())


def classify(disclosure: Disclosure) -> RiskDisclosure | None:
    """위험 공시면 분류 결과, 아니면 None.

    Args:
        disclosure: 분류할 공시 한 건.

    Returns:
        처음 걸린 패턴으로 만든 `RiskDisclosure`. 걸린 게 없거나 상장 지위 해제 공시면 None.
    """
    title = _squash(disclosure.report_nm)
    is_correction = bool(_CORRECTION.search(title))

    for kind, pattern, source in _COMPILED:
        match = pattern.search(title)
        if match:
            if kind is RiskKind.LISTING_STATUS and _RELEASE_SUFFIX.match(title, match.end()):
                continue
            return RiskDisclosure(
                disclosure=disclosure,
                kind=kind,
                matched=match.group(0) or source,
                is_correction=is_correction,
            )
    return None


def classify_all(disclosures: list[Disclosure]) -> list[RiskDisclosure]:
    """위험 공시만 골라 심각도 높은 순으로.

    Args:
        disclosures: 분류할 공시 목록.

    Returns:
        위험 공시만, 강도 높은 순(같으면 접수일 최신 순).
    """
    found = [r for r in (classify(d) for d in disclosures) if r is not None]
    found.sort(key=lambda r: (r.severity.rank, r.disclosure.rcept_dt), reverse=True)
    return found


#: 관심종목과 무관하게 '시장 전체' 로 내보내는 최소 강도. 알림 채널(`worker.broadcast`)과
#: 사이트 첫 화면의 공시 목록(`site/disclosures.py`)이 같은 기준을 쓴다.
MARKET_WIDE_MIN_SEVERITY = Severity.CRITICAL


def is_market_wide(kind: RiskKind) -> bool:
    """시장 전체 목록에 올리는 유형인가 (부도·회생 등, 관리종목·상장폐지 관련).

    Args:
        kind: 위험 공시 종류.

    Returns:
        강도가 `MARKET_WIDE_MIN_SEVERITY` 이상이면 True.
    """
    return kind.severity.rank >= MARKET_WIDE_MIN_SEVERITY.rank


def same_event_key(corp_code: str, rcept_dt: str, kind: RiskKind) -> tuple[str, str, str]:
    """한 사건이 여러 공시로 쪼개져 올 때 묶는 열쇠 — 같은 회사·같은 날·같은 종류.

    묶인 것 중에는 접수번호가 가장 빠른 것 하나를 대표로 남긴다 (`worker._collapse_same_event`).

    Args:
        corp_code: DART 고유번호.
        rcept_dt: 접수일(YYYYMMDD).
        kind: 위험 공시 종류.

    Returns:
        (회사, 접수일, 종류 값) 튜플.
    """
    return (corp_code, rcept_dt, kind.value)
