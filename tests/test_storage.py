from __future__ import annotations

from datetime import timedelta

import pytest

from fin_checkup.models import (
    AccountLine,
    Company,
    CorpCode,
    FsDiv,
    Market,
    RawStatements,
    ReportCode,
)
from fin_checkup.storage import Cache


@pytest.fixture
def cache(tmp_path):
    with Cache(tmp_path / "t.duckdb") as c:
        yield c


def test_corp_codes_roundtrip_and_lookup(cache: Cache):
    cache.save_corp_codes(
        [
            CorpCode(corp_code="00126380", corp_name="삼성전자", stock_code="005930"),
            CorpCode(corp_code="00111722", corp_name="비상장", stock_code=""),
        ]
    )
    found = cache.find_by_stock_code("005930")
    assert found is not None and found.corp_name == "삼성전자"
    assert cache.find_by_stock_code("999999") is None


def test_search_by_name_returns_listed_only(cache: Cache):
    cache.save_corp_codes(
        [
            CorpCode(corp_code="1", corp_name="삼성전자", stock_code="005930"),
            CorpCode(corp_code="2", corp_name="삼성물산", stock_code="028260"),
            CorpCode(corp_code="3", corp_name="삼성비상장", stock_code=""),
        ]
    )
    names = [c.corp_name for c in cache.search_by_name("삼성")]
    assert "삼성비상장" not in names
    assert len(names) == 2


def test_search_by_name_puts_exact_then_prefix_then_contains_and_counts_all(cache: Cache):
    """MCP `search_companies` 와 같은 순서 — 맞은 정도 → 이름 길이 → 이름순. 지표로 줄 세우지 않는다."""
    cache.save_corp_codes(
        [
            CorpCode(corp_code="1", corp_name="제일삼성", stock_code="000001"),
            CorpCode(corp_code="2", corp_name="삼성바이오로직스", stock_code="207940"),
            CorpCode(corp_code="3", corp_name="삼성전자", stock_code="005930"),
            CorpCode(corp_code="4", corp_name="삼성", stock_code="000004"),
            CorpCode(corp_code="5", corp_name="삼성SDI", stock_code="006400"),
        ]
    )
    names = [c.corp_name for c in cache.search_by_name("삼성")]
    assert names == ["삼성", "삼성전자", "삼성SDI", "삼성바이오로직스", "제일삼성"]
    assert [c.corp_name for c in cache.search_by_name("삼성", limit=2)] == ["삼성", "삼성전자"]
    assert cache.count_by_name("삼성") == 5
    assert cache.count_by_name("  ") == 0


def test_save_corp_codes_replaces_previous_snapshot(cache: Cache):
    cache.save_corp_codes([CorpCode(corp_code="1", corp_name="옛이름", stock_code="000001")])
    cache.save_corp_codes([CorpCode(corp_code="1", corp_name="새이름", stock_code="000001")])
    found = cache.find_by_stock_code("000001")
    assert found is not None and found.corp_name == "새이름"


def test_corp_codes_age(cache: Cache):
    assert cache.corp_codes_age() is None
    cache.save_corp_codes([CorpCode(corp_code="1", corp_name="A", stock_code="000001")])
    age = cache.corp_codes_age()
    assert age is not None and age < timedelta(minutes=1)


def test_company_roundtrip(cache: Cache):
    cache.save_company(
        Company(
            corp_code="00126380", corp_name="삼성전자", stock_code="005930",
            market=Market.KOSPI, industry_code="264", fiscal_month=12,
        )
    )
    got = cache.get_company("00126380")
    assert got is not None
    assert got.market is Market.KOSPI
    assert got.industry_code == "264"


def raw(fs_div: FsDiv = FsDiv.CFS, amount: float = 1000.0) -> RawStatements:
    return RawStatements(
        corp_code="00126380", bsns_year=2024, reprt_code=ReportCode.ANNUAL, fs_div=fs_div,
        lines=[
            AccountLine(
                sj_div="BS", account_id="ifrs-full_Assets", account_nm="자산총계",
                thstrm_amount=amount, ord=1,
            )
        ],
    )


