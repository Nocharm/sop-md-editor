"""Template rule tests — rule JSON reading, section / front matter verdicts, skeleton quoting."""

import copy
import json
from typing import Any

import pytest

from app.dialect import apply_edits, parse_document
from app.templates.rules import RuleError, build_skeleton, check_template, find_section_name, list_guides, parse_rules, parse_skeleton
from app.templates.service import DEFAULTS_DIR

SOP_DEFAULT = json.loads((DEFAULTS_DIR / "sop.json").read_text(encoding="utf-8"))
SOP_RULES = parse_rules(SOP_DEFAULT["rules"])
FRONT = '---\ndoc_no: "SOP-1"\ntitle: T\ntype: SOP\nlang: ko\nrev: "1"\n---\n\n'
KO_ORDER_WRONG = "# 목적\n\n# 책임\n\n# 적용 범위\n\n# 절차\n\n# 기타\n"
KO_NO_PROCEDURES = FRONT + "# 목적\n\n# 적용 범위\n\n# 책임\n"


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
        (changed(["sections", "severity"], "suspect"), "sections.severity"),  # suspect는 AI 결과의 무게라 관리자 규칙이 고를 수 없다
        (changed(["numbering", "severity"], "suspect"), "numbering.severity"),
        (changed(["sections", "items", 1, "key"], "purpose"), "sections.items[1].key"),
        (changed(["sections", "items", 0, "names"], {"en": "Purpose"}), "sections.items[0].names"),
        (changed(["sections", "items", 0, "required"], "yes"), "sections.items[0].required"),
        (changed(["sections", "items", 0, "guide"], "목적을 쓰세요."), "sections.items[0].guide"),
        (changed(["sections", "items", 0, "guide"], {"ko": "한 줄\n두 줄"}), "sections.items[0].guide"),
        (changed(["sections", "items", 0, "guide"], {"fr": "Bonjour"}), "sections.items[0].guide"),
        (changed(["front_matter", "required"], "doc_no"), "front_matter.required"),
        (changed(["numbering"], {}), "numbering.severity"),
        (changed(["numbering", "steps"], "letters"), "numbering.steps"),
        (changed(["numbering", "steps"], None), "numbering.steps"),
        (changed(["kind"], ""), "kind"),
    ],
)
def test_parse_rules_rejects(raw: dict[str, Any], path: str) -> None:
    with pytest.raises(RuleError) as error:
        parse_rules(raw)

    assert error.value.path == path


def test_section_guide_is_optional_and_blank_ones_are_dropped() -> None:
    raw = changed(["sections", "items", 0, "guide"], {"ko": " 목적을 쓰세요. ", "en": "  "})
    rules = parse_rules(raw)
    assert rules.sections[0].guide == {"ko": "목적을 쓰세요."}
    del raw["sections"]["items"][0]["guide"]
    assert parse_rules(raw).sections[0].guide == {}


def test_list_guides_gives_the_guide_of_chapters_that_are_still_empty() -> None:
    raw = changed(["sections", "items", 0, "guide"], {"ko": "목적을 쓰세요.", "en": "Say why."})
    raw["sections"]["items"][1].pop("guide", None)
    rules = parse_rules(raw)
    [first, second] = [rule.names for rule in rules.sections[:2]]
    empty = f"# {first['ko']}\n\n# {second['ko']}\n\n글\n"
    assert list_guides(parse_document(empty), rules, "ko") == [(0, "목적을 쓰세요.")]
    assert list_guides(parse_document(f"# {first['en']}\n"), rules, "en") == [(0, "Say why.")]
    assert list_guides(parse_document(f"# {second['ko']}\n\n# 템플릿에 없는 장\n"), rules, "ko") == [(0, "여기에 작성하세요."), (2, "여기에 작성하세요.")]
    assert list_guides(parse_document(f"# {second['en']}\n"), rules, "en") == [(0, "Write here.")]
    for content in ("글", "## 하위 제목", "- 항목", "| a |\n| - |"):
        assert list_guides(parse_document(f"# {first['ko']}\n\n{content}\n"), rules, "ko") == []


def test_parse_skeleton_needs_both_languages() -> None:
    with pytest.raises(RuleError) as error:
        parse_skeleton({"en": "x"})

    assert error.value.path == "skeleton.ko"


def test_check_template_clean_document_has_no_issues() -> None:
    assert check(KO_NO_PROCEDURES + "\n# 절차\n") == []


def test_check_template_sections() -> None:
    issues = codes(check(KO_ORDER_WRONG))  # 머리 없는 문서 — 줄 번호는 제목 줄 그대로

    assert ("section_order", "block", 4) in issues and ("section_extra", "warn", 8) in issues
    assert ("section_missing", "block", 0) in codes(check(KO_NO_PROCEDURES))


def test_check_template_matches_names_by_language_ignoring_case_and_spacing() -> None:
    src = FRONT.replace("lang: ko", "lang: en") + "# purpose\n\n# SCOPE\n\n# Responsibilities\n\n# Procedures\n"

    assert check(src, lang="en") == []


