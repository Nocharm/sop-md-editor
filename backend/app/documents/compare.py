"""블록 비교(설계 §6.1) — 두 원문을 블록 표지로 짝지어 같음 · 바뀜 · 더함 · 지움 · 옮김을, 블록마다 원문 줄(표지를 뺀)과 미리보기 HTML로."""

import bisect
import difflib
import re
from collections.abc import Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from html import escape
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dialect import NO_NUMBER_MARK, BlockRef, DocTree, IconView, ParsedDocument, TextEdit, apply_edits, build_doc_tree, render_html
from app.dialect.flowchart.change import diff_flowchart, list_arrow_keys
from app.dialect.flowchart.check import name_box, shorten_label
from app.dialect.flowchart.draw import FlowDrawing
from app.dialect.flowchart.svg import FlowMarks, render_svg
from app.dialect.flowchart.types import BoxKind, Flowchart
from app.dialect.flowchart.view import FlowchartView, read_flowchart_block
from app.dialect.link_labels import index_labels
from app.dialect.links import follow_labels
from app.dialect.numbers import StepNumbers, number_clauses
from app.dialect.tables import drop_delimiter
from app.documents.models import Lang, Revision, RevisionSource, SourceSnapshot
from app.documents.service import load_revision, load_snapshot, load_source
from app.errors import raise_rule
from app.ids import is_row_id
from app.templates.service import load_rules

DiffStatus = Literal["same", "changed", "added", "removed", "moved"]
WordOp = Literal["same", "add", "del"]
Word = tuple[WordOp, str]
Node = dict[str, Any]

FRONT_MATTER_ID = "front-matter"  # 문서 머리의 가짜 블록 표지 — 방언 표지(b-…)와 겹치지 않는다
WORD_RE = re.compile(r"\s+|[^\s]+")  # 낱말 = 공백 덩이 또는 공백 아닌 덩이 — 이어 붙이면 원문 그대로
LINE_DIFF_LIMIT = 4_000_000  # 한 블록 두 쪽 줄 수의 곱 한도 — 넘으면 줄 비교 없이 블록 통째로 지움 하나 · 더함 하나. 같은 줄이 많은 최악(2,000줄 × 2,000줄)이 ≈ 0.3초, 5,000줄이면 2초(2026-12-21 측정) — 올리면 큰 표 · 울타리 비교가 단일 워커를 오래 붙든다
WORD_DIFF_LIMIT = 1_000_000  # 바뀐 줄 덩이의 낱말 수 곱 한도 — 넘으면 낱말 비교 없이 그 덩이를 지움 하나 · 더함 하나로(SequenceMatcher는 제곱으로 느려진다, 300줄 표 낱말 비교 ≈ 2초 — 2026-12-21 측정). 올리면 느려지고 내리면 큰 덩이의 낱말 표시가 빠진다
LEAF_KINDS = frozenset({"heading", "para", "figure", "table", "code", "flowchart"})  # 나무에서 표지 블록(BlockRef)이 되는 노드
CONTAINER_KINDS = frozenset({"list", "quote", "box"})  # 안의 블록을 감싸는 노드 — 블록 미리보기에 그 블록으로 가는 길만 남긴다
LIST_HEAD_RE = re.compile(r"(?:[ \t>]|(?:[-+*]|\d{1,9}[.)])(?=[ \t]))+")  # 첫 줄 앞의 들여쓰기 · 인용 · 목록 표시


FlowNoteKind = Literal["added", "removed", "changed"]
FlowNotePart = Literal["box", "arrow"]


@dataclass(frozen=True)
class FlowNote:
    """그림에 표시한 상자 · 화살표 하나를 말로 — 스크린 리더용(색 · 선 모양을 못 보는 사람이 바뀐 것을 읽는다)."""

    kind: FlowNoteKind
    part: FlowNotePart
    text: str  # 상자는 그 글(없으면 id), 화살표는 "나간 상자 → 들어간 상자"와 화살표 글 — 모두 첫 줄 30자까지(name_box · shorten_label: 큰 흐름도에서 응답이 부풀지 않게)
    box_kind: BoxKind | None = None  # 상자만 — 종류만 바뀐 상자는 글이 두 쪽에서 같아 말에 종류가 있어야 한다


