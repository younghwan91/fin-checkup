# ruff: noqa: E501 — HTML·CSS 조각이 데이터다. 한 줄을 쪼개면 읽고 고치기 어렵다.
"""README 히어로 배너와 GitHub 소셜 미리보기 PNG 를 다시 그린다 (playwright 로 HTML 을 찍는다).

    uv run python scripts/brand_images.py          # docs/images/banner*.png · social-preview.png

- `banner.png` · `banner-dark.png` (1280×440, 둥근 모서리 밖은 투명) — README.md 맨 위 `<picture>`
- `banner-en.png` · `banner-en-dark.png` — README.en.md
- `social-preview.png` (1280×640) — 저장소 Settings → General → Social preview 에 오너가 올린다(API 로는 못 올린다)

두 그림 모두 말 대신 측정 한 장을 싣는다: 삼성전자(사이트 예시 규칙 — 일반 업종 중 매출액 최대) 영업이익률의 값·신호·
계산식·경계값과 경계값 눈금자. 숫자는 손으로 적지 않고 MCP 픽스처(`tests/fixtures/mcp/api_c_005930.json`, 라이브
/api/c/005930.json 스냅샷)에서 읽는다 — 픽스처를 새로 뜨면 이 스크립트를 다시 돌린다(`tests/test_readme_images.py` 가
README 예시 줄과 같은 값인지 본다). 순위·종합 점수는 넣지 않는다.

마크는 `fin_checkup.brand`, 글자는 Noto Sans KR(없으면 시스템 고딕).
모든 그림에 출처와 "측정값이며 투자권유가 아닙니다" 를 싣는다(docs/REGULATORY.md).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from fin_checkup import brand

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "images"
SITE = "younghwan91.github.io/fin-checkup"
FIXTURE = ROOT / "tests" / "fixtures" / "mcp" / "api_c_005930.json"


def _example() -> tuple[int, dict]:
    data = json.loads(FIXTURE.read_text("utf-8"))
    opm = next(m for m in data["metrics"] if m["key"] == "operating_margin")
    return data["fiscal_year"], opm


YEAR, OPM = _example()


def pct(v: float) -> str:
    return f"{v:g}%"


TEXT = {
    "ko": {
        "tagline": "재무제표 신호등",
        "headline": "상장사 재무제표를 신호등으로.<br>색마다 계산식과 경계값을 붙였습니다.",
        "legend": ("정상", "주의", "위험", "측정값", "해당 없음", "데이터 없음"),
        "legend_title": "지표 17개 · 신호는 모양과 글자로도",
        "foot": "출처: DART · 측정값이며 투자권유가 아닙니다 · 설치·가입 없음",
        "company": "삼성전자",
        "year": f"{YEAR} 사업연도",
        "ex": "예시",
        "metric": OPM["label"],
        "formula_label": "계산식",
        "threshold_label": "경계값",
        "formula": OPM["formula"],
        "threshold": OPM["threshold_text"],
        "tags": ("MCP 서버", "CLI", "사이트", "MIT"),
    },
    "en": {
        "tagline": "financial-statement traffic light",
        "headline": "Korean listed companies' financials as a traffic light. "
        "Every color comes with its formula and thresholds.",
        "legend": ("Normal", "Caution", "Risk", "Measured", "N/A", "No data"),
        "legend_title": "17 metrics · shape + word, not color alone",
        "foot": "Source: DART · Measurements, not investment advice · No install, no sign-up",
        "company": "Samsung Electronics",
        "year": f"FY{YEAR}",
        "ex": "Example",
        "metric": "Operating margin",
        "formula_label": "Formula",
        "threshold_label": "Thresholds",
        "formula": "operating income ÷ revenue × 100",
        "threshold": f"normal {pct(OPM['thresholds']['good'])}+ · caution {pct(OPM['thresholds']['warn'])}+ · risk below {pct(OPM['thresholds']['warn'])}",
        "tags": ("MCP server", "CLI", "Website", "MIT"),
    },
}
MARKS = ("green", "yellow", "red", "neutral", "not_applicable", "unknown")

# 사이트(site.css) 와 같은 색 — 밝은 / 어두운. tint 는 신호 칩 바탕.
COLORS = {
    "light": dict(
        bg="#f7f7f5", surface="#ffffff", border="#e4e4e0", border2="#cfcfc8", ink="#1b1b19", muted="#686863",
        green="#11a102", yellow="#fcb51d", red="#b93e41", neutral="#8c8c88", unknown="#6e6e69", tgreen="#eaf6ea",
        shadow="0 2px 4px rgba(27,27,25,.04), 0 8px 20px rgba(27,27,25,.05)",
    ),
    "dark": dict(
        bg="#141413", surface="#1c1c1a", border="#34342f", border2="#484842", ink="#ececea", muted="#a6a6a0",
        green="#35b400", yellow="#ffcb5f", red="#eb6e6f", neutral="#9a9a94", unknown="#8a8a84", tgreen="#1b2b1b",
        shadow="0 2px 4px rgba(0,0,0,.3), 0 8px 20px rgba(0,0,0,.25)",
    ),
}

# 사이트 .fc-mark 와 같은 여섯 모양 — 1em 크기 인라인 SVG. 색만으로 말하지 않는다.
SHAPES = {
    "green": '<circle cx="8" cy="8" r="7.2" fill="var(--green)"/>',
    "yellow": '<polygon points="8,0.9 15.6,14.4 0.4,14.4" fill="var(--yellow)"/>',
    "red": '<rect x="1.3" y="1.3" width="13.4" height="13.4" rx="1.8" fill="var(--red)"/>',
    "neutral": '<rect x="0.5" y="5" width="15" height="6" rx="2.2" fill="var(--neutral)"/>',
    "not_applicable": '<circle cx="8" cy="8" r="6.1" fill="none" stroke="var(--unknown)" stroke-width="2.1"/><line x1="3.7" y1="12.3" x2="12.3" y2="3.7" stroke="var(--unknown)" stroke-width="2.1"/>',
    "unknown": '<circle cx="8" cy="8" r="6.1" fill="none" stroke="var(--unknown)" stroke-width="2.1" stroke-dasharray="2.3 1.53"/>',
}


def _vars(c: dict[str, str]) -> str:
    return ":root{" + "".join(f"--{k}:{v};" for k, v in c.items()) + "}"


CSS = """
*{box-sizing:border-box;margin:0;padding:0}
html,body{background:var(--bg)}
body{color:var(--ink);font-family:"Noto Sans KR","Apple SD Gothic Neo","Malgun Gothic",system-ui,sans-serif;word-break:keep-all;-webkit-font-smoothing:antialiased}
.frame{position:relative;overflow:hidden;background:var(--bg)}
.lockup{display:flex;align-items:center;gap:.34em}
.lockup svg{flex:none;height:1.5em;width:auto;display:block}
.lockup .name{font-weight:700;letter-spacing:-.012em;line-height:1}
.lockup .tag{font-size:.43em;color:var(--muted);margin-top:.36em;line-height:1}
.s{display:inline-block;width:1em;height:1em;vertical-align:-.13em;flex:none}
.chip{display:inline-flex;align-items:center;gap:.34em;background:var(--tgreen);border:1.5px solid var(--border);border-radius:999px;padding:.14em .72em .14em .6em;font-weight:400;line-height:1.35;white-space:nowrap}
.num{font-variant-numeric:tabular-nums}
.tags{display:flex;gap:10px}
.tags span{color:var(--muted);border:1.5px solid var(--border2);border-radius:999px;padding:.2em .8em;background:var(--surface);line-height:1.3;white-space:nowrap}
/* 경계값 눈금자 — 사이트 지표 카드의 '아래 색 띠' 를 키운 것. 선형 축, 경계값 둘이 25%·50% 지점.
   값(경계값·이 회사)은 띠 위에, 구간 이름(모양+글자)은 띠 아래에 둔다. */
