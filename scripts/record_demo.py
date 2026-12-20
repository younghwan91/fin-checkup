# ruff: noqa: E501 — 자막·팔레트 표가 데이터다.
"""README 데모 GIF — 라이브 사이트를 playwright 로 장면마다 찍고, 자막 띠를 붙여 Pillow 로 잇는다.

    uv run python scripts/record_demo.py                 # docs/images/demo.gif · demo-dark.gif
    uv run python scripts/record_demo.py light           # 밝은 판만
    uv run python scripts/record_demo.py --base http://127.0.0.1:8000/   # 로컬 빌드로
    uv run python scripts/record_demo.py --reuse         # 저장해 둔 장면(--frames)으로 GIF 만 다시

스토리보드(11.6초, 9프레임) — 결과가 첫 프레임이다:
삼성전자 회사 쪽 맨 위(신호 개수) → 한눈에 보기 → 영업이익률 카드(계산식·경계값) → 동종업계 분포 → 5개년 표 →
머리글 검색창에 "KB금융" → KB금융 부채비율 ⊘(맞지 않는 지표는 색을 칠하지 않는다).
삼성전자는 사이트 예시 규칙(일반 업종 중 매출액 최대)으로 고른 회사, KB금융은 금융업 예시다.

- 뷰포트 680×420 CSS px 를 1.4배로 찍는다 — 680px 부터 5개년 표의 최근 연도 열이 잘리지 않고, README·모바일에서 글자가 크다.
- 장면 전환은 컷이다(스크롤 중간 프레임 없음).
- 팔레트를 모든 장면에서 뽑고 사이트 색(신호색·바탕)을 못 박는다 — 첫 프레임만으로 뽑으면 주의 노랑이 #e7b55f 로 떴다.
- 장면마다 아래 자막 띠: 무엇을 보고 있는지 + "측정값이며 투자권유가 아닙니다 · 출처: DART".
검사: tests/test_readme_images.py (12초·1MB 이하, 신호색 거리 6 이하).
"""

from __future__ import annotations

import argparse
import io
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "images"
LIVE = "https://younghwan91.github.io/fin-checkup/"
VIEW = (680, 420)
SCALE = 1.4
CAPTION_H = 58
MAX_BYTES = 1024 * 1024  # .pre-commit-config.yaml check-added-large-files --maxkb=1024
NAMES = {"light": "demo.gif", "dark": "demo-dark.gif"}

#: (장면, 머무는 ms, 자막)
SHOTS = [
    ("s1-result", 1200, "회사 이름 하나로, 지표 17개의 신호"),
    ("s2-glance", 1600, "지표마다 값과 신호"),
    ("s3-formula", 2000, "색마다 계산식·경계값"),
    ("s4-peers", 1500, "동종업계 분포 안에서의 자리"),
    ("s5-heatmap", 1600, "5개년 신호와 값"),
    ("s6-search-1", 180, "이름·종목코드·초성으로 검색"),
    ("s6-search-2", 180, "이름·종목코드·초성으로 검색"),
    ("s6-search-3", 940, "이름·종목코드·초성으로 검색"),
    ("s7-na", 2400, "맞지 않는 지표는 ⊘ — 색을 칠하지 않습니다"),
]
DISCLAIMER = "측정값이며 투자권유가 아닙니다 · 출처: DART"

#: 사이트 신호색(site.css, 밝은 / 어두운) — 정상·주의·위험·측정값·해당 없음 띠·모양 선.
SIGNAL_COLORS = {
    "light": ["#11a102", "#fcb51d", "#b93e41", "#8c8c88", "#b4b4ae", "#6e6e69"],
    "dark": ["#35b400", "#ffcb5f", "#eb6e6f", "#9a9a94", "#7c7c76", "#8a8a84"],
}
#: 팔레트에 못 박는 나머지 사이트 색 — 글자·바탕·테두리·신호 칩 바탕·링크, 그리고 자막 띠.
PINNED = {
    "light": ["#1b1b19", "#686863", "#e4e4e0", "#ffffff", "#f6f6f3", "#eaf6ea", "#fdf3df", "#fbeaea", "#f2f2f0",
              "#f5f5f3", "#1f5fae", "#2a78d6", "#d9d9d4", "#a6a6a0"],
    "dark": ["#ececea", "#a6a6a0", "#34342f", "#1c1c1a", "#131311", "#1b2b1b", "#2e2716", "#301c1c", "#232321",
             "#20201e", "#8ab8f0", "#3987e5", "#4a4a45", "#1b1b19", "#ffffff"],
}
CAPTION = {"bg": "#1b1b19", "line": "#34342f", "ink": "#ffffff", "muted": "#a6a6a0"}


