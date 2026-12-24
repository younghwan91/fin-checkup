"""시장 집계 이력 `api/market/history.json` — `/market/` 과 같은 숫자, ⚫ 는 0 이 아니다, 줄지 않는다,
라이브 이력을 404 가 아닌 이유로 못 받으면 빌드를 멈춘다."""

from __future__ import annotations

import asyncio
import html
import io
import json
import re
import statistics
import urllib.error
import urllib.request
from datetime import date
from types import SimpleNamespace

import pytest
from site_text import unmark
from test_site_market import EXTRA_26, TOTAL, _entry, card
from test_site_sector import seed_group

from fin_checkup.cli import main
from fin_checkup.config import settings
from fin_checkup.disclaimer import DISCLAIMER
from fin_checkup.metrics import engine
from fin_checkup.metrics.engine import Metric
from fin_checkup.metrics.signals import Signal
from fin_checkup.site.build import build_site
from fin_checkup.site.groups import distribution
from fin_checkup.site.history import (
    HISTORY_PATH,
    SIGNAL_KEYS,
    HistoryFetchError,
    append_row,
    check_history_shrink,
    dump,
    history_row,
    live_history,
)
from fin_checkup.storage import Cache

BASE = "https://example.github.io/fin-checkup/"
BY_LABEL = {s.label: s.value for s in Signal}


async def _build(tmp_path, history=None, name="out"):
    with Cache(tmp_path / f"{name}.duckdb") as cache:
        seed_group(cache)
        target = tmp_path / name
        await build_site(
            cache, target, 2024, built_on=date(2026, 11, 21), images=False, market_history=history
        )
    return target


def _history(out) -> dict:
    return json.loads((out / HISTORY_PATH).read_text(encoding="utf-8"))


@pytest.fixture
async def out(tmp_path):
    return await _build(tmp_path)


# ── (a) /market/ 화면과 같은 숫자 ─────────────────────────────────


async def test_row_counts_equal_the_market_page_numbers(out):
    page = unmark(html.unescape((out / "market" / "index.html").read_text(encoding="utf-8")))
    doc = _history(out)
    assert doc["schema_version"] == 1 and doc["disclaimer"] == DISCLAIMER
    (row,) = doc["rows"]
    assert row["built_on"] == "2026-11-21" and row["fiscal_year"] == 2024
    assert row["companies"] == TOTAL
    assert set(row["signals"]) == set(row["median"]) == {d.key for d in engine.METRIC_DEFS}
    for spec in engine.METRIC_DEFS:
        block = card(page, spec.key)
        found = re.findall(r"[🟢🟡🔴] (정상|주의|위험) <b>(\d+)곳</b>", block)
        shown = {BY_LABEL[label]: int(n) for label, n in found}
        counts = row["signals"][spec.key]
        assert set(counts) == set(SIGNAL_KEYS), spec.key
        judged = {k: v for k, v in counts.items() if v and k in ("green", "yellow", "red")}
        assert judged == shown, spec.key
        metric_json = json.loads((out / "api" / "market" / f"{spec.key}.json").read_text(encoding="utf-8"))
        assert metric_json["signals"] == counts, "히스토그램 JSON 과 이력 줄은 한 분포에서"
        assert sum(counts.values()) == TOTAL, spec.key


async def test_median_is_the_market_page_median(out):
    margins = [op / rev * 100 for _n, _c, rev, op in EXTRA_26]
    margins += [40 / 900 * 100, -50 / 100 * 100, 50 / 500 * 100]
    (row,) = _history(out)["rows"]
    assert row["median"]["operating_margin"] == pytest.approx(statistics.median(margins), abs=1e-6)


# ── (b) ⚫ 는 값이나 0 이 되지 않는다 ───────────────────────────────


def _metric(spec, value, signal):
    return Metric(
        key=spec.key,
        label=spec.label,
        category=spec.category,
        value=value,
        unit=spec.unit,
        signal=signal,
        description="",
        formula=spec.formula,
    )


