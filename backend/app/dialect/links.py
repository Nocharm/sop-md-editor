"""원문의 문서 안 링크(S13) — 어느 링크 · 흐름도 상자가 어디를 가리키는지, 이름표의 번호를 원문에서 바꾸는 고침(저장이 얹는다), 링크만 걷고 글을 남기는 고침(검사가 낸다).
어떤 번호를 보일지는 link_labels.py 한 곳이 정한다. 순수 — stdlib · app.dialect만."""

import re
from bisect import bisect_right
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass

from markdown_it.token import Token

from app.dialect.flowchart.types import Box
from app.dialect.link_labels import Node, find_number_spot, index_labels, read_link_target
from app.dialect.numbers import StepNumbers, number_clauses
from app.dialect.positions import SourceSpan, TracedLink, find_fence_place, read_visible_text, trace_block
from app.dialect.tree import is_figure, is_flowchart_fence, read_fence_text, read_inlines
from app.dialect.types import ParsedDocument, TextEdit

_LEAF_OPENS = ("heading_open", "paragraph_open", "table_open")  # 인라인 글을 갖는 표지 블록의 토큰
_DOC_ADDRESS_RE = re.compile(r"\]\(\s*<?#")
_LINE_HEAD_RE = re.compile(r"(?:[ \t>]|(?:[-+*]|\d{1,9}[.)])(?=[ \t]))*")  # 글 앞의 들여쓰기 · 인용 · 목록 표시
# 링크를 걷으면 줄 머리에서 목록 · 제목 · 인용 · 상자가 될 이름표 — 끝난 자리에 역슬래시를 넣으면 글로 남는다("5\. 절차" · "\- 항목")
_LINE_MARK_RE = re.compile(r"\d{1,9}(?=[.)](?:\s|$))|(?=(?:#{1,6}|[-+*])(?:\s|$)|>|:::)")


@dataclass(frozen=True)
class DocLink:
    """문서 안 링크 하나 — 주소가 "#"으로 시작한다."""

    target: str | None  # 가리킨 표지, 표지의 꼴이 아닌 주소(#5.3.2)면 None
    label: str  # 이름표에 적힌 글
    line: int
    block_id: str | None  # 링크가 든 블록의 표지
    nodes: list[Node]
    traced: TracedLink | None  # 원문 자리 — 저장 전의 표지가 글 가운데 낀 문단처럼 모르면 None


def list_links(parsed: ParsedDocument) -> list[DocLink]:
    """문서 차례."""
    if not _has_links(parsed):
        return []
    return [link for index, token in enumerate(parsed.tokens) if token.type in _LEAF_OPENS for link in _list_block_links(parsed, index)]


def _has_links(parsed: ParsedDocument) -> bool:
    """문서 안 링크가 있을 수 있는지 — 없는 원문(대부분)은 저장마다 토큰을 다시 훑거나 번호를 세지 않는다."""
    return _DOC_ADDRESS_RE.search(parsed.source) is not None or any(address.startswith("#") for address in parsed.references.values())


def _list_block_links(parsed: ParsedDocument, index: int) -> Iterator[DocLink]:
    found = [
        (address, node["c"], line)
        for children, line in _iter_inlines(parsed.tokens, index)
        for address, node in _iter_addressed(children)
        if address.startswith("#")
    ]
    if not found:
        return
    texts = trace_block(parsed, index)
    traced = [link for text in texts for link in text.links if link.address.startswith("#")] if texts is not None else []
    block_id = parsed.tokens[index].attrs.get("id")
    for number, (address, nodes, line) in enumerate(found):
        place = traced[number] if len(traced) == len(found) else None
        yield DocLink(
            target=read_link_target(address),
            label=read_visible_text({"t": "para", "c": nodes}),
            line=line if place is None else bisect_right(parsed.line_starts, place.start) - 1,
            block_id=None if block_id is None else str(block_id),
            nodes=nodes,
            traced=place,
        )


def _iter_inlines(tokens: Sequence[Token], index: int) -> Iterator[tuple[Sequence[Token], int]]:
    """블록 하나의 (인라인 토큰들, 줄) — 표는 칸마다, 그림 문단은 캡션."""
    if tokens[index].type != "table_open":
        children = tokens[index + 1].children or []
        is_caption = tokens[index].type == "paragraph_open" and is_figure(children)
        yield (children[0].children or []) if is_caption else children, _get_line(tokens[index])
        return
    while tokens[index].type != "table_close":
        if tokens[index].type == "inline":
            yield tokens[index].children or [], _get_line(tokens[index])
        index += 1


def _get_line(token: Token) -> int:
    return token.map[0] if token.map else 0


def _iter_addressed(children: Sequence[Token]) -> Iterator[tuple[str, Node]]:
    """링크마다 (주소, 이름표를 읽은 노드) — 나무의 노드는 열 수 없는 주소를 적지 않아 토큰의 주소와 맞춘다."""
    addresses = [str(token.attrs.get("href", "")) for token in children if token.type == "link_open"]
    if any(address.startswith("#") for address in addresses):
        yield from zip(addresses, _iter_link_nodes(read_inlines(children, None)), strict=True)


def _iter_link_nodes(nodes: Sequence[Node]) -> Iterator[Node]:
    for node in nodes:
        if node["t"] == "link":
            yield node
        elif "c" in node:
            yield from _iter_link_nodes(node["c"])


