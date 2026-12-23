"""흐름도 parse · draw · format API — 저장하지 않는다. 읽을 수 있는 누구나(로그인). 계약은 docs/architecture/flowchart-api.md.

판정은 app.dialect.flowchart가 한다(읽기 · 그리기 · 쓰기 · 한도). 여기는 경계에서 꼴을 거르고 그 값을 계약의 모양으로 옮기기만 한다.
"""

from dataclasses import asdict, dataclass
from typing import Annotated, Literal

from markdown_it.token import Token

from fastapi import APIRouter, Depends
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from app.auth import get_current_user
from app.checks.router import IssueOut, build_issue_outs
from app.dialect import ParsedDocument, normalize_source, parse_document
from app.dialect.flowchart.check import check_flowchart
from app.dialect.flowchart.draw import FlowDrawing, draw_flowchart
from app.dialect.flowchart.fence import format_flowchart_block, measure_indent, split_fence_block
from app.dialect.flowchart.mermaid import format_flowchart, is_box_link, read_flowchart
from app.dialect.flowchart.types import MAX_ARROWS, MAX_BOXES, MAX_COMMENTS, MAX_FLOWCHART_CHARS, MAX_ID_CHARS, MAX_LABEL_CHARS, Arrow, Box, Flowchart
from app.dialect.flowchart.view import read_flowchart_block
from app.dialect.tree import is_flowchart_fence, read_fence_lines, read_fence_text
from app.dialect.types import Issue
from app.errors import raise_rule
from app.text_input import StoredText

router = APIRouter(prefix="/api/dialect/flowcharts", tags=["flowcharts"])

MAX_BLOCK_MARKDOWN_CHARS = MAX_FLOWCHART_CHARS * 2  # 블록 줄 그대로의 글 — 울타리 안쪽 한도의 두 배(표지 · 목록 도입 줄 · 인용 머리 몫). 넘으면 422
MIN_CELL, MAX_CELL = 1, 99  # 칸의 범위 — 화면이 보낼 수 있는 행 · 열보다 넉넉하다
# 본문 꼴의 거친 한도 — 상자 60 · 화살표 120 · 글 500자 거절은 flowchart_invalid로 나가야 하니 이 한도는 그보다 훨씬 커서 거대한 본문만 막는다
RAW_MAX_BOXES, RAW_MAX_ARROWS = MAX_BOXES * 10, MAX_ARROWS * 10
RAW_MAX_ID_CHARS = MAX_ID_CHARS * 4


class FlowBoxModel(BaseModel):
    id: Annotated[str, Field(max_length=RAW_MAX_ID_CHARS)]  # 64자 한도는 경계 검사가 bad_id로
    kind: Literal["process", "decision", "terminal"]
    text: Annotated[StoredText, Field(max_length=MAX_FLOWCHART_CHARS)]
    row: int | None = None
    col: int | None = None
    link: Annotated[str, Field(max_length=RAW_MAX_ID_CHARS)] | None = None  # 누르면 갈 블록의 표지


class FlowArrowModel(BaseModel):
    source: Annotated[str, Field(max_length=RAW_MAX_ID_CHARS)]
    target: Annotated[str, Field(max_length=RAW_MAX_ID_CHARS)]
    text: Annotated[StoredText, Field(max_length=MAX_FLOWCHART_CHARS)] = ""


class FlowGraphModel(BaseModel):
    direction: Literal["TD", "LR"]
    boxes: Annotated[list[FlowBoxModel], Field(max_length=RAW_MAX_BOXES)]
    arrows: Annotated[list[FlowArrowModel], Field(max_length=RAW_MAX_ARROWS)]
    comments: Annotated[list[Annotated[StoredText, Field(max_length=MAX_FLOWCHART_CHARS)]], Field(max_length=MAX_COMMENTS * 10)] = []


class FlowBoxOut(BaseModel):  # 응답 꼴 — 한도는 두지 않는다(읽은 그래프는 읽는 쪽이 이미 한도 안으로 맞췄고, 응답 검증이 500을 내면 안 된다)
    id: str
    kind: Literal["process", "decision", "terminal"]
    text: str
    row: int | None
    col: int | None
    link: str | None


class FlowArrowOut(BaseModel):
    source: str
    target: str
    text: str