def rgb(h: str) -> tuple[int, int, int]:
    return tuple(int(h[i : i + 2], 16) for i in (1, 3, 5))  # type: ignore[return-value]


def font(bold: bool, size: int) -> ImageFont.FreeTypeFont:
    """Noto Sans KR — 자막에 한글이 있어 한글 글꼴이 없으면 멈춘다(네모 글자로 GIF 를 만들지 않는다)."""
    style = "Bold" if bold else "Regular"
    candidates = [Path.home() / f".local/share/fonts/noto-kr/NotoSansKR-{style}.otf"]
    try:
        found = subprocess.run(
            ["fc-match", "-f", "%{file}", f"Noto Sans KR:style={style}"], capture_output=True, text=True, check=False
        ).stdout
        if "NotoSansKR" in found or "NotoSansCJK" in found:
            candidates.append(Path(found))
    except FileNotFoundError:
        pass
    for path in candidates:
        if path.is_file():
            return ImageFont.truetype(str(path), size)
    raise SystemExit("Noto Sans KR 글꼴을 못 찾았다 — 설치하거나 ~/.local/share/fonts/noto-kr/ 에 둘 것")


def record(base: str, scheme: str) -> dict[str, Image.Image]:
    from playwright.sync_api import sync_playwright

    shots: dict[str, Image.Image] = {}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(
            viewport={"width": VIEW[0], "height": VIEW[1]}, device_scale_factor=SCALE, color_scheme=scheme, locale="ko-KR"
        )
        page = ctx.new_page()
        page.set_default_timeout(20000)

        def snap(key: str) -> None:
            page.wait_for_timeout(150)
            shots[key] = Image.open(io.BytesIO(page.screenshot())).convert("RGB")

        def scroll_to(js_target: str, offset: int) -> None:
            y = page.evaluate(f"() => {{ const e = {js_target}; return e.getBoundingClientRect().top + window.scrollY - {offset}; }}")
            page.evaluate("y => window.scrollTo(0, y)", y)

        page.goto(base + "c/005930/", wait_until="networkidle")
        scroll_to("document.querySelector('.fc-summary')", -6)
        snap("s1-result")
        scroll_to("document.querySelector('#glance')", 10)
        snap("s2-glance")
        scroll_to("document.querySelector('#m-operating_margin')", 10)
        snap("s3-formula")
        # 같은 카드의 동종업계 분포(박스앤위스커 + 경계값 띠)
        scroll_to("[...document.querySelectorAll('#m-operating_margin *')].find(e => /동종업계/.test(e.textContent) && e.children.length <= 2)", 150)
        snap("s4-peers")
        scroll_to("document.querySelector('#trend')", 10)
        snap("s5-heatmap")
        page.evaluate("window.scrollTo(0, 0)")
        box = page.locator(".fc-search-input").first
        box.click()
        for i, chunk in enumerate(("K", "B", "금융"), start=1):
            box.press_sequentially(chunk)
            page.wait_for_timeout(350)
            if i == 3:
                page.locator(".fc-results a", has_text="KB금융").first.wait_for()
            snap(f"s6-search-{i}")
        page.locator(".fc-results a", has_text="KB금융").first.click()
        page.wait_for_load_state("networkidle")
        scroll_to("document.querySelector('#m-debt_ratio')", 10)
        snap("s7-na")
        browser.close()
    return shots


