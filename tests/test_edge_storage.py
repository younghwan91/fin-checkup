"""DuckDB 캐시 경계값 — 잠금·입출력 실패, 읽기 전용, 빈 입력, 호출량·빈 응답 기록의 경계.

기대값은 `storage/db.py` 를 읽고 정했다. 권한(chmod)으로 실패를 만들지 않는다 — CI 가 root 로 돌면
권한 검사가 통과해 버린다. 대신 '디렉터리 자리에 파일' 과 duckdb.connect 대역을 쓴다.
"""

from __future__ import annotations

from datetime import timedelta

import duckdb
import pytest

from fin_checkup.models import AccountLine, CorpCode, FsDiv, RawStatements, ReportCode
from fin_checkup.quarter import KeyAccountRow
from fin_checkup.storage import Cache, CacheLocked


@pytest.fixture
def cache(tmp_path):
    with Cache(tmp_path / "edge.duckdb") as c:
        yield c


# ── 여는 단계의 실패 ────────────────────────────────────────────────────


def test_lock_conflict_becomes_cache_locked_with_the_path(tmp_path, monkeypatch):
    original = duckdb.IOException("Could not set lock on file: Conflicting lock is held")

    def locked(*_args, **_kwargs):
        raise original

    monkeypatch.setattr(duckdb, "connect", locked)
    path = tmp_path / "busy.duckdb"
    with pytest.raises(CacheLocked) as info:
        Cache(path)
    assert str(path) in str(info.value)
    assert info.value.__cause__ is original


def test_other_io_errors_are_not_reported_as_a_lock(tmp_path, monkeypatch):
    def broken(*_args, **_kwargs):
        raise duckdb.IOException("Cannot open file: No space left on device")

    monkeypatch.setattr(duckdb, "connect", broken)
    with pytest.raises(duckdb.IOException) as info:
        Cache(tmp_path / "full.duckdb")
    assert not isinstance(info.value, CacheLocked)


def test_a_file_where_the_directory_should_be_is_an_os_error(tmp_path):
    blocker = tmp_path / "blocker"
    blocker.write_text("not a directory", encoding="utf-8")
    with pytest.raises(OSError):
        Cache(blocker / "sub" / "c.duckdb")


def test_missing_parent_directories_are_created(tmp_path):
    with Cache(tmp_path / "a" / "b" / "c.duckdb") as c:
        assert c.get_meta("nothing") is None
    assert (tmp_path / "a" / "b").is_dir()


def test_read_only_cache_reads_but_refuses_writes(tmp_path):
    path = tmp_path / "ro.duckdb"
    with Cache(path) as writer:
        writer.set_meta("k", "v")
    with Cache(path, read_only=True) as reader:
        assert reader.get_meta("k") == "v"
        with pytest.raises(duckdb.Error):
            reader.set_meta("k", "w")


# ── 지문 ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("table", ["accounts", "api_keys", "corp_codes; DROP TABLE meta", ""])
def test_fingerprint_refuses_tables_outside_the_allow_list(cache: Cache, table):
    with pytest.raises(ValueError):
        cache.table_fingerprint(table)


def test_fingerprint_of_an_empty_table_is_zero(cache: Cache):
    assert cache.table_fingerprint("corp_codes") == (0, "0")


# ── 빈 입력 ─────────────────────────────────────────────────────────────


def test_empty_inputs_are_no_ops(cache: Cache):
    assert cache.save_corp_codes([]) == 0
    assert cache.save_key_accounts([]) == 0
    assert cache.get_statements_bulk([], 2024) == {}
    assert cache.key_account_rows([]) == []
    assert cache.list_by_industry("   ") == []
    assert cache.get_statements("00000001", 2024) is None


def test_corp_code_rows_without_a_code_are_dropped(cache: Cache):
    stored = cache.save_corp_codes(
        [
            CorpCode(corp_code="", corp_name="빈 코드", stock_code="000001"),
            CorpCode(corp_code="00000002", corp_name="정상", stock_code="000002"),
        ]
    )
    assert stored == 1
    found = cache.find_by_stock_code(" 000002 ")
    assert found is not None and found.corp_code == "00000002"


# ── 호출량 · 빈 응답 기록 · 알림 기록 ───────────────────────────────────


def test_dart_calls_accumulate_per_day_and_endpoint(cache: Cache):
    assert cache.record_dart_call("list.json", "2026-12-07") == 1
    assert cache.record_dart_call("list.json", "2026-12-07", count=3) == 4
    assert cache.record_dart_call("company.json", "2026-12-07") == 1
    assert cache.dart_calls_today("2026-12-07") == 5
    assert cache.dart_calls_by_endpoint("2026-12-07") == {"list.json": 4, "company.json": 1}
    assert cache.dart_calls_today("2026-12-08") == 0
    assert cache.dart_calls_by_endpoint("2026-12-08") == {}