@dataclass(frozen=True)
class BlockDiff:
    status: DiffStatus
    block_id: str | None
    old_source: str | None  # 블록 원문 줄(표지는 뺀다 — 원문 비교)
    new_source: str | None
    old_html: str | None  # 그 블록의 미리보기(미리보기 비교)
    new_html: str | None
    words: list[Word] | None  # changed만 — 원문 낱말 비교
    layout_only: bool = False  # 둘 다 그릴 수 있는 흐름도에서 상자 · 화살표 · 글은 같고 자리(칸) · 방향만 바뀜 — 표시할 것이 없다
    old_marks: tuple[FlowNote, ...] | None = None  # 둘 다 그릴 수 있는 흐름도가 바뀐 짝만 — 각 그림에 표시한 것(없으면 None)
    new_marks: tuple[FlowNote, ...] | None = None


@dataclass(frozen=True)
class CompareText:
    revision: Revision
    snapshot: SourceSnapshot | None  # 저장 기록의 글이면
    source: str
    steps: StepNumbers  # 그 판이 쥔 규칙의 번호 세는 법 — 두 판의 규칙이 다를 수 있다

    @property
    def label(self) -> str:
        """화면 언어와 상관없는 이름표 — 원문 머리 Rev., 없으면 판 차례. 저장 기록이면 그 version까지."""
        rev = f"Rev. {self.revision.rev_label}" if self.revision.rev_label else f"Rev. — (#{self.revision.seq})"
        return rev if self.snapshot is None else f"{rev} · v{self.snapshot.version}"


@dataclass(frozen=True)
class _Side:
    block_id: str | None
    source: str
    followed: str  # 견줄 원문 — 문서 안 링크의 이름표는 두 쪽 모두 새 글이 센 번호로
    key: tuple[object, ...]  # 두 쪽이 같은 블록인지 — 견줄 원문에서 목록에 적힌 번호와 들여쓰기, 표의 구분 줄(맞춤 · 폭)을 뺀 것
    html: str
    block: BlockRef
    flow: FlowchartView | None  # 그릴 수 있는 흐름도 블록이면 그 그림 한 벌 — 비교 표시를 새로 써 넣는 데 쓴다


async def load_compare_text(session: AsyncSession, ref: str, lang: Lang) -> CompareText:
    """비교할 글 하나 — rev-<id>는 그 판의 지금 원문, snap-<id>는 그 저장 기록의 글. 기록이 다른 언어 원문의 것이면 이 언어 아래에 없다(404)."""
    kind, _, raw_id = ref.partition("-")
    ref_id = int(raw_id)
    is_known_id = is_row_id(ref_id)  # 32비트 id 칸 밖이면 그런 행은 없다 — DB에 물으면 Postgres가 500
    if kind == "rev":
        if not is_known_id:
            raise_rule(404, "revision_not_found")
        revision = await load_revision(session, ref_id)
        source = await load_source(session, revision.id, lang)
        return CompareText(revision, None, source.source, (await load_rules(session, revision.rule_set_id)).numbering_steps)
    if not is_known_id:
        raise_rule(404, "snapshot_not_found")
    snapshot = await load_snapshot(session, ref_id)
    owner = (await session.execute(select(RevisionSource.revision_id, RevisionSource.lang).where(RevisionSource.id == snapshot.source_id))).one()
    if owner.lang != lang:
        raise_rule(404, "snapshot_not_found")
    revision = await load_revision(session, owner.revision_id)
    return CompareText(revision, snapshot, snapshot.source, (await load_rules(session, revision.rule_set_id)).numbering_steps)


