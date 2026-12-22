"""검토(opus)가 짚은 것을 못 박는 시험 — 읽기 · 쓰기 · 울타리 머리 · 그리기 한도 · 동시 계산."""

import threading
import time
from dataclasses import replace

import pytest

import app.dialect.flowchart.view as view_module
from app.dialect.flowchart.draw import draw_flowchart, is_drawable
from app.dialect.flowchart.fence import join_fence_block, split_fence_block
from app.dialect.flowchart.mermaid import escape_label, format_flowchart, read_flowchart
from app.dialect.flowchart.routes import ROUTE_WORK_LIMIT, estimate_route_work
from app.dialect.flowchart.cells import place_boxes
from app.dialect.flowchart.types import MAX_ARROWS, MAX_FLOWCHART_CHARS, MAX_LABEL_CHARS, Arrow, Box, Flowchart
from app.dialect.flowchart.view import read_flowchart_block


def read(source: str):
    chart, issues = read_flowchart(source)
    assert chart is not None, issues
    return chart, [(issue.code, issue.line) for issue in issues]


# --- 읽기 ------------------------------------------------------------------------------------


def test_other_link_before_inline_label_keeps_the_box_between() -> None:
    chart, issues = read("flowchart TD\nA --o B --> C")
    assert [box.id for box in chart.boxes] == ["A", "B", "C"] and [(a.source, a.target) for a in chart.arrows] == [("A", "B"), ("B", "C")]
    assert issues == [("flowchart_syntax", 1)]  # 다른 선은 보통 화살표로 읽고 알린다


def test_inline_label_glued_to_an_id_is_reported() -> None:
    assert read("flowchart TD\nA--No-->B")[1] == [("flowchart_syntax", 1)]  # 진짜 Mermaid는 id의 일부로 읽을 수 있다
    assert read("flowchart TD\nA -- No --> B")[1] == []
    assert read('flowchart TD\nA["가"]--No-->B')[1] == []


@pytest.mark.parametrize(
    "line",
    ['A[""] --> B', 'A --> |""| B', "A[/a] --> B", 'A["direction TB"] --> B', 'A["x %%{ y"] --> B', "A[direction LR] --> B", "A[\\a] --> B"],
)
def test_things_real_mermaid_reads_differently_are_reported(line: str) -> None:
    assert read(f"flowchart TD\n{line}")[1] == [("flowchart_syntax", 1)]


def test_the_writer_escapes_what_real_mermaid_would_misread() -> None:
    for text in ("direction TB", "Direction lr 방향", "앞 %%{ 뒤", "  `코드`", "줄\n  `둘째`", "A--No-->B", ""):
        chart = Flowchart("TD", (Box("a", "process", text), Box("b", "process", "x")), (Arrow("a", "b", text),))
        back, issues = read_flowchart(format_flowchart(chart))
        assert issues == [], (text, format_flowchart(chart))
        assert back is not None and back.boxes[0].text == "\n".join(line.strip() for line in text.split("\n")).strip() or text.strip() == ""
    assert escape_label("  `x`") == "#96;x`"  # 빈칸을 뗀 뒤 맨 앞이 백틱이면 마크다운 글


def test_directive_before_the_header_is_reported_and_the_rest_is_read() -> None:
    chart, issues = read("%%{init: {'theme': 'base'}}%%\nflowchart TD\nA --> B")
    assert issues == [("flowchart_syntax", 0)] and len(chart.boxes) == 2


@pytest.mark.parametrize("items", ["A:0,1 B:2,1", "A:100,1 B:2,1", "A:1,1 B:2", "A:1,1 b:2,x", "A:1,1 B:2,1 A:3,3", ""])
def test_wrong_grid_items_are_reported_not_dropped_silently(items: str) -> None:
    chart, issues = read(f"flowchart TD\n%% grid {items}\nA --> B")
    assert issues == [("flowchart_syntax", 1)]
    assert all(1 <= row <= 99 and 1 <= column <= 99 for row, column in chart.cells.values())


def test_grid_keeps_the_good_items_beside_the_bad_ones() -> None:
    chart, issues = read("flowchart TD\n%% grid A:1,1 B:0,0 C:99,99\nA --> B --> C")
    assert dict(chart.cells) == {"A": (1, 1), "C": (99, 99)} and issues == [("flowchart_syntax", 1)]


