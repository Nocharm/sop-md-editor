"""Links inside a document (S13) — what the views draw, what the save step writes into the source, and links that lead nowhere."""

import random
import re
import time

import pytest

from app.dialect import ParsedDocument, apply_edits, build_doc_tree, check_dialect, ensure_block_ids, parse_document, render_html
from app.dialect.links import follow_own_labels, list_links
from app.dialect.positions import read_visible_text

HEAD = "# 가 {#b-a001}\n\n## 나 {#b-b001}\n\n"
STEPS = "\n1. 첫 단계 {#b-s001}\n2. 둘째 {#b-s002}\n"
LABELS = ("5.3.2", "1.1 세척", "세척 단계", "2.5 mL", "**7.1** 굵게", "3", "4\\.2 가")


def draw(source: str) -> str:
    return render_html(build_doc_tree(parse_document(source), steps="clause"), icons={})


def follow(source: str) -> str:
    parsed = parse_document(source)
    return apply_edits(parsed.source, follow_own_labels(parsed, steps="clause"))


def list_dead(source: str) -> list[tuple[str, int, str | None, str]]:
    """(이름표, 줄, 블록 표지, 고친 원문)."""
    parsed = parse_document(source)
    issues = [issue for issue in check_dialect(parsed) if issue.code == "link_target_missing"]
    assert all(issue.severity == "block" for issue in issues)
    return [(str(issue.args["label"]), issue.line, issue.block_id, apply_edits(parsed.source, issue.fix)) for issue in issues]


def test_a_link_is_drawn_with_the_number_its_target_has_now() -> None:
    html = draw(HEAD + "[9.9 세척](#b-b001)과 [**7.1** 굵게](#b-b001), [세척 단계](#b-s002), [2.2](#b-s002)에 따른다. {#b-p001}\n" + STEPS)

    assert '<a class="md-ref" href="#b-b001" data-ref="b-b001">1.1 세척</a>과 <a class="md-ref" href="#b-b001" data-ref="b-b001"><strong>1.1</strong> 굵게</a>' in html
    assert '<a class="md-ref" href="#b-s002" data-ref="b-s002">세척 단계</a>, <a class="md-ref" href="#b-s002" data-ref="b-s002">1.1.2</a>에' in html
    assert "target=" not in html and "rel=" not in html


def test_links_in_headings_tables_and_captions_are_drawn_too() -> None:
    source = HEAD + "### [9](#b-a001) 참고 {#b-h001}\n\n{#b-t001}\n| [9.9](#b-b001) | 값 |\n|---|---|\n| a \\| [9.9](#b-b001) | 2 |\n\n![그림 [9.9](#b-b001)](asset:a-abcd1234) {#b-f001}\n"

    html = draw(source)

    assert html.count('data-ref="b-b001">1.1</a>') == 3 and 'data-ref="b-a001">1</a> 참고</h3>' in html
    assert follow(source) == source.replace("9.9", "1.1").replace("[9]", "[1]")


def test_a_target_without_a_number_or_plain_steps_leave_the_label() -> None:
    source = HEAD + "[1.2](#b-t001) [5.5](#b-s001) {#b-p001}\n" + STEPS + "\n{#b-t001}\n| 가 |\n|---|\n| 1 |\n"
    plain = render_html(build_doc_tree(parse_document(source), steps="plain"), icons={})

    assert 'data-ref="b-t001">1.2</a> <a class="md-ref" href="#b-s001" data-ref="b-s001">1.1.1</a>' in draw(source)
    assert 'data-ref="b-s001">5.5</a>' in plain and follow_own_labels(parse_document(source), steps="plain") == []


def test_a_heading_without_a_number_and_all_below_it_leave_the_label() -> None:
    source = "# 작업 지시 {#b-h001 .no-number}\n\n## 준비 {#b-h002}\n\n1. 켠다. {#b-s001}\n\n# 절차 {#b-h003}\n\n[3](#b-h001) [3.1 준비](#b-h002) [3.1.1](#b-s001) [3](#b-h003) {#b-p001}\n"

    assert follow(source) == source.replace("[3](#b-h003)", "[1](#b-h003)") and list_dead(source) == []
    assert '#b-h001" data-ref="b-h001">3</a>' in draw(source) and 'data-ref="b-h003">1</a>' in draw(source)