def test_unknown_companies_count_only_as_unknown_never_as_zero():
    spec = next(d for d in engine.METRIC_DEFS if d.key == "debt_ratio")
    entries = [
        _entry(_metric(spec, None, Signal.UNKNOWN)),  # 계정을 못 찾은 ⚫
        _entry(_metric(spec, None, Signal.UNKNOWN)),
        *[_entry(_metric(spec, float(v), Signal.GREEN)) for v in (100, 200, 300, 400, 500)],
    ]
    dist = distribution(spec, entries)
    site = SimpleNamespace(built_on=date(2026, 12, 21), year=2025, snapshot=None, current_companies=entries)
    row = history_row(site, [dist], "abc123")
    assert row["signals"]["debt_ratio"] == {
        "green": 5,
        "yellow": 0,
        "red": 0,
        "neutral": 0,
        "not_applicable": 0,
        "unknown": 2,
    }
    # ⚫ 두 곳이 0 으로 들어갔다면 중앙값은 200 이다.
    assert row["median"]["debt_ratio"] == 300.0


def test_too_few_values_give_a_null_median_not_zero():
    spec = next(d for d in engine.METRIC_DEFS if d.key == "debt_ratio")
    entries = [_entry(_metric(spec, None, Signal.UNKNOWN)) for _ in range(9)]
    entries.append(_entry(_metric(spec, 50.0, Signal.GREEN)))
    site = SimpleNamespace(built_on=date(2026, 12, 21), year=2025, snapshot=None, current_companies=entries)
    row = history_row(site, [distribution(spec, entries)], None)
    assert row["median"]["debt_ratio"] is None
    assert row["signals"]["debt_ratio"]["unknown"] == 9
    assert '"debt_ratio":null' in dump([row])


# ── 바뀐 날만 붙이고, 파일은 작다 ─────────────────────────────────


async def test_unchanged_numbers_do_not_add_a_row(tmp_path, out):
    (first,) = _history(out)["rows"]
    yesterday = {**first, "built_on": "2026-11-20", "git_sha": "old"}
    again = await _build(tmp_path, history=[yesterday], name="again")
    assert _history(again)["rows"] == [yesterday]


async def test_changed_numbers_append_after_the_live_rows(tmp_path, out):
    (first,) = _history(out)["rows"]
    older = json.loads(json.dumps(first))
    older["built_on"] = "2026-11-20"
    older["signals"]["debt_ratio"]["red"] += 1
    rows = _history(await _build(tmp_path, history=[older], name="next"))["rows"]
    assert [r["built_on"] for r in rows] == ["2026-11-20", "2026-11-21"]


def test_append_row_does_not_mutate_and_compares_only_signals_and_median():
    row = {"built_on": "2026-12-02", "signals": {"a": {"red": 1}}, "median": {"a": 1.0}}
    rows = [{"built_on": "2026-12-01", "signals": {"a": {"red": 1}}, "median": {"a": 1.0}}]
    assert append_row(rows, row) == rows
    changed = {**row, "median": {"a": 2.0}}
    assert append_row(rows, changed) == [*rows, changed]
    assert len(rows) == 1


async def test_one_row_stays_small(out):
    lines = (out / HISTORY_PATH).read_text(encoding="utf-8").splitlines()
    line = next(ln for ln in lines if ln.startswith('{"built_on"'))
    assert len(line.encode("utf-8")) < 3_000


def test_dump_of_no_rows_is_valid_json():
    assert json.loads(dump([]))["rows"] == []


# ── (c) 이력은 줄지 않는다 ────────────────────────────────────────


def _write_history(path, n: int) -> None:
    rows = [{"built_on": f"2026-12-{i + 1:02d}", "signals": {}, "median": {}} for i in range(n)]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dump(rows), encoding="utf-8")


def test_check_fails_when_history_has_fewer_rows_than_live(tmp_path):
    out = tmp_path / "out"
    _write_history(out / HISTORY_PATH, 2)
    live = tmp_path / "live.json"
    _write_history(live, 3)
    (violation,) = check_history_shrink(out, live)
    assert violation.rule == "history" and "allow_shrink" in violation.detail
    _write_history(live, 2)
    assert check_history_shrink(out, live) == []


def test_check_skips_when_there_is_no_live_history(tmp_path):
    out = tmp_path / "out"
    _write_history(out / HISTORY_PATH, 0)
    assert check_history_shrink(out, tmp_path / "missing.json") == []


def test_cli_site_check_blocks_a_shrunk_history(tmp_path, capsys):
    out = asyncio.run(_build(tmp_path))
    live = tmp_path / "live.json"
    _write_history(live, 5)
    assert main(["site", "check", str(out), "--history-baseline", str(live)]) == 1
    assert "[history]" in capsys.readouterr().out
    assert main(["site", "check", str(out), "--history-baseline", str(tmp_path / "none.json")]) == 0


