"""검토가 보는 원문 하나 — 표지 블록마다 화면 글과 그 글이 온 원문 자리(지도), 고친 뒤 다른 블록이 그대로인지 견줄 짜임. 순수 — stdlib · app.dialect만.
블록 글의 규칙은 app/dialect/positions.py read_visible_text 한 곳이고, 쓰는 차례는 anchors.py 머리에 있다. 그린 흐름도는 상자 · 화살표 글마다 나눠 본다(TextPart)."""

from bisect import bisect_left, bisect_right
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import cached_property
from itertools import accumulate, pairwise
from typing import Any

from app.dialect import ParsedDocument, Utf16Index, build_doc_tree, parse_document
from app.dialect.flowchart.labels import FlowLabel
from app.dialect.flowchart.mermaid import probe_flowchart
from app.dialect.positions import Marks, SourceSpan, TracedText, iter_visible_runs, read_drawn_labels, read_visible_text, trace_block
from app.dialect.tree import read_block_node

_LEAF_TOKENS = frozenset({"heading_open", "paragraph_open", "table_open", "fence"})  # 표지 블록이 되는 토큰 — 방언 collect_blocks와 같다
_LEAF_KINDS = frozenset({"heading", "para", "figure", "table", "code", "flowchart"})  # 그 토큰의 나무 노드

Node = dict[str, Any]
OutlineEntry = tuple[Any, ...]


@dataclass(frozen=True)
class _MappedSpan:
    """블록 글 [start, end)가 온 원문 조각."""

    start: int
    end: int
    source: SourceSpan

    def find_source(self, index: int) -> int | None:
        """조각 안(양 끝 포함) 글 자리의 원문 자리 — 통째로만 옮기는 조각은 양 끝만 안다."""
        if index == self.start:
            return self.source.start
        if index == self.end:
            return self.source.end
        return self.source.start + index - self.start if self.source.is_verbatim else None


@dataclass(frozen=True)
class _MappedText:
    """블록 글 [start, end)를 이루는 덩이 — 문단 하나, 표면 칸 하나, 그린 흐름도면 상자나 화살표 글 하나."""

    start: int
    end: int
    source: TracedText


@dataclass(frozen=True)
class TextPart:
    """닻과 고침이 넘지 않는 블록 글의 범위 — 보통은 블록 글 전체, 그린 흐름도는 상자나 화살표 글 하나."""

    start: int
    end: int
    label: FlowLabel | None = None  # 흐름도의 글일 때

    @property
    def name(self) -> str | None:
        return self.label.name if self.label is not None else None