def test_statements_roundtrip(cache: Cache):
    cache.save_statements(raw())
    got = cache.get_statements("00126380", 2024)
    assert got is not None
    assert got.fs_div is FsDiv.CFS
    assert got.lines[0].thstrm_amount == 1000.0


def test_get_statements_prefers_cfs_then_falls_back_to_ofs(cache: Cache):
    cache.save_statements(raw(FsDiv.OFS, 777.0))
    got = cache.get_statements("00126380", 2024)
    assert got is not None and got.fs_div is FsDiv.OFS

    cache.save_statements(raw(FsDiv.CFS, 999.0))
    got = cache.get_statements("00126380", 2024)
    assert got is not None and got.fs_div is FsDiv.CFS


def test_resaving_statements_does_not_duplicate_rows(cache: Cache):
    cache.save_statements(raw())
    cache.save_statements(raw(amount=2000.0))
    got = cache.get_statements("00126380", 2024)
    assert got is not None
    assert len(got.lines) == 1
    assert got.lines[0].thstrm_amount == 2000.0


def test_miss_is_remembered_and_expires(cache: Cache):
    args = ("00126380", 2024, ReportCode.ANNUAL, FsDiv.CFS)
    assert cache.is_known_miss(*args) is False
    cache.record_miss(*args)
    assert cache.is_known_miss(*args) is True
    assert cache.is_known_miss(*args, ttl=timedelta(seconds=0)) is False


def test_miss_is_scoped_per_fs_div(cache: Cache):
    cache.record_miss("00126380", 2024, ReportCode.ANNUAL, FsDiv.CFS)
    assert cache.is_known_miss("00126380", 2024, ReportCode.ANNUAL, FsDiv.OFS) is False


# ── SEC 티커 (Phase 2) ────────────────────────────────────────────


def test_sec_tickers_roundtrip(cache: Cache):
    cache.save_sec_tickers([("320193", "AAPL", "Apple Inc."), ("789019", "MSFT", "MICROSOFT")])
    assert cache.find_cik("AAPL") == ("320193", "Apple Inc.")
    assert cache.find_cik("aapl") == ("320193", "Apple Inc."), "티커는 대소문자를 가리지 않는다"
    assert cache.find_cik("NOPE") is None


def test_one_cik_can_have_several_tickers(cache: Cache):
    # Alphabet은 GOOGL과 GOOG 두 티커가 같은 CIK를 쓴다.
    saved = cache.save_sec_tickers(
        [("1652044", "GOOGL", "Alphabet Inc."), ("1652044", "GOOG", "Alphabet Inc.")]
    )
    assert saved == 2
    assert cache.find_cik("GOOGL") == ("1652044", "Alphabet Inc.")
    assert cache.find_cik("GOOG") == ("1652044", "Alphabet Inc.")


def test_duplicate_ticker_keeps_the_last_one(cache: Cache):
    saved = cache.save_sec_tickers([("1", "AAPL", "옛이름"), ("2", "AAPL", "새이름")])
    assert saved == 1
    assert cache.find_cik("AAPL") == ("2", "새이름")


def test_saving_sec_tickers_replaces_the_previous_snapshot(cache: Cache):
    cache.save_sec_tickers([("1", "OLD", "옛회사")])
    cache.save_sec_tickers([("2", "NEW", "새회사")])
    assert cache.find_cik("OLD") is None
    assert cache.find_cik("NEW") is not None


# ── 대량 저장 (실데이터에서 유실이 발생해 추가) ────────────────────


