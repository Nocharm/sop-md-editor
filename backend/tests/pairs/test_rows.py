"""Pair line and pair rows tests (D26 · D27) — where a cursor line goes in the other language, and the side by side rows."""

from app.pairs.rows import HeadingName, build_pair_rows, find_pair_line, name_heading, read_places
from tests.pairs import make_side

BODY_LINE = 9  # the front matter takes lines 0-8 (8 header lines and a blank line), the body starts on line 9

EN = "# Purpose {#b-h001}\n\nFirst step.\nSecond line of it. {#b-p001}\n\nSecond step. {#b-p002}\n"
KO = "# 목적 {#b-h001}\n\n첫 단계.\n그 둘째 줄. {#b-p001}\n\n둘째 단계. {#b-p002}\n"


def test_find_pair_line_on_a_block() -> None:
    en, ko = make_side("en", EN), make_side("ko", KO)

    first = find_pair_line(en, ko, BODY_LINE + 2)  # the first line of the paragraph
    second = find_pair_line(en, ko, BODY_LINE + 3)  # the second line of the same block

    assert first == (BODY_LINE + 2, True) and second == first


def test_find_pair_line_off_block() -> None:
    en, ko = make_side("en", EN), make_side("ko", KO)

    assert find_pair_line(en, ko, 2) == (0, True)  # inside the header
    assert find_pair_line(en, ko, BODY_LINE - 1) == (0, True)  # the blank line before the first block
    assert find_pair_line(en, ko, BODY_LINE + 1) == (BODY_LINE, True)  # a blank line goes to the block before it
    assert find_pair_line(en, ko, 500) == (BODY_LINE + 5, True)  # past the end goes to the last block


def test_find_pair_line_without_a_pair() -> None:
    en = make_side("en", EN + "\nExtra. {#b-p003}\n")
    ko = make_side("ko", KO)

    line, found = find_pair_line(en, ko, BODY_LINE + 7)

    assert found is False and line >= BODY_LINE + 5


def test_find_pair_line_without_blocks() -> None:
    en, ko = make_side("en", EN), make_side("ko", "")

    assert find_pair_line(en, ko, BODY_LINE + 2)[1] is False
    assert find_pair_line(ko, en, 5) == (0, True)


def test_pair_rows_order() -> None:
    en = make_side("en", "# A {#b-h001}\n\nOne. {#b-p001}\n\nTwo. {#b-p002}\n")
    ko = make_side("ko", "# 가 {#b-h001}\n\n둘. {#b-p002}\n\n셋. {#b-p003}\n")

    rows = build_pair_rows(en, ko, icons={"en": {}, "ko": {}})

    assert [row.block_id for row in rows] == ["front-matter", "b-h001", "b-p001", "b-p002", "b-p003"]
    by_id = {row.block_id: row for row in rows}
    assert by_id["b-p001"].sides["ko"] is None and by_id["b-p001"].sides["en"] is not None
    assert by_id["b-p003"].sides["en"] is None and by_id["b-p003"].sides["ko"] is not None
    assert by_id["b-h001"].sides["en"][0] == BODY_LINE and by_id["b-h001"].sides["ko"][0] == BODY_LINE


def test_pair_rows_out_of_order_pair_stays_at_the_english_place() -> None:
    en = make_side("en", "One. {#b-p001}\n\nTwo. {#b-p002}\n\nThree. {#b-p003}\n")
    ko = make_side("ko", "셋. {#b-p003}\n\n하나. {#b-p001}\n\n둘. {#b-p002}\n")

    rows = build_pair_rows(en, ko, icons={"en": {}, "ko": {}})

    assert [row.block_id for row in rows] == ["front-matter", "b-p001", "b-p002", "b-p003"]
    moved = next(row for row in rows if row.block_id == "b-p003")
    assert ("en", "pair_order") in [(lang, issue.code) for lang, issue in moved.issues]
    assert ("ko", "pair_order") in [(lang, issue.code) for lang, issue in moved.issues]


def test_pair_rows_wrap_list_blocks() -> None:
    en = make_side("en", "- a thing {#b-li01}\n- another {#b-li02}\n")
    ko = make_side("ko", "- 하나 {#b-li01}\n- 둘 {#b-li02}\n")

    rows = build_pair_rows(en, ko, icons={"en": {}, "ko": {}})

    second = next(row for row in rows if row.block_id == "b-li02")
    assert "<li" in second.sides["en"][1] and "<li" in second.sides["ko"][1]
    assert "another" in second.sides["en"][1] and "another" not in next(row for row in rows if row.block_id == "b-li01").sides["en"][1]


def test_pair_rows_carry_the_flowchart_issues_of_both_sides() -> None:
    chart = "{#b-flow}\n```mermaid\nflowchart TD\n    n1[\"%s\"]\n%s```\n"
    en = make_side("en", chart % ("Mix for 30 min", ""))
    ko = make_side("ko", chart % ("45분 섞는다", '    n2["격리"]\n'))

    row = next(row for row in build_pair_rows(en, ko, icons={"en": {}, "ko": {}}) if row.block_id == "b-flow")

    assert [(lang, issue.code) for lang, issue in row.issues] == [
        ("en", "pair_flowchart_boxes"), ("en", "pair_numbers"), ("ko", "pair_flowchart_boxes"), ("ko", "pair_numbers")
    ]
    assert "<svg" in row.sides["en"][1] and "격리" in row.sides["ko"][1]


