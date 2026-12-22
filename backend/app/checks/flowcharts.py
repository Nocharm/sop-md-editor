"""흐름도 parse · draw · format API — 저장하지 않는다. 읽을 수 있는 누구나(로그인). 계약은 docs/architecture/flowchart-api.md.

판정은 app.dialect.flowchart가 한다(읽기 · 그리기 · 쓰기 · 한도). 여기는 경계에서 꼴을 거르고 그 값을 계약의 모양으로 옮기기만 한다.
"""

import re
from dataclasses import asdict
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from app.auth import get_current_user
from app.checks.router import IssueOut, build_issue_outs
from app.dialect import normalize_source, parse_document
from app.dialect.flowchart.check import check_flowchart
from app.dialect.flowchart.draw import FlowDrawing, draw_flowchart, is_drawable
from app.dialect.flowchart.fence import FenceBlock, format_flowchart_block, split_fence_block
from app.dialect.flowchart.mermaid import format_flowchart, read_flowchart
from app.dialect.flowchart.types import MAX_ARROWS, MAX_BOXES, MAX_FLOWCHART_CHARS, MAX_ID_CHARS, MAX_LABEL_CHARS, Arrow, Box, Flowchart
from app.dialect.tree import is_flowchart_fence
from app.dialect.types import Issue
from app.errors import raise_rule
from app.text_input import StoredText

router = APIRouter(prefix="/api/dialect/flowcharts", tags=["flowcharts"])

MAX_BLOCK_MARKDOWN_CHARS = MAX_FLOWCHART_CHARS * 2  # 블록 줄 그대로의 글 — 울타리 안쪽 한도의 두 배(표지 · 목록 도입 줄 · 인용 머리 몫). 넘으면 422
MIN_CELL, MAX_CELL = 1, 99  # 칸의 범위 — 화면이 보낼 수 있는 행 · 열보다 넉넉하다
MAX_COMMENTS = 50  # 자리 줄이 아닌 %% 줄의 수 — 넘으면 too_big(주석이 글 한도를 우회하지 않게)
# 본문 꼴의 거친 한도 — 상자 60 · 화살표 120 · 글 500자 거절은 flowchart_invalid로 나가야 하니 이 한도는 그보다 훨씬 커서 거대한 본문만 막는다
RAW_MAX_BOXES, RAW_MAX_ARROWS = MAX_BOXES * 10, MAX_ARROWS * 10
RAW_MAX_ID_CHARS = MAX_ID_CHARS * 4
GRID_COMMENT_RE = re.compile(r"%%[ \t]*grid\b")  # 자리 줄처럼 보이는 주석은 다시 읽을 때 자리가 된다


class FlowBoxModel(BaseModel):
    id: Annotated[str, Field(max_length=RAW_MAX_ID_CHARS)]  # 64자 한도는 경계 검사가 bad_id로
    kind: Literal["process", "decision", "terminal"]
    text: Annotated[StoredText, Field(max_length=MAX_FLOWCHART_CHARS)]
    row: int | None = None
    col: int | None = None


class FlowArrowModel(BaseModel):
    source: Annotated[str, Field(max_length=RAW_MAX_ID_CHARS)]
    target: Annotated[str, Field(max_length=RAW_MAX_ID_CHARS)]
    text: Annotated[StoredText, Field(max_length=MAX_FLOWCHART_CHARS)] = ""


class FlowGraphModel(BaseModel):
    direction: Literal["TD", "LR"]
    boxes: Annotated[list[FlowBoxModel], Field(max_length=RAW_MAX_BOXES)]
    arrows: Annotated[list[FlowArrowModel], Field(max_length=RAW_MAX_ARROWS)]
    comments: Annotated[list[Annotated[StoredText, Field(max_length=MAX_FLOWCHART_CHARS)]], Field(max_length=MAX_COMMENTS * 10)] = []


class FlowLineModel(BaseModel):
    v: str
    x: float
    y: float


class FlowDrawnBoxModel(BaseModel):
    id: str
    kind: Literal["process", "decision", "terminal"]
    row: int
    col: int
    x: float
    y: float
    w: float
    h: float
    lines: list[FlowLineModel]


class FlowLabelModel(BaseModel):
    x: float
    y: float
    w: float
    h: float
    lines: list[FlowLineModel]


class FlowDrawnArrowModel(BaseModel):
    points: list[tuple[float, float]]
    head: list[tuple[float, float]]
    label: FlowLabelModel | None


class FlowDrawingModel(BaseModel):
    w: float
    h: float
    size: float
    boxes: list[FlowDrawnBoxModel]
    arrows: list[FlowDrawnArrowModel]
    rows: list[tuple[float, float]]
    cols: list[tuple[float, float]]


