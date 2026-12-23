"""Pair check tests (D24) — two languages paired by block marker: missing blocks and their fix (lists, boxes, quotes,
tables, top, empty source), kind, heading, table size and merges, icons, numbers, same text, order and the header."""

import ast
import pathlib
from typing import Any

import pytest

from app.dialect import apply_edits, build_doc_tree, check_dialect, ensure_block_ids, parse_document, to_utf16_edits
from app.imports.report import hash_block
from app.pairs import build_pair_side, check_pairs, find_insert_spot, read_block_text
from tests.documents import apply_utf16_edits
from tests.pairs import FRONT_EN, FRONT_KO, check_bodies, list_found, make_side

EN_BODY = (
    "# Purpose {#b-h001}\n\n"
    "Weigh the material within ±0.5% for 30 minutes. {#b-p001}\n\n"
    "## Safety {#b-h002}\n\n"
    "Wear :icon[goggles] and :icon[gloves]. {#b-p002}\n\n"
    "{#b-t001}\n| Step | Time |\n|---|---|\n| Mix | 10 min |\n| ^^ | 5 min |\n\n"
    "- Check the scale. {#b-l001}\n- Record the result. {#b-l002}\n\n"
    "::: note\nKeep the room dry. {#b-n001}\n:::\n"
)
KO_BODY = (
    "# 목적 {#b-h001}\n\n"
    "원료를 30분 동안 ±0.5% 이내로 칭량한다. {#b-p001}\n\n"
    "## 안전 {#b-h002}\n\n"
    ":icon[goggles] 보안경과 :icon[gloves] 장갑을 착용한다. {#b-p002}\n\n"
    "{#b-t001}\n| 단계 | 시간 |\n|---|---|\n| 혼합 | 10분 |\n| ^^ | 5분 |\n\n"
    "- 저울을 확인한다. {#b-l001}\n- 결과를 적는다. {#b-l002}\n\n"
    "::: note\n방을 건조하게 둔다. {#b-n001}\n:::\n"
)


def test_pairs_are_quiet_for_a_faithful_translation() -> None:
    ko, en = make_side("ko", KO_BODY), make_side("en", EN_BODY)

    assert check_pairs(ko, en) == [] and check_pairs(en, ko) == []


def test_pair_missing_only_on_the_side_without_the_block() -> None:
    ko, en = make_side("ko", KO_BODY), make_side("en", EN_BODY + "\nOne more step. {#b-p003}\n")

    [issue] = check_pairs(ko, en)

    assert (issue.code, issue.severity, issue.block_id, dict(issue.args)) == ("pair_missing", "block", "b-p003", {"lang": "en", "text": "One more step."})
    assert len(issue.fix) == 1 and issue.fix[0].start == issue.fix[0].end
    assert check_pairs(en, ko) == []


def test_pair_missing_fix_inserts_after_the_previous_pair() -> None:
    ko = make_side("ko", "# 목적 {#b-h001}\n\n첫 단계. {#b-p001}\n\n# 범위 {#b-h002}\n")
    en = make_side("en", "# Purpose {#b-h001}\n\nFirst step. {#b-p001}\n\nSecond step. {#b-p002}\n\n# Scope {#b-h002}\n")

    [issue] = check_pairs(ko, en)
    fixed = apply_edits(ko.parsed.source, issue.fix)
    blocks = parse_document(fixed).blocks

    assert fixed == FRONT_KO + "# 목적 {#b-h001}\n\n첫 단계. {#b-p001}\n\nSecond step. {#b-p002}\n\n# 범위 {#b-h002}\n"
    assert [block.id for block in blocks] == ["b-h001", "b-p001", "b-p002", "b-h002"]
    assert issue.line == next(block.line_start for block in blocks if block.id == "b-p002")
    assert find_insert_spot(ko, en, "b-p002") == (issue.fix[0].start, issue.line)
    assert [found.code for found in check_pairs(build_pair_side("ko", fixed, steps="clause"), en)] == ["pair_same_text"]  # 들어간 사본은 번역할 글


