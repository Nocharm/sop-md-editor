"""read_flowchart_block — 울타리 안 글 → 그래프 · 이슈 · 그림 값 · SVG, 캐시와 한도."""

from dataclasses import FrozenInstanceError

import pytest

from app.dialect.flowchart.types import MAX_ARROWS, MAX_BOXES, MAX_FLOWCHART_CHARS
import app.dialect.flowchart.view as view_module
from app.dialect.flowchart.view import VIEW_CACHE_SIZE, read_flowchart_block, read_flowchart_text
from tests.dialect.flowchart.mermaid_samples import CASES


def codes(view) -> list[str]:
    return [issue.code for issue in view.issues]


def test_readable_chart_has_everything() -> None:
    view = read_flowchart_block(CASES["2-branch-merge"])
    assert view.chart is not None and view.drawing is not None and view.svg is not None
    assert view.issues == () and view.svg.startswith("<svg")
    assert [box.id for box in view.drawing.boxes] == [box.id for box in view.chart.boxes]


def test_unreadable_text_has_no_chart_and_no_svg() -> None:
    for content in ("", "이건 흐름도가 아니다", "flowchart TD\n"):
        view = read_flowchart_block(content)
        assert (view.chart, view.drawing, view.svg) == (None, None, None)
        assert "flowchart_empty" in codes(view), content


def test_lines_that_could_not_be_read_are_reported_and_the_rest_is_drawn() -> None:
    view = read_flowchart_block('flowchart TD\n    A["가"] --> B["나"]\n    subgraph X\n    end')
    assert "flowchart_syntax" in codes(view) and view.drawing is not None and view.svg is not None


def test_too_many_boxes_or_arrows_or_characters_are_not_drawn() -> None:
    many_boxes = "flowchart TD\n" + "\n".join(f'    n{k}["상자 {k}"]' for k in range(MAX_BOXES + 1))
    many_arrows = 'flowchart TD\n    A["가"]\n    B["나"]\n' + "\n".join("    A --> B" for _ in range(MAX_ARROWS + 1))
    long_text = 'flowchart TD\n    A["' + "가" * MAX_FLOWCHART_CHARS + '"] --> B["나"]'
    for content in (many_boxes, many_arrows, long_text):
        view = read_flowchart_block(content)
        assert codes(view).count("flowchart_too_big") == 1  # 읽는 동안 걸린다 — 그래프 검사가 또 내지 않는다
        assert view.chart is None and view.drawing is None and view.svg is None


def test_at_the_limit_it_still_draws() -> None:
    boxes = "\n".join(f'    n{k}["상자 {k}"]' for k in range(MAX_BOXES))
    arrows = "\n".join(f"    n{k} --> n{k + 1}" for k in range(MAX_BOXES - 1))
    view = read_flowchart_block(f"flowchart TD\n{boxes}\n{arrows}")
    assert "flowchart_too_big" not in codes(view) and view.drawing is not None


def test_same_text_gives_the_same_cached_value_and_it_cannot_be_changed() -> None:
    view_module.clear_flowchart_caches()
    first = read_flowchart_block(CASES["1-line6"])
    assert read_flowchart_block(CASES["1-line6"]) is first
    assert read_flowchart_text(CASES["1-line6"]) is read_flowchart_text(CASES["1-line6"])
    with pytest.raises(FrozenInstanceError):
        first.svg = "x"  # type: ignore[misc]
    assert isinstance(first.issues, tuple) and read_flowchart_text.cache_info().maxsize == VIEW_CACHE_SIZE == 128


def test_other_text_gives_a_new_value() -> None:
    assert read_flowchart_block(CASES["1-line6"]) is not read_flowchart_block(CASES["3-loop-back"])
    assert read_flowchart_block(CASES["1-line6"]).svg != read_flowchart_block(CASES["3-loop-back"]).svg


def test_an_id_only_box_with_a_very_long_id_is_a_syntax_issue() -> None:
    from app.dialect.flowchart.types import MAX_ID_CHARS

    view = read_flowchart_block(f'flowchart TD\n    A["가"] --> B["나"]\n    {"x" * (MAX_ID_CHARS + 1)}')
    assert "flowchart_syntax" in codes(view) and view.drawing is not None
    assert all(box.id != "x" * (MAX_ID_CHARS + 1) for box in view.chart.boxes)
    ok = read_flowchart_block(f'flowchart TD\n    {"x" * MAX_ID_CHARS} --> B["나"]')
    assert ok.issues == () and ok.drawing is not None