def compare_documents(
    old: ParsedDocument, new: ParsedDocument, *, icons: Mapping[str, IconView], old_steps: StepNumbers, new_steps: StepNumbers
) -> list[BlockDiff]:
    """표지로 짝짓고(표지 없는 블록은 added · removed), 새 글 차례로 늘어놓되 지운 블록은 옛 글에서 바로 앞 짝 블록(뒤에 붙은
    더한 블록들) 뒤에. 원문이 다르면 changed + 낱말 비교, 같은데 짝 차례가 거꾸로면(가장 긴 차례 밖) moved. 맨 앞은 문서 머리. **위에 조항이 늘어 번호만 밀린 블록은 바뀐 것이
    아니다** — 미리보기에는 쪽마다 그 판의 번호가 보인다. 그 번호를 적은 링크 이름표([5.3.2](#b-…))와 표의 폭 · 맞춤(구분 줄)도 같다."""
    old_renderer = _BlockRenderer(build_doc_tree(old, steps=old_steps), icons)
    new_renderer = _BlockRenderer(build_doc_tree(new, steps=new_steps), icons)
    numbers = index_labels(number_clauses(new, steps=new_steps))
    old_sides = _read_sides(old_renderer, old, numbers)
    new_sides = _read_sides(new_renderer, new, numbers)
    old_index: dict[str, int] = {}
    for index, side in enumerate(old_sides):
        if side.block_id is not None:
            old_index.setdefault(side.block_id, index)
    pairs: dict[int, int] = {}  # 새 자리 → 옛 자리
    paired_old: set[int] = set()
    for index, side in enumerate(new_sides):
        found = old_index.get(side.block_id) if side.block_id is not None else None
        if found is not None and found not in paired_old:
            pairs[index] = found
            paired_old.add(found)
    in_order = _find_in_order(list(pairs.values()))  # 새 자리 차례로 넣었다
    removed_after: dict[int | None, list[_Side]] = {}  # 앞 짝 블록의 옛 자리(없으면 None) → 그 뒤에서 지운 블록
    anchor: int | None = None
    for index, side in enumerate(old_sides):
        if index in paired_old:
            anchor = index
        else:
            removed_after.setdefault(anchor, []).append(side)
    diffs = [_compare_front_matter(old, new)]
    pending = removed_after.get(None, [])
    for index, side in enumerate(new_sides):
        if index not in pairs:
            diffs.append(BlockDiff("added", side.block_id, None, side.source, None, side.html, None))
            continue
        diffs.extend(_build_removed(pending))
        before = old_sides[pairs[index]]
        diffs.append(_compare_pair(before, side, old_renderer, new_renderer, is_in_order=pairs[index] in in_order))
        pending = removed_after.get(pairs[index], [])
    diffs.extend(_build_removed(pending))
    return diffs


def render_blocks_html(parsed: ParsedDocument, tree: DocTree, *, icons: Mapping[str, IconView], only: AbstractSet[str] | None = None) -> dict[str, str]:
    """표지가 있는 블록마다의 미리보기 — 목록 · 인용 · 상자 안이면 그 블록으로 가는 감싸개만 남기고, 번호는 항목의 첫 블록에만. 나무는 부르는 쪽이 이미 만든 것이다. 표지가
    겹치면 먼저 나온 것. only가 있으면 그 표지만(AI 초안은 한 번에 몇 행만 바꾼다)."""
    renderer = _BlockRenderer(tree, icons)
    html: dict[str, str] = {}
    for block in parsed.blocks:
        if block.id is not None and block.id not in html and (only is None or block.id in only):
            html[block.id] = renderer.render(block)
    return html