def test_pair_missing_fix_at_the_top_and_into_an_empty_source() -> None:
    en = make_side("en", "Intro. {#b-p000}\n\n# Purpose {#b-h001}\n")
    top = make_side("ko", "# 목적 {#b-h001}\n")

    [issue] = check_pairs(top, en)
    fixed = apply_edits(top.parsed.source, issue.fix)

    assert fixed == FRONT_KO + "Intro. {#b-p000}\n\n# 목적 {#b-h001}\n"  # 짝 블록이 앞에 없으면 머리 바로 뒤
    assert issue.line == parse_document(fixed).blocks[0].line_start
    for empty in (make_side("ko", ""), build_pair_side("ko", "", steps="clause")):  # 블록이 없으면 끝에 — 머리만 있는 글과 빈 글
        fixes = [edit for found in check_pairs(empty, en) if found.code == "pair_missing" for edit in found.fix]
        fixed = apply_edits(empty.parsed.source, fixes)
        assert fixed == empty.parsed.source + "Intro. {#b-p000}\n\n# Purpose {#b-h001}\n\n"  # 고침을 한 번에 얹어도 빈 줄로 갈린다
        assert [block.id for block in parse_document(fixed).blocks] == ["b-p000", "b-h001"]


def test_pair_missing_fix_inside_a_list() -> None:
    en = make_side("en", "- a {#b-li01}\n- b {#b-li02}\n")
    ko = make_side("ko", "- 가 {#b-li01}\n")

    [issue] = check_pairs(ko, en)
    fixed = apply_edits(ko.parsed.source, issue.fix)
    [listed] = build_doc_tree(parse_document(fixed), steps="clause")["blocks"]

    assert fixed == FRONT_KO + "- 가 {#b-li01}\n\n- b {#b-li02}\n"  # 목록 머리 "- "까지 들어간다
    assert listed["t"] == "list" and [item["blocks"][0]["id"] for item in listed["items"]] == ["b-li01", "b-li02"]
    tight = make_side("ko", "- 가 {#b-li01}\n- 다 {#b-li03}\n")  # 빈 줄 없이 이어지는 다음 항목 앞에도
    fixed = apply_edits(tight.parsed.source, check_pairs(tight, make_side("en", "- a {#b-li01}\n- b {#b-li02}\n- c {#b-li03}\n"))[0].fix)
    [listed] = build_doc_tree(parse_document(fixed), steps="clause")["blocks"]
    assert [item["blocks"][0]["id"] for item in listed["items"]] == ["b-li01", "b-li02", "b-li03"]


def test_pair_missing_fix_inside_a_box_and_a_quote() -> None:
    en = make_side("en", "::: note\nKeep dry. {#b-n001}\n\nStore cold. {#b-n002}\n:::\n\n> First. {#b-q001}\n>\n> Second. {#b-q002}\n")
    ko = make_side("ko", "::: note\n건조하게 둔다. {#b-n001}\n:::\n\n> 첫째. {#b-q001}\n")

    issues = check_pairs(ko, en)
    fixed = apply_edits(ko.parsed.source, [edit for issue in issues for edit in issue.fix])
    box, quote = build_doc_tree(parse_document(fixed), steps="clause")["blocks"]

    assert [(issue.code, issue.block_id) for issue in issues] == [("pair_missing", "b-n002"), ("pair_missing", "b-q002")]
    assert (box["t"], [block["id"] for block in box["blocks"]]) == ("box", ["b-n001", "b-n002"])
    assert (quote["t"], [block["id"] for block in quote["blocks"]]) == ("quote", ["b-q001", "b-q002"])  # 인용 안 빈 줄은 ">"
    between = make_side("ko", "> 가 {#b-q001}\n>\n> 다 {#b-q003}\n")  # 뒤의 빈 인용 줄(">")이 이미 가른다
    [missing] = check_pairs(between, make_side("en", "> a {#b-q001}\n>\n> b {#b-q002}\n>\n> c {#b-q003}\n"))
    assert apply_edits(between.parsed.source, missing.fix) == FRONT_KO + "> 가 {#b-q001}\n>\n> b {#b-q002}\n>\n> 다 {#b-q003}\n"
    assert missing.line == FRONT_KO.count("\n") + 2


