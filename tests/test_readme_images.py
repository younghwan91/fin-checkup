"""README 그림(docs/images) — 배너·소셜 미리보기는 측정값을 싣고, 데모 GIF 는 짧고 신호색이 그대로이며,
아무도 쓰지 않는 그림은 남지 않는다.

배너·소셜 미리보기의 숫자는 손으로 적지 않는다: `scripts/brand_images.py` 가 MCP 픽스처
(`tests/fixtures/mcp/api_c_005930.json`, 라이브 /api/c/005930.json 스냅샷)에서 읽는다.
README 예시 줄도 같은 값이어야 한다.
"""

from __future__ import annotations

import importlib.util
import json
import re
import struct
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from fin_checkup.explain.banned import find_outside_allowed

ROOT = Path(__file__).resolve().parents[1]
IMAGES = ROOT / "docs" / "images"
FIXTURE = ROOT / "tests" / "fixtures" / "mcp" / "api_c_005930.json"
TEXT_SUFFIXES = (".md", ".py", ".html", ".yml", ".toml")


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def brand_images():
    return _load("brand_images")


@pytest.fixture(scope="module")
def record_demo():
    return _load("record_demo")


def _opm() -> tuple[int, dict]:
    data = json.loads(FIXTURE.read_text("utf-8"))
    return data["fiscal_year"], next(m for m in data["metrics"] if m["key"] == "operating_margin")


def _png_size(path: Path) -> tuple[int, int]:
    return struct.unpack(">II", path.read_bytes()[16:24])


def _text(html: str) -> str:
    body = re.sub(r"<style>.*?</style>", " ", html, flags=re.S)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body))


# ── 배너(README 히어로) ────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("lang", ["ko", "en"])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_banner_shows_the_fixture_measurement_with_formula_and_thresholds(brand_images, lang, theme):
    """배너는 말이 아니라 측정 한 장을 보여 준다 — 값만 두지 않고 계산식·경계값과 함께(docs/REGULATORY.md)."""
    year, opm = _opm()
    html = brand_images.banner_html(lang, theme)
    text = _text(html)
    assert opm["value_text"] in text
    assert str(year) in text
    th = opm["thresholds"]
    for bound in (th["good"], th["warn"]):
        assert f"{bound:g}%" in text
    if lang == "ko":
        assert opm["formula"] in text and opm["threshold_text"] in text
    assert "투자권유" in text if lang == "ko" else "not investment advice" in text
    assert not find_outside_allowed(text, proper_nouns=("삼성전자", "Samsung Electronics"))


@pytest.mark.parametrize("name", ["banner.png", "banner-dark.png", "banner-en.png", "banner-en-dark.png"])
def test_banner_files_are_the_hero_size(name):
    assert _png_size(IMAGES / name) == (1280, 440)
    assert (IMAGES / name).stat().st_size < 1_000_000


def test_readme_example_line_is_the_fixture_value():
    """README 예시 줄·배너·소셜 미리보기가 같은 숫자를 말한다 — 픽스처를 바꾸면 셋을 같이 고친다."""
    year, opm = _opm()
    for name in ("README.md", "README.en.md"):
        text = (ROOT / name).read_text("utf-8")
        assert opm["value_text"] in text and str(year) in text, name


# ── 소셜 미리보기 ──────────────────────────────────────────────────────────────────────
def test_social_preview_carries_one_measurement_and_no_forbidden_words(brand_images):
    _year, opm = _opm()
    text = _text(brand_images.social_html())
    assert opm["value_text"] in text and opm["formula"] in text and opm["threshold_text"] in text
    assert "투자권유" in text
    assert not find_outside_allowed(text, proper_nouns=("삼성전자",))


# ── 데모 GIF ───────────────────────────────────────────────────────────────────────────
def _gif_stats(path: Path) -> tuple[int, int, list[int]]:
    with Image.open(path) as im:
        durations = []
        for i in range(im.n_frames):
            im.seek(i)
            durations.append(im.info["duration"])
        im.seek(0)
        return im.n_frames, sum(durations), im.getpalette()


@pytest.mark.parametrize(("name", "scheme"), [("demo.gif", "light"), ("demo-dark.gif", "dark")])
def test_demo_gif_is_short_small_and_cut_not_scrolled(name, scheme):
    """결과 화면이 첫 프레임이다 — 스크롤 중간 프레임 없이 컷으로 잇고 12초·1MB(커밋 훅 한도) 안."""
    path = IMAGES / name
    frames, total_ms, _palette = _gif_stats(path)
    assert total_ms <= 12_000, total_ms
    assert frames <= 12, frames
    assert path.stat().st_size <= 1024 * 1024


@pytest.mark.parametrize(("name", "scheme"), [("demo.gif", "light"), ("demo-dark.gif", "dark")])
def test_demo_gif_keeps_the_signal_colors(record_demo, name, scheme):
    """팔레트를 첫 프레임만으로 뽑으면 주의 노랑 #fcb51d 가 #e7b55f 로 떴다 — 신호색은 팔레트에 못 박는다."""
    _frames, _ms, palette = _gif_stats(IMAGES / name)
    entries = [tuple(palette[i : i + 3]) for i in range(0, len(palette), 3)]
    for hex_color in record_demo.SIGNAL_COLORS[scheme]:
        want = record_demo.rgb(hex_color)
        nearest = min(sum((a - b) ** 2 for a, b in zip(want, got, strict=True)) ** 0.5 for got in entries)
        assert nearest <= 6, (name, hex_color, nearest)


def test_demo_captions_carry_the_disclaimer_and_no_forbidden_words(record_demo):
    assert "투자권유" in record_demo.DISCLAIMER
    assert not find_outside_allowed(" ".join(text for _key, _ms, text in record_demo.SHOTS))
    assert sum(ms for _key, ms, _text in record_demo.SHOTS) <= 12_000


# ── 쓰지 않는 그림 ─────────────────────────────────────────────────────────────────────
def test_every_docs_image_is_referenced():
    """docs/images 의 파일마다 레포 어딘가(README·문서·스크립트)에서 이름이 나온다.

    옛 Streamlit 화면(hero·checkup·sector·trend.png)이 참조 0건으로 남아 있었다."""
    tracked = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.split("\0")
    texts = []
    for rel in tracked:
        if not rel.endswith(TEXT_SUFFIXES) or rel.startswith(("docs/images/", "_workspace/")):
            continue
        path = ROOT / rel
        if path.is_file():
            texts.append(path.read_text("utf-8", errors="ignore"))
    corpus = "\n".join(texts)
    orphans = [p.name for p in sorted(IMAGES.iterdir()) if p.is_file() and p.name not in corpus]
    assert not orphans, orphans
