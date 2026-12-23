"""Clause numbers (S9 · S10) — headings and step lists are counted from where they stand; nothing the author typed decides a number."""

import random
import re
import time

import pytest

from app.dialect import build_doc_tree, parse_document, render_html
from app.dialect.numbers import StepNumbers, number_clauses


def count(source: str, steps: StepNumbers = "clause") -> list[str]:
    return [f"{number.label} {number.kind}" for number in number_clauses(parse_document(source), steps=steps)]


def test_headings_count_by_level() -> None:
    source = "# A\n\n## B\n\n## C\n\n### D\n\n# E\n\n## F\n"

    assert count(source) == ["1 heading", "1.1 heading", "1.2 heading", "1.2.1 heading", "2 heading", "2.1 heading"]


def test_a_missing_level_counts_as_one() -> None:
    assert count("# A\n\n### B\n\n### C\n\n## D\n") == ["1 heading", "1.1.1 heading", "1.1.2 heading", "1.2 heading"]
    assert count("### A\n") == ["1.1.1 heading"]


def test_steps_go_on_with_the_clause_number_across_text_tables_and_bullets() -> None:
    source = "# A\n\n## B\n\n### C\n\n1. a\n1. b\n\n글\n\n| 가 |\n|---|\n| 1 |\n\n- 점\n\n7. c\n\n#### D\n\n1. e\n\n### E\n\n1. f\n"

    assert count(source) == [
        "1 heading", "1.1 heading", "1.1.1 heading", "1.1.1.1 step", "1.1.1.2 step", "1.1.1.3 step", "1.1.1.4 heading", "1.1.1.4.1 step", "1.1.2 heading", "1.1.2.1 step",
    ]  # fmt: skip


def test_nested_steps_go_one_deeper_and_the_typed_marker_does_not_matter() -> None:
    source = "# A\n\n5. a\n\n   3. b\n   3. c\n\n      글\n\n      1. d\n5. e\n"

    assert count(source) == ["1 heading", "1.1 step", "1.1.1 step", "1.1.2 step", "1.1.2.1 step", "1.2 step"]


def test_lists_inside_a_bullet_a_quote_or_a_box_stay_plain() -> None:
    source = "# A\n\n- 점\n  1. x\n\n> 1. x\n\n::: note\n1. x\n:::\n\n1. a\n\n   ::: why\n   1. x\n   :::\n\n   - 점\n     1. x\n\n   1. b\n"

    assert count(source) == ["1 heading", "1.1 step", "1.1.1 step"]


def test_headings_inside_a_list_a_quote_or_a_box_are_not_counted() -> None:
    assert count("# A\n\n- # x\n\n> # x\n\n::: note\n# x\n:::\n\n1. # x\n\n# B\n") == ["1 heading", "1.1 step", "2 heading"]


def test_before_the_first_heading_steps_start_at_one() -> None:
    assert count("1. a\n   1. b\n2. c\n") == ["1 step", "1.1 step", "2 step"]


def test_plain_steps_leave_only_the_headings() -> None:
    assert count("# A\n\n1. a\n\n## B\n\n1. b\n", "plain") == ["1 heading", "1.1 heading"]


def test_each_number_knows_its_line_depth_and_block() -> None:
    source = "# A {#b-0001}\n\n1. 글 {#b-0002}\n{#b-0003}\n2. | 가 |\n   |---|\n   | 1 |\n3. ::: why\n   까닭 {#b-0004}\n   :::\n4. 1. 안쪽 {#b-0005}\n5. 표지 없는 글\n6. - 점 {#b-0006}\n"

    found = [(number.line, number.label, number.depth, number.block_id) for number in number_clauses(parse_document(source))]

    assert found == [
        (0, "1", 1, "b-0001"),
        (2, "1.1", 2, "b-0002"),
        (4, "1.2", 2, "b-0003"),
        (7, "1.3", 2, "b-0004"),
        (10, "1.4", 2, None),  # the words belong to the step inside — one block carries one number
        (10, "1.4.1", 3, "b-0005"),
        (11, "1.5", 2, None),
        (12, "1.6", 2, "b-0006"),
    ]


def test_the_tree_carries_the_same_numbers_and_the_depth_of_the_section() -> None:
    source = "앞 글\n\n# A\n\n## B\n\n글\n\n1. a\n   1. b\n\n- 1. x\n\n---\n\n> # 인용\n"

    blocks = build_doc_tree(parse_document(source), steps="clause")["blocks"]

    assert [(block["t"], block["depth"], block.get("number"), block.get("steps")) for block in blocks] == [
        ("para", 0, None, None), ("heading", 1, "1", None), ("heading", 2, "1.1", None), ("para", 2, None, None), ("list", 2, None, True), ("list", 2, None, None), ("hr", 2, None, None),
        ("quote", 2, None, None),
    ]  # fmt: skip
    steps, bullets, quote = blocks[4], blocks[5], blocks[7]
    assert (steps["items"][0]["number"], steps["items"][0]["blocks"][1]["items"][0]["number"]) == ("1.1.1", "1.1.1.1")
    assert "number" not in bullets["items"][0]["blocks"][0]["items"][0] and "number" not in quote["blocks"][0]
    assert not any("depth" in block for block in (*steps["items"][0]["blocks"], *quote["blocks"]))


