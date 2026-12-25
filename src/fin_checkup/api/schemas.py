"""API 응답 모델.

내부 모델을 그대로 내보내지 않는다. 응답에 무엇이 나가는지 여기서 한눈에 보여야
인증키나 이메일이 실수로 새는 걸 막을 수 있다.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from fin_checkup.disclaimer import DISCLAIMER
from fin_checkup.metrics.engine import MONEY, CheckupResult, Metric
from fin_checkup.metrics.redflags import RedFlag
from fin_checkup.presentation import sector_notice
from fin_checkup.service import Checkup


class MetricOut(BaseModel):
    """지표 하나의 측정값·신호등·계산식·경계값."""

    key: str
    label: str
    category: str
    value: float | None
    unit: str
    signal: str
    signal_label: str
    description: str
    formula: str
    note: str = ""
    #: 판정 경계값. 왜 이 색인지 감추지 않는다.
    band_good: float | None = None
    band_warn: float | None = None
    higher_is_better: bool | None = None

    @classmethod
    def of(cls, metric: Metric) -> MetricOut:
        """내부 지표를 응답 모델로 옮긴다. 금액 단위는 "currency" 로 바꾼다.

        Args:
            metric: 엔진이 계산한 지표.

        Returns:
            응답용 지표. 경계값이 없으면 band_* 는 None.
        """
        band = metric.band
        return cls(
            key=metric.key,
            label=metric.label,
            category=metric.category.value,
            value=metric.value,
            unit="currency" if metric.unit == MONEY else metric.unit,
            signal=metric.signal.value,
            signal_label=metric.signal.label,
            description=metric.description,
            formula=metric.formula,
            note=metric.note,
            band_good=band.good if band else None,
            band_warn=band.warn if band else None,
            higher_is_better=band.higher_is_better if band else None,
        )


class RedFlagOut(BaseModel):
    """적신호 한 건과 그 근거."""

    key: str
    label: str
    detail: str
    reference: str = ""

    @classmethod
    def of(cls, flag: RedFlag) -> RedFlagOut:
        """내부 적신호를 응답 모델로 옮긴다.

        Args:
            flag: 적신호 점검 결과 한 건.

        Returns:
            응답용 적신호.
        """
        return cls(key=flag.key, label=flag.label, detail=flag.detail, reference=flag.reference)


class YearlyFigure(BaseModel):
    """한 사업연도의 주요 재무 수치. 못 찾은 값은 None."""

    year: int
    revenue: float | None = None
    operating_income: float | None = None
    net_income: float | None = None
    total_assets: float | None = None
    total_liabilities: float | None = None
    total_equity: float | None = None
    operating_cash_flow: float | None = None


class CheckupOut(BaseModel):
    """회사 하나의 재무 진단 결과와 면책 문구."""

    corp_code: str
    corp_name: str
    stock_code: str = ""
    market: str | None = None
    sector: str
    sector_label: str
    #: 업종 때문에 판정하지 않은 지표가 있거나, 업종을 몰라 일반 기준으로 쟀을 때의 안내. 없으면 빈 문자열.
    sector_notice: str = ""
    bsns_year: int
    #: 요청한(비우면 최신) 사업연도의 재무제표가 없어 이전 연도를 돌려줄 때의 안내. 같으면 빈 문자열.
    year_notice: str = ""
    currency: str
    metrics: list[MetricOut]
    red_flags: list[RedFlagOut] = Field(default_factory=list)
    history: list[YearlyFigure] = Field(default_factory=list)
    counts: dict[str, int] = Field(default_factory=dict)
    #: DART 에서 새로 받지 않고 캐시만 본 이유. None 이면 필요한 만큼 DART 에서 받았다.
    cache_only_reason: str | None = None
    disclaimer: str = DISCLAIMER

    @classmethod
    def of(cls, data: Checkup) -> CheckupOut:
        """서비스의 진단 결과를 응답 모델로 옮긴다.

        Args:
            data: `CheckupService.run` 이 돌려준 진단 결과.

        Returns:
            지표·적신호·연도별 수치·신호등 개수·면책 문구를 담은 응답.
        """
        result: CheckupResult = data.result
        return cls(
            corp_code=data.corp.corp_code,
            corp_name=data.corp.corp_name,
            stock_code=data.corp.stock_code,
            market=data.company.market.value if data.company and data.company.market else None,
            sector=result.sector.value,
            sector_label=result.sector.label,
            sector_notice=sector_notice(data),
            bsns_year=result.bsns_year,
            currency=result.currency,
            metrics=[MetricOut.of(m) for m in result.metrics],
            red_flags=[RedFlagOut.of(f) for f in data.red_flags],
            history=[
                YearlyFigure(
                    year=f.bsns_year,
                    revenue=f.revenue,
                    operating_income=f.operating_income,
                    net_income=f.net_income,
                    total_assets=f.total_assets,
                    total_liabilities=f.total_liabilities,
                    total_equity=f.total_equity,
                    operating_cash_flow=f.operating_cash_flow,
                )
                for f in data.history
            ],
            counts={s.value: n for s, n in result.counts.items()},
        )


class SearchHit(BaseModel):
    """회사 검색 결과 한 건."""

    corp_code: str
    corp_name: str
    stock_code: str


class WatchItem(BaseModel):
    """관심종목 한 건."""

    corp_code: str
    corp_name: str
    stock_code: str


class AccountCreate(BaseModel):
    """이메일은 본문으로만 받는다. 쿼리스트링은 접근 로그에 그대로 남는다."""

    email: str = Field(..., min_length=3, max_length=254)


class AccountOut(BaseModel):
    """계정 요약."""

    user_id: str
    watchlist_count: int


class IssuedKeyOut(BaseModel):
    """키 원문이 나가는 유일한 응답. 다시는 볼 수 없다."""

    user_id: str
    api_key: str
    warning: str = "이 키는 지금 한 번만 표시됩니다. 안전한 곳에 보관하세요."


class HealthOut(BaseModel):
    """서버 상태 — 캐시·DART 호출량·알림 워커."""

    status: str
    corp_codes: int
    dart_calls_today: int
    dart_daily_quota: int
    alerts_last_poll: str | None = None
    #: off · running · stopped. stopped 면 띄웠던 워커가 죽은 것이다 — 로그를 봐야 한다.
    alerts_worker: str = "off"
