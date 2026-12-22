"""Template rule tests — rule JSON reading, section / front matter verdicts, skeleton quoting."""

import copy
import json
from typing import Any

import pytest

from app.dialect import apply_edits, parse_document
from app.templates.rules import RuleError, build_skeleton, check_template, parse_rules, parse_skeleton
from app.templates.service import DEFAULTS_DIR

SOP_DEFAULT = json.loads((DEFAULTS_DIR / "sop.json").read_text(encoding="utf-8"))
SOP_RULES = parse_rules(SOP_DEFAULT["rules"])
FRONT = '---\ndoc_no: "SOP-1"\ntitle: T\ntype: SOP\nlang: ko\nrev: "1"\n---\n\n'
KO_ORDER_WRONG = "# 1 목적\n\n# 2 책임\n\n# 3 적용 범위\n\n# 4 절차\n\n# 5 기타\n"
KO_NO_PROCEDURES = FRONT + "# 1 목적\n\n# 2 적용 범위\n\n# 3 책임\n"


def codes(issues: list) -> list[tuple[str, str, int]]:
    return [(i.code, i.severity, i.line) for i in issues]


def check(src: str, *, lang: str = "ko", kind: str = "SOP") -> list:
    return check_template(parse_document(src), SOP_RULES, lang=lang, kind=kind)


def changed(path: list[str | int], value: Any) -> dict[str, Any]:
    raw = copy.deepcopy(SOP_DEFAULT["rules"])
    target = raw
    for step in path[:-1]:
        target = target[step]
    target[path[-1]] = value
    return raw


@pytest.mark.parametrize(
    ("raw", "path"),
    [
        (changed(["sections", "severity"], "stop"), "sections.severity"),
        (changed(["sections", "items", 1, "key"], "purpose"), "sections.items[1].key"),
        (changed(["sections", "items", 0, "names"], {"en": "Purpose"}), "sections.items[0].names"),
        (changed(["sections", "items", 0, "required"], "yes"), "sections.items[0].required"),
        (changed(["front_matter", "required"], "doc_no"), "front_matter.required"),
        (changed(["numbering"], {}), "numbering.severity"),
        (changed(["kind"], ""), "kind"),
    ],
)
def test_parse_rules_rejects(raw: dict[str, Any], path: str) -> None:
    with pytest.raises(RuleError) as error:
        parse_rules(raw)

    assert error.value.path == path


def test_parse_skeleton_needs_both_languages() -> None:
    with pytest.raises(RuleError) as error:
        parse_skeleton({"en": "x"})

    assert error.value.path == "skeleton.ko"


def test_check_template_clean_document_has_no_issues() -> None:
    assert check(KO_NO_PROCEDURES + "\n# 4 절차\n") == []


def test_check_template_sections() -> None:
    issues = codes(check(KO_ORDER_WRONG))  # 머리 없는 문서 — 줄 번호는 제목 줄 그대로

    assert ("section_order", "block", 4) in issues and ("section_extra", "warn", 8) in issues
    assert ("section_missing", "block", 0) in codes(check(KO_NO_PROCEDURES))


def test_check_template_matches_names_by_language_ignoring_case_and_spacing() -> None:
    src = FRONT.replace("lang: ko", "lang: en") + "# 1 purpose\n\n# 2  SCOPE\n\n# 3 Responsibilities\n\n# 4 Procedures\n"

    assert check(src, lang="en") == []


def test_section_extra_in_the_other_language_name_fixes_to_this_languages_name() -> None:
    """D23 사본 직후 — 영어 세트에 한국어 장 이름이 남았을 때 고침이 그 언어 이름으로(번호 · 표지는 그대로), 얹으면 section_missing도 사라진다."""
    src = FRONT.replace("lang: ko", "lang: en") + "# 1 목적 {#b-h001}\n\n## 1.1 세부\n\n# 2 적용 범위\n\n#   3   책임  #\n\n# 4 Procedures\n"
    issues = check(src, lang="en")

    extras = [i for i in issues if i.code == "section_extra"]
    assert [(dict(i.args)["name"], len(i.fix)) for i in extras] == [("목적", 1), ("적용 범위", 1), ("책임", 1)]
    fixed = src
    for issue in sorted(extras, key=lambda i: -i.fix[0].start):
        fixed = apply_edits(fixed, issue.fix)

    assert "# 1 Purpose {#b-h001}\n" in fixed and "# 2 Scope\n" in fixed and "#   3   Responsibilities  #\n" in fixed
    assert "## 1.1 세부" in fixed  # 장(h1)만 — 템플릿에 없는 하위 제목은 그대로
    assert [i.code for i in check(fixed, lang="en")] == []
    assert any(i.code == "section_missing" for i in check(src.replace("# 1 목적 {#b-h001}\n", ""), lang="en"))


def test_section_extra_without_a_known_name_has_no_fix_and_korean_side_works_too() -> None:
    [unknown] = [i for i in check(FRONT + "# 1 Whatever\n\n# 2 적용 범위\n\n# 3 책임\n\n# 4 절차\n") if i.code == "section_extra"]
    [english] = [i for i in check(KO_NO_PROCEDURES + "\n# 4 Procedures\n") if i.code == "section_extra"]

    assert unknown.fix == () and dict(unknown.args) == {"name": "Whatever"}
    assert [(e.text, e.end - e.start) for e in english.fix] == [("절차", len("Procedures"))]


def test_section_extra_fix_works_on_a_setext_heading() -> None:
    src = FRONT + "Purpose\n=======\n\n# 2 적용 범위\n\n# 3 책임\n\n# 4 절차\n"

    [issue] = [i for i in check(src) if i.code == "section_extra"]

    assert apply_edits(src, issue.fix).startswith(FRONT + "목적\n=======\n")


def test_check_template_front_matter() -> None:
    src = '---\ntitle: T\ntype: WI\nlang: en\nrev: ""\n---\n\n# 1 목적\n\n# 2 적용 범위\n\n# 3 책임\n\n# 4 절차\n'
    issues = check(src)

    missing = [dict(i.args)["key"] for i in issues if i.code == "front_matter_missing"]
    assert missing == ["doc_no", "rev"]  # 빈 글도 없는 것
    assert [(i.code, dict(i.args)) for i in issues if i.code in ("front_matter_type", "front_matter_lang")] == [
        ("front_matter_type", {"expected": "SOP", "found": "WI"}),
        ("front_matter_lang", {"expected": "ko", "found": "en"}),
    ]


def test_check_template_includes_numbering() -> None:
    issues = check(FRONT + "# 1 목적\n\n# 3 적용 범위\n\n# 4 책임\n\n# 5 절차\n")

    assert ("number_out_of_order", "block", 10) in codes(issues)


def test_empty_items_skip_section_check() -> None:
    rules = parse_rules(changed(["sections", "items"], []))

    assert check_template(parse_document(FRONT + "# 아무 장\n"), rules, lang="ko", kind="SOP") == []


def test_build_skeleton_quotes_title() -> None:
    out = build_skeleton(SOP_DEFAULT["skeleton"]["en"], title='Weighing: "raw"', lang="en", kind="SOP", dept="")

    front = parse_document(out).front_matter
    assert front["title"] == 'Weighing: "raw"' and front["type"] == "SOP" and front["lang"] == "en" and front["dept"] == ""


def test_build_skeleton_does_not_expand_placeholders_inside_values() -> None:
    out = build_skeleton("title: {title}\nkind: {kind}\n", title="{kind}", lang="ko", kind="SOP", dept="")

    assert out == 'title: "{kind}"\nkind: SOP\n'
