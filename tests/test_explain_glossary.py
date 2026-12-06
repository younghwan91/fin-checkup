"""용어집 — 링크 대상이 실제로 있고, 정의는 한 줄이고, 금지 문구가 없다."""

from __future__ import annotations

import re

from fin_checkup.alerts.classify import RiskKind
from fin_checkup.explain import banned
from fin_checkup.explain.disclosures import DISCLOSURE_EXPLAINERS, HOW_TO_READ_ON_DART
from fin_checkup.explain.glossary import (
    GLOSSARY,
    GLOSSARY_BY_SLUG,
    find_term,
    get_term,
    term_names,
    terms_for_metric,
)
from fin_checkup.explain.metrics import METRIC_EXPLAINERS
from fin_checkup.explain.redflags import RED_FLAG_EXPLAINERS
from fin_checkup.metrics.peers import MIN_PEERS


def test_size_is_within_40_to_80():
    """한 페이지에서 훑을 수 있는 크기. 60 에서 80 으로 올렸다 — 해설 문장에 나오는데 풀이가 없던
    상장 제도·금융업 지표 용어 17개를 더했다(#48). 더 늘리기 전에 화면에 안 나오는 용어부터 뺀다."""
    assert 40 <= len(GLOSSARY) <= 80


def test_slugs_and_terms_are_unique_and_url_safe():
    slugs = [t.slug for t in GLOSSARY]
    assert len(slugs) == len(set(slugs)) == len(GLOSSARY_BY_SLUG)
    assert all(re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", s) for s in slugs)
    names = [n for t in GLOSSARY for n in term_names(t)]
    assert len(names) == len(set(names)), "같은 이름이 두 용어에 걸려 있다"


def test_every_link_target_exists():
    for t in GLOSSARY:
        for key in t.metrics:
            assert key in METRIC_EXPLAINERS, (t.slug, key)
        for key in t.red_flags:
            assert key in RED_FLAG_EXPLAINERS, (t.slug, key)
        for kind in t.disclosures:
            assert isinstance(kind, RiskKind), (t.slug, kind)
        for slug in t.see_also:
            assert slug in GLOSSARY_BY_SLUG and slug != t.slug, (t.slug, slug)


def test_every_metric_and_red_flag_is_reachable_from_the_glossary():
    linked_metrics = {k for t in GLOSSARY for k in t.metrics}
    assert linked_metrics == set(METRIC_EXPLAINERS)
    linked_flags = {k for t in GLOSSARY for k in t.red_flags}
    assert linked_flags == set(RED_FLAG_EXPLAINERS)
    assert {k for t in GLOSSARY for k in t.disclosures} == set(RiskKind)


def test_definitions_are_one_plain_line():
    for t in GLOSSARY:
        assert "\n" not in t.definition, t.slug
        assert re.search(r"요(\([^)]*\))?\.$", t.definition), t.slug


def test_lookups():
    assert get_term("fcf").term == "잉여현금흐름"
    assert find_term("FCF") is get_term("fcf")
    assert find_term("판관비") is get_term("sga")
    assert find_term("자본 총계") is get_term("equity")
    assert find_term("없는 말") is None
    # "DART (전자공시시스템)" 처럼 괄호를 단 이름은 괄호 앞뒤로도 찾힌다.
    assert find_term("DART") is get_term("dart")
    assert find_term("한국표준산업분류") is get_term("ksic")
    assert find_term("K-ICS") is get_term("k-ics")
    assert get_term("interest-expense") in terms_for_metric("interest_coverage")


def test_numbers_come_from_code():
    assert f"{MIN_PEERS}곳" in get_term("peer-group").definition


def test_no_banned_phrase():
    texts = list(banned.iter_strings(GLOSSARY))
    assert [(t, p) for t in texts for p in banned.find(t)] == []


# ── 해설 문장에 나오는데 용어집에 없는 말 (#48) ───────────────────────────
#
# 지표 해설·위험 신호·공시 유형 문장에서 '처음 보는 사람이 멈출 만한' 모양의 말을 기계적으로 뽑는다:
# 영문 약자(NIM·K-ICS), 그리고 제도·회계 용어에 흔한 끝말(…종목·…심사·…사채·…비율 등)로 끝나는 네 글자 이상의
# 붙여 쓴 말. 뽑힌 말은 용어집 이름·별칭이거나, 지표 이름이거나, 아래 검토 목록에 이유와 함께 있어야 한다.
# 새 해설 문장에 새 용어가 들어오면 이 테스트가 실패한다 — 용어집에 넣거나, 문장 안에서 풀었으면 여기 적는다.

JARGON_ENDINGS = (
    "종목", "심사", "사채", "사채권", "가액", "매매", "잠식", "여신", "비율", "채권", "자산", "부채",
    "보고서", "시장", "기업", "마진", "증자", "감자", "절차",
)

#: 용어집에 넣지 않기로 검토한 말 → 이유. 문장 안에서 바로 풀었거나, 보이는 그대로 읽히는 말.
REVIEWED_NOT_IN_GLOSSARY: dict[str, str] = {
    "자본비율": "'규제 자본비율' — BIS·K-ICS 를 묶어 부르는 말. 각각은 용어집에 있다",
    "대출채권": "'매출채권 대신 대출채권' — 은행이 빌려준 돈. 문장에서 매출채권과 견줘 읽힌다",
    "유형자산": "무형자산 정의에서 '공장·기계·토지 같은 유형자산' 으로 함께 푼다",
    "매출채권및기타채권": "공시 계정 이름 그대로 — 같은 문장에서 '미수금 같은 다른 채권까지' 로 푼다",
    "전환사채권": "공시 서식 제목('전환사채권발행결정') 안의 말. 전환사채가 용어집에 있다",
    "신주인수권부사채권": "공시 서식 제목 안의 말. 신주인수권부사채가 용어집에 있다",
    "주식등의대량보유상황보고서": "공시 서식 제목 그대로. 5% 룰(대량보유 보고)이 용어집에 있다",
    "소유상황보고서": "'임원·주요주주 특정증권등 소유상황보고서' — 서식 이름. 문장 앞머리에서 무엇인지 푼다",
    "주요주주특정증권등소유상황보고서": "공시 서식 제목 그대로. 주요주주가 용어집에 있다",
    "발행가액": "'새 주식을 파는 값' — 같은 해설에서 할인 발행을 설명하며 읽힌다",
}


def _explanation_texts() -> list[str]:
    return list(
        banned.iter_strings(
            (METRIC_EXPLAINERS, RED_FLAG_EXPLAINERS, DISCLOSURE_EXPLAINERS, HOW_TO_READ_ON_DART)
        )
    )


def _metric_names() -> set[str]:
    names = set()
    for e in METRIC_EXPLAINERS.values():
        names.add("".join(e.label.split()))
        head = re.fullmatch(r"(.+?)\s*\((.+)\)", e.label)
        if head:
            names |= {head.group(1).strip(), head.group(2).strip()}
    return names


def _spaced_names() -> list[str]:
    """띄어 쓴 용어 이름("지배기업 소유주지분", "상장적격성 실질심사") — 긴 것부터.

    끝말로 뽑는 검사는 띄어쓰기에서 끊겨 "지배기업" 만 집어 든다. 그래서 띄어 쓴 이름은 먼저 문장에서 지운다.
    붙여 쓴 짧은 이름(리스·주석)은 지우지 않는다 — 새 용어 안의 일부까지 지워 검사를 빠져나가게 하므로.
    """
    raw: set[str] = set()
    labels = [e.label for e in METRIC_EXPLAINERS.values()]
    for name in [n for t in GLOSSARY for n in (t.term, *t.aliases)] + labels:
        head = re.fullmatch(r"(.+?)\s*\((.+)\)", name)
        raw |= {name, head.group(1), head.group(2)} if head else {name}
    return sorted((n for n in raw if " " in n.strip()), key=len, reverse=True)


def jargon_candidates(text: str) -> set[str]:
    for name in _spaced_names():
        text = re.sub(r"\s*".join(map(re.escape, name.split())), " ", text)
    acronyms = re.findall(r"(?<![A-Za-z])[A-Z](?:-?[A-Z0-9])+(?![A-Za-z])", text)
    endings = "|".join(sorted(JARGON_ENDINGS, key=len, reverse=True))
    words = [w for w in re.findall(rf"[가-힣]*(?:{endings})", text) if len(w) >= 4]
    return set(acronyms) | set(words)


def test_jargon_detector_finds_the_shapes_it_is_meant_to():
    found = jargon_candidates("코스닥은 투자주의환기종목으로 지정하고, 은행은 NIM 과 K-ICS 를 봐요.")
    assert {"투자주의환기종목", "NIM", "K-ICS"} <= found
    assert "코스닥은" not in found and "은행은" not in found
    # 띄어 쓴 용어 이름은 통째로 용어집 말이다 — 앞 토막("지배기업")만 따로 잡지 않는다.
    assert "지배기업" not in jargon_candidates("비지배지분을 뺀 지배기업 소유주지분으로 봐요.")
    assert "지배기업" in jargon_candidates("지배기업이 바뀌었어요.")


def test_terms_in_explanations_are_in_the_glossary():
    known = _metric_names()
    missing = sorted(
        {
            word
            for text in _explanation_texts()
            for word in jargon_candidates(text)
            if find_term(word) is None and word not in known and word not in REVIEWED_NOT_IN_GLOSSARY
        }
    )
    assert missing == [], (
        f"해설 문장에 나오는데 용어집에 없는 말: {missing} — "
        "explain/glossary.py 에 넣거나, 문장 안에서 풀었다면 "
        "REVIEWED_NOT_IN_GLOSSARY 에 이유와 함께 적으세요."
    )


def test_reviewed_list_has_no_stale_entries():
    """해설에서 빠졌거나 용어집에 들어간 말은 검토 목록에서도 뺀다 — 목록이 쓰레기통이 되지 않게."""
    used = {w for text in _explanation_texts() for w in jargon_candidates(text)}
    stale = [w for w in REVIEWED_NOT_IN_GLOSSARY if w not in used or find_term(w) is not None]
    assert stale == []