def test_saving_a_realistic_corp_code_volume_is_complete_and_fast(cache: Cache):
    """DART 전체 목록은 11만 건이 넘는다.

    한 줄씩 넣던 구현은 5분을 넘겨 타임아웃에 잘렸고, 8,444건이 조용히 사라졌다.
    건수와 소요 시간을 함께 고정해 같은 일이 반복되지 않게 한다.
    """
    import time

    codes = [
        CorpCode(corp_code=f"{i:08d}", corp_name=f"회사{i}", stock_code=f"{i:06d}"[:6])
        for i in range(120_000)
    ]
    started = time.monotonic()
    saved = cache.save_corp_codes(codes)
    elapsed = time.monotonic() - started

    assert saved == 120_000, "저장 건수가 요청 건수와 일치해야 한다"
    assert cache.conn.execute("SELECT count(*) FROM corp_codes").fetchone()[0] == 120_000
    assert elapsed < 60, f"11만 건 저장이 {elapsed:.1f}초 걸렸다 — 타임아웃에 잘릴 수 있다"


def test_save_corp_codes_returns_stored_count_not_requested_count(cache: Cache):
    # 같은 corp_code가 두 번 오면 하나만 남고, 반환값도 실제 저장 건수여야 한다.
    dupes = [
        CorpCode(corp_code="00000001", corp_name="첫번째", stock_code="000001"),
        CorpCode(corp_code="00000001", corp_name="두번째", stock_code="000001"),
    ]
    assert cache.save_corp_codes(dupes) == 1
    found = cache.find_by_stock_code("000001")
    assert found is not None and found.corp_name == "두번째"


def test_bulk_insert_handles_a_chunk_boundary(cache: Cache):
    from fin_checkup.storage.db import BULK_CHUNK

    for count in (BULK_CHUNK - 1, BULK_CHUNK, BULK_CHUNK + 1):
        codes = [
            CorpCode(corp_code=f"{i:08d}", corp_name=f"회사{i}", stock_code=f"{i:06d}")
            for i in range(count)
        ]
        assert cache.save_corp_codes(codes) == count


def test_statement_lines_survive_a_large_filing(cache: Cache):
    # 전체 재무제표는 한 기업·한 해에 수백 줄이 나온다.
    lines = [
        AccountLine(sj_div="BS", account_id=f"tag{i}", account_nm=f"계정{i}",
                    thstrm_amount=float(i), ord=i)
        for i in range(900)
    ]
    raw = RawStatements(
        corp_code="00126380", bsns_year=2024, reprt_code=ReportCode.ANNUAL,
        fs_div=FsDiv.CFS, lines=lines,
    )
    cache.save_statements(raw)
    got = cache.get_statements("00126380", 2024)
    assert got is not None and len(got.lines) == 900


# ── 스레드 안전성 ──────────────────────────────────────────────────


def test_cache_is_safe_to_share_across_threads(cache: Cache):
    """FastAPI는 동기 엔드포인트를 스레드풀에서 돌린다. 연결 하나를 스레드가 나눠 쓰면
    DuckDB의 `execute().fetchone()`이 다른 스레드의 결과를 집어온다 — 실측으로 요청 네 건 중
    한 건꼴로 다른 사용자의 user_id가 돌아왔다. 그 상태로 관심종목을 읽고 지우게 된다."""
    import threading

    from fin_checkup.auth import generate_key

    keys = []
    for i in range(16):
        user_id = f"user-{i:02d}"
        cache.create_account(user_id, f"{user_id}@example.com")
        issued = generate_key(user_id)
        cache.save_api_key(issued.key_hash, user_id, issued.prefix)
        keys.append((issued.key_hash, user_id))

    mismatches: list[tuple[str, str | None]] = []
    errors: list[BaseException] = []

    def worker(seed: int) -> None:
        try:
            for n in range(300):
                key_hash, expected = keys[(seed + n) % len(keys)]
                got = cache.resolve_api_key(key_hash)
                if got != expected:
                    mismatches.append((expected, got))
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors, errors[:3]
    assert not mismatches, f"{len(mismatches)}건이 다른 사용자로 풀렸다: {mismatches[:3]}"



# ── 마이그레이션 ──────────────────────────────────────────────────


