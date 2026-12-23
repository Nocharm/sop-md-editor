"""AI draft marks in the pair check (D74) — the "pair missing" fix copies a block without its mark, the same fix can put a draft in (A4), and a mark never changes what the pair check says."""

import pytest

from app.dialect import TextEdit, apply_edits, build_doc_tree, check_dialect, parse_document
from app.pairs import build_missing_insert, build_pair_side, check_pairs
from tests.pairs import FRONT_KO, check_bodies, make_side
from tests.pairs.test_check_pairs import EN_BODY, KO_BODY
from tests.pairs.test_flowchart_pairs import EN, KO, wrap


def mark_every_marker(body: str) -> str:
    return body.replace("}", " .ai-draft}")


def test_the_pair_missing_fix_copies_a_draft_block_without_its_mark() -> None:
    ko = make_side("ko", "# 목적 {#b-h001}\n\n첫 단계. {#b-p001}\n")
    en = make_side("en", "# Purpose {#b-h001}\n\nFirst step. {#b-p001}\n\nSecond step. {#b-p002 .ai-draft}\n\n{#b-t001 .ai-draft}\n| a |\n|---|\n| 1 |\n")

    issues = [issue for issue in check_pairs(ko, en) if issue.code == "pair_missing"]
    inserts = [build_missing_insert(ko, en, str(issue.block_id)) for issue in issues]
    fixed = ko.parsed.source
    for issue in reversed(issues):
        fixed = apply_edits(fixed, issue.fix)

    assert [(TextEdit(insert.pos, insert.pos, insert.text),) for insert in inserts] == [issue.fix for issue in issues]  # one call for one block finds the same place

    assert [issue.block_id for issue in issues] == ["b-p002", "b-t001"]
    assert ".ai-draft" not in fixed and "{#b-p002}" in fixed and "{#b-t001}\n| a |" in fixed
    assert not any(block.is_draft for block in parse_document(fixed).blocks)
    assert "ai_draft" not in {issue.code for issue in check_dialect(parse_document(fixed))}


@pytest.mark.parametrize(
    "block_id, text, kind",
    [("b-p002", "둘째 단계. {#b-p002}", "paragraph"), ("b-t001", "{#b-t001}\n| 가 |\n|---|\n| 1 |", "table"), ("b-h002", "## 안전 {#b-h002}", "heading")],
)
def test_a_translated_draft_block_goes_into_the_place_of_its_twin(block_id: str, text: str, kind: str) -> None:
    ko = make_side("ko", "# 목적 {#b-h001}\n\n첫 단계. {#b-p001}\n\n# 범위 {#b-h009}\n")
    en = make_side(
        "en", "# Purpose {#b-h001}\n\nFirst step. {#b-p001}\n\nSecond step. {#b-p002}\n\n{#b-t001}\n| a |\n|---|\n| 1 |\n\n## Safety {#b-h002}\n\n# Scope {#b-h009}\n"
    )
    anchor = {"b-p002": "b-p001", "b-t001": "b-p001", "b-h002": "b-p001"}[block_id]

    insert = build_missing_insert(ko, en, block_id, anchor, text=text, is_draft=True)
    out = apply_edits(ko.parsed.source, [TextEdit(insert.pos, insert.pos, insert.text)])
    assert build_missing_insert(ko, en, block_id, text=text, is_draft=True) == insert  # the block before it is found here when the caller does not know it

    parsed = parse_document(out)
    [block] = [block for block in parsed.blocks if block.id == block_id]
    assert (block.kind, block.is_draft) == (kind, True)
    assert [b.id for b in parsed.blocks if b.is_draft] == [block_id]
    assert [b.id for b in parsed.blocks][:2] == ["b-h001", "b-p001"] and parsed.blocks[2].id == block_id  # right after its previous pair
    assert insert.line == block.line_start - (1 if kind == "table" else 0)
    assert [issue.code for issue in check_dialect(parsed)] == ["ai_draft"]
    assert out.startswith(FRONT_KO)