class ParseFlowchartIn(BaseModel):
    markdown: Annotated[StoredText, Field(max_length=MAX_BLOCK_MARKDOWN_CHARS)]


class ParseFlowchartOut(BaseModel):
    graph: FlowGraphModel
    drawing: FlowDrawingModel | None
    issues: list[IssueOut]


class DrawFlowchartIn(BaseModel):
    graph: FlowGraphModel


class DrawFlowchartOut(BaseModel):
    drawing: FlowDrawingModel | None
    issues: list[IssueOut]


class FormatFlowchartIn(BaseModel):
    graph: FlowGraphModel
    markdown: Annotated[StoredText, Field(max_length=MAX_BLOCK_MARKDOWN_CHARS)] | None = None


class FormatFlowchartOut(BaseModel):
    markdown: str


@router.post("/parse", response_model=ParseFlowchartOut)
async def parse_flowchart(body: ParseFlowchartIn, _: str = Depends(get_current_user)) -> ParseFlowchartOut:
    """흐름도 블록 줄 그대로(앞의 표지 줄 · 목록 · 인용 머리째) → 그래프 · 그림 값 · 이슈(줄은 보낸 글 기준). mermaid 울타리 하나가 아니면 422 not_a_flowchart."""
    return await run_in_threadpool(_build_parse_out, body.markdown)


@router.post("/draw", response_model=DrawFlowchartOut)
async def draw_flowchart_graph(body: DrawFlowchartIn, _: str = Depends(get_current_user)) -> DrawFlowchartOut:
    """그래프 → 그림 값. 꼴 · 한도가 틀리면 422 flowchart_invalid {reason}."""
    return await run_in_threadpool(_build_draw_out, body.graph)


@router.post("/format", response_model=FormatFlowchartOut)
async def format_flowchart_graph(body: FormatFlowchartIn, _: str = Depends(get_current_user)) -> FormatFlowchartOut:
    """그래프 → 블록 글. markdown이 null이면 새 울타리, 있으면 그 블록의 안쪽 줄만 새로(여닫는 줄 · 표지 · 줄 머리는 그대로)."""
    return await run_in_threadpool(_build_format_out, body.graph, body.markdown)


def _build_parse_out(markdown: str) -> ParseFlowchartOut:
    parsed = parse_document(markdown)
    fences = [token for token in parsed.tokens if token.type == "fence"]
    if len(fences) != 1 or not is_flowchart_fence(fences[0]) or parsed.front_matter:
        raise_rule(422, "not_a_flowchart")
    view = fences[0].meta["flowchart"]  # 파서가 읽은 그대로 — 나무 · 미리보기와 같은 한 번의 읽기
    issues = [issue for issue in parsed.issues if issue.code.startswith("flowchart_")]  # 이슈 줄은 파서가 이미 보낸 글의 줄로 옮겼다
    graph = _build_graph_model(view.chart) if view.chart is not None else FlowGraphModel(direction="TD", boxes=[], arrows=[], comments=[])
    return ParseFlowchartOut(graph=graph, drawing=_build_drawing_model(view.drawing), issues=build_issue_outs(issues, parsed.source))


def _build_draw_out(graph: FlowGraphModel) -> DrawFlowchartOut:
    chart = _read_graph_in(graph)
    issues: list[Issue] = check_flowchart(chart)
    if not chart.boxes:
        issues.append(Issue("flowchart_empty", "block", 0))
        return DrawFlowchartOut(drawing=None, issues=build_issue_outs(issues, ""))
    return DrawFlowchartOut(drawing=_build_drawing_model(draw_flowchart(chart)), issues=build_issue_outs(issues, ""))


def _build_format_out(graph: FlowGraphModel, markdown: str | None) -> FormatFlowchartOut:
    chart = _read_graph_in(graph)
    if markdown is None:
        return FormatFlowchartOut(markdown=format_flowchart_block(chart))
    return FormatFlowchartOut(markdown=format_flowchart_block(chart, _read_fence_block(normalize_source(markdown))))


def _read_fence_block(markdown: str) -> FenceBlock:
    """고치던 블록 줄 → 울타리 가르기. 파서가 보는 mermaid 울타리 하나가 아니면 422 — 가르개가 다른 줄을 울타리로 잡는 글도 거절한다."""
    parsed = parse_document(markdown)
    fences = [token for token in parsed.tokens if token.type == "fence"]
    block = split_fence_block(markdown)
    if (
        len(fences) != 1
        or not is_flowchart_fence(fences[0])
        or parsed.front_matter
        or block is None
        or fences[0].map is None
        or len(block.before) != fences[0].map[0]
    ):
        raise_rule(422, "not_a_flowchart")
    return block


