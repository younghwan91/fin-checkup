"""사이트 글은 합니다체 — 지표 해설 `/m/`·읽는 법 `/learn/` 에 해요체 어미가 섞이지 않는다.

2026-12-21: `/m/<key>/` 의 경계값 근거 문장을 `metrics/basis.py`(합니다체)로 바꾼 뒤, 같은 페이지의
정의·왜 보나요·주의점은 해요체("…예요", "…해요")라 한 페이지 안에서 말투가 갈렸다. 사이트 독자용 글은
합니다체 하나로 쓴다. 렌더된 페이지와 그 페이지를 만드는 원천 문장(해설 데이터·템플릿)을 둘 다 본다 —
원천만 보면 템플릿에 손으로 쓴 문장이, 페이지만 보면 시드에 안 나오는 업종·규칙 문장이 빠진다.

해요체로 남는 것: '왜 이 색' 문장(`explain.why_color`)은 회사 카드 그림·MCP 응답과 같은 해요체 한 벌이다.
그 문장에 끼워 넣는 해설 조각은 `SpecialRule.fact`·`SectorCaveat.fact` 에 따로 두고, 여기서는 뺀다
(그쪽 말투는 `tests/test_explain_why.py`·`tests/test_site_cards.py` 가 본다).
"""

from __future__ import annotations

import dataclasses
import html
import re
from collections.abc import Iterable, Iterator
from datetime import date
from enum import Enum
from pathlib import Path

import pytest
from hub_seed import seed_site_cache
from site_text import haeyo_endings

from fin_checkup.explain import disclosures, glossary, metrics, redflags, sector_reading, worked
from fin_checkup.explain.metrics import explainers, threshold_text
from fin_checkup.metrics.sector import Sector
from fin_checkup.site import examples
from fin_checkup.site.build import build_site
from fin_checkup.site.pages import learn
from fin_checkup.storage import Cache

TEMPLATES = Path(__file__).resolve().parents[1] / "src" / "fin_checkup" / "site" / "templates"
#: 해요체 한 벌로 두는 '왜 이 색' 조각 — 위 모듈 설명.
WHY_VOICE_FIELDS = frozenset({"fact"})


@pytest.fixture(scope="module")
async def out(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("register")
    with Cache(tmp / "site.duckdb") as cache:
        seed_site_cache(cache)
        target = tmp / "out"
        await build_site(cache, target, 2024, built_on=date(2026, 12, 21))
    return target


def visible(path: Path) -> str:
    """페이지 <body> 의 보이는 글 — 태그·스크립트를 걷어 낸다."""
    text = html.unescape(path.read_text(encoding="utf-8")).split("<body", 1)[1]
    text = re.sub(r"<script\b.*?</script>", " ", text, flags=re.S)
    return re.sub(r"<[^>]+>", " ", text)


def site_pages(out: Path) -> list[Path]:
    pages = sorted((out / "m").rglob("index.html")) + sorted((out / "learn").rglob("index.html"))
    return pages


async def test_metric_and_learn_pages_are_written_in_hamnida_style(out):
    pages = site_pages(out)
    rels = {p.relative_to(out).parent.as_posix() for p in pages}
    assert {"m", "m/roe", "learn", "learn/first-read", "learn/glossary", "learn/sectors"} <= rels, rels
    assert len([r for r in rels if r.startswith("m/")]) == len(explainers())
    found = {p.relative_to(out).as_posix(): hits for p in pages if (hits := haeyo_endings(visible(p)))}
    assert not found, found


def _strings(obj: object) -> Iterator[str]:
    """dataclass·튜플·dict 안의 문자열 — '왜 이 색' 해요체 필드(`fact`)는 건너뛴다."""
    if isinstance(obj, Enum):
        return
    if isinstance(obj, str):
        yield obj
    elif dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        for f in dataclasses.fields(obj):
            if f.name not in WHY_VOICE_FIELDS:
                yield from _strings(getattr(obj, f.name))
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from _strings(k)
            yield from _strings(v)
    elif isinstance(obj, Iterable):
        for item in obj:
            yield from _strings(item)


def _module_strings(module) -> Iterator[tuple[str, str]]:
    for name, value in sorted(vars(module).items()):
        if name.startswith("__") or callable(value) or isinstance(value, type):
            continue
        for text in _strings(value):
            yield f"{module.__name__}:{name}", text


SOURCES = (metrics, glossary, redflags, disclosures, sector_reading, worked, learn, examples)


def test_source_strings_of_those_pages_are_hamnida_style():
    found = [
        (where, hits) for m in SOURCES for where, text in _module_strings(m) if (hits := haeyo_endings(text))
    ]
    found += [
        (f"threshold_text({e.key}, {s.name})", hits)
        for e in explainers()
        for s in Sector
        if (hits := haeyo_endings(threshold_text(e.key, s)))
    ]
    found += [(f"red flag {f.key}", hits) for f in redflags.red_flag_explainers()
              for hits in (haeyo_endings(f.title + f.detection),) if hits]
    assert not found, found


def test_the_why_voice_pieces_stay_haeyo():
    """`fact` 는 '왜 이 색' 문장 안에 들어간다 — 그 문장(카드·MCP)이 해요체라
    여기만 바꾸면 한 문장에서 말투가 갈린다."""
    for e in explainers():
        for rule in e.special_rules:
            assert haeyo_endings(rule.fact) and "니다" not in rule.fact, rule.fact
            assert not haeyo_endings(rule.when), rule.when
        for caveat in e.sector_caveats:
            assert haeyo_endings(caveat.fact) and "니다" not in caveat.fact, caveat.fact
            assert not haeyo_endings(caveat.why), caveat.why


@pytest.mark.parametrize("template", sorted(p.relative_to(TEMPLATES).as_posix() for p in (
    *TEMPLATES.glob("learn/*.html"), *TEMPLATES.glob("metric/*.html"))))
def test_templates_of_those_pages_are_hamnida_style(template):
    text = (TEMPLATES / template).read_text(encoding="utf-8")
    text = re.sub(r"\{#.*?#\}", " ", text, flags=re.S)
    assert not haeyo_endings(text), haeyo_endings(text)