def test_reopening_purges_foreign_currency_money_metrics(tmp_path):
    """이미 백필된 캐시에는 달러 FCF 가 원화 대조군에 섞여 있다. 코드만 고쳐서는 효과가
    없고, 다시 열 때 그 행을 지워야 한다. 비율 지표는 통화와 무관하니 남긴다."""
    from fin_checkup.storage.db import _MIGRATION_FOREIGN_MONEY

    path = tmp_path / "m.duckdb"
    with Cache(path) as c:
        c.conn.execute("DELETE FROM meta WHERE key = ?", [_MIGRATION_FOREIGN_MONEY])
        usd = RawStatements(
            corp_code="USD1", bsns_year=2024, reprt_code=ReportCode.ANNUAL, fs_div=FsDiv.CFS,
            lines=[AccountLine(sj_div="BS", account_id="ifrs-full_Assets", account_nm="자산총계",
                               thstrm_amount=1.0, currency="USD")],
        )
        krw = RawStatements(
            corp_code="KRW1", bsns_year=2024, reprt_code=ReportCode.ANNUAL, fs_div=FsDiv.CFS,
            lines=[AccountLine(sj_div="BS", account_id="ifrs-full_Assets", account_nm="자산총계",
                               thstrm_amount=1.0)],
        )
        c.save_statements(usd)
        c.save_statements(krw)
        c.save_metric_values("USD1", 2024, {"fcf": 5.0, "roe": 10.0})
        c.save_metric_values("KRW1", 2024, {"fcf": 7.0, "roe": 12.0})

    with Cache(path) as c:
        values = c.peer_metric_values(["USD1", "KRW1"], 2024)
        assert values["fcf"] == [7.0]
        assert sorted(values["roe"]) == [10.0, 12.0]
        assert c.get_meta(_MIGRATION_FOREIGN_MONEY) == "done"


def test_bulk_metric_values_replace_only_the_given_companies(tmp_path):
    """묶음 쓰기도 회사 하나씩 갈아끼운 것과 같은 결과 — 빈 값은 지난 행만 지운다."""
    with Cache(tmp_path / "m.duckdb") as c:
        c.save_metric_values("A", 2024, {"roe": 1.0, "fcf": 2.0})
        c.save_metric_values("B", 2024, {"roe": 3.0})
        c.save_metric_values("C", 2024, {"roe": 4.0})
        c.save_metric_values("A", 2023, {"roe": 9.0})

        assert c.save_metric_values_bulk(2024, {"A": {"roe": 5.0}, "B": {}}) == 1
        assert c.save_metric_values_bulk(2024, {}) == 0

        rows = c.conn.execute(
            "SELECT corp_code, bsns_year, metric_key, value FROM metric_values ORDER BY 1, 2, 3"
        ).fetchall()
    assert rows == [("A", 2023, "roe", 9.0), ("A", 2024, "roe", 5.0), ("C", 2024, "roe", 4.0)]


def _listed(corp_code: str, name: str, stock_code: str, market: Market | None, industry: str = "264"):
    return Company(corp_code=corp_code, corp_name=name, stock_code=stock_code, market=market,
                   industry_code=industry)


def test_listed_with_statements_is_the_site_build_population(cache: Cache):
    """사이트는 상장사 중 그 해 사업보고서가 캐시에 있는 회사만 그린다. 종목코드순."""
    cache.save_corp_codes(
        [
            CorpCode(corp_code="00126380", corp_name="삼성전자", stock_code="005930"),
            CorpCode(corp_code="00164779", corp_name="SK하이닉스", stock_code="000660"),
            CorpCode(corp_code="00111722", corp_name="비상장", stock_code=""),
            CorpCode(corp_code="00999999", corp_name="재무없음", stock_code="123456"),
        ]
    )
    cache.save_company(_listed("00126380", "삼성전자", "005930", Market.KOSPI))
    cache.save_company(_listed("00164779", "SK하이닉스", "000660", Market.KOSPI))
    cache.save_company(_listed("00999999", "재무없음", "123456", Market.KOSDAQ))
    for code in ("00126380", "00164779", "00111722"):
        statements = raw()
        statements.corp_code = code
        cache.save_statements(statements)

    listed = cache.list_listed_with_statements(2024)
    assert [c.stock_code for c in listed] == ["000660", "005930"]
    assert cache.list_listed_with_statements(2023) == []