# (en, ko) — ko에 없는 블록이 en에서는 앞 짝 블록(없으면 ko 첫 블록)을 둘러싼 상자 · 목록 항목 · 인용 밖에 있다
BOUNDARY_PAIRS = [
    pytest.param(
        "# H {#b-head}\n\n::: note\nInside {#b-in01}\n:::\n\nAfter the box {#b-af01}\n",
        "# 제목 {#b-head}\n\n::: note\n안 {#b-in01}\n:::\n",
        id="after-a-box",
    ),
    pytest.param(
        "1. Step one {#b-st01}\n\n   ::: why\n   Because it matters {#b-wy01}\n   :::\n\n2. Step two {#b-st02}\n",
        "1. 첫 단계 {#b-st01}\n\n   ::: why\n   중요해서 {#b-wy01}\n   :::\n",
        id="next-step-after-a-why-box",
    ),
    pytest.param(
        "Intro {#b-intr}\n\n::: note\nInside {#b-in01}\n:::\n",
        "::: note\n안 {#b-in01}\n:::\n",
        id="before-a-box",
    ),
    pytest.param(
        FRONT_EN + "1. Step one {#b-st01}\n\n   ::: why\n   Because it matters {#b-wy01}\n   :::\n\n   Then weigh. {#b-th01}\n\n2. Step two {#b-st02}\n",
        FRONT_KO + "1. 첫 단계 {#b-st01}\n\n   ::: why\n   중요해서 {#b-wy01}\n   :::\n\n2. 둘째 단계 {#b-st02}\n",
        id="same-step-after-a-why-box",
    ),
    pytest.param(
        FRONT_EN + "1. Step one {#b-st01}\n\n   ::: why\n   Because it matters {#b-wy01}\n   :::\n\nAfter the steps {#b-af01}\n",
        FRONT_KO + "1. 첫 단계 {#b-st01}\n\n   ::: why\n   중요해서 {#b-wy01}\n   :::\n",
        id="after-a-list-that-ends-in-a-why-box",
    ),
    pytest.param(
        FRONT_EN + "::: note\nInside 𝑥 {#b-in01}\n\nAlso inside {#b-in02}\n:::\n\nAfter the box {#b-af01}\n",
        FRONT_KO + "::: note\n안 𝑥 {#b-in01}\n:::",  # 글 끝의 상자(끝 줄바꿈 없음) — 하나는 상자 안, 하나는 밖. 𝑥는 UTF-16에서 둘
        id="inside-and-after-a-box-at-the-end",
    ),
    pytest.param(
        FRONT_EN + "Intro {#b-intr}\n\n> ::: note\n> Inside {#b-in01}\n> :::\n",
        FRONT_KO + "> ::: note\n> 안 {#b-in01}\n> :::\n",
        id="before-a-box-in-a-quote",
    ),
    pytest.param(
        FRONT_EN + "1. Step one {#b-st01}\n\n   ::: why\n   Because it matters {#b-wy01}\n   :::\n\n2. Step two {#b-st02}\n\n3. Step three {#b-st03}\n",
        FRONT_KO + "1. 첫 단계 {#b-st01}\n\n   ::: why\n   중요해서 {#b-wy01}\n   :::\n\n3. 셋째 단계 {#b-st03}\n",
        id="step-between-a-why-box-and-the-next-step",
    ),
    pytest.param(
        FRONT_EN + "::: note\nInside {#b-in01}\n:::\n\nAfter the box {#b-af01}\n\n{#b-tb01}\n| a | b |\n|---|---|\n| 1 | 2 |\n",
        FRONT_KO + "::: note\n안 {#b-in01}\n:::\n{#b-tb01}\n| 가 | 나 |\n|---|---|\n| 1 | 2 |\n",  # 닫는 줄 바로 아래 표지 줄 — 표지 줄과 표 사이에 넣지 않는다
        id="between-a-box-and-a-marked-table",
    ),
]


def read_shape(nodes: list[dict[str, Any]]) -> list[tuple[Any, ...]]:
    """나무의 겹 모양 — 상자 · 인용 · 목록 항목에 든 블록 표지(글은 언어마다 다르니 보지 않는다)."""
    shape: list[tuple[Any, ...]] = []
    for node in nodes:
        if node["t"] == "box":
            shape.append(("box", node["kind"], read_shape(node["blocks"])))
        elif node["t"] == "quote":
            shape.append(("quote", read_shape(node["blocks"])))
        elif node["t"] == "list":
            shape.append(("list", node["ordered"], [read_shape(item["blocks"]) for item in node["items"]]))
        else:
            shape.append((node["t"], node.get("id")))
    return shape


