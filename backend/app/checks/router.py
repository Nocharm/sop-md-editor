"""미리보기 · 번호 다시 매기기 · 표 격자 API — 저장하지 않는다. 읽을 수 있는 누구나(로그인), 모든 글 위치는 요청 글 기준 UTF-16."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.checks.collect import PreviewResult, load_source_context, preview_source
from app.db import get_session
from app.dialect import (
    Align,
    GridCell,
    Issue,
    TableGrid,
    TextEdit,
    check_dialect,
    format_table,
    normalize_source,
    parse_document,
    to_utf16_edit,
    validate_grid,
)
from app.documents import service as documents
from app.documents.models import Lang
from app.documents.schemas import TextEditOut
from app.errors import raise_rule
from app.templates.numbering import renumber_clauses
from app.text_input import MAX_SOURCE_CHARS, StoredText

router = APIRouter(prefix="/api", tags=["checks"])

MAX_TABLE_MARKDOWN_CHARS = 100_000  # 표 하나를 편집 창에 올릴 때 보내는 글의 한도 — 원문 한도(50만)의 1/5
MAX_FORMAT_GRIDS = 50  # 한 번에 쓰는 표 수 — 원문 한 벌의 표를 한 번에 다시 쓰는 데 넉넉하다


class IssueOut(BaseModel):
    code: str
    severity: str
    line: int
    args: dict[str, str | int]
    block_id: str | None
    fix: list[TextEditOut]


class BlockOut(BaseModel):
    id: str | None
    kind: str
    line_start: int
    line_end: int


class PreviewIn(BaseModel):
    lang: Lang
    source: Annotated[StoredText, Field(max_length=MAX_SOURCE_CHARS)]


class PreviewOut(BaseModel):
    html: str
    checks: list[IssueOut]
    blocks: list[BlockOut]


class RenumberOut(BaseModel):
    edits: list[TextEditOut]


class GridCellOut(BaseModel):
    text: str  # 이스케이프를 푼 글 — 줄바꿈은 "\n"
    colspan: int
    rowspan: int
    covered: bool


class GridOut(BaseModel):
    aligns: list[Align]
    header_rows: int
    rows: list[list[GridCellOut]]


class GridCellIn(BaseModel):
    text: Annotated[StoredText, Field(max_length=MAX_TABLE_MARKDOWN_CHARS)]
    colspan: int = 1
    rowspan: int = 1
    covered: bool = False


class GridIn(BaseModel):
    aligns: list[Literal["", "left", "center", "right"]]
    header_rows: int = 1
    rows: list[list[GridCellIn]]


class ParseTableIn(BaseModel):
    markdown: Annotated[StoredText, Field(max_length=MAX_TABLE_MARKDOWN_CHARS)]


class ParseTableOut(BaseModel):
    grid: GridOut
    issues: list[IssueOut]


class FormatTablesIn(BaseModel):
    grids: Annotated[list[GridIn], Field(max_length=MAX_FORMAT_GRIDS)]


class FormatTablesOut(BaseModel):
    markdown: list[str]


@router.post("/revisions/{revision_id}/preview", response_model=PreviewOut)
async def create_preview(
    revision_id: int, body: PreviewIn, _: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> PreviewOut:
    revision = await documents.load_revision(session, revision_id)
    ctx = await load_source_context(session, revision, body.lang)
    result = await run_in_threadpool(preview_source, body.source, ctx)  # 긴 문서의 해석이 다른 요청을 막지 않게
    return _build_preview_out(result)


@router.post("/revisions/{revision_id}/renumber", response_model=RenumberOut)
async def create_renumber_edits(
    revision_id: int, body: PreviewIn, _: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> RenumberOut:
    await documents.load_revision(session, revision_id)
    parsed = await run_in_threadpool(parse_document, body.source)
    return RenumberOut(edits=[_convert_edit(parsed.source, edit) for edit in renumber_clauses(parsed)])


@router.post("/dialect/tables/parse", response_model=ParseTableOut)
async def parse_table(body: ParseTableIn, _: str = Depends(get_current_user)) -> ParseTableOut:
    """표 하나(앞의 표지 줄은 된다)를 격자로 — 표가 아니거나 표 밖 글이 있으면 422 not_a_table."""
    parsed = parse_document(body.markdown)
    tables = [token for token in parsed.tokens if token.type == "table_open"]
    if len(parsed.blocks) != 1 or parsed.blocks[0].kind != "table" or len(tables) != 1:
        raise_rule(422, "not_a_table")
    grid: TableGrid = tables[0].meta["grid"]
    return ParseTableOut(grid=_build_grid_out(grid), issues=[_build_issue_out(issue, parsed.source) for issue in check_dialect(parsed)])


@router.post("/dialect/tables/format", response_model=FormatTablesOut)
async def format_tables(body: FormatTablesIn, _: str = Depends(get_current_user)) -> FormatTablesOut:
    """격자를 파이프 표로. 칸 글의 앞뒤 공백 · 줄바꿈 표기는 다시 읽을 때 사라지므로 미리 떼어 읽어도 같은 격자가 되게 하고,
    칸 글 안에 직접 쓴 "<br>"은 다시 읽을 때 줄바꿈이 된다(방언 D2). 꼴이 틀리면 422 grid_invalid."""
    markdown: list[str] = []
    for index, grid_in in enumerate(body.grids):
        grid = _read_grid_in(grid_in)
        problems = validate_grid(grid)
        if problems:
            raise_rule(422, "grid_invalid", grid=index, reason="; ".join(problems[:5]))
        markdown.append(format_table(grid))
    return FormatTablesOut(markdown=markdown)


def _read_grid_in(grid: GridIn) -> TableGrid:
    rows = tuple(
        tuple(GridCell(normalize_source(cell.text).strip(), cell.colspan, cell.rowspan, cell.covered) for cell in row) for row in grid.rows
    )
    return TableGrid(tuple(grid.aligns), rows, grid.header_rows)


def _build_grid_out(grid: TableGrid) -> GridOut:
    return GridOut(
        aligns=list(grid.aligns),
        header_rows=grid.header_rows,
        rows=[[GridCellOut(text=c.text, colspan=c.colspan, rowspan=c.rowspan, covered=c.covered) for c in row] for row in grid.rows],
    )


def _build_preview_out(result: PreviewResult) -> PreviewOut:
    return PreviewOut(
        html=result.html,
        checks=[_build_issue_out(issue, result.source) for issue in result.issues],
        blocks=[BlockOut(id=b.id, kind=b.kind, line_start=b.line_start, line_end=b.line_end) for b in result.blocks],
    )


def _build_issue_out(issue: Issue, source: str) -> IssueOut:
    return IssueOut(
        code=issue.code,
        severity=issue.severity,
        line=issue.line,
        args=dict(issue.args),
        block_id=issue.block_id,
        fix=[_convert_edit(source, edit) for edit in issue.fix],
    )


def _convert_edit(source: str, edit: TextEdit) -> TextEditOut:
    converted = to_utf16_edit(source, edit)
    return TextEditOut(start=converted.start, end=converted.end, text=converted.text)
