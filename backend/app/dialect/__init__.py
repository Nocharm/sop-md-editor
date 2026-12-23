"""SOP 방언 핵심(순수 — DB · FastAPI · 설정을 들이지 않는다). 미리보기 · 검사 · PDF가 이 한 해석을 쓴다."""

from app.dialect.check import check_dialect
from app.dialect.draft_marks import restore_draft_marks
from app.dialect.front_matter import read_front_matter, read_head, set_front_matter_value
from app.dialect.html import render_html
from app.dialect.inline_icons import ICON_KEY_PATTERN
from app.dialect.labels import CONTAINER_LABELS
from app.dialect.markers import (
    DRAFT_MARK,
    MARKER_LINE_RE,
    NO_NUMBER_MARK,
    add_draft_mark,
    apply_edits,
    build_confirm_edits,
    build_draft_edit,
    build_number_edit,
    compose_edits,
    ensure_block_ids,
    find_draft_mark,
    format_marker,
    new_block_id,
    remove_draft_marks,
    split_glued_markers,
)
from app.dialect.offsets import Utf16Index, from_utf16_index, to_utf16_edit, to_utf16_edits, to_utf16_index
from app.dialect.parser import normalize_source, parse_document
from app.dialect.tables import format_table, read_table_grid, split_table_row, validate_grid
from app.dialect.tree import build_doc_tree, iter_text_nodes
from app.dialect.types import (
    Align,
    BlockKind,
    BlockRef,
    DocTree,
    GridCell,
    IconView,
    Issue,
    ParsedDocument,
    RuleSeverity,
    Severity,
    StrayMarker,
    TableGrid,
    TextEdit,
)

__all__ = [
    "CONTAINER_LABELS",
    "DRAFT_MARK",
    "ICON_KEY_PATTERN",
    "MARKER_LINE_RE",
    "NO_NUMBER_MARK",
    "Align",
    "BlockKind",
    "BlockRef",
    "DocTree",
    "GridCell",
    "IconView",
    "Issue",
    "ParsedDocument",
    "RuleSeverity",
    "Severity",
    "StrayMarker",
    "TableGrid",
    "TextEdit",
    "Utf16Index",
    "add_draft_mark",
    "apply_edits",
    "build_confirm_edits",
    "build_doc_tree",
    "build_draft_edit",
    "build_number_edit",
    "check_dialect",
    "compose_edits",
    "ensure_block_ids",
    "find_draft_mark",
    "format_marker",
    "format_table",
    "from_utf16_index",
    "iter_text_nodes",
    "new_block_id",
    "normalize_source",
    "parse_document",
    "read_front_matter",
    "read_head",
    "read_table_grid",
    "remove_draft_marks",
    "render_html",
    "restore_draft_marks",
    "set_front_matter_value",
    "split_glued_markers",
    "split_table_row",
    "to_utf16_edit",
    "to_utf16_edits",
    "to_utf16_index",
    "validate_grid",
]
