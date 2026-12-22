"""울타리 안 글 → 흐름도 한 벌(그래프 · 이슈 · 그림 값 · SVG)(순수). 타자마다 도는 미리보기에서 고친 그림만 다시 계산하려고 글을 열쇠로 캐시한다."""

from dataclasses import dataclass
from functools import lru_cache
from threading import Lock

from app.dialect.flowchart.check import check_flowchart
from app.dialect.flowchart.draw import FlowDrawing, draw_flowchart
from app.dialect.flowchart.mermaid import read_flowchart
from app.dialect.flowchart.svg import render_svg
from app.dialect.flowchart.types import Flowchart
from app.dialect.types import Issue

VIEW_CACHE_SIZE = 128  # 문서 몇 개의 흐름도를 한꺼번에 — 올리면 메모리(그림 하나 수십 KB), 내리면 타자마다 다시 그린다


@dataclass(frozen=True)
class FlowchartView:
    chart: Flowchart | None  # 못 읽었으면 None
    issues: tuple[Issue, ...]  # 읽기 이슈 + 그래프 검사, 줄은 울타리 안 줄
    drawing: FlowDrawing | None  # 못 읽었거나 한도를 넘으면 None
    svg: str | None


_lock = Lock()  # 스레드에서 같은 글을 함께 부르면 한 번만 계산한다 — 그리는 데 1초쯤 걸릴 수 있어 둘이 같이 돌지 않게(잠금 하나면 충분)


def read_flowchart_block(content: str) -> FlowchartView:
    """울타리 안 글 → 흐름도 한 벌. 캐시가 같은 값을 돌려주므로 받은 쪽은 고치지 않는다(비교 표시는 render_svg(marks)로 새로 쓴다)."""
    with _lock:
        return _read_flowchart_block(content)


@lru_cache(maxsize=VIEW_CACHE_SIZE)
def _read_flowchart_block(content: str) -> FlowchartView:
    chart, issues = read_flowchart(content)
    if chart is None:
        return FlowchartView(None, tuple(issues), None, None)
    issues = [*issues, *check_flowchart(chart, len(content))]
    try:
        drawing = draw_flowchart(chart)
    except ValueError:  # 읽기가 이미 수 · 글자 한도를 걸고, 그리개는 칸을 흩어 놓은 큰 그림(길 찾기가 몇 초)도 거른다
        if not any(issue.code == "flowchart_too_big" for issue in issues):
            issues.append(Issue("flowchart_too_big", "block", 0, {"boxes": len(chart.boxes), "arrows": len(chart.arrows)}))
        return FlowchartView(chart, tuple(issues), None, None)
    return FlowchartView(chart, tuple(issues), drawing, render_svg(drawing))


read_flowchart_block.cache_info = _read_flowchart_block.cache_info  # type: ignore[attr-defined]
read_flowchart_block.cache_clear = _read_flowchart_block.cache_clear  # type: ignore[attr-defined]