class _BlockRenderer:
    """표지 블록마다(나무 노드 줄 = 블록 첫 줄) 뿌리에서 그 노드까지의 길을 둔다."""

    def __init__(self, tree: DocTree, icons: Mapping[str, IconView]) -> None:
        self.tree = tree
        self.icons = icons
        self.paths: dict[int, tuple[Node, tuple[tuple[Node, int], ...], frozenset[int]]] = {}  # 줄 → (노드, 감싸개와 항목 번호, 그 가운데 이 블록이 항목의 첫 블록인 겹)
        started: set[tuple[int, int]] = set()  # 첫 블록이 나온 항목 — (목록 노드의 id, 항목 번호)
        stack: list[tuple[Node, tuple[tuple[Node, int], ...]]] = [(node, ()) for node in reversed(tree["blocks"])]
        while stack:
            node, ancestors = stack.pop()
            if node["t"] in LEAF_KINDS:
                items = [(id(container), item_index) for container, item_index in ancestors]
                self.paths.setdefault(node["line"], (node, ancestors, frozenset(depth for depth, item in enumerate(items) if item not in started)))
                started.update(items)
            elif node["t"] == "list":
                for item_index in reversed(range(len(node["items"]))):
                    path = (*ancestors, (node, item_index))
                    stack.extend((child, path) for child in reversed(node["items"][item_index]["blocks"]))
            elif node["t"] in CONTAINER_KINDS:
                stack.extend((child, (*ancestors, (node, -1))) for child in reversed(node["blocks"]))

    def read_flow(self, block: BlockRef) -> FlowchartView | None:
        found = self.paths.get(block.line_start)
        if found is None or found[0]["t"] != "flowchart" or found[0]["svg"] is None:
            return None
        view = read_flowchart_block(found[0]["v"])  # 나무가 이미 그린 글이라 캐시다
        return view if view.chart is not None and view.drawing is not None else None

    def render(self, block: BlockRef, *, svg: str | None = None) -> str:
        """svg가 있으면 흐름도 블록의 그림을 그것으로 바꿔 그린다(비교 표시) — 없으면 미리보기와 같은 글."""
        found = self.paths.get(block.line_start)
        if found is None:
            return ""
        node, ancestors, firsts = found
        if svg is not None:
            node = {**node, "svg": svg}
        for depth, (container, item_index) in reversed(list(enumerate(ancestors))):
            if container["t"] == "list":
                item = {**container["items"][item_index], "blocks": [node], "continued": depth not in firsts}
                start = container["start"] + item_index if container["ordered"] else container["start"]
                node = {**container, "start": start, "items": [item]}
            else:
                node = {**container, "blocks": [node]}
        node = {name: value for name, value in node.items() if name != "depth"}  # 칸 하나에 그리는 글이라 바깥 들여쓰기는 뺀다
        return render_html({**self.tree, "blocks": [node]}, icons=self.icons)

    def read_lists(self, block: BlockRef) -> tuple[bool, ...]:
        """그 블록을 둘러싼 목록들(바깥부터) — 번호 목록이면 참."""
        found = self.paths.get(block.line_start)
        return tuple(container["ordered"] for container, _ in found[1] if container["t"] == "list") if found is not None else ()


def _read_sides(renderer: _BlockRenderer, parsed: ParsedDocument, numbers: Mapping[str, str]) -> list[_Side]:
    """numbers는 표지 → 새 글에서 센 번호."""
    labels = follow_labels(parsed, numbers)
    starts = [edit.start for edit in labels]
    sides: list[_Side] = []
    for block in parsed.blocks:
        source, lists = _read_block_source(parsed, block), renderer.read_lists(block)
        first, stop = (bisect.bisect_left(starts, parsed.line_starts[line] if line < len(parsed.lines) else len(parsed.source)) for line in (block.line_start, block.line_end))
        followed = _read_block_source(parsed, block, labels[first:stop]) if first < stop else source
        is_table = block.kind == "table"  # 열쇠에 든다 — 구분 줄을 뺀 표는 줄글로 읽히던 같은 줄들과 글이 같다
        content = "\n".join(drop_delimiter(followed.split("\n"))) if is_table else followed
        key = (lists, is_table, _fold_list_heads(content) if lists else content)
        sides.append(_Side(block.id, source, followed, key, renderer.render(block), block, renderer.read_flow(block)))
    return sides