def test_zero_ttl_never_trusts_a_recorded_miss(cache: Cache):
    cache.record_miss("00000001", 2024, ReportCode.ANNUAL, FsDiv.CFS)
    assert cache.is_known_miss("00000001", 2024, ReportCode.ANNUAL, FsDiv.CFS) is True
    assert cache.is_known_miss("00000001", 2024, ReportCode.ANNUAL, FsDiv.CFS, ttl=timedelta(0)) is False
    assert cache.is_known_miss("00000001", 2024, ReportCode.Q1, FsDiv.CFS) is False


def test_marking_notified_twice_is_harmless(cache: Cache):
    assert cache.was_notified("chat", "20261207000001") is False
    cache.mark_notified("chat", "20261207000001")
    cache.mark_notified("chat", "20261207000001")
    assert cache.was_notified("chat", "20261207000001") is True
    assert cache.was_notified("other", "20261207000001") is False


def test_api_key_cannot_be_revoked_twice_or_used_after_revocation(cache: Cache):
    cache.save_api_key("hash", "user", "fc_abc")
    assert cache.resolve_api_key("hash") == "user"
    assert cache.revoke_api_key("hash") is True
    assert cache.revoke_api_key("hash") is False
    assert cache.resolve_api_key("hash") is None
    assert cache.revoke_api_key("unknown") is False


# ── 지우고 다시 넣는 쓰기의 원자성 ─────────────────────────────────────


def _corp(code: str, name: str) -> CorpCode:
    return CorpCode(corp_code=code, corp_name=name, stock_code=code[-6:])


def _statements(*amounts: float) -> RawStatements:
    return RawStatements(
        corp_code="00000001",
        bsns_year=2024,
        reprt_code=ReportCode.ANNUAL,
        fs_div=FsDiv.CFS,
        lines=[
            AccountLine(sj_div="BS", account_id=f"id{i}", account_nm=f"계정{i}", thstrm_amount=v, ord=i)
            for i, v in enumerate(amounts)
        ],
    )


def _key_row(amount: float) -> KeyAccountRow:
    return KeyAccountRow(
        corp_code="00000001", bsns_year=2025, reprt_code="11013", fs_div="CFS", sj_div="IS",
        account_nm="매출액", ord=1, thstrm_dt="2025.03.31", thstrm_amount=amount,
        frmtrm_dt="2024.03.31", frmtrm_amount=1.0, currency="KRW", rcept_no="20250515000001",
    )


@pytest.mark.parametrize(
    ("table", "write", "columns"),
    [
        ("corp_codes", lambda c, v: c.save_corp_codes([_corp("00000001", f"회사{v}")]), "corp_name"),
        ("sec_tickers", lambda c, v: c.save_sec_tickers([("1", "AAPL", f"회사{v}")]), "title"),
        ("metric_values", lambda c, v: c.save_metric_values("00000001", 2024, {"roe": float(v)}), "value"),
        ("statement_lines", lambda c, v: c.save_statements(_statements(float(v))), "thstrm_amount"),
        ("key_accounts", lambda c, v: c.save_key_accounts([_key_row(float(v))]), "thstrm_amount"),
    ],
)
def test_a_failed_replacement_keeps_the_previous_rows(cache: Cache, monkeypatch, table, write, columns):
    """지운 뒤 넣다가 실패하면 앞 행이 그대로 남는다. 묶지 않았을 땐 지운 것만 남았다."""
    write(cache, 1)
    query = f"SELECT {columns} FROM {table}"
    before = cache.conn.execute(query).fetchall()
    assert len(before) == 1

    def broken(*_args, **_kwargs):
        raise duckdb.Error("disk full")

    with monkeypatch.context() as patch:
        patch.setattr(Cache, "_bulk_insert", broken)
        with pytest.raises(duckdb.Error, match="disk full"):
            write(cache, 2)
    assert cache.conn.execute(query).fetchall() == before

    write(cache, 3)  # 트랜잭션이 열린 채 남지 않았다
    assert cache.conn.execute(query).fetchall() != before


def test_an_empty_refresh_does_not_wipe_the_company_lists(cache: Cache):
    cache.save_corp_codes([_corp("00000001", "회사")])
    cache.save_sec_tickers([("1", "AAPL", "Apple")])
    assert cache.save_corp_codes([]) == 1
    assert cache.save_sec_tickers([]) == 1
    assert cache.find_cik("AAPL") is not None
    cache.save_sec_tickers([("2", "BRK-B", "Berkshire")])
    assert cache.find_cik("brk.b") == ("2", "Berkshire")