.ruler{position:relative}
.ruler .above{position:relative;height:1.55em}
.ruler .above span{position:absolute;bottom:.38em;transform:translateX(-50%);white-space:nowrap;line-height:1}
.ruler .above .t{color:var(--muted)}
.ruler .above .t::after{content:"";position:absolute;left:50%;top:calc(100% + .1em);width:2px;height:.3em;background:var(--border2);transform:translateX(-50%)}
.ruler .above .me{font-weight:700}
.ruler .bar{position:relative;display:flex;gap:4px;height:1em}
.ruler .bar i{display:block;height:100%}
.ruler .bar .b1{background:var(--red);flex:0 0 calc(25% - 2px);border-radius:999px 0 0 999px}
.ruler .bar .b2{background:var(--yellow);flex:0 0 calc(25% - 4px)}
.ruler .bar .b3{background:var(--green);flex:1;border-radius:0 999px 999px 0}
.ruler .bar .dot{position:absolute;left:var(--pos);top:50%;width:1.56em;height:1.56em;border-radius:50%;background:var(--ink);border:.27em solid var(--surface);transform:translate(-50%,-50%)}
.ruler .below{position:relative;height:1.4em;margin-top:.5em}
.ruler .below span{position:absolute;top:0;transform:translateX(-50%);white-space:nowrap;line-height:1.3}
.defs{display:grid;grid-template-columns:auto 1fr;column-gap:1em;row-gap:.12em;line-height:1.42}
.defs dt{font-weight:400;color:var(--muted);white-space:nowrap}
.who{color:var(--muted);line-height:1.3;white-space:nowrap}
.who b{color:var(--ink);font-weight:700}
"""


def _page(theme: str, css: str, body: str) -> str:
    return f'<!doctype html><html lang="ko"><head><meta charset="utf-8"><style>{_vars(COLORS[theme])}{CSS}{css}</style></head><body>{body}</body></html>'


def _mark(theme: str) -> str:
    svg = brand.mark_svg(theme).strip()
    return svg.replace('viewBox="0 0 64 64"', f'viewBox="{brand.TIGHT_VIEWBOX}"')


def _lockup(theme: str, lang: str) -> str:
    return f'<div class="lockup">{_mark(theme)}<div><div class="name">fin-checkup</div><div class="tag">{TEXT[lang]["tagline"]}</div></div></div>'


def _shape(key: str) -> str:
    return f'<svg class="s" viewBox="0 0 16 16" aria-hidden="true">{SHAPES[key]}</svg>'


def _chip(lang: str) -> str:
    """이 예시의 신호 칩 — 픽스처의 신호를 그대로(초록이 아니면 그림을 다시 설계해야 하므로 멈춘다)."""
    if OPM["signal"]["key"] != "green":
        raise SystemExit(f"예시 신호가 {OPM['signal']['key']} 로 바뀌었다 — 눈금자·칩 색을 다시 볼 것")
    return f'<span class="chip">{_shape("green")}{TEXT[lang]["legend"][0]}</span>'


def ruler_pos(th: dict, value: float) -> float:
    """경계값 둘을 25%·50% 지점에 두는 선형 축에서 value 의 위치(%). 축 밖이면 끝에 붙인다."""
    warn, good = th["warn"], th["good"]
    lo, hi = warn - (good - warn), good + 2 * (good - warn)
    return round(min(max((value - lo) / (hi - lo) * 100, 2), 98), 2)


def _ruler(lang: str, *, label: bool = True) -> str:
    """영업이익률 눈금자. label=False 면 점 위에 값을 다시 적지 않는다(바로 옆에 큰 숫자가 있을 때)."""
    th = OPM["thresholds"]
    pos = ruler_pos(th, OPM["value"])
    names = TEXT[lang]["legend"]
    me = f'<span class="me" style="left:{pos}%">{OPM["value_text"]}</span>' if label else ""
    return (
        f'<div class="ruler num" style="--pos:{pos}%">'
        f'<div class="above"><span class="t" style="left:25%">{pct(th["warn"])}</span><span class="t" style="left:50%">{pct(th["good"])}</span>{me}</div>'
        f'<div class="bar"><i class="b1"></i><i class="b2"></i><i class="b3"></i><b class="dot"></b></div>'
        f'<div class="below"><span style="left:12.5%">{_shape("red")} {names[2]}</span>'
        f'<span style="left:37.5%">{_shape("yellow")} {names[1]}</span>'
        f'<span style="left:75%">{_shape("green")} {names[0]}</span></div></div>'
    )


def _who(lang: str) -> str:
    t = TEXT[lang]
    return f'<div class="who">{t["ex"]} · <b>{t["company"]}</b> · {t["year"]}</div>'


def _defs(lang: str) -> str:
    t = TEXT[lang]
    return f'<dl class="defs"><dt>{t["formula_label"]}</dt><dd>{t["formula"]}</dd><dt>{t["threshold_label"]}</dt><dd>{t["threshold"]}</dd></dl>'


def _legend(lang: str) -> str:
    t = TEXT[lang]
    items = "".join(f"<li>{_shape(key)}{label}</li>" for key, label in zip(MARKS, t["legend"], strict=True))
    return f'<div class="legend"><span class="lt">{t["legend_title"]}</span><ul>{items}</ul></div>'


def banner_html(lang: str, theme: str) -> str:
    """README 히어로(1280×440) — 왼쪽 로고·두 줄 문구, 오른쪽 측정 카드 한 장, 아래 여섯 모양 범례·출처·면책."""
    t = TEXT[lang]
    ko = lang == "ko"
    css = f"""