def _fold_list_heads(source: str) -> str:
    """목록 안 블록의 원문에서 적힌 번호와 들여쓰기를 뺀 것 — 앞에 단계가 하나 늘면 편집기가 뒤의 "2."를 "3."으로 고쳐 적고("9."가 "10."이 되면 안의 글이 한 칸 밀린다),
    화면의 번호는 앱이 센다. 어느 목록 안인지는 read_lists가 따로 본다."""
    first, *rest = source.split("\n")
    head = LIST_HEAD_RE.match(first)
    quotes = head.group().count(">") if head is not None else 0
    return "\n".join([">" * quotes + first[head.end() if head is not None else 0 :], *(line.lstrip(" \t") for line in rest)])


def _read_block_source(parsed: ParsedDocument, block: BlockRef, edits: Sequence[TextEdit] = ()) -> str:
    """블록의 원문 줄 — 제목 · 문단 끝 표지는 잘라 낸다(표 · 울타리 표지 줄은 블록 줄 밖에 있다). 번호 없음 표시만은 남긴다: 켜고 끄면 읽는 사람에게 달라 보이는데 글에는 흔적이 없어,
    바뀐 제목으로도 낱말 비교로도 드러나게 "{.no-number}"로 보인다. edits는 이 블록 안의 고침 — 얹어서 낸다."""
    start = parsed.line_starts[block.line_start]
    last = block.line_end - 1
    end = parsed.line_starts[last] + len(parsed.lines[last])
    note = f" {{{NO_NUMBER_MARK.strip()}}}" if block.is_unnumbered else ""
    cuts = [TextEdit(*block.marker, note)] if block.marker is not None and start <= block.marker[0] < end else []
    return apply_edits(parsed.source[start:end], [TextEdit(edit.start - start, edit.end - start, edit.text) for edit in (*cuts, *edits)])


def _compare_front_matter(old: ParsedDocument, new: ParsedDocument) -> BlockDiff:
    """문서 머리는 늘 짝이 있는 가짜 블록 하나 — 없으면 빈 글로 본다."""
    old_source, new_source = _read_front_matter_source(old), _read_front_matter_source(new)
    status: DiffStatus = "same" if old_source == new_source else "changed"
    words = None if status == "same" else _compare_words(old_source, new_source)
    old_html, new_html = render_front_matter_html(old.front_matter), render_front_matter_html(new.front_matter)
    return BlockDiff(status, FRONT_MATTER_ID, old_source, new_source, old_html, new_html, words)


def _read_front_matter_source(parsed: ParsedDocument) -> str:
    token = parsed.tokens[0] if parsed.tokens else None
    if token is None or token.type != "front_matter" or not token.map:
        return ""
    start, end = token.map
    return "\n".join(parsed.lines[start:end])


def render_front_matter_html(meta: Mapping[str, str]) -> str:
    """미리보기 HTML은 문서 머리를 그리지 않는다(PDF 머리 칸이 그린다) — 비교에서는 칸 이름 · 값 표로."""
    if not meta:
        return ""
    rows = "".join(f"<tr><th>{escape(key)}</th><td>{escape(value)}</td></tr>" for key, value in meta.items())
    return f'<table class="md-meta"><tbody>{rows}</tbody></table>'


def _compare_pair(old: _Side, new: _Side, old_renderer: _BlockRenderer, new_renderer: _BlockRenderer, *, is_in_order: bool) -> BlockDiff:
    if old.key != new.key:
        words = _compare_words(_align_notation(old, new), new.followed)
        if old.flow is None or new.flow is None:  # 한쪽만 그릴 수 있거나 둘 다 못 그리면 글 비교만
            return BlockDiff("changed", new.block_id, old.source, new.source, old.html, new.html, words)
        return _compare_flowcharts(old, new, old_renderer, new_renderer, words)
    status: DiffStatus = "same" if is_in_order else "moved"
    return BlockDiff(status, new.block_id, old.source, new.source, old.html, new.html, None)


