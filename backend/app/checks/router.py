"""미리보기 · 점검 보고서 · 표 격자 API — 저장하지 않는다. 읽을 수 있는 누구나(로그인), 모든 글 위치는 요청 글(보고서는 실은 글) 기준 UTF-16."""

from collections.abc import Sequence
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Path
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.checks.collect import SourceContext, load_source_context, preview_source
from app.checks.report import load_report
from app.checks.report_schemas import RevisionReportOut
from app.db import get_session
from app.dialect import (
    Align,
    GridCell,
    Issue,
    TableGrid,
    TextEdit,
    check_dialect,
    fold_weights,
    format_table,
    measure_table,
    normalize_source,
    parse_document,
    pick_weights,
    read_head,
    rewrite_delimiter,
    to_utf16_edits,
    validate_grid,
)
from app.documents import service as documents
from app.documents.models import Lang
from app.documents.practice import is_practice_revision
from app.documents.schemas import TextEditOut
from app.errors import raise_rule
from app.ids import PathId
from app.media.icons import load_icon_views
from app.sysadmin import require_sysadmin
from app.templates.rules import RuleError, build_skeleton, parse_rule_set
from app.templates.service import KIND_PATTERN
from app.text_input import MAX_SOURCE_CHARS, StoredText

router = APIRouter(prefix="/api", tags=["checks"])

MAX_TABLE_MARKDOWN_CHARS = 100_000  # 표 하나를 편집 창에 올릴 때 보내는 글의 한도 — 원문 한도(50만)의 1/5
MAX_FORMAT_GRIDS = 50  # 한 번에 쓰는 표 수 — 원문 한 벌의 표를 한 번에 다시 쓰는 데 넉넉하다
MAX_GRID_ROWS = 1_000  # 표 하나의 줄 수 한도 — 넘으면 422(경계에서 막아 쓰기 쪽이 무한정 일하지 않게)
MAX_GRID_COLUMNS = 100  # 표 하나의 열 수 한도
TABLE_TOKEN_TYPES = frozenset(
    {"table_open", "table_close", "thead_open", "thead_close", "tbody_open", "tbody_close", "tr_open", "tr_close",
     "th_open", "th_close", "td_open", "td_close", "inline"}
)  # 최상위 표 하나가 내는 토큰 — 그 밖의 토큰(인용 · 목록 · 상자 · 머리 칸 · 문단)이 있으면 표 편집 창이 다룰 표가 아니다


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


class NumberOut(BaseModel):
    """번호가 붙는 줄 하나 — 원문에는 번호가 없어 편집기가 이것을 그린다."""

    line: int
    label: str  # "5.3.1"
    depth: int
    kind: Literal["heading", "step"]


class TargetOut(BaseModel):
    """문서 안 링크가 가리킬 수 있는 곳 하나."""

    id: str
    kind: Literal["heading", "step", "table", "figure", "flowchart"]
    label: str  # 조항 번호, 없으면 ""
    text: str
    line: int


class GuideOut(BaseModel):
    """아직 비어 있는 장 — 템플릿의 안내 글을 그 제목 아래에 흐리게 보인다. 원문 · HTML · PDF에는 없다."""

    line: int  # 제목 줄
    text: str


class TableOut(BaseModel):
    """표 하나의 열 폭 — 편집기가 구분 줄 끝에 보이고, 미리보기에서 열 사이를 끌 때 쓴다."""

    line: int  # 구분 줄
    shares: list[int]  # 열마다 % — 합이 100이다(열이 100을 넘는 표만 모두 1)
    is_auto: bool  # 줄표가 모두 셋이라 내용에 맞춘 것
    min_share: int | None  # 열 하나를 좁힐 수 있는 끝 — null이면 열이 너무 많아 고르게만 나눈다(끌 수 없다)


class TextPlaceOut(BaseModel):
    """블록 하나의 보이는 글이 원문 어디에서 왔는지 — 미리보기에서 누른 글자로 커서를 옮기고 커서의 낱말을 미리보기에 표시한다. 자리를 모르는 블록은 없다."""

    line: int  # 블록의 첫 줄(data-line)
    length: int  # 보이는 글의 길이 — 화면이 그린 글과 다르면 쓰지 않는다
    spans: list[tuple[int, int, int, int]]  # (글의 자리, 길이, 원문의 처음, 끝) — 두 길이가 같으면 글자마다, 다르면 양 끝만 맞는다