@pytest.mark.parametrize(("en_source", "ko_source"), BOUNDARY_PAIRS)
def test_pair_missing_fix_keeps_box_boundaries(en_source: str, ko_source: str) -> None:
    en, ko = build_pair_side("en", en_source, steps="clause"), build_pair_side("ko", ko_source, steps="clause")
    new_ids = iter(f"b-new{n}" for n in range(1, 100))

    missing = [issue for issue in check_pairs(ko, en) if issue.code == "pair_missing"]
    edits = [edit for issue in missing for edit in issue.fix]
    fixed = apply_edits(ko.parsed.source, edits)
    saved = build_pair_side("ko", apply_edits(fixed, ensure_block_ids(parse_document(fixed), make_id=lambda: next(new_ids))), steps="clause")

    assert missing
    assert read_shape(saved.tree["blocks"]) == read_shape(en.tree["blocks"])  # 다른 언어와 같은 상자 · 목록 항목 · 인용에 — 저장이 단 새 표지도 없다
    assert [issue.code for issue in check_pairs(saved, en) + check_pairs(en, saved) if issue.code == "pair_missing"] == []
    assert [issue.code for issue in check_dialect(saved.parsed)] == [issue.code for issue in check_dialect(ko.parsed)]
    utf16 = [{"start": edit.start, "end": edit.end, "text": edit.text} for edit in to_utf16_edits(ko.parsed.source, edits)]
    assert apply_utf16_edits(ko.parsed.source, utf16) == fixed  # API가 내는 UTF-16 고침도 같은 글
    for issue in missing:  # 줄은 그 고침 하나만 얹었을 때 블록이 시작하는 줄, 짝 줄(find_insert_spot)과 같은 자리
        alone = parse_document(apply_edits(ko.parsed.source, issue.fix))
        assert issue.line == next(block.line_start for block in alone.blocks if block.id == issue.block_id)
        assert find_insert_spot(ko, en, str(issue.block_id)) == (issue.fix[0].start, issue.line)


# (en, ko) — ko에 없는 블록이 en에서는 ko에 없는 상자 안에 있다
NEW_BOX_PAIRS = [
    pytest.param(
        "1. Step one {#b-st01}\n\n   ::: why\n   Because it matters {#b-wy01}\n   :::\n\n2. Step two {#b-st02}\n",
        "1. 첫 단계 {#b-st01}\n\n2. 둘째 단계 {#b-st02}\n",
        ["b-wy01"],
        id="a-why-box-in-a-step",
    ),
    pytest.param(
        "1. Step one {#b-st01}\n\n2. Step two {#b-st02}\n\n   ::: why\n   Because it matters {#b-wy01}\n\n   And it is quick {#b-wy02}\n   :::\n\n3. Step three {#b-st03}\n",
        "1. 첫 단계 {#b-st01}\n3. 셋째 단계 {#b-st03}\n",
        ["b-st02", "b-wy01"],
        id="a-step-and-its-why-box-of-two-paragraphs",
    ),
    pytest.param(
        "Intro {#b-intr}\n\n::: note\n- a {#b-li01}\n- b {#b-li02}\n\n{#b-tb01}\n| x |\n|---|\n| 1 |\n:::\n\nEnd {#b-end1}\n",
        "들어가며 {#b-intr}\n\n끝 {#b-end1}\n",
        ["b-li01"],
        id="a-note-with-a-list-and-a-table",
    ),
    pytest.param("> Intro {#b-intr}\n>\n> ::: warning\n> Hot {#b-in01}\n> :::\n", "> 들어가며 {#b-intr}\n", ["b-in01"], id="a-warning-in-a-quote"),
    pytest.param("::: note\nFirst {#b-in01}\n:::\n\nAfter {#b-af01}\n", "뒤 {#b-af01}\n", ["b-in01"], id="a-box-at-the-top"),
    pytest.param("::: note\nOnly {#b-in01}\n:::\n", "", ["b-in01"], id="a-box-into-an-empty-source"),
]


@pytest.mark.parametrize(("en_source", "ko_source", "with_fix"), NEW_BOX_PAIRS)
def test_pair_missing_fix_brings_the_box_the_block_is_in(en_source: str, ko_source: str, with_fix: list[str]) -> None:
    en, ko = make_side("en", en_source), make_side("ko", ko_source)

    missing = [issue for issue in check_pairs(ko, en) if issue.code == "pair_missing"]
    fixed = build_pair_side("ko", apply_edits(ko.parsed.source, [edit for issue in missing for edit in issue.fix]), steps="clause")

    assert [issue.block_id for issue in missing if issue.fix] == with_fix  # 한 상자는 고침 하나가 통째로 넣는다
    assert read_shape(fixed.tree["blocks"]) == read_shape(en.tree["blocks"])
    assert not [issue.code for issue in check_pairs(fixed, en) + check_pairs(en, fixed) if issue.severity == "block"]
    first = next(issue for issue in missing if issue.fix and ko.parsed.source.count(":::") == 0 and any(":::" in edit.text for edit in issue.fix))
    alone = parse_document(apply_edits(ko.parsed.source, first.fix))
    assert first.line == next(block.line_start for block in alone.blocks if block.id == first.block_id)


