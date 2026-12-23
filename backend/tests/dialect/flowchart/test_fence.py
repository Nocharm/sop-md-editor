"""울타리 가르기 — 목록 · 인용 · 상자 안 흐름도의 머리를 떼고 읽고 다시 붙여 쓴다."""

import pytest

from app.dialect import build_doc_tree, parse_document
from app.dialect.flowchart.fence import (
    FenceBlock,
    format_flowchart_block,
    join_fence_block,
    read_fence_prefix,
    split_fence_block,
)
from app.dialect.flowchart.mermaid import format_flowchart, read_flowchart
from app.dialect.flowchart.types import Arrow, Box, Flowchart
from app.dialect.tree import read_fence_lines, read_fence_text

FENCE = "```"

CASES = {
    "top": f"{{#b-f001}}\n{FENCE}mermaid\nflowchart TD\n A[가] --> B[나]\n{FENCE}\n\n뒤 글\n",
    "list": f"1. 단계 {{#b-p001}}\n\n   {{#b-f001}}\n   {FENCE}mermaid\n   flowchart TD\n     A[가] --> B[나]\n   {FENCE}\n\n2. 다음 {{#b-p002}}\n",
    "list first line": f"- {FENCE}mermaid\n  flowchart TD\n  A[가] --> B[나]\n  {FENCE}\n- 다음\n",
    "nested list": f"- 하나\n  1. 둘\n\n     {FENCE}mermaid\n     flowchart TD\n     A[가] --> B[나]\n     {FENCE}\n",
    "quote": f"> 인용\n>\n> {FENCE}mermaid\n> flowchart TD\n> A[가] --> B[나]\n> {FENCE}\n",
    "quote with a blank line": f"> {FENCE}mermaid\n> flowchart TD\n>\n> A[가] --> B[나]\n> {FENCE}\n",
    "marker glued to a quote": f">- {FENCE}mermaid\n>   flowchart TD\n>   A[가] --> B[나]\n>   {FENCE}\n> 뒤\n",
    "number glued to a quote": f">1. {FENCE}mermaid\n>    flowchart TD\n>    A[가] --> B[나]\n>    {FENCE}\n>2. 다음\n",
    "marker glued to an inner quote": f"- >- {FENCE}mermaid\n  >   flowchart TD\n  >   A[가] --> B[나]\n  >   {FENCE}\n- 다음\n",
    "tab after a glued marker": f">-\t{FENCE}mermaid\n>    flowchart TD\n>    A[가] --> B[나]\n>    {FENCE}\n>-\t다음\n",
    "box in list": f"1. 단계\n\n   ::: note\n   {FENCE}mermaid\n   flowchart TD\n   A[가] --> B[나]\n   {FENCE}\n   :::\n2. 다음\n",
    "tilde longer": "~~~~ mermaid\nflowchart TD\nA[가] --> B[나]\n~~~~\n끝\n",
    "four backticks": "````mermaid\nflowchart TD\nA[가] --> B[나]\n````\n",
    "unclosed": f"{FENCE}mermaid\nflowchart TD\nA[가] --> B[나]\n",
    "unclosed in list": f"- {FENCE}mermaid\n  flowchart TD\n  A[가] --> B[나]\n",
}


def read_block(block: FenceBlock):
    chart, issues = read_flowchart(block.body)
    assert chart is not None
    assert issues == []
    return chart