class PreviewOut(BaseModel):
    html: str
    checks: list[IssueOut]
    blocks: list[BlockOut]
    numbers: list[NumberOut]
    targets: list[TargetOut]
    guides: list[GuideOut]
    tables: list[TableOut]
    texts: list[TextPlaceOut]


class TemplatePreviewIn(BaseModel):
    rules: dict[str, Any]
    skeleton: dict[str, Any]


class TemplatePreviewOut(BaseModel):
    ko: PreviewOut
    en: PreviewOut


class GridCellOut(BaseModel):
    text: str  # 이스케이프를 푼 글 — 줄바꿈은 "\n"
    colspan: int
    rowspan: int
    covered: bool


class GridOut(BaseModel):
    aligns: list[Align]
    header_rows: int
    rows: list[list[GridCellOut]]
    weights: list[int] | None  # 열마다 폭의 비율 — 적힌 줄표 수가 아니라 같은 폭이 나오는 가장 짧은 줄표 수(다시 쓸 때의 것). null이면 내용에 맞춘다


class GridCellIn(BaseModel):
    text: Annotated[StoredText, Field(max_length=MAX_TABLE_MARKDOWN_CHARS)]
    colspan: int = 1
    rowspan: int = 1
    covered: bool = False


class GridIn(BaseModel):
    aligns: Annotated[list[Literal["", "left", "center", "right"]], Field(max_length=MAX_GRID_COLUMNS)]
    header_rows: int = 1
    rows: Annotated[list[Annotated[list[GridCellIn], Field(max_length=MAX_GRID_COLUMNS)]], Field(max_length=MAX_GRID_ROWS)]
    weights: Annotated[list[Annotated[int, Field(ge=1, le=100)]], Field(max_length=MAX_GRID_COLUMNS)] | None = None  # GridOut이 준 것 — 하나가 100을 넘지 않는다


class ParseTableIn(BaseModel):
    markdown: Annotated[StoredText, Field(max_length=MAX_TABLE_MARKDOWN_CHARS)]


class ParseTableOut(BaseModel):
    grid: GridOut
    issues: list[IssueOut]


class FormatTablesIn(BaseModel):
    grids: Annotated[list[GridIn], Field(max_length=MAX_FORMAT_GRIDS)]


class FormatTablesOut(BaseModel):
    markdown: list[str]


class WriteDelimiterIn(BaseModel):
    line: Annotated[StoredText, Field(max_length=MAX_TABLE_MARKDOWN_CHARS)]  # 원문의 구분 줄 하나 — 목록 · 인용의 줄 머리째
    shares: Annotated[list[Annotated[int, Field(ge=1, le=100)]], Field(max_length=MAX_GRID_COLUMNS)] | None  # 열마다 % — null이면 다시 자동


class WriteDelimiterOut(BaseModel):
    line: str