def test_the_same_numbers_with_the_list_and_without() -> None:
    source = "# A\n\n1. a\n2. b\n"
    clause, plain = (build_doc_tree(parse_document(source), steps=steps) for steps in ("clause", "plain"))

    assert clause["blocks"][1]["steps"] is True and "steps" not in plain["blocks"][1]
    assert plain["blocks"][0]["number"] == "1" and "number" not in plain["blocks"][1]["items"][0]


# --- headings without a number ---


def test_a_heading_without_a_number_takes_none_and_neither_does_what_is_below_it() -> None:
    source = (
        "# A\n\n# X {#b-0001 .no-number}\n\n1. x\n\n## Y\n\n1. y\n\n### Z\n\n# B\n\n## C\n\n1. c\n\n"
        "## D {#b-0002 .ai-draft .no-number}\n\n1. d\n   1. e\n\n### F {#b-0003 .no-number}\n\n## G\n\n1. g\n"
    )

    assert count(source) == ["1 heading", "2 heading", "2.1 heading", "2.1.1 step", "2.2 heading", "2.2.1 step"]
    assert count(source, "plain") == ["1 heading", "2 heading", "2.1 heading", "2.2 heading"]


@pytest.mark.parametrize("seed", range(6))
def test_the_numbers_around_it_go_on_as_if_it_were_not_there(seed: int) -> None:
    rng = random.Random(seed)
    lines: list[str] = []
    counted: list[str] = []  # the same document without those headings and everything below them
    muted = 0
    for index in range(200):
        level, is_unnumbered = rng.choice((0, 0, 0, 1, 2, 2, 3, 4)), rng.random() < 0.2  # level 0 is a step
        line = f"{'#' * level or '1.'} 글 {{#b-{index:04d}{' .no-number' if level and is_unnumbered else ''}}}"
        if level and (muted == 0 or level <= muted):
            muted = level if is_unnumbered else 0
        lines.append(line)
        counted += [line] if muted == 0 else []

    def read(sources: list[str]) -> list[tuple[str | None, str]]:
        return [(number.block_id, number.label) for number in number_clauses(parse_document("\n\n".join(sources)))]

    assert 0 < len(counted) < len(lines) and read(lines) == read(counted)


def test_a_heading_without_a_number_stands_where_its_level_stands() -> None:
    source = "# A\n\n## X {#b-0001 .no-number}\n\n글\n\n1. a\n\n### Y\n"
    tree = build_doc_tree(parse_document(source), steps="clause")

    assert [(block["t"], block["depth"], block.get("number"), block.get("steps")) for block in tree["blocks"]] == [
        ("heading", 1, "1", None), ("heading", 2, None, None), ("para", 2, None, None), ("list", 2, None, None), ("heading", 3, None, None),
    ]  # fmt: skip
    html = render_html(tree, icons={})
    assert '<h2 data-depth="2" data-line="2" data-block-id="b-0001">X</h2>' in html and '<ol data-depth="2" data-line="6"><li data-line="6">' in html
    assert "no-number" not in html


def test_a_tree_without_numbers_cannot_be_drawn() -> None:
    tree = build_doc_tree(parse_document("# A\n"), steps=None)

    assert "number" not in tree["blocks"][0]
    with pytest.raises(ValueError, match="without clause numbers"):
        render_html(tree, icons={})


@pytest.mark.parametrize("seed", range(6))
def test_every_counted_number_is_drawn_once_and_in_order(seed: int) -> None:
    rng = random.Random(seed)
    lines: list[str] = []
    for index in range(120):
        kind = rng.choice(["heading", "step", "step", "nested", "text", "bullet", "box"])
        lines += {
            "heading": [f"{'#' * rng.randint(1, 6)} 제목 {index}", ""], "step": [f"{rng.randint(0, 99)}. 단계 {index}"], "nested": [f"1. 겉 {index}", f"   1. 속 {index}"],
            "text": ["", f"글 {index}", ""], "bullet": ["", f"- 점 {index}", f"  1. 점 속 {index}", ""], "box": ["", "::: note", f"1. 상자 속 {index}", ":::", ""],
        }[kind]  # fmt: skip
    parsed = parse_document("\n".join(lines))

    labels = [number.label for number in number_clauses(parsed)]
    drawn = re.findall(r'<span class="md-number">([^<]+)</span>', render_html(build_doc_tree(parsed, steps="clause"), icons={}))

    assert drawn == labels and len(set(labels)) == len(labels)
    assert sorted(labels, key=lambda label: [int(part) for part in label.split(".")]) == labels


def test_counting_a_long_document_is_linear() -> None:
    def measure(size: int) -> float:
        parsed = parse_document("# A\n\n" + "1. 단계\n" * size)
        started = time.perf_counter()
        number_clauses(parsed)
        return time.perf_counter() - started

    small, large = min(measure(2_000) for _ in range(3)), min(measure(16_000) for _ in range(3))

    assert large < max(small, 0.001) * 8 * 4
