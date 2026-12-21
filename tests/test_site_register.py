"""독자용 글은 합니다체 — 지표 해설 `/m/`·읽는 법 `/learn/`·회사 페이지·'왜 이 색' 문장·공유 카드에
해요체 어미가 섞이지 않는다.

2026-12-21: `/m/<key>/` 의 경계값 근거 문장을 `metrics/basis.py`(합니다체)로 바꾼 뒤, 같은 페이지의
정의·왜 보나요·주의점은 해요체("…예요", "…해요")라 한 페이지 안에서 말투가 갈렸다. 사이트 독자용 글은
합니다체 하나로 쓴다. 렌더된 페이지와 그 페이지를 만드는 원천 문장(해설 데이터·템플릿)을 둘 다 본다 —
원천만 보면 템플릿에 손으로 쓴 문장이, 페이지만 보면 시드에 안 나오는 업종·규칙 문장이 빠진다.

같은 날 두 번째 정리: '왜 이 색' 문장(`explain.why_color`)과 그 조각(`SpecialRule.fact`), 공유 카드·카드뉴스
글자도 합니다체로 바꿨다. 해요체로 남겨 두면 회사 페이지 한 장 안에서 해설(합니다체)과 '왜 이 색'(해요체)이
갈리고, MCP 응답도 두 말투가 섞였다. `SectorCaveat` 의 해요체 쌍둥이 필드(`fact`)는 지웠다 —
`why` 하나를 쓴다.

권유형 '…세요.' 허용(`site_text.HAEYO`)이 필요한 곳은 셋뿐이다: `/m/` 주의점('…견주세요.'), '왜 이 색'의
'…자체를 보세요.'·'…확인해 주세요.', 회사 페이지의 '…참고하세요.'. 공유 카드 원천에는 권유가 없어 엄하게 본다.
"""

from __future__ import annotations

import ast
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

from fin_checkup.explain import disclosures, glossary, metrics, redflags, sector_reading, why, worked
from fin_checkup.explain.metrics import SectorCaveat, explainers, get_explainer, threshold_text
from fin_checkup.explain.why import BASIS_SENTENCES, why_color
from fin_checkup.metrics import basis
from fin_checkup.metrics.engine import (
    METRIC_DEFS,
    MISSING_ACCOUNT_NOTE,
    NO_PRIOR_YEAR_NOTE,
    Metric,
    MetricDef,
)
from fin_checkup.metrics.peers import PeerStat, SelfDelta
from fin_checkup.metrics.sector import Sector
from fin_checkup.metrics.signals import Signal
from fin_checkup.metrics.units import UNIT_SUSPECT_MARKER
from fin_checkup.site import examples
from fin_checkup.site.build import build_site
from fin_checkup.site.images import cards, market, og
from fin_checkup.site.pages import learn
from fin_checkup.storage import Cache

SRC = Path(__file__).resolve().parents[1] / "src" / "fin_checkup"
TEMPLATES = SRC / "site" / "templates"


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


def company_pages(out: Path) -> list[Path]:
    return sorted((out / "c").glob("*/index.html"))


async def test_metric_and_learn_pages_are_written_in_hamnida_style(out):
    pages = site_pages(out)
    rels = {p.relative_to(out).parent.as_posix() for p in pages}
    assert {"m", "m/roe", "learn", "learn/first-read", "learn/glossary", "learn/sectors"} <= rels, rels
    assert len([r for r in rels if r.startswith("m/")]) == len(explainers())
    found = {p.relative_to(out).as_posix(): hits for p in pages if (hits := haeyo_endings(visible(p)))}
    assert not found, found


async def test_company_pages_are_written_in_hamnida_style(out):
    """회사 페이지 — '왜 이 색' 문장(`why_color`)·질문 보드·업종 안내가 한 장에 같이 실린다."""
    pages = company_pages(out)
    assert {p.parent.name for p in pages} >= {"005930", "105560", "028300"}, pages
    found = {p.relative_to(out).as_posix(): hits for p in pages if (hits := haeyo_endings(visible(p)))}
    assert not found, found


def _strings(obj: object) -> Iterator[str]:
    """dataclass·튜플·dict 안의 문자열."""
    if isinstance(obj, Enum):
        return
    if isinstance(obj, str):
        yield obj
    elif dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        for f in dataclasses.fields(obj):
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


SOURCES = (metrics, glossary, redflags, disclosures, sector_reading, worked, why, learn, examples)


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


def test_the_why_pieces_are_hamnida_and_the_caveat_has_one_reason():
    """`SpecialRule.fact` 는 '왜 이 색' 문장 안에 들어간다 — 앞 문장(…정상입니다)과 같은 합니다체.
    ⊘ 의 까닭은 `SectorCaveat.why` 하나다 — 해설 페이지와 '왜 이 색' 이 같은 문장을 쓴다."""
    assert [f.name for f in dataclasses.fields(SectorCaveat)] == ["sector", "why", "instead"]
    for e in explainers():
        for rule in e.special_rules:
            assert "니다" in rule.fact and not haeyo_endings(rule.fact), rule.fact
        for caveat in e.sector_caveats:
            assert caveat.why.endswith("니다."), caveat.why