@router.post("/revisions/{revision_id}/preview", response_model=PreviewOut)
async def create_preview(
    revision_id: PathId, body: PreviewIn, _: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> PreviewOut:
    revision = await documents.load_revision(session, revision_id)
    ctx = await load_source_context(session, revision, body.lang)
    doc_no = (await run_in_threadpool(read_head, body.source)).get("doc_no", "").strip()
    is_practice = await is_practice_revision(session, revision_id)  # 연습 문서의 번호는 회사의 번호와 견주지 않는다(확정도 같다)
    is_taken = not is_practice and revision.state == "draft" and await documents.find_number_owner(session, doc_no, except_id=revision.document_id) is not None
    head_issues = [Issue("doc_no_taken", "block", 0, {"doc_no": doc_no})] if is_taken else []  # 확정이 막을 것을 쓰는 동안 알린다(설계 S20)
    return await run_in_threadpool(build_preview_out, body.source, ctx, head_issues)  # 해석 · 검사 · 위치 변환 모두 스레드에서 — 긴 문서가 다른 요청을 막지 않게


@router.post("/admin/templates/{kind}/preview", response_model=TemplatePreviewOut)
async def preview_template(
    body: TemplatePreviewIn,
    kind: str = Path(pattern=KIND_PATTERN),
    _: str = Depends(require_sysadmin),
    session: AsyncSession = Depends(get_session),
) -> TemplatePreviewOut:
    """고치는 중인 템플릿을 저장하면 새 문서가 어떻게 시작하는지 — 두 언어의 뼈대를 그 규칙으로 그린다."""
    try:
        rules, skeleton = parse_rule_set(kind, body.rules, body.skeleton)
    except RuleError as error:
        raise_rule(422, "rules_invalid", path=error.path, message=error.message)
    outs: dict[str, PreviewOut] = {}
    for lang in ("ko", "en"):
        ctx = SourceContext(lang=lang, kind=kind, rules=rules, icons=await load_icon_views(session, lang), asset_ids=frozenset())
        source = build_skeleton(skeleton[lang], title=kind, lang=lang, kind=kind, dept="")
        outs[lang] = await run_in_threadpool(build_preview_out, source, ctx)
    return TemplatePreviewOut(**outs)


@router.get("/revisions/{revision_id}/report", response_model=RevisionReportOut)
async def get_report(revision_id: PathId, _: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)) -> RevisionReportOut:
    """이 개정을 확정하려면 무엇이 남았나 — 저장된 글로, 판의 상태나 언어 수와 상관없이."""
    return await load_report(session, revision_id)


@router.post("/dialect/tables/parse", response_model=ParseTableOut)
async def parse_table(body: ParseTableIn, _: str = Depends(get_current_user)) -> ParseTableOut:
    """최상위 표 하나(앞의 표지 줄은 된다)를 격자로 — 표가 아니거나 표 밖 글 · 머리 칸 · 인용 · 목록 · 상자 안 표 · 들여쓴 표면 422 not_a_table.
    표 편집 창은 맨 위 표의 줄 범위만 덮어쓰므로 안에 든 표를 꺼내 쓰면 표가 제자리를 잃는다 — 그런 표는 글로 고친다."""
    return await run_in_threadpool(_build_parse_table_out, body.markdown)


@router.post("/dialect/tables/format", response_model=FormatTablesOut)
async def format_tables(body: FormatTablesIn, _: str = Depends(get_current_user)) -> FormatTablesOut:
    """격자를 파이프 표로. 칸 글의 앞뒤 공백 · 줄바꿈 표기는 다시 읽을 때 사라지므로 미리 떼어 읽어도 같은 격자가 되게 하고,
    칸 글 안에 직접 쓴 "<br>"은 다시 읽을 때 줄바꿈이 된다(방언 D2). 꼴이 틀리거나 칸 글이나 쓴 글이 원문 한도를 넘으면 422 grid_invalid."""
    total = sum(len(cell.text) for grid in body.grids for row in grid.rows for cell in row)
    if total > MAX_SOURCE_CHARS:
        raise_rule(422, "grid_invalid", reason="the cell text is over the source limit")
    return FormatTablesOut(markdown=await run_in_threadpool(_build_format_markdown, body.grids))


@router.post("/dialect/tables/delimiter", response_model=WriteDelimiterOut)
async def write_delimiter(body: WriteDelimiterIn, _: str = Depends(get_current_user)) -> WriteDelimiterOut:
    """구분 줄 하나를 이 폭이 나오는 줄표로 고쳐 쓴다 — 미리보기에서 열 사이를 끈 화면이 그 줄만 바꾼다. 나머지 줄 · 줄 머리 · 맞춤은 그대로라 목록 · 인용 · 상자 안의 표에도 된다.
    표의 구분 줄이 아니거나 열 수가 다르면 422 not_a_table."""
    line = rewrite_delimiter(body.line, body.shares)
    if line is None:
        raise_rule(422, "not_a_table")
    return WriteDelimiterOut(line=line)


