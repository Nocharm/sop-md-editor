"""방언 파서 — 원문 하나를 토큰 · 블록 표지 · 외톨이 표지 · 문서 머리 · 표 격자로 읽는다(미리보기 · 검사 · PDF가 같은 해석)."""

from collections.abc import Sequence
from dataclasses import replace
from typing import Any

from markdown_it import MarkdownIt
from markdown_it.token import Token
from mdit_py_plugins.container import container_plugin
from mdit_py_plugins.front_matter import front_matter_plugin

from app.dialect.flowchart.view import read_flowchart_text
from app.dialect.front_matter import read_front_matter
from app.dialect.inline_icons import split_icon_tokens
from app.dialect.labels import CONTAINER_LABELS
from app.dialect.markers import collect_blocks, erase_marker_lines, find_marker_lines, strip_inline_markers
from app.dialect.tables import parse_table_block, read_table_grid
from app.dialect.tree import is_flowchart_fence, read_fence_text
from app.dialect.types import Issue, ParsedDocument

LITERAL_BLOCKS = ("fence", "code_block", "html_block", "front_matter")  # 안의 표지 모양 줄은 표지가 아니라 글
# 표지를 지워도 문단 안에 남는 줄은 표지만 있는 줄이 아니라 문단의 끝 줄이다 — 네 칸 넘게 들여쓴 ">"처럼 문단에 이어진 글 뒤에 단 표지
TEXT_BLOCKS = ("paragraph_open", "heading_open")


def _build_markdown() -> MarkdownIt:
    md = MarkdownIt("commonmark", {"html": True, "linkify": False, "typographer": False}).enable(["table", "strikethrough"])
    md.use(front_matter_plugin)
    for kind in CONTAINER_LABELS:
        md.use(container_plugin, kind)
    md.block.ruler.at("table", parse_table_block, {"alt": ["paragraph", "reference"]})  # alt는 기본 표 규칙과 같게
    md.core.ruler.after("block", "sop_block_markers", strip_inline_markers)
    md.core.ruler.after("text_join", "sop_icons", split_icon_tokens)
    return md


_MARKDOWN = _build_markdown()


def normalize_source(source: str) -> str:
    return source.replace("\r\n", "\n").replace("\r", "\n")


def parse_document(source: str) -> ParsedDocument:
    source = normalize_source(source)
    lines = tuple(source.split("\n"))
    line_starts = _find_line_starts(lines)
    marker_lines = find_marker_lines(lines)
    env: dict[str, Any] = {}
    tokens = _MARKDOWN.parse(erase_marker_lines(lines, marker_lines), env)
    literal = _find_literal_lines(tokens, marker_lines)
    if literal:  # 드문 경우만 두 번 읽는다 — 울타리 코드 안 "{#b-…}" 줄을 지우면 코드 글이 바뀌고, 문단 끝 줄의 표지를 지우면 문단이 표지를 잃는다
        marker_lines = {n: found for n, found in marker_lines.items() if n not in literal}
        env = {}
        tokens = _MARKDOWN.parse(erase_marker_lines(lines, marker_lines), env)
    front_matter: dict[str, str] = {}
    issues: list[Issue] = []
    if tokens and tokens[0].type == "front_matter":
        front_matter, issue = read_front_matter(tokens[0].content)
        if issue is not None:
            issues.append(issue)
    blocks, strays = collect_blocks(tokens, lines, line_starts, marker_lines)
    issues.extend(_read_table_grids(tokens))
    issues.extend(_read_flowcharts(tokens))
    return ParsedDocument(
        source=source,
        lines=lines,
        line_starts=line_starts,
        front_matter=front_matter,
        tokens=tokens,
        blocks=blocks,
        strays=strays,
        issues=tuple(issues),
        references={label: str(found["href"]) for label, found in env.get("references", {}).items()},
    )


def _find_line_starts(lines: Sequence[str]) -> tuple[int, ...]:
    starts = [0]
    for line in lines[:-1]:
        starts.append(starts[-1] + len(line) + 1)
    return tuple(starts)


def _find_literal_lines(tokens: Sequence[Token], marker_lines: dict[int, tuple[str, str]]) -> set[int]:
    if not marker_lines:
        return set()
    spans = [token.map for token in tokens if token.type in (*LITERAL_BLOCKS, *TEXT_BLOCKS) and token.map]
    return {n for n in marker_lines for start, end in spans if start <= n < end}


def _read_table_grids(tokens: Sequence[Token]) -> list[Issue]:
    """표마다 격자를 table_open.meta["grid"]에 — 나무가 칸 병합을, 검사가 병합 이슈를 쓴다. 이슈 줄은 원문 줄로."""
    issues: list[Issue] = []
    for token in tokens:
        if token.type != "table_open" or not token.map:
            continue
        rows = token.meta["rows"]
        grid, found = read_table_grid(rows, 0, range(2, len(rows)))
        token.meta["grid"] = grid
        issues.extend(replace(issue, line=issue.line + token.map[0]) for issue in found)
    return issues


def _read_flowcharts(tokens: Sequence[Token]) -> list[Issue]:
    """mermaid 울타리마다 흐름도의 그래프 · 이슈를 fence.meta["flowchart"]에 — 그리지는 않는다(길 찾기가 느려 저장이 기다리지 않게. 그림은 나무를 만들 때). 이슈 줄은 원문 줄로.
    목록 · 인용 · 상자 안 울타리의 token.content는 이미 머리를 뗀 글이라 줄 번호만 맞춘다(안쪽 첫 줄 = 여는 울타리 다음 줄)."""
    issues: list[Issue] = []
    for token in tokens:
        if not is_flowchart_fence(token) or not token.map:
            continue
        view = read_flowchart_text(read_fence_text(token))
        token.meta["flowchart"] = view
        start = token.map[0]
        for issue in view.issues:
            is_whole_block = issue.code in ("flowchart_empty", "flowchart_too_big")  # 줄이 없는 판정 — 블록(여는 울타리 줄)을 가리킨다
            issues.append(replace(issue, line=start if is_whole_block else start + 1 + issue.line))
    return issues
