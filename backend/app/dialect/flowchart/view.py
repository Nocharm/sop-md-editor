"""울타리 안 글 → 흐름도(그래프 · 이슈) 읽기와 그림 한 벌(그림 값 · SVG)(순수). 타자마다 도는 미리보기에서 고친 그림만 다시 계산하려고 글을 열쇠로 캐시한다.

읽기(read_flowchart_text)는 싸고 파서가 부른다. 그리기(read_flowchart_block)는 길 찾기가 1초 넘게 걸릴 수 있어 나무를 만들 때(미리보기 · PDF · API)만 부른다 — 저장이 그리기를 기다리지 않게.
"""

from collections import OrderedDict
from dataclasses import dataclass
from functools import lru_cache
from threading import Lock

from app.dialect.flowchart.check import check_flowchart
from app.dialect.flowchart.draw import FlowDrawing, draw_flowchart, is_drawable
from app.dialect.flowchart.mermaid import read_flowchart
from app.dialect.flowchart.svg import render_svg
from app.dialect.flowchart.types import Flowchart
from app.dialect.types import Issue

VIEW_CACHE_SIZE = 128  # 문서 몇 개의 흐름도를 한꺼번에 — 올리면 메모리(그림 하나 수십 KB), 내리면 타자마다 다시 그린다


@dataclass(frozen=True)
class FlowchartRead:
    chart: Flowchart | None  # 못 읽었으면 None
    issues: tuple[Issue, ...]  # 읽기 이슈 + 그래프 검사 + 그릴 수 없는 크기(어림), 줄은 울타리 안 줄


@dataclass(frozen=True)
class FlowchartView:
    chart: Flowchart | None
    issues: tuple[Issue, ...]
    drawing: FlowDrawing | None  # 못 읽었거나 한도를 넘으면 None
    svg: str | None
    is_over_budget: bool = False  # 어림은 통과했지만 길 찾기의 실제 일이 예산을 넘어 그리지 못함 — 읽기 이슈에는 없는 판정이라 부르는 쪽이 flowchart_too_big으로 알린다


@lru_cache(maxsize=VIEW_CACHE_SIZE)
def read_flowchart_text(content: str) -> FlowchartRead:
    """울타리 안 글 → 그래프와 이슈. 그리지 않는다. 캐시가 같은 값을 돌려주므로 받은 쪽은 고치지 않는다."""
    chart, issues = read_flowchart(content)
    if chart is None:
        return FlowchartRead(None, tuple(issues))
    issues = [*issues, *check_flowchart(chart, len(content))]
    if not is_drawable(chart) and not any(issue.code == "flowchart_too_big" for issue in issues):  # 읽기가 이미 수 · 글자 한도를 걸고, 그리개는 칸을 흩어 놓은 큰 그림도 어림으로 거른다
        issues.append(Issue("flowchart_too_big", "block", 0, {"boxes": len(chart.boxes), "arrows": len(chart.arrows)}))
    return FlowchartRead(chart, tuple(issues))


_guard = Lock()  # 캐시와 글별 잠금 표만 짧게 지킨다 — 그리는 동안은 잡지 않는다
_cache: OrderedDict[str, FlowchartView] = OrderedDict()
_pending: dict[str, Lock] = {}  # 지금 그리는 글마다 잠금 하나 — 느린 흐름도 하나가 다른 글의 미리보기를 막지 않고, 같은 글을 함께 부르면 한 번만 그린다


def read_flowchart_block(content: str) -> FlowchartView:
    """울타리 안 글 → 흐름도 한 벌(그림 포함). 캐시가 같은 값을 돌려주므로 받은 쪽은 고치지 않는다(비교 표시는 render_svg(marks)로 새로 쓴다)."""
    with _guard:
        hit = _cache.get(content)
        if hit is not None:
            _cache.move_to_end(content)
            return hit
        lock = _pending.setdefault(content, Lock())
    with lock:
        with _guard:
            hit = _cache.get(content)
            if hit is not None:
                return hit
        view = _draw_view(content)
        with _guard:
            _cache[content] = view
            while len(_cache) > VIEW_CACHE_SIZE:
                _cache.popitem(last=False)
            _pending.pop(content, None)
        return view


def _draw_view(content: str) -> FlowchartView:
    read = read_flowchart_text(content)
    if read.chart is None or any(issue.code == "flowchart_too_big" for issue in read.issues):
        return FlowchartView(read.chart, read.issues, None, None)
    try:
        drawing = draw_flowchart(read.chart)
    except ValueError:  # 길 찾기가 예산을 넘음
        return FlowchartView(read.chart, read.issues, None, None, is_over_budget=True)
    return FlowchartView(read.chart, read.issues, drawing, render_svg(drawing))


def clear_flowchart_caches() -> None:
    """시험용 — 읽기 · 그리기 캐시를 비운다."""
    read_flowchart_text.cache_clear()
    with _guard:
        _cache.clear()