def _build_parse_table_out(markdown: str) -> ParseTableOut:
    parsed = parse_document(markdown)
    tables = [token for token in parsed.tokens if token.type == "table_open"]
    if len(parsed.blocks) != 1 or parsed.blocks[0].kind != "table" or len(tables) != 1 or tables[0].level != 0:
        raise_rule(422, "not_a_table")
    if any(token.type not in TABLE_TOKEN_TYPES for token in parsed.tokens) or parsed.front_matter:
        raise_rule(422, "not_a_table")
    block = parsed.blocks[0]
    if any(line[:1] in (" ", "\t") for line in parsed.lines[block.line_start : block.line_end]):
        raise_rule(422, "not_a_table")
    grid: TableGrid = tables[0].meta["grid"]
    return ParseTableOut(grid=_build_grid_out(grid), issues=build_issue_outs(check_dialect(parsed), parsed.source))


def _build_format_markdown(grids: list[GridIn]) -> list[str]:
    markdown: list[str] = []
    written = 0
    for index, grid_in in enumerate(grids):
        grid = _read_grid_in(grid_in)
        problems = validate_grid(grid)
        if problems:
            raise_rule(422, "grid_invalid", grid=index, reason="; ".join(problems[:5]))
        written += measure_table(grid)
        if written > MAX_SOURCE_CHARS:  # 칸 글이 한도 안이어도 줄 맞춤으로 채운 빈칸이 넘길 수 있다 — 글을 짓기 전에 본다
            raise_rule(422, "grid_invalid", grid=index, reason="the written table is over the source limit")
        markdown.append(format_table(grid))
    return markdown


def _read_grid_in(grid: GridIn) -> TableGrid:
    rows = tuple(
        tuple(GridCell(normalize_source(cell.text).strip(), cell.colspan, cell.rowspan, cell.covered) for cell in row) for row in grid.rows
    )
    return TableGrid(tuple(grid.aligns), rows, grid.header_rows, None if grid.weights is None else fold_weights(grid.weights))


def _build_grid_out(grid: TableGrid) -> GridOut:
    return GridOut(
        aligns=list(grid.aligns),
        header_rows=grid.header_rows,
        rows=[[GridCellOut(text=c.text, colspan=c.colspan, rowspan=c.rowspan, covered=c.covered) for c in row] for row in grid.rows],
        weights=None if grid.weights is None else list(pick_weights(grid.weights)),
    )


def build_preview_out(source: str, ctx: SourceContext, head_issues: Sequence[Issue] = ()) -> PreviewOut:
    result = preview_source(source, ctx)
    return PreviewOut(
        html=result.html,
        checks=build_issue_outs([*head_issues, *result.issues], result.source),
        blocks=[BlockOut(id=b.id, kind=b.kind, line_start=b.line_start, line_end=b.line_end) for b in result.blocks],
        numbers=[NumberOut(line=n.line, label=n.label, depth=n.depth, kind=n.kind) for n in result.numbers],
        targets=[TargetOut(id=t.id, kind=t.kind, label=t.label, text=t.text, line=t.line) for t in result.targets],
        guides=[GuideOut(line=line, text=text) for line, text in result.guides],
        tables=[TableOut(line=t.line, shares=list(t.shares), is_auto=t.is_auto, min_share=t.min_share) for t in result.tables],
        texts=[TextPlaceOut(line=p.line, length=p.length, spans=list(p.spans)) for p in result.texts],
    )


def build_issue_outs(issues: list[Issue], source: str) -> list[IssueOut]:
    """고침 위치를 한 번에 UTF-16으로 — 고침이 수천 개여도 글을 한 번만 훑는다."""
    fixes = [edit for issue in issues for edit in issue.fix]
    converted = iter(_convert_edits(source, fixes))
    return [
        IssueOut(
            code=issue.code,
            severity=issue.severity,
            line=issue.line,
            args=dict(issue.args),
            block_id=issue.block_id,
            fix=[next(converted) for _ in issue.fix],
        )
        for issue in issues
    ]


def _convert_edits(source: str, edits: list[TextEdit]) -> list[TextEditOut]:
    return [TextEditOut(start=e.start, end=e.end, text=e.text) for e in to_utf16_edits(source, edits)]