@dataclass(frozen=True, eq=False)
class ReviewBlock:
    """표지 블록 하나. 원문 자리는 처음 물을 때 만든다."""

    id: str
    kind: str  # 나무 노드 종류 — heading · para · figure · table · code · flowchart
    line: int  # 원문 첫 줄(0부터)
    text: str  # 화면에 보이는 글
    _node: Node = field(repr=False)
    _parsed: ParsedDocument = field(repr=False)
    _token_index: int = field(repr=False)

    @cached_property
    def utf16(self) -> Utf16Index:
        return Utf16Index(self.text)

    @property
    def source(self) -> str:
        """이 블록이 든 원문 전체 — 원문 자리는 모두 이 글의 것이다."""
        return self._parsed.source

    @cached_property
    def labels(self) -> list[FlowLabel]:
        """그린 흐름도의 상자 · 화살표 글, 블록 글의 차례대로 — 다른 블록과 그리지 못한 흐름도는 빈 목록."""
        return read_drawn_labels(self._node)

    @cached_property
    def undrawn(self) -> "ReviewBlock":
        """그린 흐름도를 그리지 못한 것처럼 — 보이는 글이 울타리 원문인 블록. 다른 블록은 그대로다."""
        if not self.labels:
            return self
        node = {**self._node, "svg": None}
        return replace(self, text=read_visible_text(node), _node=node)

    @property
    def fence_text(self) -> str:
        """흐름도 울타리 안의 원문 — 상자 글의 자리(FlowLabel.span)는 이 글의 것이다."""
        return self._node["v"]

    @cached_property
    def misread_count(self) -> int:
        """흐름도에서 진짜 Mermaid가 다르게 읽을 곳의 수 — 받은 제안이 이것을 늘리지 않는지 본다."""
        return probe_flowchart(self.fence_text)[1]

    @property
    def is_draft(self) -> bool:
        """AI가 쓰고 사람이 아직 확인하지 않은 블록인지(D73)."""
        return bool(self._node.get("draft"))

    @property
    def entry(self) -> OutlineEntry:
        """문서의 짜임(ReviewSource.outline)에 이 블록이 드는 꼴."""
        return self.kind, self.id, _read_shape(self._node), self.text

    @property
    def is_literal(self) -> bool:
        """빈칸 · 줄바꿈까지 글인 블록인지 — 코드와, 그리지 못해 원문이 보이는 흐름도."""
        return self.kind in ("code", "flowchart") and not self.labels

    @cached_property
    def parts(self) -> list[TextPart]:
        starts = accumulate((len(label.text) + 1 for label in self.labels), initial=0)  # 글 사이에 줄바꿈 하나
        return [TextPart(at, at + len(label.text), label) for label, at in zip(self.labels, starts, strict=False)] or [TextPart(0, len(self.text))]

    @cached_property
    def marks(self) -> list[Marks]:
        """글자마다의 서식 — 굵게 · 기울임 · 지움 · 코드 · 링크(주소까지)."""
        return [marks for text, marks in iter_visible_runs(self._node) for _ in text]

    @cached_property
    def _texts(self) -> list[_MappedText]:
        """글 덩이를 블록 글 자리로 늘어놓는다 — 원문을 걸어 얻은 글이 화면 글과 다르면 자리를 모른다(빈 목록)."""
        mapped: list[_MappedText] = []
        walked: list[str] = []
        at = 0
        for traced in trace_block(self._parsed, self._token_index, as_source=not self.labels) or []:
            text = "".join(span.text for span in traced.spans)
            at += len(traced.lead)
            mapped.append(_MappedText(at, at + len(text), traced))
            walked += (traced.lead, text)
            at += len(text)
        return mapped if "".join(walked) == self.text else []

    @cached_property
    def _spans(self) -> list[_MappedSpan]:
        spans: list[_MappedSpan] = []
        for text in self._texts:
            at = text.start
            for span in text.source.spans:
                spans.append(_MappedSpan(at, at + len(span.text), span))
                at += len(span.text)
        return spans

    def find_part(self, start: int, end: int) -> TextPart | None:
        """글 [start, end)가 든 범위 — 상자 둘에 걸치면 None."""
        return next((part for part in self.parts if part.start <= start and end <= part.end), None)

    def find_named_part(self, name: str | None) -> TextPart | None:
        """그 이름의 상자 · 화살표 글, 이름이 없으면(None) 보통 블록의 글 전체."""
        return next((part for part in self.parts if part.name == name), None)

    def find_source_range(self, start: int, end: int) -> tuple[int, int] | None:
        """글 [start, end)의 첫 조각 시작 ~ 끝 조각 끝 — 사이에 ** 같은 표시가 있어도 된다(화면이 칠할 범위). 자리를 모르면 None."""
        spans = self._get_spans(start, end)
        if not spans:
            return None
        low, high = spans[0].find_source(max(start, spans[0].start)), spans[-1].find_source(min(end, spans[-1].end))
        if low is None or high is None:
            return None
        # 흐름도는 글 차례와 원문 차례가 다를 수 있다(뒤에 적은 상자가 먼저 나온다) — 상자 여럿이면 그 가운데 가장 앞과 뒤
        return min([low, *(span.source.start for span in spans[1:])]), max([high, *(span.source.end for span in spans[:-1])])

    def find_edit_range(self, start: int, end: int, *, is_opening: bool = False) -> tuple[int, int] | None:
        """글 [start, end)를 바꿀 원문 범위 — 원문에서도 끊기지 않고 이어질 때만이고 표시(** · 링크 · 아이콘)나 칸 경계가 끼면 None. start == end면
        글을 넣을 자리: 앞 글자 바로 뒤, 고른 글의 맨 앞(is_opening)이면 뒤 글자 바로 앞 — 고른 글 밖의 표시를 넘지 않게."""
        if start == end:
            before, after = self._find_char_end(start), self._find_char_start(start)
            at = after if before is None or (is_opening and after is not None) else before
            return None if at is None else (at, at)
        spans = self._get_spans(start, end)
        if not spans or spans[0].start > start or spans[-1].end < end:
            return None
        if any(left.end != right.start or left.source.end != right.source.start for left, right in pairwise(spans)):
            return None
        low, high = spans[0].find_source(start), spans[-1].find_source(end)
        return None if low is None or high is None else (low, high)

    def find_enclosing_range(self, start: int, end: int) -> tuple[int, int] | None:
        """앞 글자의 끝 ~ 뒤 글자의 시작(같은 덩이 안에서, 없으면 덩이의 처음 · 끝) — 글 [start, end)에 닿은 표시까지 든 원문 범위. 빈 글 · 빈 칸도
        자리가 있어 받기 취소가 되돌리는 단위로 쓴다."""
        if not self._texts:
            return None
        first, last = self._get_text(start), self._get_text(end)
        low = self._find_char_end(start) if start > first.start else first.source.start
        high = self._find_char_start(end) if end < last.end else last.source.end
        return None if low is None or high is None else (low, high)

    def is_line_start(self, index: int) -> bool:
        """글 자리가 문단 · 칸이나 그 안 줄의 처음인지 — 여기 닿은 빈칸은 마크다운이 버린다."""
        return index == 0 or self._is_break(index - 1) or (bool(self._texts) and self._get_text(index).start == index)

    def is_line_end(self, index: int) -> bool:
        return index == len(self.text) or self._is_break(index) or (bool(self._texts) and self._get_text(index).end == index)

    def _is_break(self, index: int) -> bool:
        """그 글자가 줄바꿈인지 — 화면에 빈칸으로 보이는 문단 안 줄바꿈도."""
        spans = [span.source for span in self._get_spans(index, index + 1) if not span.source.is_verbatim]
        return self.text[index] == "\n" or any("\n" in self._parsed.source[span.start : span.end] for span in spans)

    def _get_text(self, index: int) -> _MappedText:
        return self._texts[bisect_right(self._texts, index, key=lambda text: text.start) - 1]

    def _get_spans(self, start: int, end: int) -> list[_MappedSpan]:
        first = bisect_right(self._spans, start, key=lambda span: span.end)
        return self._spans[first : bisect_left(self._spans, end, key=lambda span: span.start)]

    def _find_char_end(self, index: int) -> int | None:
        """index 앞 글자의 원문 끝 — 그 글자가 원문에 없으면(블록 처음 · 칸 경계) None."""
        found = bisect_left(self._spans, index, key=lambda span: span.end)
        if found == len(self._spans) or self._spans[found].start >= index:
            return None
        return self._spans[found].find_source(index)

    def _find_char_start(self, index: int) -> int | None:
        """index 글자의 원문 시작 — 그 글자가 원문에 없으면(블록 끝 · 칸 경계) None."""
        found = bisect_right(self._spans, index, key=lambda span: span.end)
        if found == len(self._spans) or self._spans[found].start > index:
            return None
        return self._spans[found].find_source(index)