def _read_graph_in(graph: FlowGraphModel) -> Flowchart:
    """보낸 그래프 → 순수 그래프. 틀린 것은 422 flowchart_invalid {reason}, 같은 칸을 둘이 쓰면 먼저 적힌 것이 지키고 나머지는 자리 없는 상자."""
    if (
        len(graph.boxes) > MAX_BOXES
        or len(graph.arrows) > MAX_ARROWS
        or len(graph.comments) > MAX_COMMENTS
        or any(len(box.text) > MAX_LABEL_CHARS for box in graph.boxes)
        or any(len(arrow.text) > MAX_LABEL_CHARS for arrow in graph.arrows)
        or any(len(comment) > MAX_LABEL_CHARS for comment in graph.comments)
    ):
        raise_rule(422, "flowchart_invalid", reason="too_big")
    seen: set[str] = set()
    for box in graph.boxes:
        if not _is_box_id(box.id):
            raise_rule(422, "flowchart_invalid", reason="bad_id")
        if box.id in seen:
            raise_rule(422, "flowchart_invalid", reason="duplicate_id")
        seen.add(box.id)
        if (box.row is None) != (box.col is None) or any(v is not None and not MIN_CELL <= v <= MAX_CELL for v in (box.row, box.col)):
            raise_rule(422, "flowchart_invalid", reason="bad_cell")
    if any(arrow.source not in seen or arrow.target not in seen for arrow in graph.arrows):
        raise_rule(422, "flowchart_invalid", reason="unknown_box")
    comments = tuple(_read_comment(comment) for comment in graph.comments)
    taken: set[tuple[int, int]] = set()
    cells: dict[str, tuple[int, int]] = {}
    for box in graph.boxes:
        if box.row is not None and box.col is not None and (box.row, box.col) not in taken:
            taken.add((box.row, box.col))
            cells[box.id] = (box.row, box.col)
    boxes = tuple(Box(box.id, box.kind, normalize_source(box.text)) for box in graph.boxes)
    arrows = tuple(Arrow(arrow.source, arrow.target, normalize_source(arrow.text)) for arrow in graph.arrows)
    chart = Flowchart(graph.direction, boxes, arrows, cells, comments)
    if boxes and not is_drawable(chart):  # 그리개 입구와 같은 한도를 한 번 더 — 위 검사가 놓친 것이 ValueError(500)가 되기 전에 거절
        raise_rule(422, "flowchart_invalid", reason="too_big")
    return chart


def _is_box_id(box_id: str) -> bool:
    """읽는 쪽이 같은 상자 id로 읽는가 — 영문 · 숫자 · _ · 사이의 -, 길이 한도, Mermaid 낱말 거절을 읽기 모듈에 맡긴다(판정 사본을 두지 않는다)."""
    if not box_id or len(box_id) > MAX_ID_CHARS:
        return False
    chart, issues = read_flowchart(format_flowchart(Flowchart("TD", (Box(box_id, "process", "x"),), ())))
    return chart is not None and not issues and [box.id for box in chart.boxes] == [box_id]


def _read_comment(comment: str) -> str:
    """자리 줄이 아닌 %% 한 줄 — 읽을 때 앞뒤 빈칸을 떼므로 같게 떼고, 줄바꿈 · 지시문(%%{) · 자리 줄 꼴 · 글 없는 %%는 거절."""
    line = comment.strip()
    if len(line.splitlines()) != 1 or not line.startswith("%%") or line.startswith("%%{") or GRID_COMMENT_RE.match(line) or not line.strip("% \t"):
        raise_rule(422, "flowchart_invalid", reason="bad_comment")
    return line


def _build_graph_model(chart: Flowchart) -> FlowGraphModel:
    def place(box_id: str) -> tuple[int | None, int | None]:
        cell = chart.cells.get(box_id)
        return (None, None) if cell is None else cell

    return FlowGraphModel(
        direction=chart.direction,
        boxes=[FlowBoxModel(id=b.id, kind=b.kind, text=b.text, row=place(b.id)[0], col=place(b.id)[1]) for b in chart.boxes],
        arrows=[FlowArrowModel(source=a.source, target=a.target, text=a.text) for a in chart.arrows],
        comments=list(chart.comments),
    )


def _build_drawing_model(drawing: FlowDrawing | None) -> FlowDrawingModel | None:
    return None if drawing is None else FlowDrawingModel.model_validate(asdict(drawing))