class FlowGraphOut(BaseModel):
    direction: Literal["TD", "LR"]
    boxes: list[FlowBoxOut]
    arrows: list[FlowArrowOut]
    comments: list[str]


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
    link: str | None
    mark: list[list[tuple[float, float]]]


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
    graph: FlowGraphOut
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


@dataclass(frozen=True)
class _Block:
    lines: list[str]  # 보낸 글의 줄 — 안쪽 줄 말고는 그대로 돌려준다
    lead: str  # 줄마다 뗀 들여쓰기(여는 줄의 것, 뗀 게 없으면 빈 글) — 새로 쓰는 안쪽 줄에 되돌린다
    parsed: ParsedDocument  # 들여쓰기를 뗀 글을 읽은 것 — 줄 번호는 보낸 글과 같다
    fence: Token  # 파서가 본 mermaid 울타리 하나


def _build_parse_out(markdown: str) -> ParseFlowchartOut:
    block = _read_block(normalize_source(markdown))
    content = read_fence_text(block.fence)
    issues = [issue for issue in block.parsed.issues if issue.code.startswith("flowchart_")]  # 이슈 줄은 파서가 이미 보낸 글의 줄로 옮겼다
    view = read_flowchart_block(content)  # 울타리가 하나인 것을 안 뒤에야 그린다 — 나무 · 미리보기와 같은 읽기 · 같은 캐시
    if view.is_over_budget:
        issues.append(Issue("flowchart_too_big", "block", block.fence.map[0] if block.fence.map else 0, {"boxes": len(view.chart.boxes), "arrows": len(view.chart.arrows)}))
    graph = _build_graph_out(view.chart)
    return ParseFlowchartOut(graph=graph, drawing=_build_drawing_model(view.drawing), issues=build_issue_outs(issues, block.parsed.source))


def _build_draw_out(graph: FlowGraphModel) -> DrawFlowchartOut:
    chart = _read_graph_in(graph)
    issues: list[Issue] = check_flowchart(chart)
    if not chart.boxes:
        issues.append(Issue("flowchart_empty", "block", 0))
        return DrawFlowchartOut(drawing=None, issues=build_issue_outs(issues, ""))
    try:
        drawing = draw_flowchart(chart)
    except ValueError:  # 어림 한도나 길 찾기 예산을 넘은 큰 그림 — 보낸 쪽이 줄이게
        raise_rule(422, "flowchart_invalid", reason="too_big")
    return DrawFlowchartOut(drawing=_build_drawing_model(drawing), issues=build_issue_outs(issues, ""))


def _build_format_out(graph: FlowGraphModel, markdown: str | None) -> FormatFlowchartOut:
    chart = _read_graph_in(graph)
    try:
        if markdown is None:
            return FormatFlowchartOut(markdown=format_flowchart_block(chart))
        block = _read_block(normalize_source(markdown))
        fence_block = split_fence_block(block.parsed.source, read_fence_lines(block.fence))  # 파서가 본 줄 그대로 — 닫지 않은 울타리의 끝을 짐작하지 않는다
        if fence_block is None:
            raise_rule(422, "not_a_flowchart")
        rows = format_flowchart_block(chart, fence_block).split("\n")
    except ValueError:  # 쓴 글이 읽기 한도(2만 자)를 넘음 — 다시 열 수 없는 글은 내지 않는다
        raise_rule(422, "flowchart_invalid", reason="too_big")
    above, below = len(fence_block.before) + 1, len(fence_block.after) + (fence_block.closing is not None)
    inner = [block.lead + row if row else row for row in rows[above : len(rows) - below]]
    return FormatFlowchartOut(markdown="\n".join([*block.lines[:above], *inner, *block.lines[len(block.lines) - below :]]))