@dataclass(frozen=True, eq=False)
class ReviewSource:
    """해석한 원문 하나 — 닻 여럿을 이것 하나로 푼다. 물은 블록만 글과 지도를 만든다."""

    parsed: ParsedDocument
    _blocks: dict[str, ReviewBlock | None] = field(default_factory=dict, init=False, repr=False)

    @cached_property
    def utf16(self) -> Utf16Index:
        return Utf16Index(self.parsed.source)

    @cached_property
    def _token_indexes(self) -> Mapping[str, int]:
        """표지 → 그 블록을 여는 토큰의 자리. 같은 표지가 둘이면 먼저 나온 것(D12 — 저장이 둘째를 새 표지로 바꾼다)."""
        found: dict[str, int] = {}
        for index, token in enumerate(self.parsed.tokens):
            if token.type in _LEAF_TOKENS and "id" in token.attrs:
                found.setdefault(str(token.attrs["id"]), index)
        return found

    @cached_property
    def outline(self) -> list[OutlineEntry]:
        """문서의 짜임 — 겹(목록 · 항목 · 인용 · 상자)과 블록을 차례대로. 블록 항목은 (종류, 표지, 모양, 글)이다."""
        return list(_read_outline(build_doc_tree(self.parsed, steps=None)["blocks"]))

    def get_block(self, block_id: str) -> ReviewBlock | None:
        if block_id not in self._blocks:
            self._blocks[block_id] = self._read_block(block_id)
        return self._blocks[block_id]

    def _read_block(self, block_id: str) -> ReviewBlock | None:
        index = self._token_indexes.get(block_id)
        node = read_block_node(self.parsed, index) if index is not None else None
        if index is None or node is None:
            return None
        return ReviewBlock(block_id, node["t"], node["line"], read_visible_text(node), node, self.parsed, index)


def build_review_source(source: str) -> ReviewSource:
    return ReviewSource(parse_document(source))


def _read_outline(blocks: Sequence[Node]) -> Iterator[OutlineEntry]:
    """줄 번호는 넣지 않는다 — 제안이 문단 안 줄바꿈을 지우면 뒤 블록의 줄이 당겨진다."""
    for node in blocks:
        kind = node["t"]
        if kind in _LEAF_KINDS:
            yield kind, node["id"], _read_shape(node), read_visible_text(node)
        elif kind == "list":
            yield kind, node["ordered"], node["start"], len(node["items"])
            for item in node["items"]:
                yield "item", len(item["blocks"])
                yield from _read_outline(item["blocks"])
        elif "blocks" in node:
            yield kind, node.get("kind"), len(node["blocks"])
            yield from _read_outline(node["blocks"])
        else:
            yield kind, node.get("v")


def _read_shape(node: Node) -> object:
    """글 말고 블록에서 달라지면 안 되는 것 — 제목 단계 · 코드 언어 · 표의 열 맞춤과 병합 · 흐름도의 방향과 상자와 화살표와 칸."""
    if node["t"] == "table":
        return node["aligns"], node["header_rows"], [[(cell["cs"], cell["rs"]) for cell in row["cells"]] for row in node["rows"]]
    if labels := read_drawn_labels(node):
        return _cut_labels(node["v"], labels)
    return node.get("level"), node.get("lang"), node.get("asset")


def _cut_labels(content: str, labels: Sequence[FlowLabel]) -> list[str]:
    """흐름도 원문에서 상자 · 화살표 글을 도려낸 나머지 조각들 — 이것이 글자까지 같으면 글 말고는 그대로다."""
    kept: list[str] = []
    at = 0
    for start, end in sorted({label.span for label in labels if label.span is not None and label.is_written}):
        kept.append(content[at:start])
        at = end
    return [*kept, content[at:]]