def _align_notation(old: _Side, new: _Side) -> str:
    """낱말 비교에 쓸 옛 글 — 같은 꼴의 목록 안이면 적힌 번호를, 표면 구분 줄을 새 글의 것으로. 밀린 번호와 고친 폭을 바뀐 낱말로 칠하지 않는다."""
    lines = old.followed.split("\n")
    if old.block.kind == new.block.kind == "table":
        lines[1] = new.followed.split("\n")[1]
    if old.key[0] and old.key[0] == new.key[0]:
        old_head, new_head = LIST_HEAD_RE.match(old.followed), LIST_HEAD_RE.match(new.followed)
        lines[0] = (new_head.group() if new_head else "") + lines[0][old_head.end() if old_head else 0 :]
    return "\n".join(lines)


def _compare_flowcharts(old: _Side, new: _Side, old_renderer: _BlockRenderer, new_renderer: _BlockRenderer, words: list[Word]) -> BlockDiff:
    """둘 다 그릴 수 있는 흐름도 — 바뀐 상자 · 화살표에 표시를 달아 다시 그린다. 표시할 것이 없는데 그림이 다르면 자리 · 방향만 바뀐 것."""
    assert old.flow is not None and new.flow is not None  # 부르는 쪽이 본다 — 타입 좁히기
    old_chart, new_chart = old.flow.chart, new.flow.chart
    assert old_chart is not None and new_chart is not None and old.flow.drawing is not None and new.flow.drawing is not None
    old_marks, old_notes = _build_marks(old_chart, new_chart, "removed")
    new_marks, new_notes = _build_marks(new_chart, old_chart, "added")
    if not old_notes and not new_notes:
        has_unread_lines = any(issue.code == "flowchart_syntax" for flow in (old.flow, new.flow) for issue in flow.issues)  # 읽지 못한 줄이 바뀌었는지는 그림에서 알 수 없다
        is_layout_only = not has_unread_lines and _read_layout(old_chart, old.flow.drawing) != _read_layout(new_chart, new.flow.drawing)  # 같은 그림은 주석 · 표기만 바뀐 것 — 글 비교가 보여 준다
        return BlockDiff("changed", new.block_id, old.source, new.source, old.html, new.html, words, layout_only=is_layout_only)
    old_html = old_renderer.render(old.block, svg=render_svg(old.flow.drawing, old_marks))
    new_html = new_renderer.render(new.block, svg=render_svg(new.flow.drawing, new_marks))
    return BlockDiff("changed", new.block_id, old.source, new.source, old_html, new_html, words, old_marks=old_notes, new_marks=new_notes)


def _read_layout(chart: Flowchart, drawing: FlowDrawing) -> tuple[object, ...]:
    """그림의 모양 — 크기와, 상자는 id로 화살표는 (나간, 들어간, 몇째) 열쇠로 묶은 자리. 상자 · 화살표를 적은 차례만 달라진 것은 같은 그림이다."""
    return (
        drawing.w,
        drawing.h,
        drawing.size,
        {box.id: box for box in drawing.boxes},
        dict(zip(list_arrow_keys(chart.arrows), drawing.arrows, strict=True)),
    )