# ── (d) 라이브 이력을 못 받으면 빌드를 멈춘다 ─────────────────────


class _Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _opener(result):
    def opener(url, timeout):
        assert url == BASE + HISTORY_PATH
        if isinstance(result, BaseException):
            raise result
        return _Response(result)

    return opener


def _http_error(code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(BASE + HISTORY_PATH, code, "x", {}, None)


def test_live_404_starts_an_empty_history():
    assert live_history(BASE, _opener(_http_error(404))) == []


def test_live_rows_are_read():
    body = dump([{"built_on": "2026-12-01", "signals": {}, "median": {}}]).encode()
    assert live_history(BASE, _opener(body)) == [{"built_on": "2026-12-01", "signals": {}, "median": {}}]


@pytest.mark.parametrize(
    "failure",
    [
        _http_error(500),
        _http_error(403),
        urllib.error.URLError("down"),
        TimeoutError("timed out"),
        b"<html>not json</html>",
        b'{"rows": "oops"}',
        b"[1, 2]",
    ],
    ids=["500", "403", "network", "timeout", "not-json", "bad-rows", "not-object"],
)
def test_live_failure_other_than_404_raises(failure):
    with pytest.raises(HistoryFetchError):
        live_history(BASE, _opener(failure))


@pytest.fixture
def seeded_db(tmp_path, monkeypatch):
    db = tmp_path / "cli.duckdb"
    with Cache(db) as c:
        seed_group(c)
    monkeypatch.setattr(settings, "fin_checkup_db_path", db)
    return db


def test_cli_build_fails_and_writes_nothing_when_live_history_errors(
    tmp_path, seeded_db, monkeypatch, capsys
):
    monkeypatch.setattr(urllib.request, "urlopen", _opener(urllib.error.URLError("down")))
    out = tmp_path / "site-out"
    args = ["site", "build", "--year", "2024", "--out", str(out), "--no-images", "--base-url", BASE]
    assert main(args) == 1
    assert not out.exists()
    assert "덮어쓰지 않도록" in capsys.readouterr().out


def test_cli_build_appends_to_the_live_history(tmp_path, seeded_db, monkeypatch):
    live = [{"built_on": "2026-11-01", "signals": {}, "median": {}}]
    monkeypatch.setattr(urllib.request, "urlopen", _opener(dump(live).encode()))
    out = tmp_path / "site-out"
    args = ["site", "build", "--year", "2024", "--out", str(out), "--no-images", "--base-url", BASE]
    assert main(args) == 0
    rows = _history(out)["rows"]
    assert rows[0] == live[0] and len(rows) == 2


def test_cli_build_with_a_relative_base_does_not_fetch(tmp_path, seeded_db, monkeypatch):
    def boom(*_a, **_k):
        raise AssertionError("상대주소 빌드는 라이브를 부르지 않는다")

    monkeypatch.setattr(urllib.request, "urlopen", boom)
    out = tmp_path / "site-out"
    assert main(["site", "build", "--year", "2024", "--out", str(out), "--no-images"]) == 0
    assert len(_history(out)["rows"]) == 1


def test_module_check_command(tmp_path, capsys):
    from fin_checkup.site.history import main as history_main

    out = tmp_path / "out"
    _write_history(out / HISTORY_PATH, 3)
    live = tmp_path / "live.json"
    _write_history(live, 4)
    assert history_main(["check", str(out), str(live)]) == 1
    _write_history(live, 3)
    assert history_main(["check", str(out), str(live)]) == 0
    assert "3줄" in capsys.readouterr().out


def test_pages_workflow_guards_history_with_allow_shrink():
    from pathlib import Path

    wf = (Path(__file__).parent.parent / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")
    # 회사 수 가드(#234)와 이력 가드가 같은 입력 하나를 쓴다 — 입력이 둘이면 YAML 이 뒤의 것만 남긴다.
    assert wf.count("allow_shrink:") == 1
    assert "이력 가드" in wf.split("allow_shrink:")[1].split("\n")[1]
    assert "inputs.allow_shrink != true" in wf
    assert "fin_checkup.site.history check site-out" in wf
