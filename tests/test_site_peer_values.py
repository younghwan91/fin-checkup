"""업종 값 목록(`site/peer_values.py`) — 빌드 한 번에 묶음마다 한 번 읽고, 회사는 자기 몫만 받는다.

신호 자의 점·"N곳 밖" 이 `PeerStat`(JSON `peer`)과 같은 표본에서 나와야 한다 — 표본 수·사분위가 같은지 본다.
"""

from __future__ import annotations

import statistics

import pytest

from fin_checkup.metrics.peers import PeerScope
from fin_checkup.models import AccountLine, Company, CorpCode, FsDiv, Market, RawStatements, ReportCode
from fin_checkup.site.peer_values import MARKET_GROUP, PeerValueIndex, build_peer_index

YEAR = 2025


def _raw(code: str, *, bank: bool, roa: float) -> RawStatements:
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
def seeded(tmp_path, test_settings):
    """KSIC 64 — 은행 모양 7곳과 비금융 지주 9곳(나눠 쓰는 묶음)."""
    from fin_checkup.service import CheckupService
    from fin_checkup.storage import Cache

    with Cache(tmp_path / "peers.duckdb") as cache:
        for prefix, bank, n, industry in (("B", True, 7, "64110"), ("H", False, 9, "64999")):
            for i in range(n):
                code = f"{prefix}{i:07d}"
                cache.save_company(Company(
                    corp_code=code, corp_name=f"{prefix}사{i}", stock_code=f"{prefix}{i:05d}",
                    industry_code=industry, market=Market.KOSPI,
                ))
                cache.save_statements(_raw(code, bank=bank, roa=(0.5 if bank else 3.0) + i * 0.1))
        service = CheckupService(cache, settings=test_settings)
        service.backfill_metric_values(YEAR)
        yield service, cache


async def _run(service, code):
    return await service.run(CorpCode(corp_code=code, corp_name=code, stock_code=""), end_year=YEAR, years=1,
                             allow_fetch=False)


async def test_slice_is_the_same_sample_as_the_peer_stat(seeded):
    service, cache = seeded
    bank, holding = await _run(service, "B0000003"), await _run(service, "H0000000")
    index = build_peer_index(service, cache, [bank, holding])
    for data in (bank, holding):
        values = index.for_company(data)
        assert values, data.corp.corp_code
        for key, vals in values.items():
            stat = data.peers[key]
            assert len(vals) == stat.sample_size
            assert list(vals) == sorted(vals)
            q1, _, q3 = statistics.quantiles(vals, n=4, method="inclusive")
            assert (q1, statistics.median(vals), q3) == pytest.approx((stat.q1, stat.median, stat.q3))
    assert len(index.for_company(bank)["roa"]) == 6, "자기를 뺀 은행 모양 6곳 — 비금융 지주는 빠진다"
    assert len(index.for_company(holding)["roa"]) == 8


async def test_each_group_is_read_once_and_the_company_is_left_out(seeded):
    service, cache = seeded
    calls: list[int] = []
    real = cache.metric_values_by_corp

    def counting(codes, year):
        calls.append(len(codes))
        return real(codes, year)

    cache.metric_values_by_corp = counting  # type: ignore[method-assign]
    runs = [await _run(service, f"B{i:07d}") for i in range(7)]
    index = build_peer_index(service, cache, runs)
    assert calls == [7], "은행 묶음 한 번 — 회사마다 다시 읽지 않는다"
    for data in runs:
        own = data.result.by_key("roa").value
        vals = index.for_company(data)["roa"]
        assert own not in vals


def test_mismatched_sample_passes_nothing():
    """원본에서 다시 계산한 표본처럼 수가 맞지 않으면 점을 넘기지 않는다(자는 사분위만 그린다)."""
    from types import SimpleNamespace

    stat = SimpleNamespace(scope=PeerScope.MARKET, sample_size=5)
    data = SimpleNamespace(
        corp=SimpleNamespace(corp_code="X"), history=[SimpleNamespace(bsns_year=YEAR)], peers={"roa": stat}
    )
    def values(n):
        return {(YEAR, MARKET_GROUP): {"roa": tuple((f"C{i}", float(i)) for i in range(n))}}

    index = PeerValueIndex(groups=values(4))
    assert index.for_company(data) == {}  # type: ignore[arg-type]
    full = PeerValueIndex(groups=values(5))
    assert full.for_company(data) == {"roa": (0.0, 1.0, 2.0, 3.0, 4.0)}  # type: ignore[arg-type]