def test_reopening_purges_interest_coverage_computed_from_finance_costs(tmp_path):
    """옛 규칙은 상장사 94% 의 이자보상배율을 금융원가로 냈다. 그 값이 대조군에 남아
    있으면 고친 판정을 옛 분포에 견주게 된다 — 다시 열 때 지우고 backfill 로 다시 채운다."""
    from fin_checkup.storage.db import _MIGRATION_INTEREST_SOURCE

    path = tmp_path / "m.duckdb"
    with Cache(path) as c:
        c.conn.execute("DELETE FROM meta WHERE key = ?", [_MIGRATION_INTEREST_SOURCE])
        c.save_metric_values("A", 2024, {"interest_coverage": 2.5, "roe": 10.0})

    with Cache(path) as c:
        values = c.peer_metric_values(["A"], 2024)
        assert "interest_coverage" not in values
        assert values["roe"] == [10.0]
        assert c.get_meta(_MIGRATION_INTEREST_SOURCE) == "done"
        c.save_metric_values("A", 2024, {"interest_coverage": 48.0})

    with Cache(path) as c:
        assert c.peer_metric_values(["A"], 2024)["interest_coverage"] == [48.0], "한 번만 돈다"


def test_reopening_purges_receivable_turnover_computed_from_other_receivables(tmp_path):
    """옛 규칙은 합계 태그를 먼저 잡아 '기타수취채권' 같은 미수금 줄을 매출채권으로 썼다.
    그 회전율이 대조군에 남지 않게 다시 열 때 지우고 backfill 로 다시 채운다."""
    from fin_checkup.storage.db import _MIGRATION_RECEIVABLE_SOURCE

    path = tmp_path / "r.duckdb"
    with Cache(path) as c:
        c.conn.execute("DELETE FROM meta WHERE key = ?", [_MIGRATION_RECEIVABLE_SOURCE])
        c.save_metric_values("A", 2024, {"receivable_turnover": 90.0, "roe": 10.0})

    with Cache(path) as c:
        values = c.peer_metric_values(["A"], 2024)
        assert "receivable_turnover" not in values
        assert values["roe"] == [10.0]
        assert c.get_meta(_MIGRATION_RECEIVABLE_SOURCE) == "done"


def test_reopening_purges_fcf_computed_from_one_ppe_class(tmp_path):
    """옛 규칙은 종류별로만 적은 회사의 '기타유형자산의취득' 한 줄을 설비투자로 썼다."""
    from fin_checkup.storage.db import _MIGRATION_CAPEX_SOURCE

    path = tmp_path / "f.duckdb"
    with Cache(path) as c:
        c.conn.execute("DELETE FROM meta WHERE key = ?", [_MIGRATION_CAPEX_SOURCE])
        c.save_metric_values("A", 2024, {"fcf": 90.0, "roe": 10.0})

    with Cache(path) as c:
        values = c.peer_metric_values(["A"], 2024)
        assert "fcf" not in values
        assert values["roe"] == [10.0]
        assert c.get_meta(_MIGRATION_CAPEX_SOURCE) == "done"