def _build_marks(side: Flowchart, against: Flowchart, only_kind: FlowNoteKind) -> tuple[FlowMarks, tuple[FlowNote, ...]]:
    """side 그림의 표시와 그 말 — 상대에 없는 것은 only_kind(옛 쪽 removed · 새 쪽 added), 글 · 종류가 다른 것은 changed."""
    diff = diff_flowchart(side, against)
    names = {box.id: name_box(box) for box in side.boxes}
    box_marks: dict[str, str] = {}
    arrow_marks: dict[int, str] = {}
    notes: list[FlowNote] = []
    for box in side.boxes:
        kind = only_kind if box.id in diff.only else "changed" if box.id in diff.changed else None
        if kind is not None:
            box_marks[box.id] = kind
            notes.append(FlowNote(kind, "box", names[box.id], box.kind))
    for n, arrow in enumerate(side.arrows):
        kind = only_kind if n in diff.only_arrows else "changed" if n in diff.changed_arrows else None
        if kind is not None:
            arrow_marks[n] = kind
            text = f"{names[arrow.source]} → {names[arrow.target]}"
            label = shorten_label(arrow.text)
            notes.append(FlowNote(kind, "arrow", f"{text}: {label}" if label else text))
    return FlowMarks(box_marks, arrow_marks), tuple(notes)


def _build_removed(sides: Sequence[_Side]) -> list[BlockDiff]:
    return [BlockDiff("removed", side.block_id, side.source, None, side.html, None, None) for side in sides]


def _find_in_order(values: Sequence[int]) -> set[int]:
    """가장 긴 증가 부분열의 값들(옛 자리) — 이 차례를 지킨 짝은 그대로, 나머지 짝은 옮긴 것. O(n log n)."""
    tail_values: list[int] = []
    tail_positions: list[int] = []
    previous = [-1] * len(values)
    for position, value in enumerate(values):
        index = bisect.bisect_left(tail_values, value)
        if index > 0:
            previous[position] = tail_positions[index - 1]
        if index == len(tail_values):
            tail_values.append(value)
            tail_positions.append(position)
        else:
            tail_values[index] = value
            tail_positions[index] = position
    kept: set[int] = set()
    position = tail_positions[-1] if tail_positions else -1
    while position != -1:
        kept.add(values[position])
        position = previous[position]
    return kept


def _compare_words(old: str, new: str) -> list[Word]:
    """원문 낱말 비교 — 줄로 먼저 짝짓고 바뀐 줄 덩이 안에서만 낱말을 본다(같은 줄은 낱말 비교를 건너뛴다).
    낱말 하나가 한 항목이라 이어 붙이면 양쪽 원문이 그대로 나온다. 줄 · 낱말 비교가 한도를 넘는 덩이는 지움 하나 · 더함 하나."""
    old_lines, new_lines = old.splitlines(keepends=True), new.splitlines(keepends=True)
    if len(old_lines) * len(new_lines) > LINE_DIFF_LIMIT:
        return _replace_whole(old, new)
    words: list[Word] = []
    for tag, a1, a2, b1, b2 in difflib.SequenceMatcher(None, old_lines, new_lines, autojunk=False).get_opcodes():
        old_words = WORD_RE.findall("".join(old_lines[a1:a2]))
        if tag == "equal":
            words.extend(("same", word) for word in old_words)
            continue
        new_words = WORD_RE.findall("".join(new_lines[b1:b2]))
        if len(old_words) * len(new_words) > WORD_DIFF_LIMIT:
            words.extend(_replace_whole("".join(old_lines[a1:a2]), "".join(new_lines[b1:b2])))
            continue
        words.extend(_compare_word_lists(old_words, new_words))
    return words


def _replace_whole(old: str, new: str) -> list[Word]:
    """비교하기에 너무 큰 덩이 — 지움 하나 · 더함 하나(빈 쪽은 뺀다). 이어 붙이면 양쪽 원문 그대로라 화면이 같은 꼴로 그린다."""
    words: list[Word] = []
    if old:
        words.append(("del", old))
    if new:
        words.append(("add", new))
    return words


def _compare_word_lists(old_words: list[str], new_words: list[str]) -> list[Word]:
    words: list[Word] = []
    for tag, a1, a2, b1, b2 in difflib.SequenceMatcher(None, old_words, new_words, autojunk=False).get_opcodes():
        if tag == "equal":
            words.extend(("same", word) for word in old_words[a1:a2])
        else:
            words.extend(("del", word) for word in old_words[a1:a2])
            words.extend(("add", word) for word in new_words[b1:b2])
    return words