def follow_labels(parsed: ParsedDocument, numbers: Mapping[str, str]) -> list[TextEdit]:
    """이름표의 번호를 가리킨 곳의 번호로 — numbers는 표지 → 번호(판 비교는 다른 판의 번호로도 부른다). 원문에서 이어지지 않는 번호는 두고, 다음 저장이 다시 본다."""
    edits: list[TextEdit] = []
    for link in list_links(parsed):
        number = numbers.get(link.target or "")
        spot = find_number_spot(link.nodes, number) if number is not None else None
        if spot is None or number is None or link.traced is None or spot.nodes[spot.at]["v"][spot.start : spot.end] == number:
            continue
        place = _find_place(link.traced.spans, spot.offset + spot.start, spot.offset + spot.end)
        if place is not None:
            edits.append(TextEdit(*place, number))
    return edits


def follow_own_labels(parsed: ParsedDocument, *, steps: StepNumbers) -> list[TextEdit]:
    """이 원문이 스스로 세는 번호로 — 저장이 표지와 함께 얹는다."""
    return follow_labels(parsed, index_labels(number_clauses(parsed, steps=steps))) if _has_links(parsed) else []


def _find_place(spans: Sequence[SourceSpan], start: int, end: int) -> tuple[int, int] | None:
    """이름표의 글 [start, end)가 차지하는 원문 — 원문에서도 끊기지 않고, 글자마다 자리를 아는 조각에서 시작하고 끝날 때만."""
    at = 0
    kept: list[tuple[int, SourceSpan]] = []
    for span in spans:
        if at < end and start < at + len(span.text):
            kept.append((at, span))
        at += len(span.text)
    if not kept or any(left.end != right.start for (_, left), (_, right) in zip(kept, kept[1:], strict=False)):
        return None
    (first_at, first), (last_at, last) = kept[0], kept[-1]
    if not (first.is_verbatim or start == first_at) or not (last.is_verbatim or end == last_at + len(last.text)):
        return None
    return first.start + (start - first_at if first.is_verbatim else 0), last.start + end - last_at if last.is_verbatim else last.end


def build_unlink_fix(parsed: ParsedDocument, link: DocLink) -> tuple[TextEdit, ...]:
    """링크를 걷고 글만 남긴다 — 줄 머리에서 목록이나 제목으로 읽힐 글("5. 절차")은 이스케이프한다. 자리를 모르면 고침이 없다."""
    if link.traced is None:
        return ()
    source, start, label_end, end = parsed.source, link.traced.start, link.traced.label_end, link.traced.end
    edits = [TextEdit(start, start + 1, ""), TextEdit(label_end, end, "")]
    line = bisect_right(parsed.line_starts, start) - 1
    left = source[start + 1 : label_end] + source[end : parsed.line_starts[line] + len(parsed.lines[line])]
    if _LINE_HEAD_RE.fullmatch(source, parsed.line_starts[line], start) and (mark := _LINE_MARK_RE.match(left)) and mark.end() <= label_end - start - 1:
        edits.insert(1, TextEdit(start + 1 + mark.end(), start + 1 + mark.end(), "\\"))
    return tuple(edits)


def iter_linked_boxes(parsed: ParsedDocument) -> Iterator[tuple[Token, Box]]:
    """링크가 있는 흐름도 상자 — (울타리 토큰, 상자), 문서 차례."""
    for token in parsed.tokens:
        chart = token.meta["flowchart"].chart if is_flowchart_fence(token) and "flowchart" in token.meta else None
        for box in chart.boxes if chart is not None else ():
            if box.link is not None:
                yield token, box


def find_box_link(parsed: ParsedDocument, token: Token, box: Box) -> tuple[int, tuple[TextEdit, ...]]:
    """상자의 링크를 적은 줄과, 그 링크만 걷는 고침 — 혼자 쓰는 줄이면 줄째 지운다."""
    assert box.link_span is not None  # 원문에서 읽은 링크에는 늘 자리가 있다 — 타입 좁히기
    (start, end), content = box.link_span, read_fence_text(token)
    line = _get_line(token) + 1 + content.count("\n", 0, start)
    if content.split("\n")[content.count("\n", 0, start)].strip() != content[start:end]:
        return line, (TextEdit(*find_fence_place(parsed, token, start, end), ""),)
    after = parsed.line_starts[line + 1] if line + 1 < len(parsed.lines) else len(parsed.source)
    return line, (TextEdit(parsed.line_starts[line], after, ""),)


def retarget_links(parsed: ParsedDocument, names: Mapping[str, str]) -> list[TextEdit]:
    """링크 · 흐름도 상자가 가리킨 표지를 바꾸는 고침 — names는 지금 표지 → 새 표지. 블록의 표지를 바꾸는 쪽이 함께 얹는다. 두지 않으면 링크가 갈 곳을 잃는다."""
    places = [(link.target, link.traced.label_end, link.traced.end) for link in list_links(parsed) if link.target in names and link.traced is not None]
    for token, box in iter_linked_boxes(parsed):
        if box.link in names and box.link_span is not None:
            places.append((box.link, *find_fence_place(parsed, token, *box.link_span)))
    edits: list[TextEdit] = []
    for target, start, end in places:
        at = parsed.source.find(f"#{target}", start, end) + 1  # 참조식 링크([글][이름])의 주소는 여기 없다 — 앱은 그 꼴로 쓰지 않는다
        if at:
            edits.append(TextEdit(at, at + len(target), names[target]))
    return edits