def test_label_limit_is_measured_on_the_decoded_text() -> None:
    ok = "&#35;" * MAX_LABEL_CHARS  # 날 글은 2,500자지만 푼 글은 500자
    chart, issues = read(f'flowchart TD\nA["{ok}"] --> B')
    assert issues == [] and len(chart.boxes[0].text) == MAX_LABEL_CHARS
    chart, issues = read(f'flowchart TD\nA["{"&#35;" * (MAX_LABEL_CHARS + 1)}"] --> B')
    assert issues == [("flowchart_syntax", 1)] and len(chart.boxes[0].text) == MAX_LABEL_CHARS


def test_too_big_by_characters_counts_what_it_can() -> None:
    source = "flowchart TD\n" + "\n".join(f'n{k}["가"] --> n{k + 1}["나"]' for k in range(1_000))
    assert len(source) > MAX_FLOWCHART_CHARS
    _, issues = read_flowchart(source)
    assert issues[0].code == "flowchart_too_big" and issues[0].args["boxes"] > 1000 and issues[0].args["arrows"] == 1_000


def test_cells_cannot_be_changed_through_the_graph() -> None:
    chart, _ = read("flowchart TD\n%% grid A:1,1\nA --> B")
    with pytest.raises(TypeError):
        chart.cells["B"] = (2, 1)  # type: ignore[index]
    assert chart.cells == {"A": (1, 1)} and replace(chart, cells={"B": (3, 3)}).cells == {"B": (3, 3)}


def test_thousands_of_bad_lines_are_read_quickly() -> None:
    started = time.perf_counter()
    _, issues = read("flowchart TD\nA --> B\n" + "?\n" * 9_900)
    assert len(issues) == 9_900 and time.perf_counter() - started < 1.0


# --- 쓰기 ------------------------------------------------------------------------------------


@pytest.mark.parametrize("comment", ["그냥 글", "%%{init}%%", "%% 두\n줄", "%% 두\r줄"])
def test_writer_refuses_comments_that_would_not_read_back_as_one_comment(comment: str) -> None:
    chart = Flowchart("TD", (Box("a", "process", "x"),), (), comments=(comment,))
    with pytest.raises(ValueError, match="comment"):
        format_flowchart(chart)


def test_writer_refuses_text_longer_than_the_reader_accepts() -> None:
    boxes = tuple(Box(f"n{k}", "process", '"' * MAX_LABEL_CHARS) for k in range(10))  # 따옴표는 #quot;로 여섯 배가 된다
    with pytest.raises(ValueError, match="character limit"):
        format_flowchart(Flowchart("TD", boxes, ()))


# --- 울타리 머리 -------------------------------------------------------------------------------


@pytest.mark.parametrize("opening", ["> > ```mermaid", ">>```mermaid", ">  >   ```mermaid", "> - ```mermaid"])
def test_nested_quotes_are_stripped_in_every_marker_style(opening: str) -> None:
    quote = opening[: opening.index("`")]
    inner = quote.replace("-", " ")
    for row_quote in {inner, ">>" if inner.count(">") == 2 else inner}:  # 두 겹이면 `>>` 꼴 줄도 같은 겹
        md = f"{opening}\n{row_quote}A[x] --> B\n{row_quote}C --> D\n{inner}```"
        block = split_fence_block(md)
        assert block is not None and block.body.split("\n") == ["A[x] --> B", "C --> D"], (opening, row_quote, block.body)
        again = split_fence_block(join_fence_block(block, block.body))
        assert again is not None and again.body == block.body


# --- 그리기 한도 · 동시 계산 -----------------------------------------------------------------------


