"""기여 문서·건강 파일·이슈 양식이 실제 저장소 규칙과 어긋나지 않는지.

첫 외부 기여자는 문서를 그대로 따른다. 문서가 없는 라벨로 보내거나(빈 `good first issue`), 브랜치 규칙
(`develop`)·필수 검사(`check-identity`)를 말하지 않거나, 커밋 말 규칙이 저장소와 반대("한국어 권장")면
첫 PR 이 그 자리에서 막힌다 — 첫 외부 PR #69 가 실제로 그랬다. 테스트 수·시간 같은 숫자는 낡기 쉬워
실제 값과 묶는다. 저장소 설정(라벨 목록·규칙)은 네트워크라 여기서 보지 않고, 같은 저장소 안의 사실과만 묶는다.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
CONTRIBUTING = ROOT / "CONTRIBUTING.md"
SECURITY = ROOT / ".github" / "SECURITY.md"
CONDUCT = ROOT / ".github" / "CODE_OF_CONDUCT.md"
FORMS = ROOT / ".github" / "ISSUE_TEMPLATE"
REQUIRED_CHECKS = ["lint", "test (3.11)", "test (3.13)", "mcpb", "check-identity"]

#: 상대 링크를 검사하는 문서 — 파일을 옮기면(예: 감사 문서를 `docs/audits/` 로) 여기서 깨진 링크가 드러난다.
LINKED_DOCS = [
    CONTRIBUTING,
    SECURITY,
    CONDUCT,
    ROOT / "ROADMAP.md",
    ROOT / "docs" / "audits" / "2026-12-static-audit.md",
    ROOT / "docs" / "code_reviews" / "README.md",
]

_LINK = re.compile(r"\]\(([^)\s]+)\)")


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _slug(heading: str) -> str:
    """GitHub 이 마크다운 제목에 붙이는 앵커 — 소문자, 글자·숫자·공백·하이픈만 남기고 공백은 하이픈."""
    s = re.sub(r"[^\w\- ]", "", heading.strip().lower())
    return s.replace(" ", "-")


def _anchors(text: str) -> set[str]:
    return {_slug(m) for m in re.findall(r"^#{1,6} (.+)$", text, re.M)}


def _test_function_count() -> int:
    pattern = re.compile(r"^\s*(?:async )?def test_", re.M)
    return sum(len(pattern.findall(_text(p))) for p in (ROOT / "tests").rglob("*.py"))


def _forms() -> dict[str, dict]:
    return {p.name: yaml.safe_load(_text(p)) for p in sorted(FORMS.glob("*.yml")) if p.name != "config.yml"}


# ---- CONTRIBUTING.md ----


def test_contributing_sends_prs_to_develop_and_names_every_required_check():
    text = _text(CONTRIBUTING)
    assert "`develop`" in text
    assert "base 를 `develop`" in text
    for check in REQUIRED_CHECKS:
        assert f"`{check}`" in text, check


def test_every_ci_job_is_in_the_contributing_table():
    # 잡을 더하고 문서를 잊으면 기여자는 자기 PR 의 빨간 X 가 무엇인지 모른다.
    ci = yaml.safe_load(_text(ROOT / ".github" / "workflows" / "ci.yml"))
    text = _text(CONTRIBUTING)
    for job_id, job in ci["jobs"].items():
        versions = job.get("strategy", {}).get("matrix", {}).get("python-version")
        names = [f"{job_id} ({v})" for v in versions] if versions else [job_id]
        for name in names:
            assert f"`{name}`" in text, name
    identity = yaml.safe_load(_text(ROOT / ".github" / "workflows" / "commit-identity.yml"))
    assert "check-identity" in identity["jobs"]


def test_contributing_explains_fork_ci_approval_and_identity_check_for_forks():
    text = _text(CONTRIBUTING)
    assert "승인 대기" in text
    assert "포크에서 온 PR 은 기여자 본인의 이메일 그대로 통과" in text


def test_commit_language_rule_matches_the_repository():
    # 프로젝트 CLAUDE.md 는 영문 Conventional Commits 다. 문서의 예시는 그대로 베껴진다(#69).
    text = _text(CONTRIBUTING)
    assert "한국어 권장" not in text
    assert "영문 [Conventional Commits]" in text
    example = re.search(r"`(fix\([a-z]+\): [^`]+)`", text)
    assert example and example.group(1).isascii(), example


def test_contributing_has_the_how_it_is_built_section_without_claiming_human_review():
    # README 가 `CONTRIBUTING.md#만드는-방식` 으로 링크한다. 사람 리뷰가 있는 것처럼 쓰면 PR 목록이 반증한다.
    text = _text(CONTRIBUTING)
    assert "만드는-방식" in _anchors(text)
    section = text.split("## 만드는 방식", 1)[1].split("\n## ", 1)[0]
    assert "AI 코딩 에이전트" in section
    assert "필수 검사" in section
    assert "사람이 줄마다 읽는 리뷰 단계는 없습니다" in section
    for claim in ("사람이 리뷰", "리뷰를 거쳐", "검토한 뒤 병합"):
        assert claim not in section, claim


def test_contributing_offers_a_keyless_path_to_real_data():
    text = _text(CONTRIBUTING)
    assert "scripts/fetch_snapshot.sh" in text
    assert "--snapshot" in text
    assert (ROOT / "scripts" / "fetch_snapshot.sh").exists()


def test_stated_test_counts_track_the_real_count():
    # "419개"·"~25초" 처럼 낡은 숫자가 남지 않게 — 적었다면 실제 `def test_` 수의 ±20% 안.
    text = _text(CONTRIBUTING)
    real = _test_function_count()
    stated = [int(n.replace(",", "")) for n in re.findall(r"테스트 함수 ([\d,]+)개", text)]
    stated += [int(n.replace(",", "")) for n in re.findall(r"about ([\d,]+) test functions", text)]
    assert stated, "테스트 수를 적지 않았다면 이 테스트를 지운다"
    for n in stated:
        assert 0.8 * real <= n <= 1.2 * real, (n, real)
    assert "25초" not in text


def test_paths_named_in_contributing_exist():
    text = _text(CONTRIBUTING)
    pattern = r"`((?:tests|scripts|src/fin_checkup|examples|docs|\.github)/[\w./-]+\.\w+)`"
    paths = set(re.findall(pattern, text))
    assert paths
    for rel in sorted(paths):
        assert (ROOT / rel).exists(), rel


def test_contributing_labels_cover_every_issue_form_label():
    text = _text(CONTRIBUTING)
    for name, form in _forms().items():
        for label in form.get("labels", []):
            assert f"| `{label}` |" in text, (name, label)


# ---- 링크 ----


@pytest.mark.parametrize("doc", LINKED_DOCS, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_relative_links_and_anchors_resolve(doc):
    text = _text(doc)
    for target in _LINK.findall(text):
        if re.match(r"[a-z]+:", target):
            continue
        path, _, anchor = target.partition("#")
        dest = (doc.parent / path).resolve() if path else doc
        assert dest.exists(), f"{doc.name}: {target}"
        if anchor and dest.suffix == ".md":
            assert anchor in _anchors(_text(dest)), f"{doc.name}: {target}"


def test_audit_document_moved_and_nothing_points_at_the_old_root_file():
    assert not (ROOT / "AUDIT_MASTER.md").exists()
    audit = _text(ROOT / "docs" / "audits" / "2026-12-static-audit.md")
    assert "지금 상태" in audit.split("\n## ", 1)[0]
    for doc in LINKED_DOCS + [ROOT / "README.md", ROOT / "README.en.md", ROOT / "ARCHITECTURE.md"]:
        assert "](AUDIT_MASTER.md" not in _text(doc) and "/AUDIT_MASTER.md)" not in _text(doc), doc


# ---- 건강 파일 ----


@pytest.mark.parametrize("doc", [SECURITY, CONDUCT], ids=lambda p: p.name)
def test_health_files_use_private_reporting_and_no_email_or_placeholder(doc):
    text = _text(doc)
    assert "https://github.com/younghwan91/fin-checkup/security/advisories/new" in text
    assert not re.search(r"[\w.+-]+@[\w-]+\.[a-z]{2,}", text), "메일 주소 대신 GitHub 비공개 제보로"
    assert "<오너" not in text and "초안" not in text


def test_security_policy_promises_no_response_deadline():
    text = _text(SECURITY)
    assert "약속하지 못합니다" in text
    assert not re.search(r"\d+\s*(일|영업일|시간)\s*(안|이내)", text)


# ---- 이슈 양식 ----


def _required(form: dict) -> list[str]:
    """반드시 채워야 하는 칸 — `validations.required` 와 필수 체크박스."""
    out = []
    for item in form["body"]:
        options = item.get("attributes", {}).get("options", [])
        boxes = [o for o in options if isinstance(o, dict)]
        if item.get("validations", {}).get("required") or any(o.get("required") for o in boxes):
            out.append(item["id"])
    return out


def test_data_form_needs_only_three_fields_and_keeps_prefill_ids():
    # 회사 페이지가 ?template=data.yml&code=…&year=… 로 칸을 미리 채운다.
    # id 가 바뀌면 미리 채우기가 조용히 끊긴다.
    form = _forms()["data.yml"]
    ids = [item.get("id") for item in form["body"] if item["type"] != "markdown"]
    assert {"code", "year"} <= set(ids)
    assert _required(form) == ["code", "metric", "seen"]


@pytest.mark.parametrize("name", ["bug.yml", "data.yml", "feature.yml", "explainer.yml"])
def test_issue_forms_are_well_formed(name):
    form = _forms()[name]
    assert form["name"] and form["description"] and form["labels"]
    ids = [item["id"] for item in form["body"] if item["type"] != "markdown"]
    assert len(ids) == len(set(ids)), ids
    for item in form["body"]:
        assert item["type"] in {"markdown", "input", "textarea", "dropdown", "checkboxes"}
        if item["type"] == "dropdown":
            assert item["attributes"]["options"]


def test_issue_template_config_points_security_reports_away_from_public_issues():
    config = yaml.safe_load(_text(FORMS / "config.yml"))
    assert config["blank_issues_enabled"] is False
    urls = [link["url"] for link in config["contact_links"]]
    assert "https://github.com/younghwan91/fin-checkup/security/policy" in urls


def test_pull_request_template_says_the_base_is_develop():
    first = _text(ROOT / ".github" / "PULL_REQUEST_TEMPLATE.md").splitlines()[0]
    assert "develop" in first
