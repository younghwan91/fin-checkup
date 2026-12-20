"""동종업계 묶음 KSIC 64 를 금융회사와 비금융 회사로 나눈다 — 비교 집단의 정의만, 경계값은 그대로.

KSIC 64 에는 은행·금융지주·캐피탈과 비금융 지주((주)LG·효성 등)가 함께 있다(FY2025 상장 120곳 중 96곳이
일반 기준으로 판정). 한 대조군이면 KB금융 ROA 를 비금융 지주와 견준다 —
묶음 중앙값 2.14%, 은행·금융지주끼리 0.61%.
"""

from __future__ import annotations

import pytest

from fin_checkup.metrics.sector import SPLIT_PEER_GROUPS, Sector
from fin_checkup.models import AccountLine, Company, CorpCode, FsDiv, Market, RawStatements, ReportCode

YEAR = 2025


def _raw(code: str, *, bank: bool, roa: float) -> RawStatements:
    """은행 모양(유동·비유동 구분 없음)이거나 비금융 지주 모양(구분 있음)인 재무제표. ROA 는 순이익 ÷ 자산."""

    def line(sj, aid, name, amount, order):
        return AccountLine(
            sj_div=sj, account_id=aid, account_nm=name, ord=order, thstrm_amount=amount, frmtrm_amount=amount
        )

    assets = 1_000_000.0
    lines = [
        line("BS", "ifrs-full_Assets", "자산총계", assets, 1),
        line("BS", "ifrs-full_Liabilities", "부채총계", assets * 0.6, 2),
        line("BS", "ifrs-full_Equity", "자본총계", assets * 0.4, 3),
        line("IS", "ifrs-full_ProfitLoss", "당기순이익", assets * roa / 100, 6),
    ]
    if not bank:
        lines += [
            line("BS", "ifrs-full_CurrentAssets", "유동자산", assets * 0.3, 4),
            line("BS", "ifrs-full_CurrentLiabilities", "유동부채", assets * 0.2, 5),
        ]
    return RawStatements(
        corp_code=code, bsns_year=YEAR, reprt_code=ReportCode.ANNUAL, fs_div=FsDiv.CFS, lines=lines
    )


@pytest.fixture
def service(tmp_path, test_settings):
    from fin_checkup.service import CheckupService
    from fin_checkup.storage import Cache

    with Cache(tmp_path / "ksic64.duckdb") as cache:
        for i in range(7):  # 은행·금융지주 모양 7곳, ROA 0.5~0.8%
            code = f"B{i:07d}"
            cache.save_company(
                Company(
                    corp_code=code,
                    corp_name=f"테스트은행{i}",
                    stock_code=f"10{i:04d}",
                    industry_code="64110",
                    market=Market.KOSPI,
                )
            )
            cache.save_statements(_raw(code, bank=True, roa=0.5 + i * 0.05))
        for i in range(9):  # 비금융 지주 모양 9곳(기타 금융업 649 코드), ROA 3~5%
            code = f"H{i:07d}"
            cache.save_company(
                Company(
                    corp_code=code,
                    corp_name=f"테스트홀딩스{i}",
                    stock_code=f"20{i:04d}",
                    industry_code="64999",
                    market=Market.KOSPI,
                )
            )
            cache.save_statements(_raw(code, bank=False, roa=3.0 + i * 0.25))
        svc = CheckupService(cache, settings=test_settings)
        svc.backfill_metric_values(YEAR)
        yield svc


def test_ksic_64_is_split():
    assert "64" in SPLIT_PEER_GROUPS


async def _peers(service, code: str, name: str):
    data = await service.run(
        CorpCode(corp_code=code, corp_name=name, stock_code=""), end_year=YEAR, years=1, allow_fetch=False
    )
    return data


async def test_bank_is_compared_with_financial_companies_only(service):
    data = await _peers(service, "B0000000", "테스트은행0")
    assert data.result.sector.is_financial
    roa = data.peers["roa"]
    assert roa.sample_size == 6, "자기를 뺀 은행 모양 6곳 — 비금융 지주 9곳은 빠진다"
    assert roa.median < 1.0


async def test_non_financial_holding_is_compared_with_its_own_kind(service):
    data = await _peers(service, "H0000000", "테스트홀딩스0")
    assert data.result.sector is Sector.GENERAL
    roa = data.peers["roa"]
    assert roa.sample_size == 8 and roa.median > 3.0