def test_listed_population_excludes_unlisted_markets(cache: Cache):
    """종목코드가 남아 있어도 지금 상장돼 있지 않으면(DART corp_cls 'E' → OTHER) 모집단 밖이다.

    corpCode.xml 은 상장폐지·비상장 전환 회사의 옛 종목코드를 그대로 둔다(신한은행 000010,
    국민은행 …). 종목코드만 보면 실데이터 2024년에 217곳이 '상장사' 페이지를 받았다.
    시장 구분을 모르는 회사(companies 행 없음·market NULL)도 상장이라고 단정하지 않는다.
    """
    corps = [
        ("00126380", "삼성전자", "005930", Market.KOSPI),
        ("00400000", "에이치엘비", "028300", Market.KOSDAQ),
        ("00500000", "코넥스사", "200000", Market.KONEX),
        ("00149646", "신한은행", "000010", Market.OTHER),
        ("00700000", "시장모름", "300000", None),
        ("00800000", "회사정보없음", "400000", None),
    ]
    cache.save_corp_codes([CorpCode(corp_code=c, corp_name=n, stock_code=s) for c, n, s, _ in corps])
    for code, name, stock, market in corps[:-1]:
        cache.save_company(_listed(code, name, stock, market))
    for code, *_ in corps:
        statements = raw()
        statements.corp_code = code
        cache.save_statements(statements)

    listed = cache.list_listed_with_statements(2024)
    assert [c.stock_code for c in listed] == ["005930", "028300", "200000"]


def test_peer_populations_exclude_unlisted_companies(cache: Cache):
    """대조군 라벨은 '동종업계 상장사'·'전체 상장사' 다. 상장 안 된 회사가 섞이면 라벨이 거짓이 된다."""
    cache.save_company(_listed("00126380", "삼성전자", "005930", Market.KOSPI))
    cache.save_company(_listed("00400000", "에이치엘비", "028300", Market.KOSDAQ))
    cache.save_company(_listed("00149646", "신한은행", "000010", Market.OTHER))
    cache.save_company(_listed("00700000", "시장모름", "300000", None))
    for code in ("00126380", "00400000", "00149646", "00700000", "00800000"):
        statements = raw()
        statements.corp_code = code
        cache.save_statements(statements)

    assert cache.list_by_industry("26") == ["00126380", "00400000"]
    assert cache.list_with_statements(2024) == ["00126380", "00400000"]
    # 지표 미리 계산(backfill)은 상장 여부와 무관하게 재무가 있는 회사 전부를 본다.
    assert cache.list_with_statements(2024, listed_only=False) == [
        "00126380", "00149646", "00400000", "00700000", "00800000"
    ]


def test_corp_codes_keep_the_english_name(cache: Cache):
    cache.save_corp_codes(
        [
            CorpCode(corp_code="1", corp_name="삼성전자", stock_code="005930", corp_eng_name="SAMSUNG"),
            CorpCode(corp_code="2", corp_name="영문없음", stock_code="000002"),
        ]
    )
    assert cache.find_by_stock_code("005930").corp_eng_name == "SAMSUNG"
    assert cache.find_by_stock_code("000002").corp_eng_name == ""
    assert {c.corp_eng_name for c in cache.listed_corp_codes()} == {"SAMSUNG", ""}


def test_an_old_cache_gains_the_english_name_column(tmp_path):
    """영문명 열이 생기기 전의 캐시도 열린다 — 열을 붙이고 옛 행은 빈 영문명으로 읽는다."""
    import duckdb

    path = tmp_path / "old.duckdb"
    con = duckdb.connect(str(path))
    con.execute(
        "CREATE TABLE corp_codes (corp_code VARCHAR PRIMARY KEY, corp_name VARCHAR NOT NULL, "
        "stock_code VARCHAR, modify_date VARCHAR, fetched_at TIMESTAMP NOT NULL)"
    )
    con.execute("INSERT INTO corp_codes VALUES ('1', '삼성전자', '005930', '', now())")
    con.close()
    with Cache(path) as cache:
        assert cache.find_by_stock_code("005930").corp_eng_name == ""
        renamed = CorpCode(corp_code="1", corp_name="삼성전자", stock_code="005930", corp_eng_name="S")
        cache.save_corp_codes([renamed])
        assert cache.find_by_stock_code("005930").corp_eng_name == "S"