def test_a_block_joins_the_box_its_neighbour_already_has() -> None:
    en = make_side("en", "1. Step {#b-st01}\n\n   ::: why\n   One {#b-wy01}\n\n   Two {#b-wy02}\n   :::\n")
    ko = make_side("ko", "1. 단계 {#b-st01}\n\n   ::: why\n   하나 {#b-wy01}\n   :::\n")

    [issue] = check_pairs(ko, en)
    fixed = apply_edits(ko.parsed.source, issue.fix)

    assert issue.block_id == "b-wy02" and fixed.count("::: why") == 1
    assert read_shape(build_pair_side("ko", fixed, steps="clause").tree["blocks"]) == read_shape(en.tree["blocks"])


# (있는 쪽, 없는 쪽) — 같은 블록들인데 한쪽에만 상자가 있다
LOST_BOX_PAIRS = [
    pytest.param(
        "1. Step {#b-st01}\n\n   ::: why\n   One {#b-wy01}\n\n   Two {#b-wy02}\n   :::\n\n2. Next {#b-st02}\n",
        "1. 단계 {#b-st01}\n\n   하나 {#b-wy01}\n\n   둘 {#b-wy02}\n\n2. 다음 {#b-st02}\n",
        id="two-paragraphs-of-a-step",
    ),
    pytest.param(
        "Intro {#b-intr}\n\n::: note\n1. a {#b-li01}\n2. b {#b-li02}\n:::\n\nEnd {#b-end1}\n",
        "들어가며 {#b-intr}\n\n1. 가 {#b-li01}\n2. 나 {#b-li02}\n\n끝 {#b-end1}\n",
        id="a-whole-list",
    ),
    pytest.param(
        "> ::: warning\n> {#b-tb01}\n> | a |\n> |---|\n> | 1 |\n> :::\n",
        "> {#b-tb01}\n> | 가 |\n> |---|\n> | 1 |\n",
        id="a-table-in-a-quote",
    ),
]


@pytest.mark.parametrize(("boxed", "plain"), LOST_BOX_PAIRS)
def test_pair_box_blocks_a_box_only_one_language_has_and_puts_it_around_the_same_blocks(boxed: str, plain: str) -> None:
    en, ko = make_side("en", boxed), make_side("ko", plain)

    found = [issue for issue in check_pairs(ko, en) if issue.code == "pair_box"]
    fixed = build_pair_side("ko", apply_edits(ko.parsed.source, [edit for issue in found for edit in issue.fix]), steps="clause")

    assert {issue.severity for issue in found} == {"block"} and [bool(issue.fix) for issue in found] == [True] + [False] * (len(found) - 1)
    assert found[0].args["mine"] == "—" and found[0].args["other"] in {"why", "note", "warning"}
    assert read_shape(fixed.tree["blocks"]) == read_shape(en.tree["blocks"])
    assert not [issue for issue in check_pairs(fixed, en) if issue.code == "pair_box"]
    assert [bool(issue.fix) for issue in check_pairs(en, ko) if issue.code == "pair_box"] == [False] * len(found)  # 상자가 있는 쪽은 알리기만 한다


@pytest.mark.parametrize(
    ("boxed", "plain"),
    [
        pytest.param("::: note\nOne {#b-in01}\n\nTwo {#b-in02}\n:::\n", "하나 {#b-in01}\n\n끼운 글 {#b-xx01}\n\n둘 {#b-in02}\n", id="another-block-in-between"),
        pytest.param("::: note\nOne {#b-in01}\n\nTwo {#b-in02}\n:::\n", "하나 {#b-in01}\n", id="part-of-the-box-is-missing"),
        pytest.param("::: note\n1. a {#b-li01}\n:::\n\n2. b {#b-li02}\n", "1. 가 {#b-li01}\n2. 나 {#b-li02}\n", id="the-list-goes-on-outside-the-box"),
        pytest.param("::: why\nText {#b-in01}\n:::\n", "::: note\n글 {#b-in01}\n:::\n", id="another-kind-of-box"),
    ],
)
def test_pair_box_only_tells_when_it_cannot_put_the_box_back(boxed: str, plain: str) -> None:
    found = [issue for issue in check_pairs(make_side("ko", plain), make_side("en", boxed)) if issue.code == "pair_box"]

    assert found and not any(issue.fix for issue in found)


