"""반쪽 빌드가 초록으로 지나가지 않게 — 단계별 결과·첫 화면 안내·직전 대비 회사 수·크기 상한·글꼴 필수.

Pages 빌드에서 최근 위험 공시 단계가 실패해도(DART 장애·한도) 워크플로는 초록이었고, 첫 화면은 공시 섹션이
그냥 없어서 방문자는 "공시가 없다" 와 "불러오지 못했다" 를 구분할 수 없었다. 글꼴 설치가 실패하면 공유 카드
PNG 가 통째로 빠진 채 배포됐고, 회사 수 가드는 절대값 2,000 이라 2,500곳에서 2,100곳으로 줄어도 통과했다.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

import pytest
import yaml
from hub_seed import seed_site_cache

from fin_checkup.cli import main
from fin_checkup.clock import KST
from fin_checkup.config import settings
from fin_checkup.site.build import build_site
from fin_checkup.site.buildinfo import BUILD_JSON
from fin_checkup.site.guard import check_shrink, check_size
from fin_checkup.storage import Cache

ROOT = Path(__file__).resolve().parents[1]
BUILT_AT = datetime(2026, 11, 21, 7, 12, 3, tzinfo=KST)
FAILED_NOTE = "공시를 불러오지 못했습니다"


async def _build(tmp_path, name, **kw):
    with Cache(tmp_path / f"{name}.duckdb") as cache:
        seed_site_cache(cache)
        target = tmp_path / name
        await build_site(cache, target, 2024, built_on=BUILT_AT.date(), built_at=BUILT_AT, images=False, **kw)
    return target


def _doc(out: Path) -> dict:
    return json.loads((out / BUILD_JSON).read_text(encoding="utf-8"))


@pytest.fixture
async def failed(tmp_path):
    return await _build(tmp_path, "failed", disclosures_failed=True, checked_on=date(2026, 11, 20))


@pytest.fixture
async def plain(tmp_path):
    return await _build(tmp_path, "plain")


async def test_build_json_records_each_stage(failed, plain):
    assert _doc(failed)["stages"] == {"disclosures": "failed", "images": "skipped"}
    assert _doc(plain)["stages"] == {"disclosures": "skipped", "images": "skipped"}
    assert _doc(failed)["checked_on"] == "2026-11-20"
    assert _doc(plain)["checked_on"] is None


async def test_landing_says_disclosures_failed_instead_of_showing_nothing(failed, plain):
    assert FAILED_NOTE in (failed / "index.html").read_text(encoding="utf-8")
    assert FAILED_NOTE not in (plain / "index.html").read_text(encoding="utf-8")


async def test_footer_shows_last_checked_date_beside_the_snapshot(failed, plain):
    assert "마지막 확인 2026-11-20" in (failed / "index.html").read_text(encoding="utf-8")
    assert "마지막 확인" not in (plain / "index.html").read_text(encoding="utf-8")


def _site(tmp_path: Path, companies: int, size: int = 10) -> Path:
    out = tmp_path / "out"
    out.mkdir()
    (out / BUILD_JSON).write_text(json.dumps({"counts": {"companies": companies}}), encoding="utf-8")
    (out / "blob.bin").write_bytes(b"x" * size)
    return out


def _baseline(tmp_path: Path, companies: int) -> Path:
    path = tmp_path / "previous-build.json"
    path.write_text(json.dumps({"counts": {"companies": companies}}), encoding="utf-8")
    return path


@pytest.mark.parametrize(("now", "blocked"), [(2450, False), (2449, True), (2600, False)])
def test_company_count_may_not_drop_below_98_percent_of_the_previous_build(tmp_path, now, blocked):
    found = check_shrink(_site(tmp_path, now), _baseline(tmp_path, 2500), 0.98)
    assert bool(found) is blocked
    if blocked:
        assert found[0].rule == "coverage" and "2,500" in found[0].detail


def test_shrink_check_is_skipped_without_a_previous_build(tmp_path):
    out = _site(tmp_path, 10)
    assert check_shrink(out, tmp_path / "missing.json", 0.98) == []
    broken = tmp_path / "broken.json"
    broken.write_text("<html>404</html>", encoding="utf-8")
    assert check_shrink(out, broken, 0.98) == []
    assert check_shrink(out, _baseline(tmp_path, 2500), 0) == []  # 사람이 줄어든 것을 승인했을 때


def test_shrink_check_fails_when_the_new_build_json_is_missing(tmp_path):
    out = _site(tmp_path, 10)
    (out / BUILD_JSON).unlink()
    assert [v.rule for v in check_shrink(out, _baseline(tmp_path, 2500), 0.98)] == ["coverage"]


def test_site_size_cap(tmp_path):
    out = _site(tmp_path, 1, size=2 * 1024 * 1024)
    assert check_size(out, 3) == []
    found = check_size(out, 1)
    assert [v.rule for v in found] == ["size"]


def test_cli_site_check_takes_baseline_and_size_cap(tmp_path, capsys):
    out = _site(tmp_path, 100)
    base = _baseline(tmp_path, 200)
    assert main(["site", "check", str(out), "--baseline", str(base), "--min-ratio", "0.98"]) == 1
    assert "[coverage]" in capsys.readouterr().out
    # 가짜 폴더라 다른 가드(면책·SEO)는 어차피 걸린다 — 이 두 규칙만 본다.
    main(["site", "check", str(out), "--baseline", str(base), "--min-ratio", "0"])
    assert "[coverage]" not in capsys.readouterr().out
    main(["site", "check", str(out), "--baseline", str(tmp_path / "none.json")])
    printed = capsys.readouterr().out
    assert "[coverage]" not in printed and "비교하지 않습니다" in printed
    assert main(["site", "check", str(out), "--max-mb", "0.000001"]) == 1
    assert "[size]" in capsys.readouterr().out


def _cli_db(tmp_path, monkeypatch) -> None:
    db = tmp_path / "cli.duckdb"
    with Cache(db) as c:
        seed_site_cache(c)
    monkeypatch.setattr(settings, "fin_checkup_db_path", db)


def test_cli_build_fails_when_images_are_required_but_fonts_are_missing(tmp_path, monkeypatch, capsys):
    _cli_db(tmp_path, monkeypatch)
    monkeypatch.setattr("fin_checkup.site.build.resolve_fonts", lambda: None)
    out = tmp_path / "site-out"
    assert main(["site", "build", "--year", "2024", "--out", str(out), "--require-images"]) == 1
    assert "글꼴" in capsys.readouterr().out
    assert not (out / BUILD_JSON).exists(), "글꼴이 없으면 빌드 전에 멈춘다"


def test_cli_build_records_a_failed_disclosure_stage_and_checked_on(tmp_path, monkeypatch):
    _cli_db(tmp_path, monkeypatch)
    out = tmp_path / "site-out"
    args = ["site", "build", "--year", "2024", "--out", str(out), "--no-images", "--disclosures-failed",
            "--checked-on", "2026-11-20"]
    assert main(args) == 0
    doc = _doc(out)
    assert doc["stages"]["disclosures"] == "failed" and doc["checked_on"] == "2026-11-20"


def test_cli_build_treats_an_unreadable_disclosure_file_as_failed(tmp_path, monkeypatch):
    _cli_db(tmp_path, monkeypatch)
    bad = tmp_path / "disclosures.json"
    bad.write_text("{}", encoding="utf-8")
    out = tmp_path / "site-out"
    args = ["site", "build", "--year", "2024", "--out", str(out), "--no-images", "--disclosures", str(bad)]
    assert main(args) == 0
    assert _doc(out)["stages"]["disclosures"] == "failed"


# ── pages.yml ────────────────────────────────────────────────────


def _steps() -> dict[str, dict]:
    doc = yaml.safe_load((ROOT / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8"))
    return {s.get("name", s.get("uses", "")): s for s in doc["jobs"]["build"]["steps"]}, doc


def test_pages_workflow_fails_on_missing_fonts_and_reports_failed_disclosures():
    steps, doc = _steps()
    font = next(s for n, s in steps.items() if "글꼴" in n)
    assert not font.get("continue-on-error"), "글꼴 설치 실패는 빌드 실패다"
    build = steps["사이트 빌드"]["run"]
    assert "--require-images" in build
    assert "--disclosures-failed" in build
    assert "--checked-on" in build
    assert doc["jobs"]["build"]["permissions"]["actions"] == "read", "collect.yml 실행 기록을 읽는다"


def test_pages_workflow_guards_shrink_and_size():
    steps, _ = _steps()
    guard = steps["산출물 가드"]["run"]
    assert "--min-companies 2000" in guard
    assert "--baseline" in guard and "--min-ratio" in guard
    assert "--max-mb 900" in guard