def test_pair_rows_carry_both_sides_issues() -> None:
    en = make_side("en", "Take 30 minutes. {#b-p001}\n\nOnly in English. {#b-p002}\n")
    ko = make_side("ko", "45분 걸린다. {#b-p001}\n")

    rows = build_pair_rows(en, ko, icons={"en": {}, "ko": {}})

    by_id = {row.block_id: row for row in rows}
    missing = [(lang, issue) for lang, issue in by_id["b-p002"].issues if issue.code == "pair_missing"]
    assert [lang for lang, _ in missing] == ["ko"] and missing[0][1].args == {"lang": "en", "text": "Only in English."}
    assert missing[0][1].line >= BODY_LINE
    assert sorted(lang for lang, issue in by_id["b-p001"].issues if issue.code == "pair_numbers") == ["en", "ko"]


def test_pair_rows_tell_the_chapter_the_draft_mark_and_what_can_be_drafted() -> None:
    en = make_side("en", "Intro. {#b-p000}\n\n# Purpose {#b-h001}\n\n## Safety {#b-h011}\n\nOne. {#b-p001 .ai-draft}\n\n# Scope {#b-h002}\n\n둘. {#b-p002}\n")
    ko = make_side("ko", "머리말. {#b-p000}\n\n# 목적 {#b-h001}\n\n## 안전 {#b-h011}\n\n하나. {#b-p001}\n\n한국어만. {#b-p009}\n\n# 범위 {#b-h002}\n\n둘. {#b-p002}\n")

    rows = {row.block_id: row for row in build_pair_rows(en, ko, icons={"en": {}, "ko": {}}, draftable={"en": {"b-p002", "b-p009"}})}

    assert {block_id: row.chapter for block_id, row in rows.items()} == {
        "front-matter": None, "b-p000": None, "b-h001": "b-h001", "b-h011": "b-h001", "b-p001": "b-h001", "b-p009": "b-h001", "b-h002": "b-h002", "b-p002": "b-h002",
    }
    assert [block_id for block_id, row in rows.items() if row.sides["en"] is not None and row.sides["en"].is_draft] == ["b-p001"]
    assert [(lang, block_id) for block_id, row in rows.items() for lang, cell in row.sides.items() if cell is not None and cell.can_draft] == [("en", "b-p002")]
    assert rows["b-p009"].sides["en"] is None  # a block this language does not have has no cell to say it in
    assert rows["b-p002"].sides["en"].text_hash == rows["b-p002"].sides["ko"].text_hash != rows["b-p001"].sides["ko"].text_hash
    assert all(len(cell.text_hash) == 16 for row in rows.values() for cell in row.sides.values() if cell is not None)


def test_a_row_stands_under_the_nearest_heading_above_it_in_either_language() -> None:
    en = make_side("en", "Intro. {#b-p000}\n\n# Purpose {#b-h001}\n\nOne. {#b-p001}\n\n## Scope {#b-h012}\n\nTwo. {#b-p002}\n")
    ko = make_side("ko", "머리말. {#b-p000}\n\n# 목적 {#b-h001}\n\n하나. {#b-p001}\n\n## 안전 {#b-h011}\n\n한국어만. {#b-p009}\n\n## 1.2 범위 {#b-h012}\n\n둘. {#b-p002}\n")
    sides = {"en": en, "ko": ko}

    places = read_places(sides)

    assert [(block_id, place.chapter, place.heading) for block_id, place in places.items()] == [
        ("b-p000", None, None), ("b-h001", "b-h001", "b-h001"), ("b-p001", "b-h001", "b-h001"), ("b-h011", "b-h001", "b-h011"), ("b-p009", "b-h001", "b-h011"),
        ("b-h012", "b-h001", "b-h012"), ("b-p002", "b-h001", "b-h012"),
    ]
    assert {block_id: place.heading for block_id, place in read_places({"en": en}).items()} == {"b-p000": None, "b-h001": "b-h001", "b-p001": "b-h001", "b-h012": "b-h012", "b-p002": "b-h012"}
    assert name_heading(sides, "b-h012", created_lang="ko") == HeadingName("1.2", {"en": "Scope", "ko": "범위"})  # a number a person typed is not part of the name
    assert name_heading(sides, "b-h012", created_lang="en").number == "1.1"
    assert name_heading(sides, "b-h011", created_lang="en") == HeadingName("1.1", {"ko": "안전"})
    assert name_heading(sides, None, created_lang="ko") == HeadingName()


def test_a_few_rows_are_the_same_as_in_the_whole_view() -> None:
    en, ko = make_side("en", EN + "\nThird. {#b-p003}\n"), make_side("ko", KO)
    icons = {"en": {}, "ko": {}}

    whole = {row.block_id: row for row in build_pair_rows(en, ko, icons=icons)}

    assert build_pair_rows(en, ko, icons=icons, only={"b-p003", "b-p001", "b-nope"}) == [whole["b-p001"], whole["b-p003"]]
    assert build_pair_rows(en, ko, icons=icons, only={"front-matter"}) == [whole["front-matter"]] and build_pair_rows(en, ko, icons=icons, only=set()) == []


def test_the_header_row_has_a_hash_of_its_values() -> None:
    rows = [build_pair_rows(make_side("en", EN), make_side("ko", KO), icons={"en": {}, "ko": {}})[0] for _ in range(2)]

    assert rows[0] == rows[1] and rows[0].sides["en"].text_hash != rows[0].sides["ko"].text_hash