@pytest.mark.parametrize("name", list(CASES))
def test_split_read_write_read(name: str) -> None:
    source = CASES[name]
    block = split_fence_block(source)
    assert block is not None
    assert block.info == "mermaid"
    chart = read_block(block)
    assert [(b.id, b.text) for b in chart.boxes] == [("A", "가"), ("B", "나")]
    # 안쪽 줄만 쓴 것은 처음 글의 안쪽만 바꾼다
    written = format_flowchart_block(chart, block)
    again = split_fence_block(written)
    assert again is not None
    assert (again.before, again.opening, again.prefix, again.closing, again.after) == (block.before, block.opening, block.prefix, block.closing, block.after)
    assert [(b.id, b.kind, b.text) for b in read_block(again).boxes] == [(b.id, b.kind, b.text) for b in chart.boxes]
    # 줄 머리 — 안쪽 줄마다 같은 머리
    for line in written.split("\n")[len(block.before) + 1 : len(block.before) + 1 + len(block.body.split("\n"))]:
        assert line.startswith(block.prefix.rstrip())
    # 울타리 밖 줄은 글자 그대로
    assert written.split("\n")[: len(block.before) + 1] == source.split("\n")[: len(block.before) + 1]
    assert tuple(written.split("\n")[len(written.split("\n")) - len(block.after) :]) == block.after


@pytest.mark.parametrize("name", list(CASES))
def test_document_shape_stays_the_same(name: str) -> None:
    source = CASES[name]
    block = split_fence_block(source)
    assert block is not None
    after = format_flowchart_block(read_block(block), block)

    def shape(text: str):
        def walk(blocks):
            return [(b["t"], b.get("id"), walk(b.get("blocks", [])), [walk(i["blocks"]) for i in b.get("items", [])]) for b in blocks]

        return walk(build_doc_tree(parse_document(text), steps="clause")["blocks"])

    assert shape(after) == shape(source)


def test_changing_the_graph_rewrites_only_inside() -> None:
    source = CASES["list"]
    block = split_fence_block(source)
    assert block is not None
    chart = read_block(block)
    bigger = Flowchart(chart.direction, (*chart.boxes, Box("C", "decision", "다?")), (*chart.arrows, Arrow("B", "C")))
    written = format_flowchart_block(bigger, block)
    assert written.startswith("1. 단계 {#b-p001}\n\n   {#b-f001}\n   ```mermaid\n   flowchart TD\n")
    assert '   C{"다?"}' in written
    assert written.endswith("   ```\n\n2. 다음 {#b-p002}\n")


def test_unclosed_fence_stays_unclosed() -> None:
    block = split_fence_block(CASES["unclosed"])
    assert block is not None
    assert block.closing is None
    assert not format_flowchart_block(read_block(block), block).rstrip().endswith("```")


def test_closing_needs_same_character_and_enough_length() -> None:
    source = "````mermaid\nflowchart TD\nA --> B\n```\n~~~~\n````\n뒤"
    block = split_fence_block(source)
    assert block is not None
    assert block.body.split("\n")[-3:] == ["A --> B", "```", "~~~~"]  # 짧은 닫는 글 · 다른 글자는 안쪽
    assert block.after == ("뒤",)


def test_marker_and_intro_lines_are_untouched() -> None:
    block = split_fence_block(CASES["list"])
    assert block is not None
    assert block.before == ("1. 단계 {#b-p001}", "", "   {#b-f001}")
    assert block.after[-2:] == ("2. 다음 {#b-p002}", "")
    assert block.prefix == "   "


def test_prefix_of_opening_lines() -> None:
    assert read_fence_prefix("```mermaid") == ""
    assert read_fence_prefix("   ```mermaid") == "   "
    assert read_fence_prefix("- ```mermaid") == "  "
    assert read_fence_prefix("12. ```mermaid") == "    "
    assert read_fence_prefix("> ```mermaid") == "> "
    assert read_fence_prefix("> - ```mermaid") == ">   "
    assert read_fence_prefix("글 ```mermaid") == ""  # 울타리 줄이 아니면 빈 머리
    # ">" 바로 뒤의 목록 표시 — 그 자리가 빈칸이 되면 인용이 하나를 먹는다. 처음에는 한 칸 모자라 안쪽 줄이 목록 밖으로 나가고 뒤 글이 코드가 됐다
    assert read_fence_prefix(">- ```mermaid") == ">   "
    assert read_fence_prefix(">10. ```mermaid") == ">     "
    assert read_fence_prefix(">>- ```mermaid") == ">>   "
    assert read_fence_prefix(">- > ```mermaid") == ">   > "
    assert read_fence_prefix(">-\t```mermaid") == ">    "  # 탭은 원래 폭(두 칸)의 빈칸으로 — 한 칸 밀려 폭이 달라진다
    assert read_fence_prefix("> -\t```mermaid") == ">  \t"  # 밀리지 않으면 그대로 둔다