def test_pair_missing_fix_copies_a_table_with_its_marker_line() -> None:
    en = make_side("en", "# Purpose {#b-h001}\n\n{#b-t001}\n| a | b |\n|---|---|\n| 1 | 2 |\n\nNext. {#b-p001}\n")
    ko = make_side("ko", "# 목적 {#b-h001}\n다음. {#b-p001}\n")

    [issue] = check_pairs(ko, en)
    fixed = apply_edits(ko.parsed.source, issue.fix)

    assert read_block_text(en.parsed, en.parsed.blocks[1]) == "{#b-t001}\n| a | b |\n|---|---|\n| 1 | 2 |"
    assert read_block_text(en.parsed, en.parsed.blocks[0]) == "# Purpose {#b-h001}"
    # 아래 글과도 빈 줄로 갈라야 표의 행이 되지 않는다
    assert [(block.kind, block.id) for block in parse_document(fixed).blocks] == [("heading", "b-h001"), ("table", "b-t001"), ("paragraph", "b-p001")]


def test_pair_kind_heading_and_table_checks() -> None:
    assert check_bodies("목적 {#b-h001}\n", "# Purpose {#b-h001}\n") == [("pair_kind", "block", {"mine": "para", "other": "heading"})]
    assert check_bodies("## 칭량 {#b-h001}\n", "### Weighing {#b-h001}\n") == [("pair_heading", "block", {"mine": 2, "other": 3})]
    assert check_bodies("## 6.2 칭량 {#b-h001}\n", "## 6.3 Weighing {#b-h001}\n") == []  # 적어 둔 번호는 견주지 않는다 — 지우라는 검사가 따로 있고, 수로 읽지도 않는다
    assert check_bodies("## 6.2 칭량 {#b-h001}\n", "## Weighing {#b-h001}\n") == []
    assert check_bodies("1. 켠다. {#b-p001}\n2. 끈다. {#b-p002}\n", "3. Turn on. {#b-p001}\n4. Turn off. {#b-p002}\n") == []  # 목록에 적은 번호도
    assert check_bodies("1.5 g을 넣는다. {#b-p001}\n", "Add 1.5 g. {#b-p001}\n") == []  # 짧은 번호로 시작하는 문단은 글의 수
    table_3x2 = "{#b-t001}\n| 가 | 나 |\n|---|---|\n| 1 | 2 |\n| 3 | 4 |\n"
    table_3x3 = "{#b-t001}\n| a | b | c |\n|---|---|---|\n| 1 | 2 | x |\n| 3 | 4 | y |\n"
    assert check_bodies(table_3x2, table_3x3) == [("pair_table_size", "block", {"mine": "3×2", "other": "3×3"})]
    merged = "{#b-t001}\n| 가 | 나 |\n|---|---|\n| 1 | 2 |\n| ^^ | 4 |\n"
    plain = "{#b-t001}\n| a | b |\n|---|---|\n| 1 | 2 |\n| x | 4 |\n"
    assert check_bodies(merged, plain) == [("pair_table_merge", "block", {})]


def test_a_heading_numbered_in_one_language_only_is_a_difference_each_side_can_fix() -> None:
    """한쪽 제목에만 번호가 없으면 그 뒤의 장 번호가 두 언어에서 모두 어긋난다."""
    ko = make_side("ko", "# 작업 지시 {#b-h001 .no-number}\n\n# 준비 {#b-h002}\n")
    en = make_side("en", "# Instruction {#b-h001 .ai-draft}\n\n# Preparation {#b-h002}\n")

    [in_ko], [in_en] = check_pairs(ko, en), check_pairs(en, ko)

    assert list_found([in_ko, in_en]) == [
        ("pair_heading_number", "block", {"mine": "unnumbered", "other": "numbered"}), ("pair_heading_number", "block", {"mine": "numbered", "other": "unnumbered"}),
    ]  # fmt: skip
    counted, plain = apply_edits(ko.parsed.source, in_ko.fix), apply_edits(en.parsed.source, in_en.fix)
    assert "# 작업 지시 {#b-h001}\n" in counted and "# Instruction {#b-h001 .no-number .ai-draft}\n" in plain  # 초안 표시는 그대로다
    assert check_pairs(ko.reparse(counted), en) == check_pairs(en.reparse(plain), ko) == []


def test_a_number_that_is_missing_because_of_the_title_above_is_told_there_only() -> None:
    ko, en = "# 부록 {#b-h001 .no-number}\n\n## 표 {#b-h002%s}\n", "# Appendix {#b-h001%s}\n\n## Table {#b-h002}\n"

    assert [(issue.code, issue.block_id) for issue in check_pairs(make_side("ko", ko % ""), make_side("en", en % ""))] == [("pair_heading_number", "b-h001")]
    assert check_bodies(ko % " .no-number", en % " .no-number") == []  # 둘 다 이미 번호가 없다 — 보이는 차이가 없다
    assert [code for code, *_ in check_bodies("# 부록 {#b-h001 .no-number}\n", "## Appendix {#b-h001}\n")] == ["pair_heading", "pair_heading_number"]