def caption(text: str, width: int) -> Image.Image:
    """자막 띠 — 왼쪽 자막, 오른쪽 면책 한 줄. 둘이 겹치면 자막 글자를 줄인다(면책은 지우지 않는다)."""
    bar = Image.new("RGB", (width, CAPTION_H), rgb(CAPTION["bg"]))
    d = ImageDraw.Draw(bar)
    d.line((0, 0, width, 0), fill=rgb(CAPTION["line"]), width=2)
    small = font(False, 16)
    right = d.textlength(DISCLAIMER, font=small)
    size = 26
    while size > 18 and 24 + d.textlength(text, font=font(True, size)) + 28 > width - 24 - right:
        size -= 1
    d.text((24, CAPTION_H // 2), text, font=font(True, size), fill=rgb(CAPTION["ink"]), anchor="lm")
    d.text((width - 24, CAPTION_H // 2), DISCLAIMER, font=small, fill=rgb(CAPTION["muted"]), anchor="rm")
    return bar


def compose(shot: Image.Image, text: str) -> Image.Image:
    frame = Image.new("RGB", (shot.width, shot.height + CAPTION_H))
    frame.paste(shot, (0, 0))
    frame.paste(caption(text, shot.width), (0, shot.height))
    return frame


def palette_image(frames: list[Image.Image], scheme: str, colors: int = 224) -> Image.Image:
    """모든 장면에서 색을 뽑고, 사이트 색은 그대로 못 박은 팔레트."""
    pinned = [rgb(h) for h in dict.fromkeys(SIGNAL_COLORS[scheme] + PINNED[scheme] + list(CAPTION.values()))]
    thumbs = [f.resize((f.width // 2, f.height // 2), Image.Resampling.BOX) for f in frames]
    sheet = Image.new("RGB", (thumbs[0].width, sum(t.height for t in thumbs)))
    y = 0
    for t in thumbs:
        sheet.paste(t, (0, y))
        y += t.height
    free = colors - len(pinned)
    base = sheet.quantize(colors=free, method=Image.Quantize.MEDIANCUT).getpalette()[: free * 3]
    flat = [c for color in pinned for c in color] + base
    pal = Image.new("P", (1, 1))
    pal.putpalette(flat + [0] * (768 - len(flat)))
    return pal


def save_gif(frames: list[Image.Image], durations: list[int], out: Path, scheme: str) -> int:
    pal = palette_image(frames, scheme)
    images = [f.quantize(palette=pal, dither=Image.Dither.NONE) for f in frames]
    # optimize=False — 켜면 Pillow 가 안 쓰인 색을 빼며 팔레트를 다시 짜서 못 박은 색 순서가 흐트러진다.
    images[0].save(out, save_all=True, append_images=images[1:], duration=durations, loop=0, optimize=False, disposal=1)
    return out.stat().st_size


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("schemes", nargs="*", choices=["light", "dark"], default=["light", "dark"])
    parser.add_argument("--base", default=LIVE, help="사이트 주소 (끝에 /)")
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--frames", type=Path, help="장면 PNG 를 저장할(--reuse 면 읽을) 폴더")
    parser.add_argument("--reuse", action="store_true", help="사이트를 다시 열지 않고 --frames 의 장면으로 GIF 만")
    args = parser.parse_args()
    if args.reuse and not args.frames:
        parser.error("--reuse 는 --frames 와 함께")
    durations = [ms for _key, ms, _text in SHOTS]
    for scheme in args.schemes:
        if args.reuse:
            shots = {key: Image.open(args.frames / f"{key}-{scheme}.png").convert("RGB") for key, *_ in SHOTS}
        else:
            shots = record(args.base, scheme)
            if args.frames:
                args.frames.mkdir(parents=True, exist_ok=True)
                for key, img in shots.items():
                    img.save(args.frames / f"{key}-{scheme}.png")
        frames = [compose(shots[key], text) for key, _ms, text in SHOTS]
        out = args.out / NAMES[scheme]
        size = save_gif(frames, durations, out, scheme)
        print(f"{out} — 프레임 {len(frames)} · {sum(durations) / 1000:.1f}초 · {frames[0].size} · {size / 1024:.0f}KB")
        if size > MAX_BYTES:
            raise SystemExit(f"{MAX_BYTES // 1024}KB 를 넘는다 — 장면을 줄일 것")


if __name__ == "__main__":
    main()
