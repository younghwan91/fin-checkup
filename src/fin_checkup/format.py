"""금액·지표 표시 형식.

한국은 억/조, 미국은 M/B 단위로 읽는다. 통화에 따라 다르게 끊어준다.
CLI와 Streamlit이 같은 함수를 써서 두 화면의 숫자가 어긋나지 않게 한다.
"""

from __future__ import annotations

from fin_checkup.metrics.engine import MONEY, Metric
from fin_checkup.metrics.signals import Band

MISSING = "—"
#: 경계 바로 옆의 값을 가를 때까지 늘리는 소수 자릿수의 상한.
MAX_DECIMALS = 6


def format_money(value: float | None, currency: str = "KRW", compact: bool = True) -> str:
    """금액을 통화에 맞는 단위로 쓴다(원화는 조·억·만, 그 밖은 B·M·K).

    Args:
        value: 금액. None 이면 데이터 없음.
        currency: 통화 코드.
        compact: 큰 단위로 줄일지. False 면 원래 숫자에 쉼표.

    Returns:
        금액 문자열, value 가 None 이면 `MISSING`.
    """
    if value is None:
        return MISSING
    if currency == "KRW":
        return _format_krw(value, compact)
    return _format_usd(value, currency, compact)


def _format_krw(value: float, compact: bool) -> str:
    """원화 금액을 조·억·만 원 단위로.

    Args:
        value: 금액.
        compact: 큰 단위로 줄일지.

    Returns:
        "1.2조원" 같은 문자열.
    """
    if not compact:
        return f"{value:,.0f}원"
    sign = "-" if value < 0 else ""
    size = abs(value)
    if size >= 1e12:
        return f"{sign}{size / 1e12:,.1f}조원"
    if round(size / 1e8) >= 10_000:  # 10,000억 으로 반올림되면 1.0조 로
        return f"{sign}{size / 1e12:,.1f}조원"
    if size >= 1e8:
        return f"{sign}{size / 1e8:,.0f}억원"
    if round(size / 1e4) >= 10_000:  # 10,000만 으로 반올림되면 1억 으로
        return f"{sign}{size / 1e8:,.0f}억원"
    if size >= 1e4:
        return f"{sign}{size / 1e4:,.0f}만원"
    return f"{sign}{size:,.0f}원"


def _format_usd(value: float, currency: str, compact: bool) -> str:
    """원화가 아닌 금액을 B·M·K 단위로(달러면 $ 기호).

    Args:
        value: 금액.
        currency: 통화 코드.
        compact: 큰 단위로 줄일지.

    Returns:
        "$1.2B" 같은 문자열.
    """
    symbol = "$" if currency == "USD" else f"{currency} "
    sign = "-" if value < 0 else ""
    size = abs(value)
    if not compact:
        return f"{sign}{symbol}{size:,.0f}"
    if size >= 1e9:
        return f"{sign}{symbol}{size / 1e9:,.1f}B"
    if round(size / 1e6, 1) >= 1_000:  # $1,000.0M 으로 반올림되면 $1.0B 로
        return f"{sign}{symbol}{size / 1e9:,.1f}B"
    if size >= 1e6:
        return f"{sign}{symbol}{size / 1e6:,.1f}M"
    if round(size / 1e3, 1) >= 1_000:  # $1,000.0K 으로 반올림되면 $1.0M 으로
        return f"{sign}{symbol}{size / 1e6:,.1f}M"
    if size >= 1e3:
        return f"{sign}{symbol}{size / 1e3:,.1f}K"
    return f"{sign}{symbol}{size:,.0f}"


def value_decimals(value: float, band: Band | None) -> int:
    """값을 적을 소수 자릿수. 보통 둘째 자리, 반올림하면 신호가 달라 보이는 값은 갈릴 때까지 늘린다.

    0.99917배를 "1.00배" 로 적으면 "1.00배는 1배 미만이라 🔴" 가 된다(디엘 2025). 신호는 맞고 글자가 틀렸다.

    Args:
        value: 지표 값.
        band: 판정한 경계값. 없으면 둘째 자리.

    Returns:
        2 이상 `MAX_DECIMALS` 이하의 자릿수.
    """
    if band is None:
        return 2
    signal = band.evaluate(value)
    fits = (n for n in range(2, MAX_DECIMALS) if band.evaluate(round(value, n)) is signal)
    return next(fits, MAX_DECIMALS)


def format_value(value: float, unit: str, currency: str = "KRW", band: Band | None = None) -> str:
    """값 하나를 지표 카드 본문과 같은 모양으로 — 금액은 축약, 그 밖은 소수 둘째 자리 + 단위.

    그림 이름표·분포 요약도 이 함수를 쓴다. 한 카드 안에서 같은 값이 13.07% 와 13.1% 로 갈리지 않게.

    Args:
        value: 값.
        unit: `MONEY` 또는 지표 단위(%, 배 …).
        currency: 금액의 통화.
        band: 이 값을 판정한 경계값. 주면 반올림한 글자가 신호와 어긋나지 않게 자릿수를 늘린다.

    Returns:
        값과 단위를 붙인 문자열.
    """
    if unit == MONEY:
        return format_money(value, currency)
    return f"{value:,.{value_decimals(value, band)}f}{unit}"


def format_metric(metric: Metric, currency: str = "KRW") -> str:
    """지표 값 한 줄 표시. 값이 없으면 '—'.

    Args:
        metric: 지표.
        currency: 금액 지표에 쓸 통화.

    Returns:
        값과 단위를 붙인 문자열.
    """
    if metric.value is None:
        return MISSING
    return format_value(metric.value, metric.unit, currency, metric.band)


def chart_scale(values: list[float | None], currency: str = "KRW") -> tuple[float, str]:
    """추이 그래프의 (나눌 값, 축 라벨).

    단위를 고정하면 삼성전자 매출 300조가 '3M 억원'으로 찍힌다. 실제 값의 크기를
    보고 조/억, B/M을 고른다.

    Args:
        values: 그래프에 그릴 금액들(None 은 건너뛴다).
        currency: 통화 코드.

    Returns:
        (나눌 값, 축 라벨).
    """
    largest = max((abs(v) for v in values if v is not None), default=0.0)
    if currency == "KRW":
        if largest >= 1e12:  # 1조 이상
            return 1e12, "조원"
        if largest >= 1e8:
            return 1e8, "억원"
        return 1e4, "만원"
    unit = "달러" if currency == "USD" else currency
    if largest >= 1e9:
        return 1e9, f"십억 {unit}"
    if largest >= 1e6:
        return 1e6, f"백만 {unit}"
    return 1e3, f"천 {unit}"