def test_a_number_typed_where_the_app_counts_none_is_text() -> None:
    ko, en = "# 부록 {#b-h001 .no-number}\n\n## 1.1 표 {#b-h002}\n", "# Appendix {#b-h001 .no-number}\n\n## 1.2 Table {#b-h002}\n"

    assert check_bodies(ko, en) == [("pair_numbers", "warn", {"mine": "1.1", "other": "1.2"})]
    assert make_side("ko", ko).blocks["b-h002"].plain == "1.1 표" and make_side("ko", ko.replace(" .no-number", "")).blocks["b-h002"].plain == "표"


def test_switching_the_number_leaves_the_hash_of_the_text_alone() -> None:
    """번호가 있는지는 글이 아니다 — 확인한 초안 · 번역 확인 결과 · 들여오기 확인 목록이 "글이 바뀌었다"가 되지 않게."""
    numbered, plain = make_side("ko", "# 부록 {#b-h001}\n"), make_side("ko", "# 부록 {#b-h001 .no-number}\n")

    assert numbered.blocks["b-h001"].text_hash == plain.blocks["b-h001"].text_hash
    assert hash_block(numbered.parsed, numbered.parsed.blocks[0]) == hash_block(plain.parsed, plain.parsed.blocks[0])


def test_changing_the_widths_of_a_table_leaves_the_hash_of_the_text_alone() -> None:
    """구분 줄은 표의 모양이다(S28) — 열 사이를 끌었다고 확인한 초안 · 번역 확인 결과 · 들여오기 확인 목록이 "글이 바뀌었다"가 되지 않고, 두 언어의 폭은 달라도 된다."""
    table = "{#b-t001}\n| 가 | 나 |\n|---|---|\n| 1 | 2 |\n"
    fitted, typed = make_side("ko", table), make_side("ko", table.replace("|---|---|", "| :--------- | ---- |"))
    edited = make_side("ko", table.replace("| 2 |", "| 3 |"))

    assert fitted.blocks["b-t001"].text_hash == typed.blocks["b-t001"].text_hash != edited.blocks["b-t001"].text_hash
    assert hash_block(fitted.parsed, fitted.parsed.blocks[0]) == hash_block(typed.parsed, typed.parsed.blocks[0]) != hash_block(edited.parsed, edited.parsed.blocks[0])
    assert check_bodies(table, "{#b-t001}\n| A | B |\n| -------- | ---- |\n| 1 | 2 |\n") == []


def test_pair_missing_fix_brings_the_heading_without_its_number() -> None:
    ko, en = make_side("ko", "# 준비 {#b-h002}\n"), make_side("en", "# Instruction {#b-h001 .no-number .ai-draft}\n\n# Preparation {#b-h002}\n")

    [issue] = check_pairs(ko, en)

    assert "# Instruction {#b-h001 .no-number}\n\n# 준비 {#b-h002}\n" in apply_edits(ko.parsed.source, issue.fix)


def test_pair_icons_numbers_same_text() -> None:
    assert check_bodies(":icon[goggles] :icon[gloves] 착용 {#b-p001}\n", "Wear :icon[goggles] {#b-p001}\n") == [
        ("pair_icons", "block", {"mine": "goggles, gloves", "other": "goggles"})
    ]
    assert check_bodies("30분 동안 섞는다. {#b-p001}\n", "Mix for 45 minutes. {#b-p001}\n") == [
        ("pair_numbers", "warn", {"mine": "30", "other": "45"})
    ]
    assert check_bodies("값 1, 2, 3, 4, 5, 6 {#b-p001}\n", "Values {#b-p001}\n") == [  # 쪽마다 다섯까지
        ("pair_numbers", "warn", {"mine": "1, 2, 3, 4, 5, …", "other": "—"})
    ]
    assert check_bodies("## Weighing {#b-h001}\n", "## Weighing {#b-h001}\n") == [("pair_same_text", "warn", {})]
    assert check_bodies("N/A {#b-p001}\n", "N/A {#b-p001}\n") == []
    assert check_bodies("끝. {#b-p001}\n", "끝. {#b-p001}\n") == [("pair_same_text", "warn", {})]  # 한글은 한 글자도 낱말이다
    code = "{{#b-f001}}\n```text\nwait {n} min\n```\n"
    assert check_bodies(code.format(n=30), code.format(n=45)) == []  # 코드 글은 수 · 같은 글을 보지 않는다
    # 흐름도는 이제 본다(D49) — 2단계에는 그림의 글을 읽지 못해 쉬었다. "30분" ↔ "45분"은 흐름도에서도 가장 위험하다. 나머지는 test_flowchart_pairs.py
    flow = "{{#b-f001}}\n```mermaid\nflowchart TD\nA[{n} min] --> B\n```\n"
    assert check_bodies(flow.format(n=30), flow.format(n=45)) == [("pair_numbers", "warn", {"mine": "30", "other": "45"})]