html,body{{background:transparent}}
.frame{{width:1280px;height:440px;padding:36px 60px 0;border-radius:26px;border:2px solid var(--border)}}
.main{{display:flex;justify-content:space-between;gap:44px;height:292px}}
.left{{flex:1;min-width:0;display:flex;flex-direction:column;justify-content:center;gap:{28 if ko else 24}px;padding-bottom:4px}}
.lockup{{font-size:58px}}
.headline{{font-size:{30 if ko else 25}px;line-height:1.46;letter-spacing:-.01em;{"" if ko else "text-wrap:balance;max-width:540px;"}}}
.mcard{{flex:none;width:{576 if ko else 590}px;height:292px;background:var(--surface);border:1.5px solid var(--border);border-left:9px solid var(--green);border-radius:22px;padding:20px 30px 20px 28px;display:flex;flex-direction:column;justify-content:space-between;box-shadow:var(--shadow)}}
.mcard .hd{{display:flex;align-items:center;justify-content:space-between;gap:12px}}
.mcard .who,.mcard .chip{{font-size:20px}}
.mcard .row{{display:flex;align-items:baseline;justify-content:space-between;gap:16px}}
.mcard .nm{{font-size:{34 if ko else 30}px;font-weight:700;line-height:1.2;white-space:nowrap}}
.mcard .val{{font-size:66px;font-weight:700;letter-spacing:-.035em;line-height:1;white-space:nowrap}}
.ruler{{font-size:19px}}
.defs{{font-size:{19.5 if ko else 18.5}px}}
.legend{{position:absolute;left:60px;right:60px;top:350px;border-top:1.5px solid var(--border);padding-top:13px;display:flex;align-items:center;justify-content:space-between;font-size:{21 if ko else 20}px;white-space:nowrap}}
.legend .lt{{color:var(--muted)}}
.legend ul{{list-style:none;display:flex;gap:{26 if ko else 22}px}}
.legend li{{display:flex;align-items:center;gap:8px}}
.foot{{position:absolute;left:60px;right:60px;bottom:18px;font-size:19px;color:var(--muted);line-height:1.3;white-space:nowrap}}
"""
    body = f"""<div class="frame">