def test_section_extra_in_the_other_language_name_fixes_to_this_languages_name() -> None:
    """D23 사본 직후 — 영어 세트에 한국어 장 이름이 남았을 때 고침이 그 언어 이름으로(표지는 그대로), 얹으면 section_missing도 사라진다."""
    src = FRONT.replace("lang: ko", "lang: en") + "# 목적 {#b-h001}\n\n## 세부\n\n# 적용 범위\n\n#   책임  #\n\n# Procedures\n"
    issues = check(src, lang="en")

    extras = [i for i in issues if i.code == "section_extra"]
    assert [(dict(i.args)["name"], len(i.fix)) for i in extras] == [("목적", 1), ("적용 범위", 1), ("책임", 1)]
    fixed = src
    for issue in sorted(extras, key=lambda i: -i.fix[0].start):
        fixed = apply_edits(fixed, issue.fix)

    assert "# Purpose {#b-h001}\n" in fixed and "# Scope\n" in fixed and "#   Responsibilities  #\n" in fixed
    assert "## 세부" in fixed  # 장(h1)만 — 템플릿에 없는 하위 제목은 그대로
    assert [i.code for i in check(fixed, lang="en")] == []
    assert any(i.code == "section_missing" for i in check(src.replace("# 목적 {#b-h001}\n", ""), lang="en"))


def test_find_section_name_gives_the_chapter_name_of_this_language() -> None:
    names = {("목적", "en"): "Purpose", ("적용   범위", "en"): "Scope", ("PROCEDURES", "ko"): "절차", ("Purpose", "en"): None, ("목적", "ko"): None, ("기타", "en"): None, ("", "en"): None}
    names |= {("목적 (Purpose)", "en"): "Purpose", ("Scope / 적용 범위", "ko"): "적용 범위", ("목적 (Scope)", "en"): None}  # both names of one chapter

    assert {key: find_section_name(SOP_RULES, *key) for key in names} == names


def test_the_name_changes_and_the_marker_with_its_classes_stays() -> None:
    source = FRONT.replace("lang: ko", "lang: en") + "# 목적 {#b-h001 .no-number .ai-draft}\n"

    [issue] = [issue for issue in check(source, lang="en") if issue.code == "section_extra"]

    assert apply_edits(source, issue.fix) == source.replace("목적", "Purpose")


def test_section_extra_without_a_known_name_has_no_fix() -> None:
    [unknown] = [i for i in check(FRONT + "# Whatever\n\n# 적용 범위\n\n# 책임\n\n# 절차\n") if i.code == "section_extra"]

    assert unknown.fix == () and dict(unknown.args) == {"name": "Whatever"}


def test_korean_source_accepts_english_section_names_without_a_block_or_a_fix() -> None:
    """D69 — 회사 SOP 템플릿의 국문 세트는 절 제목이 영어다. 그 언어 이름과 영어 이름이 섞여도 같은 장이고, 막음도 고침도 없다(전에는 section_extra + 영어를 국문으로 바꾸는 고침이었다)."""
    english = FRONT + "# Purpose\n\n원료를 바르게 칭량한다.\n\n# Scope\n\n# Responsibilities\n\n# Procedures\n"
    mixed = FRONT + "# purpose\n\n# 적용 범위\n\n# RESPONSIBILITIES\n\n# 절차\n"

    assert check(english) == [] and check(mixed) == []
    assert ("section_missing", "block", 0) in codes(check(english.replace("# Procedures\n", "")))  # 영어 이름이어도 빠진 장은 빠진 것
    assert [c[:2] for c in codes(check(FRONT + "# Purpose\n\n칭량한다.\n\n# Responsibilities\n\n# Scope\n\n# Procedures\n"))] == [("section_order", "block")]


def test_a_fresh_copy_of_the_english_source_is_still_blocked_in_korean() -> None:
    """D23 — 영문을 베낀 직후의 국문 원문에는 한글이 하나도 없다. 영어 장 이름을 받으면 한 줄도 번역하지 않은 세트가 얼린다."""
    copied = check(FRONT + "# Purpose\n\nWeigh the material.\n\n# Scope\n\n# Responsibilities\n\n# Procedures\n")

    assert [i.code for i in copied].count("section_missing") == 4
    assert [(dict(i.args)["name"], len(i.fix)) for i in copied if i.code == "section_extra"] == [("Purpose", 1), ("Scope", 1), ("Responsibilities", 1), ("Procedures", 1)]


def test_an_english_name_beside_the_korean_chapter_is_a_leftover() -> None:
    both = check(FRONT + "# 목적\n\n# Purpose\n\n# 적용 범위\n\n# 책임\n\n# 절차\n")

    assert [(i.code, dict(i.args)["name"], len(i.fix)) for i in both] == [("section_extra", "Purpose", 1)]