def _read_block(markdown: str) -> _Block:
    """고치던 블록 줄 → 파서가 보는 mermaid 울타리 하나. 아니면 422 not_a_flowchart.
    들여쓴 울타리는 여는 줄 앞 빈칸만큼 모든 줄에서 떼고 읽는다 — 품은 목록이 이 글에 없어서, 그대로 두면 네 칸 이상 들여쓴 울타리(`10.` 단계 아래 · 두 겹 목록)는
    코드 블록이 되고 여는 줄보다 깊은 닫는 줄은 안쪽 글이 된다."""
    lines = markdown.split("\n")
    first = split_fence_block(markdown)
    indent = "" if first is None else first.opening[: len(first.opening) - len(first.opening.lstrip(" \t"))]
    for lead in dict.fromkeys((indent, "")):
        text = "\n".join(_drop_indent(line, measure_indent(lead)) for line in lines) if lead else markdown
        parsed = parse_document(text)
        fences = [token for token in parsed.tokens if token.type == "fence"]
        opening = split_fence_block(text)
        if (  # 파서가 본 울타리가 mermaid 하나이고, 가르개가 처음 잡은 여는 줄과 같은 줄이어야 한다(들여써서 코드 블록이 된 첫 울타리 뒤에 다른 울타리가 있는 글을 거른다)
            len(fences) == 1
            and is_flowchart_fence(fences[0])
            and not parsed.front_matter
            and opening is not None
            and fences[0].map is not None
            and len(opening.before) == fences[0].map[0]
        ):
            return _Block(lines, lead, parsed, fences[0])
    raise_rule(422, "not_a_flowchart")


def _drop_indent(line: str, width: int) -> str:
    """줄 앞 빈칸을 그 폭만큼 뗀 줄(덜 들여쓴 줄은 있는 만큼) — 글자 수로 떼면 탭과 빈칸이 섞인 글에서 닫는 줄의 깊이가 달라진다."""
    return " " * max(0, measure_indent(line) - width) + line.lstrip(" \t")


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
        if box.link is not None and not is_box_link(box.link):
            raise_rule(422, "flowchart_invalid", reason="bad_link")
    if any(arrow.source not in seen or arrow.target not in seen for arrow in graph.arrows):
        raise_rule(422, "flowchart_invalid", reason="unknown_box")
    comments = tuple(_read_comment(comment) for comment in graph.comments)
    taken: set[tuple[int, int]] = set()
    cells: dict[str, tuple[int, int]] = {}
    for box in graph.boxes:
        if box.row is not None and box.col is not None and (box.row, box.col) not in taken:
            taken.add((box.row, box.col))
            cells[box.id] = (box.row, box.col)
    boxes = tuple(Box(box.id, box.kind, normalize_source(box.text), link=box.link) for box in graph.boxes)
    arrows = tuple(Arrow(arrow.source, arrow.target, normalize_source(arrow.text)) for arrow in graph.arrows)
    return Flowchart(graph.direction, boxes, arrows, cells, comments)


def _is_box_id(box_id: str) -> bool:
    """읽는 쪽이 같은 상자 id로 읽는가 — 영문 · 숫자 · _ · 사이의 -, 길이 한도, Mermaid 낱말 거절을 읽기 모듈에 맡긴다(판정 사본을 두지 않는다)."""
    if not box_id or len(box_id) > MAX_ID_CHARS:
        return False
    chart, issues = read_flowchart(format_flowchart(Flowchart("TD", (Box(box_id, "process", "x"),), ())))
    return chart is not None and not issues and [box.id for box in chart.boxes] == [box_id]


def _read_comment(comment: str) -> str:
    """자리 줄이 아닌 %% 한 줄 — 읽을 때 앞뒤 빈칸을 떼므로 같게 떼고, 읽는 쪽이 같은 주석으로 되읽지 않는 글(줄바꿈 · 지시문 · 자리 줄 꼴 · 글 없는 %%)은 거절."""
    line = comment.strip()
    if "\n" not in line and "\r" not in line:
        chart, issues = read_flowchart(f'flowchart TD\n    {line}\n    a["x"]')
        if chart is not None and not issues and chart.comments == (line,):
            return line
    raise_rule(422, "flowchart_invalid", reason="bad_comment")


def _build_graph_out(chart: Flowchart | None) -> FlowGraphOut:
    if chart is None:
        return FlowGraphOut(direction="TD", boxes=[], arrows=[], comments=[])

    def place(box_id: str) -> tuple[int | None, int | None]:
        cell = chart.cells.get(box_id)
        return (None, None) if cell is None else cell

    return FlowGraphOut(
        direction=chart.direction,
        boxes=[FlowBoxOut(id=b.id, kind=b.kind, text=b.text, row=place(b.id)[0], col=place(b.id)[1], link=b.link) for b in chart.boxes],
        arrows=[FlowArrowOut(source=a.source, target=a.target, text=a.text) for a in chart.arrows],
        comments=list(chart.comments),
    )


def _build_drawing_model(drawing: FlowDrawing | None) -> FlowDrawingModel | None:
    return None if drawing is None else FlowDrawingModel.model_validate(asdict(drawing))