def test_the_source_gets_the_number_the_views_already_show() -> None:
    source = HEAD + "앞 [9.9 세척][go] · [2\\.2](<#b-s001> '제목') · [**7.1**\n굵게](#b-b001) · `[9.9](#b-b001)` · [**5**.3.2](#b-b001) {#b-p001}\n" + STEPS + "\n[go]: #b-b001\n"

    followed = follow(source)

    assert followed == source.replace("[9.9 세척]", "[1.1 세척]").replace("2\\.2", "1.1.1").replace("**7.1**", "**1.1**")
    assert follow(followed) == followed


def test_a_label_waits_for_the_next_save_when_a_marker_stands_inside_the_paragraph() -> None:
    source = HEAD + "앞 {#b-p001} [9.9](#b-b001) 뒤 {#b-p002}\n"
    parsed = parse_document(source)

    assert follow(source) == source and '>1.1</a>' in draw(source)
    assert "[1.1](#b-b001)" in follow(apply_edits(source, ensure_block_ids(parsed)))


@pytest.mark.parametrize(
    ("body", "label", "line", "fixed"),
    [
        ("세척은 [5.3.2 세척](#b-gone)에 따른다. {#b-p001}\n", "5.3.2 세척", 0, "세척은 5.3.2 세척에 따른다. {#b-p001}\n"),
        ("글\n둘째 줄 [**5.3**](#5.3) 끝 {#b-p001}\n", "5.3", 1, "글\n둘째 줄 **5.3** 끝 {#b-p001}\n"),
        ("[5. 절차](#b-gone) 참조 {#b-p001}\n", "5. 절차", 0, "5\\. 절차 참조 {#b-p001}\n"),
        ("1. [5](#b-gone). 절차 {#b-p001}\n", "5", 0, "1. 5\\. 절차 {#b-p001}\n"),
        ("> - [- 항목](#b-gone) {#b-p001}\n", "- 항목", 0, "> - \\- 항목 {#b-p001}\n"),
        ("[](#b-gone) 글 {#b-p001}\n", "—", 0, " 글 {#b-p001}\n"),
    ],
)
def test_a_link_to_nothing_blocks_and_the_fix_keeps_the_words(body: str, label: str, line: int, fixed: str) -> None:
    assert list_dead(body) == [(label, line, "b-p001", fixed)]
    before, after = (build_doc_tree(parse_document(source), steps="clause")["blocks"] for source in (body, fixed))
    assert [block["t"] for block in before] == [block["t"] for block in after]
    assert "<a" not in draw(body) and list_dead(fixed) == []


def test_a_link_to_nothing_in_a_table_row_names_that_row() -> None:
    source = "{#b-t001}\n| 가 | 나 |\n|---|---|\n| 1 | [5.3](#b-gone) |\n"

    assert list_dead(source) == [("5.3", 3, "b-t001", source.replace("[5.3](#b-gone)", "5.3"))]


@pytest.mark.parametrize("body", ["[5.3.2] (#b-a001)", "[5.3.2](#b-a001", "[5.3.2](b-a001)", "5.3.2(#b-a001)", "[5.3.2](#b-a001 .ai-draft)"])
def test_a_link_that_reads_as_text_is_warned_about(body: str) -> None:
    issues = [(issue.code, issue.severity, issue.line) for issue in check_dialect(parse_document(f"# 가 {{#b-a001}}\n\n{body}\n"))]

    assert issues == [("link_malformed", "warn", 2)]


def test_a_good_link_and_a_link_in_code_have_no_issue() -> None:
    assert check_dialect(parse_document("# 가 {#b-a001}\n\n[1](#b-a001) [밖](https://a.b/#b-gone)\n")) == []


def test_list_links_tells_where_each_link_stands() -> None:
    source = "# [1](#b-a001) {#b-a001}\n\n- 가 [나](#b-p001) {#b-p001}\n"
    links = list_links(parse_document(source))

    assert [(link.target, link.label, link.line, link.block_id) for link in links] == [("b-a001", "1", 0, "b-a001"), ("b-p001", "나", 2, "b-p001")]
    assert [source[link.traced.start : link.traced.end] for link in links if link.traced is not None] == ["[1](#b-a001)", "[나](#b-p001)"]