def test_korean_source_accepts_a_chapter_named_in_both_languages() -> None:
    """옛 Word 문서의 국문은 "목적 (Purpose)"처럼 두 이름을 함께 쓴다 — 들여오면 장마다 section_missing 막음으로 시작했다."""
    body = "# 목적 (Purpose)\n\n원료를 바르게 칭량한다.\n\n# 적용 범위(SCOPE)\n\n# Responsibilities / 책임\n\n# 절차 Procedures\n"

    assert check(FRONT + body) == []
    assert ("section_missing", "block", 0) in codes(check(FRONT + body.replace("# 적용 범위(SCOPE)\n", "# 목적 (Scope)\n")))  # 서로 다른 장의 이름을 섞은 것은 아니다
    assert [c[:2] for c in codes(check(FRONT + body.replace("# 적용 범위(SCOPE)\n\n# Responsibilities / 책임\n", "# 책임 (Responsibilities)\n\n# 적용 범위 (Scope)\n")))] == [("section_order", "block")]


@pytest.mark.parametrize("lang", ["en", "ko"])
def test_two_chapter_names_in_an_untranslated_copy_are_blocked_and_fixed_to_this_language(lang: str) -> None:
    """D23 — 두 이름을 쓴 원문을 베낀 직후의 사본. 받으면 한 줄도 옮기지 않은 세트가 막음 없이 얼린다."""
    text = "원료를 바르게 칭량한다." if lang == "en" else "Weigh the material."
    src = FRONT.replace("lang: ko", f"lang: {lang}") + f"# 목적 (Purpose)\n\n{text}\n\n# 적용 범위 (Scope)\n\n# 책임 (Responsibilities)\n\n# 절차 (Procedures)\n"
    issues = check(src, lang=lang)

    assert [i.code for i in issues].count("section_missing") == 4
    fixed = src
    for issue in sorted((i for i in issues if i.fix), key=lambda i: -i.fix[0].start):
        fixed = apply_edits(fixed, issue.fix)
    assert ("# Purpose\n" if lang == "en" else "# 목적\n") in fixed and check(fixed, lang=lang) == []


def test_english_source_still_fixes_korean_section_names_and_a_korean_name_is_not_taken_for_english() -> None:
    src = FRONT.replace("lang: ko", "lang: en") + "# 목적\n\n# Scope\n\n# Responsibilities\n\n# Procedures\n"

    [extra] = [i for i in check(src, lang="en") if i.code == "section_extra"]

    assert [(e.text, e.end - e.start) for e in extra.fix] == [("Purpose", len("목적"))]


def test_section_extra_fix_works_on_a_setext_heading() -> None:
    front = FRONT.replace("lang: ko", "lang: en")
    src = front + "목적\n=======\n\n# Scope\n\n# Responsibilities\n\n# Procedures\n"

    [issue] = [i for i in check(src, lang="en") if i.code == "section_extra"]

    assert apply_edits(src, issue.fix).startswith(front + "Purpose\n=======\n")


def test_check_template_front_matter() -> None:
    src = '---\ntitle: T\ntype: WI\nlang: en\nrev: ""\n---\n\n# 목적\n\n# 적용 범위\n\n# 책임\n\n# 절차\n'
    issues = check(src)

    missing = [dict(i.args)["key"] for i in issues if i.code == "front_matter_missing"]
    assert missing == ["doc_no", "rev"]  # 빈 글도 없는 것
    assert [(i.code, dict(i.args)) for i in issues if i.code in ("front_matter_type", "front_matter_lang")] == [
        ("front_matter_type", {"expected": "SOP", "found": "WI"}),
        ("front_matter_lang", {"expected": "ko", "found": "en"}),
    ]


def test_chapter_names_are_read_past_a_number_still_typed_in_front() -> None:
    src = FRONT.replace("lang: ko", "lang: en") + "# 1 목적 {#b-h001}\n\n# 2. Scope\n\n#   3   책임  #\n\n# 4 Procedures\n"
    issues = check(src, lang="en")

    extras = [i for i in issues if i.code == "section_extra"]
    assert [dict(i.args)["name"] for i in extras] == ["목적", "책임"] and [i.code for i in issues if i.code == "section_missing"] == ["section_missing"] * 2
    fixed = apply_edits(src, [edit for issue in extras for edit in issue.fix])
    assert "# 1 Purpose {#b-h001}\n" in fixed and "#   3   Responsibilities  #\n" in fixed  # only the name — the numbers have their own fix
    assert codes(check(fixed, lang="en")) == [("typed_numbers", "block", 8)]


def test_check_template_includes_numbering() -> None:
    issues = check(FRONT + "# 목적\n\n### 배경\n\n# 적용 범위\n\n# 책임\n\n# 4 절차\n")

    assert codes(issues) == [("heading_skip_level", "block", 10), ("typed_numbers", "block", 16)]


def test_the_steps_option_says_how_step_lists_are_numbered() -> None:
    assert "steps" not in SOP_DEFAULT["rules"]["numbering"] and SOP_RULES.numbering_steps == "clause"  # without it steps go on with the clause number
    assert parse_rules(changed(["numbering", "steps"], "plain")).numbering_steps == "plain"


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