def test_no_fence_and_code_in_text() -> None:
    assert split_fence_block("그냥 글\n둘째 줄") is None
    assert split_fence_block("글 ```mermaid` 뒤") is None
    assert split_fence_block("```x`\n글") is None  # 정보 글에 백틱이 있으면 울타리가 아니다


def test_not_mermaid_is_reported_by_info() -> None:
    block = split_fence_block("```python\nprint(1)\n```")
    assert block is not None
    assert block.info == "python"  # 흐름도인지는 부르는 쪽이 본다


def test_new_block_without_a_fence() -> None:
    chart = Flowchart("TD", (Box("n1", "terminal", "시작"), Box("n2", "terminal", "끝")), (Arrow("n1", "n2"),))
    text = format_flowchart_block(chart)
    block = split_fence_block(text)
    assert block is not None
    assert block.info == "mermaid"
    assert read_block(block).boxes == read_flowchart(block.body)[0].boxes
    assert text.startswith("```mermaid\nflowchart TD\n")
    assert text.endswith("\n```")


def test_join_with_empty_body() -> None:
    block = split_fence_block(CASES["quote"])
    assert block is not None
    joined = join_fence_block(block, "")
    assert joined.split("\n")[-2:] == ["> ```", ""]
    assert "flowchart" not in joined


@pytest.mark.parametrize(
    "source",
    [
        "- ```mermaid\n  flowchart TD\n\tA[가] --> B[나]\n  B --> C\n- 다음\n",  # 탭으로 들여쓴 안쪽 줄 — 처음에는 여기서 울타리가 끝난 줄 알았다
        "- 항목\n\n     ```mermaid\n  flowchart TD\n  A[가] --> B[나]\n\n뒤\n",  # 여는 줄보다 얕아도 항목 안이다
        "- 항목\n\n  ```mermaid\n  flowchart TD\n  A[가] --> B[나]\n     ```\n  뒤\n",  # 여는 줄보다 깊은 닫는 줄
        "- ```mermaid\n  flowchart TD\n  A[가] --> B[나]\n\n\n",
    ],
    ids=["tab", "shallow", "deep-closing", "blank-tail"],
)
def test_the_lines_the_parser_saw_decide_where_the_fence_ends(source: str) -> None:
    parsed = parse_document(source)
    token = next(token for token in parsed.tokens if token.type == "fence")

    block = split_fence_block(source, read_fence_lines(token))

    assert block is not None and format_flowchart(read_block(block)) == format_flowchart(read_flowchart(read_fence_text(token))[0])
    written = format_flowchart_block(Flowchart("LR", (Box("Z", "process", "새"),), ()), block)
    [again] = [token for token in parse_document(written).tokens if token.type == "fence"]
    assert read_fence_text(again).rstrip("\n") == 'flowchart LR\n    Z["새"]'  # 안쪽이 통째로 바뀌고 옛 줄이 남지 않는다
    assert [token.content for token in parse_document(written).tokens if token.type == "inline"] == [token.content for token in parsed.tokens if token.type == "inline"]


def test_lines_less_indented_than_the_prefix_are_still_read() -> None:
    source = "- ```mermaid\n  flowchart TD\n\n A --> B\n  ```\n"
    block = split_fence_block(source)
    assert block is not None
    assert block.body.split("\n") == ["flowchart TD", "", "A --> B"]