@pytest.mark.parametrize("text", ["## 안전 {#b-h002} ##", "안전 {#b-h002}\n----", "여러 줄\n제목 {#b-h002}\n==="])
def test_a_draft_heading_goes_in_however_its_twin_is_written(text: str) -> None:
    ko, en = make_side("ko", "# 목적 {#b-h001}\n"), make_side("en", "# Purpose {#b-h001}\n\n" + text + "\n")

    insert = build_missing_insert(ko, en, "b-h002", text=text, is_draft=True)
    out = apply_edits(ko.parsed.source, [TextEdit(insert.pos, insert.pos, insert.text)])

    assert text.replace("{#b-h002}", "{#b-h002 .ai-draft}") in out
    assert [(block.id, block.kind, block.is_draft) for block in parse_document(out).blocks] == [("b-h001", "heading", False), ("b-h002", "heading", True)]


def test_a_missing_insert_needs_a_block_of_the_other_side_and_starts_the_source_when_nothing_is_before_it() -> None:
    ko, en = make_side("ko", "나중 글. {#b-p009}\n"), make_side("en", "First. {#b-p001}\n\nLater. {#b-p009}\n")

    insert = build_missing_insert(ko, en, "b-p001", text="처음. {#b-p001}", is_draft=True)

    assert [block.id for block in parse_document(apply_edits(ko.parsed.source, [TextEdit(insert.pos, insert.pos, insert.text)])).blocks] == ["b-p001", "b-p009"]
    with pytest.raises(ValueError, match="b-nope is not in the en source"):
        build_missing_insert(ko, en, "b-nope")


def test_a_mark_in_the_text_given_to_a_missing_insert_is_not_doubled_and_a_plain_one_stays_plain() -> None:
    ko, en = make_side("ko", "# 목적 {#b-h001}\n"), make_side("en", "# Purpose {#b-h001}\n\nStep. {#b-p001}\n")

    marked = build_missing_insert(ko, en, "b-p001", "b-h001", text="단계. {#b-p001 .ai-draft}", is_draft=True)
    plain = build_missing_insert(ko, en, "b-p001", "b-h001", text="단계. {#b-p001 .ai-draft}", is_draft=False)
    default = build_missing_insert(ko, en, "b-p001", "b-h001")

    assert marked.text.count(".ai-draft") == 1 and plain.text.count(".ai-draft") == 0
    assert "{#b-p001}" in default.text and "Step." in default.text


def test_a_mark_changes_nothing_the_pair_check_says() -> None:
    ko_body = KO_BODY + "\nSame text. {#b-p004}\n\n한쪽에만 있는 글. {#b-p005}\n"
    en_body = EN_BODY + "\nSame text. {#b-p004}\n\nOne more step 30 min. {#b-p003}\n"
    marked_en = mark_every_marker(en_body)

    expected = check_bodies(ko_body, en_body)

    assert {code for code, _, _ in expected} >= {"pair_same_text", "pair_missing"}
    assert check_bodies(ko_body, marked_en) == expected
    assert check_bodies(mark_every_marker(ko_body), en_body) == expected
    ko = make_side("ko", mark_every_marker(KO_BODY))
    assert check_pairs(ko, make_side("en", EN_BODY)) == [] and build_doc_tree(ko.parsed, steps="clause")["blocks"][0].get("draft") is True


def test_a_flowchart_shape_fix_leaves_the_marker_line_of_either_side_alone() -> None:
    en_marked = wrap(EN, "b-flow").replace("{#b-flow}", "{#b-flow .ai-draft}")
    ko_short = wrap("\n".join(line for line in KO.split("\n") if "n4" not in line))  # one box and its arrow fewer than the other language
    ko, en = make_side("ko", ko_short), make_side("en", en_marked)

    fixes = [issue for issue in check_pairs(ko, en) if issue.code.startswith("pair_flowchart")]
    out = ko.parsed.source
    for issue in fixes:
        out = apply_edits(out, issue.fix)

    assert fixes and out != ko.parsed.source
    assert ".ai-draft" not in out and out.count("{#b-flow}") == 1  # the other language's mark is not copied with its shape
    assert [block.is_draft for block in parse_document(out).blocks] == [False]
    assert not [issue for issue in check_pairs(build_pair_side("ko", out, steps="clause"), en) if issue.code in ("pair_flowchart_boxes", "pair_flowchart_arrows", "pair_flowchart_layout")]