<div class="main">
  <div class="left">{_lockup(theme, lang)}<p class="headline">{t["headline"]}</p></div>
  <div class="mcard">
    <div class="hd">{_who(lang)}{_chip(lang)}</div>
    <div class="row"><div class="nm">{t["metric"]}</div><div class="val num">{OPM["value_text"]}</div></div>
    {_ruler(lang, label=False)}
    {_defs(lang)}
  </div>
</div>
{_legend(lang)}
<p class="foot">{t["foot"]}</p>
</div>"""
    return _page(theme, css, body)


def readme_pitch(readme: str) -> str:
    """README 제목(# fin-checkup) 아래 첫 굵은 줄 — 소셜 미리보기는 이 한 줄 소개를 그대로 싣는다."""
    m = re.search(r"^# fin-checkup\s*$.*?^\*\*(.+?)\*\*\s*$", readme, re.M | re.S)
    if not m:
        raise SystemExit("README 제목 아래 굵은 한 줄 소개를 못 찾았다")
    return m.group(1)


def social_html() -> str:
    """소셜 미리보기(1280×640) — 로고·꼬리표, README 한 줄 소개(한·영), 측정 띠 한 장(값 + 눈금자 + 계산식·경계값)."""
    t = TEXT["ko"]
    ko = readme_pitch((ROOT / "README.md").read_text("utf-8"))
    en = readme_pitch((ROOT / "README.en.md").read_text("utf-8"))
    tags = "".join(f"<span>{tag}</span>" for tag in t["tags"])
    css = """
.frame{width:1280px;height:640px;padding:44px 64px 0}
.top{display:flex;align-items:center;justify-content:space-between;height:80px}
.lockup{font-size:54px}
.tags span{font-size:21px}
h1{font-size:48px;line-height:1.25;font-weight:700;letter-spacing:-.022em;margin-top:26px;white-space:nowrap}
.sub{font-size:25px;color:var(--muted);margin-top:8px;line-height:1.4;white-space:nowrap}
.strip{position:absolute;left:64px;right:64px;bottom:88px;height:256px;background:var(--surface);border:1.5px solid var(--border);border-left:9px solid var(--green);border-radius:22px;display:flex;align-items:stretch;padding:26px 44px 24px 34px;gap:52px;box-shadow:var(--shadow)}
.l{flex:none;display:flex;flex-direction:column;justify-content:space-between}
.who{font-size:24px}
.nm{font-size:36px;font-weight:700;display:flex;align-items:center;gap:14px;line-height:1.2;white-space:nowrap}
.nm .chip{font-size:23px}
.val{font-size:92px;font-weight:700;letter-spacing:-.035em;line-height:.96}
.r{flex:1;min-width:0;display:flex;flex-direction:column;justify-content:space-between;padding:2px 0}
.ruler{font-size:23px}
.defs{font-size:22px}
.foot{position:absolute;left:64px;right:64px;bottom:32px;display:flex;justify-content:space-between;font-size:23px;color:var(--muted);line-height:1.3;white-space:nowrap}
.foot b{color:var(--ink);font-weight:400}
"""
    body = f"""<div class="frame">
<div class="top">{_lockup("light", "ko")}<div class="tags">{tags}</div></div>
<h1>{ko}</h1>
<p class="sub">{en}</p>
<div class="strip">
  <div class="l">{_who("ko")}<div class="nm"><span>{t["metric"]}</span>{_chip("ko")}</div><div class="val num">{OPM["value_text"]}</div></div>
  <div class="r">{_ruler("ko")}{_defs("ko")}</div>
</div>
<p class="foot"><span>{t["foot"]}</span><b>{SITE}</b></p>
</div>"""
    return _page("light", css, body)


#: 그림 밖으로 나간 요소 — 글자가 길어져(README 한 줄 소개를 바꾸는 등) 잘리면 그리지 않고 멈춘다.
OVERFLOW_JS = """() => {
  const f = document.querySelector('.frame').getBoundingClientRect();
  const bad = [];
  for (const e of document.querySelectorAll('.frame *')) {
    const r = e.getBoundingClientRect();
    if (!r.width || !r.height) continue;
    if (r.right > f.right + 0.5 || r.bottom > f.bottom + 0.5 || r.left < f.left - 0.5 || r.top < f.top - 0.5)
      bad.push(e.tagName + '.' + (e.className.baseVal ?? e.className));
  }
  for (const c of document.querySelectorAll('.mcard,.strip')) {
    const cr = c.getBoundingClientRect();
    for (const e of c.querySelectorAll('*')) {
      const r = e.getBoundingClientRect();
      if (r.width && (r.right > cr.right + 0.5 || r.bottom > cr.bottom + 0.5)) bad.push('card>' + e.tagName + '.' + (e.className.baseVal ?? e.className));
    }
  }
  return [...new Set(bad)].slice(0, 10);
}"""


def render(pages: dict[str, tuple[str, int, int, bool]], out: Path) -> None:
    from playwright.sync_api import sync_playwright

    problems = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for name, (html, width, height, transparent) in pages.items():
            page = browser.new_page(viewport={"width": width, "height": height})
            page.set_content(html)
            page.evaluate("document.fonts.ready")
            if over := page.evaluate(OVERFLOW_JS):
                problems.append(f"{name}: {over}")
                page.close()
                continue
            page.screenshot(
                path=str(out / name), clip={"x": 0, "y": 0, "width": width, "height": height}, omit_background=transparent
            )
            page.close()
        browser.close()
    if problems:
        sys.exit("그림 밖으로 넘친 요소 — 글자 크기나 문구를 줄일 것:\n" + "\n".join(problems))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    pages = {
        "banner.png": (banner_html("ko", "light"), 1280, 440, True),
        "banner-dark.png": (banner_html("ko", "dark"), 1280, 440, True),
        "banner-en.png": (banner_html("en", "light"), 1280, 440, True),
        "banner-en-dark.png": (banner_html("en", "dark"), 1280, 440, True),
        "social-preview.png": (social_html(), 1280, 640, False),
    }
    render(pages, args.out)
    for name in pages:
        print(args.out / name)


if __name__ == "__main__":
    main()