@pytest.mark.parametrize("seed", range(5))
def test_following_is_settled_by_one_save_and_changes_nothing_but_numbers(seed: int) -> None:
    rng = random.Random(seed)
    lines: list[str] = []
    for index in range(80):
        link = f"[{rng.choice(LABELS)}](#b-{rng.randrange(80):04d})"
        text = rng.choice([f"글 {link} 뒤", f"{link}", f"앞 {link}, {link} 3회", "링크 없는 글"])
        lines += {0: [f"{'#' * rng.randint(1, 4)} {text}"], 1: [f"1. {text}"], 2: [text], 3: [f"- {text}"], 4: [f"> {text}"]}[index % 5]
        lines[-1] += f" {{#b-{index:04d}}}"
        lines.append("")
    source = "\n".join(lines)

    followed = follow(source)

    assert follow(followed) == followed and followed != source
    assert re.sub(r"(?<=\[)(\**)[\d.\\]+", r"\1#", source) == re.sub(r"(?<=\[)(\**)[\d.\\]+", r"\1#", followed)
    assert read_all(parse_document(source), "clause") == read_all(parse_document(followed), None)  # 저장한 글은 화면이 이미 보이던 글이다


def read_all(parsed: ParsedDocument, steps: str | None) -> list[str]:
    """블록마다 보이는 글 — steps가 None이면 이름표도 원문에 적힌 그대로다."""
    found: list[str] = []
    stack = list(build_doc_tree(parsed, steps=steps)["blocks"])  # type: ignore[arg-type]
    while stack:
        node = stack.pop(0)
        if "c" in node:
            found.append(read_visible_text(node))
        stack = [*node.get("blocks", ()), *(block for item in node.get("items", ()) for block in item["blocks"]), *stack]
    return found


def test_many_links_are_followed_in_linear_time() -> None:
    def measure(count: int) -> float:
        parsed = parse_document(HEAD + "\n\n".join(f"[9.9](#b-b001) 글 {{#b-{n:06d}}}" for n in range(count)) + "\n")
        started = time.perf_counter()
        assert len(follow_own_labels(parsed, steps="clause")) == count
        return time.perf_counter() - started

    small, large = min(measure(300) for _ in range(3)), min(measure(2_400) for _ in range(3))

    assert large < max(small, 0.002) * 8 * 4


# --- 흐름도 상자의 링크 -----------------------------------------------------------------------------------

CHART = '```mermaid\nflowchart TD\n    n1["세척"] --> n2["건조"]\n    click n1 href "#b-b001"\n    click n2 href "#b-gone"\n```\n'


def test_a_box_that_leads_nowhere_blocks_and_the_fix_takes_the_line_out() -> None:
    source = HEAD + "{#b-w001}\n" + CHART
    [issue] = check_dialect(parse_document(source))

    assert (issue.code, issue.severity, issue.line, issue.block_id) == ("link_target_missing", "block", 9, "b-w001")
    assert issue.args == {"label": "건조", "box": "건조", "id": "n2"}
    assert list_dead(source) == [("건조", 9, "b-w001", source.replace('    click n2 href "#b-gone"\n', ""))]


@pytest.mark.parametrize(
    ("source", "fixed"),
    [
        ("".join(f"> {line}\n" for line in CHART.splitlines()), "".join(f"> {line}\n" for line in CHART.splitlines() if "gone" not in line)),
        ("1. 단계\n\n" + "".join(f"   {line}\n" for line in CHART.splitlines()), "1. 단계\n\n" + "".join(f"   {line}\n" for line in CHART.splitlines() if "gone" not in line)),
        (CHART.replace('    click n2 href "#b-gone"\n', "").replace('"#b-b001"', '"#b-b001"; click n2 href "#b-gone"; n2 --> n1'), CHART.replace('    click n2 href "#b-gone"\n', "").replace('"#b-b001"', '"#b-b001"; ; n2 --> n1')),
        (CHART.removesuffix("\n```\n"), CHART.removesuffix('    click n2 href "#b-gone"\n```\n')),
    ],
    ids=["in a quote", "in a list", "with other statements on its line", "in a fence that is not closed"],
)
def test_the_fix_of_a_box_touches_only_its_own_statement(source: str, fixed: str) -> None:
    [(box, _, _, changed)] = list_dead(HEAD + source)

    assert (box, changed) == ("건조", HEAD + fixed) and list_dead(changed) == []


def test_a_linked_box_of_the_tree_knows_its_target_and_its_place() -> None:
    [node] = [block for block in build_doc_tree(parse_document(HEAD + CHART), steps="clause")["blocks"] if block["t"] == "flowchart"]

    assert [box.get("ref") for box in node["boxes"]] == ["b-b001", "b-gone"]
    assert all(0 <= box["x"] <= box["x"] + box["w"] <= node["w"] and 0 <= box["y"] <= box["y"] + box["h"] <= node["h"] for box in node["boxes"])
    assert 'data-box-id="n1" data-ref="b-b001"' in draw(HEAD + CHART)