def test_pair_order_uses_english_order_on_both_sides() -> None:
    en = make_side("en", "Alpha {#b-aaaa}\n\nBeta {#b-bbbb}\n\nGamma {#b-cccc}\n")
    ko = make_side("ko", "알파 {#b-aaaa}\n\n감마 {#b-cccc}\n\n베타 {#b-bbbb}\n")

    from_ko, from_en = check_pairs(ko, en), check_pairs(en, ko)

    assert [(issue.code, issue.block_id, issue.line) for issue in from_ko] == [("pair_order", "b-bbbb", 13)]  # 줄은 그쪽 원문의 줄
    assert [(issue.code, issue.block_id, issue.line) for issue in from_en] == [("pair_order", "b-bbbb", 11)]


def test_pair_front_matter_fields() -> None:
    ko = build_pair_side("ko", FRONT_KO + "# 목적 {#b-h001}\n", steps="clause")
    en = build_pair_side("en", FRONT_EN.replace('rev: "4"', 'rev: "5"') + "# Purpose {#b-h001}\n", steps="clause")
    no_doc_no = build_pair_side("en", FRONT_EN.replace('doc_no: "SOP-QA-001"\n', "") + "# Purpose {#b-h001}\n", steps="clause")
    broken = build_pair_side("en", "---\nrev: [5\n---\n\n# Purpose {#b-h001}\n", steps="clause")

    assert [(issue.code, issue.line, dict(issue.args)) for issue in check_pairs(ko, en)] == [
        ("pair_front_matter", 0, {"field": "rev", "mine": "4", "other": "5"})
    ]
    assert [(issue.code, issue.line, dict(issue.args)) for issue in check_pairs(en, ko)] == [
        ("pair_front_matter", 0, {"field": "rev", "mine": "5", "other": "4"})
    ]
    assert list_found(check_pairs(ko, no_doc_no)) == [("pair_front_matter", "block", {"field": "doc_no", "mine": "SOP-QA-001", "other": "—"})]
    assert check_pairs(ko, broken) == []  # 못 읽는 머리는 템플릿 검사(front_matter_invalid)가 알린다


def test_blocks_without_ids_are_not_paired() -> None:
    en = make_side("en", "# Purpose {#b-h001}\n\nNew text without a marker yet.\n")
    ko = make_side("ko", "# 목적 {#b-h001}\n\n표지가 아직 없는 새 글\n")

    assert check_pairs(ko, en) == [] and check_pairs(en, ko) == []


def test_a_repeated_marker_pairs_its_first_block() -> None:
    en = make_side("en", "Weigh. {#b-p001}\n")
    ko = make_side("ko", "칭량한다. {#b-p001}\n\nWeigh. {#b-p001}\n")  # 붙여 넣은 사본 — 저장이 둘째를 새 표지로 바꾼다(D12)

    assert check_pairs(ko, en) == [] and check_pairs(en, ko) == []


def test_pair_checks_are_pure() -> None:
    stdlib_ok = {"bisect", "collections", "dataclasses", "decimal", "functools", "hashlib", "math", "re", "typing", "unicodedata"}
    app_ok = {"app.dialect", "app.pairs.check", "app.pairs.flowcharts", "app.pairs.links", "app.pairs.numbers", "app.pairs.units", "app.pairs.wrong_lang", "app.templates.numbering"}
    root = pathlib.Path(__file__).resolve().parents[2] / "app" / "pairs"
    for path in (root / name for name in ("__init__.py", "numbers.py", "units.py", "wrong_lang.py", "flowcharts.py", "links.py", "check.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""] if isinstance(node, ast.ImportFrom) else []
            for name in names:
                assert name.split(".")[0] in stdlib_ok or name in app_ok or name.startswith("app.dialect."), (
                    f"{path.name} imports {name} — the pair checks stay pure (stdlib, app.dialect, app.templates.numbering). "
                    "Put DB or API code in its own module (partner.py, rows.py, router.py) and import that module directly, not from app/pairs/__init__.py"
                )