#: 공유 카드·카드뉴스 글자를 만드는 원천 — 모듈 안 문자열 상수뿐 아니라 함수 속 f-string 까지 본다.
CARD_SOURCES = (cards, market, og, basis)


def _literals(module) -> Iterator[tuple[str, str]]:
    """모듈 파일의 문자열 조각(docstring 은 뺀다) — 함수 안에서 만드는 카드 문장도 원천에서 잡는다."""
    path = Path(module.__file__)
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docs = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        and node.body
        and isinstance(node.body[0], ast.Expr)
        and isinstance(node.body[0].value, ast.Constant)
    }
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs:
            yield f"{path.relative_to(SRC).as_posix()}:{node.lineno}", node.value


@pytest.mark.parametrize("module", CARD_SOURCES, ids=lambda m: m.__name__)
def test_share_card_text_sources_are_hamnida_style(module):
    """카드 글자는 그림이라 렌더된 HTML 검사에 걸리지 않는다. 권유 문장이 없어 '…세요.' 도 허용하지 않는다."""
    found = [
        (where, hits)
        for where, text in _literals(module)
        if (hits := haeyo_endings(text, allow_please=False))
    ]
    assert not found, found
    assert basis.THRESHOLD_BASIS_SHORT_KO.endswith("니다."), basis.THRESHOLD_BASIS_SHORT_KO


def _metric(spec: MetricDef, signal: Signal, value: float | None, note: str = "", **kw) -> Metric:
    return Metric(
        spec.key, spec.label, spec.category, value, spec.unit, signal, spec.description, spec.formula,
        note=note, **kw,
    )


def _why_samples() -> Iterator[tuple[str, str]]:
    """'왜 이 색' 문장이 갈 수 있는 길마다 하나씩 — 경계 구간·⚪·⊘(업종·규칙)·⚫(각 사유)·규칙·근거 비고."""
    peer = PeerStat("operating_margin", median=3.1, sample_size=34, unit="%", q1=1.0, q3=6.0, value=15.0)
    for spec in METRIC_DEFS:
        e = get_explainer(spec.key)
        for sector in Sector:
            band = spec.band_for(sector)
            if band is None:
                yield f"{spec.key} ⚪", why_color(_metric(spec, Signal.NEUTRAL, 1.0), sector=sector)
                continue
            for value in (-1e9, -1.0, 0.0, 0.5, 1.0, 5.0, 10.0, 50.0, 150.0, 1e9):
                m = _metric(spec, band.evaluate(value), value, band=band)
                delta = SelfDelta(
                    spec.key, previous=1.0, current=value, higher_is_better=True, unit=spec.unit
                )
                yield f"{spec.key} {sector.name} {value}", why_color(m, peer, delta, sector=sector)
        for caveat in e.sector_caveats:
            m = _metric(spec, Signal.NOT_APPLICABLE, None, f"{caveat.sector.label}에는 적용하지 않는다")
            yield f"{spec.key} ⊘ {caveat.sector.name}", why_color(m)
        for rule in e.special_rules:
            value = 1.0 if rule.signal is Signal.NEUTRAL else None
            m = _metric(spec, rule.signal, value, rule.note_marker or "규칙", proxy=value is not None)
            yield f"{spec.key} rule {rule.signal.name}", why_color(m)
        for note in (MISSING_ACCOUNT_NOTE, NO_PRIOR_YEAR_NOTE, "", f"{UNIT_SUSPECT_MARKER} 메모"):
            yield f"{spec.key} ⚫ {note!r}", why_color(_metric(spec, Signal.UNKNOWN, None, note))
    spec = next(d for d in METRIC_DEFS if d.key == "interest_coverage")
    for note in BASIS_SENTENCES:
        for signal, band in ((Signal.NEUTRAL, None), (Signal.GREEN, spec.band_for(Sector.GENERAL))):
            yield f"basis {note[:10]} {signal.name}", why_color(_metric(spec, signal, 99.0, note, band=band))


def test_why_color_sentences_are_hamnida_style():
    """회사 페이지·카드뉴스·MCP 가 같은 문장을 쓴다 — 시드에 안 나오는 업종·규칙·사유 길까지 만들어 본다.
    권유형은 '…자체를 보세요.'(⊘ 규칙)·'…확인해 주세요.'(금액 단위 의심) 두 곳이 쓴다."""
    samples = list(_why_samples())
    assert len(samples) > 500
    found = [(where, hits) for where, text in samples if (hits := haeyo_endings(text))]
    assert not found, found[:10]
    assert all("니다" in text for _where, text in samples), [s for s in samples if "니다" not in s[1]][:5]


@pytest.mark.parametrize("template", sorted(p.relative_to(TEMPLATES).as_posix() for p in (
    *TEMPLATES.glob("learn/*.html"), *TEMPLATES.glob("metric/*.html"))))
def test_templates_of_those_pages_are_hamnida_style(template):
    text = (TEMPLATES / template).read_text(encoding="utf-8")
    text = re.sub(r"\{#.*?#\}", " ", text, flags=re.S)
    assert not haeyo_endings(text), haeyo_endings(text)