def make_staircase(count: int, returns: int) -> Flowchart:
    ids = [f"n{k}" for k in range(count)]
    arrows = [Arrow(a, b) for a, b in zip(ids, ids[1:], strict=False)] + [Arrow(ids[k], ids[k // 3]) for k in range(5, count, 5)][:returns]
    return Flowchart("TD", tuple(Box(i, "process", i) for i in ids), tuple(arrows), {i: (k + 1, k + 1) for k, i in enumerate(ids)})


def test_hand_drawn_staircase_of_sixty_boxes_still_draws() -> None:
    chart = make_staircase(60, 11)
    assert is_drawable(chart)
    started = time.perf_counter()
    draw_flowchart(chart)
    assert time.perf_counter() - started < 5.0


def test_a_big_scattered_chart_is_refused_instead_of_taking_seconds() -> None:
    import random

    rng = random.Random(2)
    cells: set[tuple[int, int]] = {(k % 30 + 1, k % 30 + 1) for k in range(30)}
    while len(cells) < 60:
        cells.add((rng.randint(1, 30), rng.randint(1, 30)))
    placed = dict(zip((f"n{k}" for k in range(60)), sorted(cells), strict=True))
    chart = Flowchart("TD", tuple(Box(i, "process", "가") for i in placed), tuple(Arrow(f"n{rng.randrange(60)}", f"n{rng.randrange(60)}") for _ in range(120)), placed)
    assert estimate_route_work(place_boxes(chart), chart.arrows) > ROUTE_WORK_LIMIT
    assert not is_drawable(chart)
    with pytest.raises(ValueError, match="over the drawing limits"):
        draw_flowchart(chart)
    view = read_flowchart_block(format_flowchart(chart))
    assert view.drawing is None and view.svg is None and "flowchart_too_big" in [i.code for i in view.issues]


def test_the_same_text_called_from_threads_is_calculated_once(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[int] = []
    real = view_module.draw_flowchart

    def slow(chart: Flowchart):
        calls.append(1)
        time.sleep(0.2)
        return real(chart)

    monkeypatch.setattr(view_module, "draw_flowchart", slow)
    view_module.clear_flowchart_caches()
    content = "flowchart TD\nA --> B --> C --> thread"
    results: list[object] = []
    threads = [threading.Thread(target=lambda: results.append(read_flowchart_block(content))) for _ in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(calls) == 1 and len(results) == 6 and all(result is results[0] for result in results)


# --- 길 찾기 예산 · 글마다 잠금 -------------------------------------------------------------------------


def count_pops(chart: Flowchart) -> int:
    import app.dialect.flowchart.routes as routes

    made: list[routes._Router] = []

    class Counting(routes._Router):
        def __init__(self, *args, **kwargs) -> None:  # noqa: ANN002, ANN003
            super().__init__(*args, **kwargs)
            made.append(self)

    original = routes._Router
    routes._Router = Counting  # type: ignore[misc]
    try:
        draw_flowchart(chart)
    finally:
        routes._Router = original  # type: ignore[misc]
    return made[-1].pops


def test_the_hand_drawn_staircase_fits_the_pop_budget_with_room() -> None:
    from app.dialect.flowchart.routes import ROUTE_POP_BUDGET

    assert count_pops(make_staircase(60, 11)) < ROUTE_POP_BUDGET * 0.8


def test_repeated_and_self_arrows_stay_cheap_and_scattered_cells_stay_inside_the_budget() -> None:
    import random

    boxes2 = (Box("a", "process", "가"), Box("b", "process", "나"))
    boxes60 = tuple(Box(f"n{k}", "process", "가") for k in range(60))
    cases = {
        "120 arrows between the same two boxes": Flowchart("TD", boxes2, tuple(Arrow("a", "b") for _ in range(MAX_ARROWS)), {"a": (1, 1), "b": (6, 6)}),
        "120 alternating": Flowchart("TD", boxes2, tuple(Arrow("a", "b") if k % 2 else Arrow("b", "a") for k in range(MAX_ARROWS)), {"a": (1, 1), "b": (6, 6)}),
        "60 self arrows": Flowchart("TD", boxes60, tuple(Arrow(f"n{k}", f"n{k}") for k in range(60)), {f"n{k}": (k + 1, k + 1) for k in range(60)}),
    }
    rng = random.Random(1)
    spots = sorted({(rng.randint(1, 12), rng.randint(1, 12)) for _ in range(400)})[:60]
    cases["scattered 12x12"] = Flowchart("TD", boxes60, tuple(Arrow(f"n{rng.randrange(60)}", f"n{rng.randrange(60)}") for _ in range(MAX_ARROWS)), dict(zip((f"n{k}" for k in range(60)), spots, strict=True)))
    for name, chart in cases.items():
        started = time.perf_counter()
        try:
            draw_flowchart(chart)
        except ValueError:
            pass  # refused is fine — taking long is not
        assert time.perf_counter() - started < 2.5, name


def test_a_search_over_the_pop_budget_stops_with_value_error_and_the_view_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.dialect.flowchart.routes as routes

    monkeypatch.setattr(routes, "ROUTE_POP_BUDGET", 3)
    chart = make_staircase(10, 2)
    with pytest.raises(ValueError, match="work budget"):
        draw_flowchart(chart)
    view_module.clear_flowchart_caches()
    content = format_flowchart(chart)
    view = read_flowchart_block(content)
    assert view.drawing is None and view.svg is None and view.is_over_budget
    assert "flowchart_too_big" not in [issue.code for issue in view_module.read_flowchart_text(content).issues]
    view_module.clear_flowchart_caches()


def test_a_slow_drawing_does_not_block_other_texts_or_cached_reads(monkeypatch: pytest.MonkeyPatch) -> None:
    release = threading.Event()
    started = threading.Event()
    real = view_module.draw_flowchart

    def gated(chart: Flowchart):
        if chart.boxes[0].id == "slow":
            started.set()
            assert release.wait(5)
        return real(chart)

    monkeypatch.setattr(view_module, "draw_flowchart", gated)
    view_module.clear_flowchart_caches()
    cached = read_flowchart_block("flowchart TD\nA --> B")
    slow = "flowchart TD\nslow --> B"
    holder: list[object] = []
    worker = threading.Thread(target=lambda: holder.append(read_flowchart_block(slow)))
    worker.start()
    try:
        assert started.wait(5)
        began = time.perf_counter()
        assert read_flowchart_block("flowchart TD\nA --> B") is cached  # a cached text needs no lock
        other = read_flowchart_block("flowchart TD\nC --> D")  # another text is drawn while the slow one runs
        assert other.drawing is not None and time.perf_counter() - began < 1.0
    finally:
        release.set()
        worker.join()
    assert holder and read_flowchart_block(slow) is holder[0]
    view_module.clear_flowchart_caches()


# --- 닫는 줄을 파서와 맞춘다 ----------------------------------------------------------------------------


def fence_end_by_parser(markdown: str) -> tuple[int, int]:
    """파서(markdown-it)가 본 울타리 토큰의 (처음 줄, 끝 줄 다음)."""
    from app.dialect import parse_document

    tokens = [token for token in parse_document(markdown).tokens if token.type == "fence"]
    assert len(tokens) == 1 and tokens[0].map is not None
    return tokens[0].map[0], tokens[0].map[1]


@pytest.mark.parametrize(
    "markdown",
    [
        "```mermaid\nflowchart TD\n    A --> B\n    ```\n    C --> D\n```\n뒤 글",  # 안쪽의 네 칸 들여쓴 ```는 닫는 줄이 아니다
        "```mermaid\nflowchart TD\n    A --> B\n   ```\n뒤 글",  # 세 칸까지는 닫는 줄
        "- 항목\n\n  ```mermaid\n  flowchart TD\n  A --> B\n      ```\n  C --> D\n  ```\n\n뒤 글",
        "- 항목\n\n  ```mermaid\n  flowchart TD\n  A --> B\n\n다음 문단",  # 닫지 않은 울타리 — 항목이 끝나면 울타리도 끝난다
        "> ```mermaid\n> flowchart TD\n> A --> B\n\n다음 문단",
        "```mermaid\nflowchart TD\nA --> B\n\n다음 줄",  # 머리가 없으면 글 끝까지
    ],
    ids=["inner-4-spaces", "close-3-spaces", "list-inner-4", "unclosed-in-list", "unclosed-in-quote", "unclosed-top"],
)
def test_the_fence_splitter_ends_the_fence_where_the_parser_does(markdown: str) -> None:
    block = split_fence_block(markdown)
    start, end = fence_end_by_parser(markdown)

    assert block is not None and len(block.before) == start
    rows = markdown.split("\n")
    inner_end = start + 1 + len(block.body.split("\n")) if block.body or block.closing is not None else start + 1
    closing = 1 if block.closing is not None else 0
    assert len(rows) - len(block.after) == inner_end + closing  # the split covers the lines before "after" exactly
    if block.closing is not None:
        assert end == inner_end + 1  # the parser's end (exclusive) is the line after the closing fence
    else:
        assert end <= inner_end + 1
        assert ("다음 문단" in "\n".join(block.after)) if "다음 문단" in markdown else ("다음 줄" in block.body and block.after == ())  # the text after the container stays outside; the top-level fence runs to the end
    assert join_fence_block(block, block.body) == markdown  # putting it back changes nothing
