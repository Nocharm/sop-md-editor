r"""화면 글과 원문 자리 — 표지 블록이 화면에 보이는 글(검토 의견의 기준)과, 그 글 조각마다 원문 어느 글자 범위에서 왔는지. 그린 흐름도의 글은 상자 · 화살표
글이고 자리는 읽을 때 적어 둔 것(flowchart/labels.py)이다.

인라인 토큰은 자리를 갖지 않는다. 원문에서 글을 찾아 맞추면 목록 번호("1. **1** kg")나 링크 주소("[a](b)b")에 걸리므로, 토큰 차례대로 인라인
원문을 처음부터 다시 걸으며 글과 표시(** · 주소 · 아이콘 …)를 빠짐없이 맞춘다 — 링크 · 코드 · 이스케이프가 어디서 끝나는지는 파서의 그 규칙에
묻는다. 하나라도 어긋나면 그 블록은 자리를 모른다고 한다(trace_block이 None)."""

import re
from bisect import bisect_left
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from markdown_it.common.normalize_url import normalizeLink
from markdown_it.common.utils import mdTrim
from markdown_it.rules_inline import StateInline, autolink, backtick, entity, escape, image, link
from markdown_it.token import Token

from app.dialect.flowchart.labels import FlowLabel, list_labels
from app.dialect.flowchart.mermaid import trace_label
from app.dialect.flowchart.types import Flowchart
from app.dialect.flowchart.view import read_flowchart_block, read_flowchart_text
from app.dialect.markers import ATX_CLOSING_RE, TRAILING_MARKER_RE
from app.dialect.parser import _MARKDOWN
from app.dialect.tables import BR_RE, is_headless, split_table_row
from app.dialect.tree import is_figure, is_flowchart_fence, read_fence_text
from app.dialect.types import ParsedDocument

_SPECIAL_RE = re.compile(r"[\\&]")  # 원문과 글이 달라질 수 있는 글자 — 이스케이프(\*) · 글자 참조(&amp;)의 시작
_SOFT_BREAK_RE = re.compile(r" ?\n[ \t]*")  # 파서가 줄 끝 빈칸 하나와 다음 줄 앞 빈칸을 버린다
_HARD_BREAK_RE = re.compile(r"(?: {2,}|\\)\n[ \t]*")

Node = dict[str, Any]
Marks = tuple[tuple[str, str | None], ...]  # 글자에 걸린 서식의 겹(바깥 것부터) — (종류, 링크 주소). 주소가 곧 글인 링크는 빈 글, 열 수 없는 주소는 None


@dataclass(frozen=True)
class SourceSpan:
    """화면 글 조각(text)이 온 범위. is_verbatim이면 글자마다 자리가 맞고, 아니면(이스케이프 · 글자 참조 · 줄바꿈) 통째로만 옮길 수 있다."""

    text: str
    start: int
    end: int
    is_verbatim: bool


@dataclass(frozen=True)
class TracedLink:
    """원문의 링크 하나 — [이름표](주소), 참조식이면 [이름표][이름]."""

    address: str
    spans: tuple[SourceSpan, ...]  # 이름표의 글 조각
    start: int  # "["의 자리
    label_end: int  # 이름표를 닫는 "]"의 자리
    end: int


@dataclass(frozen=True)
class TracedText:
    """이어 읽는 글 한 덩이 — 제목 · 문단 · 캡션 · 울타리 · 표 칸 · 흐름도의 상자나 화살표 글."""

    lead: str  # 앞 덩이와의 사이(원문에 없는 글자) — 표 칸은 탭, 표 줄 · 흐름도 글은 줄바꿈, 첫 덩이는 빈 글
    spans: tuple[SourceSpan, ...]
    start: int  # 덩이가 원문에서 차지하는 범위 — 맨 앞뒤의 표시까지, 빈 표 칸은 칸의 빈칸 전체
    end: int
    links: tuple[TracedLink, ...] = ()  # 나무에 링크로 놓인 것(<주소>는 빼고), 그 차례대로


@dataclass(frozen=True)
class _Spots:
    """인라인 원문 글자마다 원문 자리. ends에는 원문 한 글자가 아닌 것만 — 줄바꿈은 다음 줄 머리까지, 표 칸의 "|"는 역슬래시까지. 열쇠는 오름차순."""

    starts: Sequence[int]
    ends: Mapping[int, int]

    def get_end(self, index: int) -> int:
        return self.ends.get(index, self.starts[index] + 1)


class _TraceMismatch(Exception):
    """토큰과 원문이 어긋났다 — trace_block만 받는다."""


def read_visible_text(node: Node) -> str:
    """나무의 표지 블록 하나가 화면에 보이는 글 — <br>은 줄바꿈, <pre> 밖의 줄바꿈은 빈칸 하나, 표는 칸 사이 탭 · 줄 사이 줄바꿈, 그림 문단은 캡션,
    아이콘 · 그림 · 원시 HTML은 빈 글(아이콘 등록이나 그림 유무로 글이 달라지지 않게). 그린 흐름도는 상자 글 다음에 화살표 글을 한 줄씩(list_labels), 그리지
    못한 것은 원문 글이다. 화면도 미리보기 DOM을 같은 규칙으로 걷는다."""
    return "".join(text for text, _ in iter_visible_runs(node))


def iter_visible_runs(node: Node) -> Iterator[tuple[str, Marks]]:
    """화면 글을 서식이 같은 조각으로 이어 낸다."""
    kind = node["t"]
    if kind == "table":
        for r, row in enumerate(node["rows"]):
            if r:
                yield "\n", ()
            for c, cell in enumerate(row["cells"]):
                if c:
                    yield "\t", ()
                yield from _iter_inline_runs(cell["c"], ())
    elif labels := read_drawn_labels(node):
        yield "\n".join(label.text for label in labels), ()
    elif kind in ("code", "flowchart"):
        yield node["v"].lstrip("\n"), ()  # HTML은 읽을 때마다 <pre> 바로 뒤의 줄바꿈 하나를 버린다(화면은 정화까지 두 번 읽는다)
    else:
        yield from _iter_inline_runs(node["c"], ())


def read_drawn_labels(node: Node) -> list[FlowLabel]:
    """그린 흐름도의 상자 · 화살표 글 — 흐름도가 아니거나 그리지 못해 원문이 보이면 빈 목록(그린 것에는 상자가 하나는 있다)."""
    chart = read_flowchart_text(node["v"]).chart if node["t"] == "flowchart" and node["svg"] is not None else None
    return list_labels(chart) if chart is not None else []


def _iter_inline_runs(nodes: Sequence[Node], marks: Marks) -> Iterator[tuple[str, Marks]]:
    for node in nodes:
        kind = node["t"]
        if kind == "text":
            yield _flatten_breaks(node["v"]), marks
        elif kind == "code":
            yield _flatten_breaks(node["v"]), (*marks, (kind, None))
        elif kind == "soft":
            yield " ", marks
        elif kind == "br":
            yield "\n", marks
        elif "c" in node:
            yield from _iter_inline_runs(node["c"], (*marks, (kind, _read_address(node) if kind == "link" else None)))


def _read_address(link: Node) -> str | None:
    """링크의 주소(문서 안 링크는 #표지) — 주소가 곧 글인 링크(<https://…>)는 글을 고치면 주소도 따라가니 주소를 적지 않는다."""
    if "ref" in link:
        return f"#{link['ref']}"
    href, shown = link["href"], _join_runs(link["c"])
    is_own = href is not None and (":" in shown or "@" in shown) and href in (normalizeLink(shown), normalizeLink(f"mailto:{shown}"))
    return "" if is_own else href


def _join_runs(nodes: Sequence[Node]) -> str:
    return "".join(text for text, _ in _iter_inline_runs(nodes, ()))


def _flatten_breaks(text: str) -> str:
    """글자 참조(&#10;)로 든 줄바꿈도 화면에는 빈칸이다."""
    return text.replace("\n", " ").replace("\r", " ")


def trace_block(parsed: ParsedDocument, index: int, *, as_source: bool = False) -> list[TracedText] | None:
    """parsed.tokens[index](제목 · 문단 · 표 · 울타리를 여는 토큰)의 글 덩이들 — lead와 조각을 이어 붙이면 read_visible_text와 같은 글이다. as_source면 그린 흐름도도
    그리지 못한 것처럼 울타리 글로."""
    token = parsed.tokens[index]
    try:
        if token.type == "table_open":
            return _trace_table(parsed, index)
        if token.type == "fence":
            view = read_flowchart_block(read_fence_text(token)) if is_flowchart_fence(token) and not as_source else None  # 나무가 그린 그 그림(캐시)
            if view is not None and view.chart is not None and view.svg is not None:
                return _trace_flowchart(parsed, token, view.chart)
            return [_trace_fence(parsed, token)]
        return [_trace_paragraph(parsed, token, parsed.tokens[index + 1])]
    except _TraceMismatch:
        return None


def _trace_paragraph(parsed: ParsedDocument, opened: Token, inline: Token) -> TracedText:
    first, content, children = _get_first_line(opened), inline.content, inline.children or []
    texts = content.split("\n")
    is_atx = opened.type == "heading_open" and opened.markup.startswith("#")
    lines = [_cut_line_tail(line, is_atx=is_atx) for line in parsed.lines[first : first + len(texts)]]
    spots = _map_lines(parsed, first, lines, texts)
    if opened.type == "paragraph_open" and is_figure(children):
        spans, links, start, end = _trace_caption(content, children[0])
    else:
        tracer = _InlineTracer(content)
        spans, links, start, end = tracer.trace(children), tracer.traced_links, 0, len(content)
    if start == end:  # 글이 없는 제목 · 캡션
        at = spots.starts[start] if start < len(spots.starts) else parsed.line_starts[first] + len(lines[0])
        return TracedText("", (), at, at)
    return TracedText("", _place(spans, spots), spots.starts[start], spots.get_end(end - 1), _place_links(links, spots))


def _trace_caption(content: str, token: Token) -> tuple[list[SourceSpan], list[TracedLink], int, int]:
    """캡션은 그림의 이름표([ ] 안)다 — 따로 걸어 제자리로 옮긴다."""
    label_end, end = _InlineTracer(content).find_link_end(is_image=True)
    if end != len(content):
        raise _TraceMismatch
    start = len("![")
    tracer = _InlineTracer(content[start:label_end])
    spans = _shift_spans(tracer.trace(token.children or []), start)
    links = [
        replace(link, spans=tuple(_shift_spans(link.spans, start)), start=link.start + start, label_end=link.label_end + start, end=link.end + start)
        for link in tracer.traced_links
    ]
    return spans, links, start, label_end


def _shift_spans(spans: Sequence[SourceSpan], by: int) -> list[SourceSpan]:
    return [replace(span, start=span.start + by, end=span.end + by) for span in spans]


def _trace_fence(parsed: ParsedDocument, token: Token) -> TracedText:
    first = _get_first_line(token) + 1
    texts = token.content.removesuffix("\n").split("\n")
    while len(texts) > 1 and not texts[0]:  # 맨 앞 빈 줄은 화면에 없다(read_visible_text)
        texts, first = texts[1:], first + 1
    if texts == [""]:
        at = min(parsed.line_starts[first - 1] + len(parsed.lines[first - 1]) + 1, len(parsed.source))
        return TracedText("", (), at, at)
    spots = _map_lines(parsed, first, parsed.lines[first : first + len(texts)], texts)
    spans: list[SourceSpan] = []
    at = 0
    for text in texts:
        if at:
            spans.append(SourceSpan("\n", at - 1, at, False))
        if text:
            spans.append(SourceSpan(text, at, at + len(text), True))
        at += len(text) + 1
    return TracedText("", _place(spans, spots), spots.starts[0], spots.get_end(len(spots.starts) - 1))


def find_fence_place(parsed: ParsedDocument, token: Token, start: int, end: int) -> tuple[int, int]:
    """울타리 안 글의 [start, end)가 온 원문 자리 — 목록 · 인용 안의 울타리는 줄마다 머리가 떼어져 있다."""
    first, texts = _get_first_line(token) + 1, read_fence_text(token).split("\n")
    spots = _map_lines(parsed, first, parsed.lines[first : first + len(texts)], texts)
    return spots.starts[start], spots.get_end(end - 1)


def _trace_flowchart(parsed: ParsedDocument, token: Token, chart: Flowchart) -> list[TracedText]:
    """그린 흐름도 — 상자 · 화살표 글마다 덩이 하나. 차례는 그림의 것이라 원문 자리가 뒤로 갈 수 있다(상자는 처음 나온 차례, 글은 마지막에 적은 것)."""
    first, content = _get_first_line(token) + 1, read_fence_text(token)
    texts = content.split("\n")
    spots = _map_lines(parsed, first, parsed.lines[first : first + len(texts)], texts)
    traced: list[TracedText] = []
    for label in list_labels(chart):
        if label.span is None:  # 원문에서 읽은 글에는 늘 자리가 있다
            raise _TraceMismatch
        start, end = label.span
        spans = _place(_trace_label(label.text, content[start:end], start), spots)
        traced.append(TracedText("\n" if traced else "", spans, spots.starts[start], spots.get_end(end - 1)))
    return traced


def _trace_label(text: str, raw: str, base: int) -> list[SourceSpan]:
    """상자 글 하나의 조각 — <br> 조각은 읽을 때 버린 앞뒤 빈칸까지 가져, 조각이 원문에서도 이어진다(걸친 글을 고칠 수 있게)."""
    pieces = [SourceSpan(*piece) for piece in trace_label(raw, base) if piece[0]]
    if "".join(piece.text for piece in pieces) != text:  # 한도를 넘어 잘린 글(flowchart_syntax로 막힌 줄)
        return [SourceSpan(text, base, base + len(raw), False)] if text else []
    for at, piece in enumerate(pieces):
        if piece.text == "\n":
            start = pieces[at - 1].end if at else base
            end = pieces[at + 1].start if at + 1 < len(pieces) else base + len(raw)
            pieces[at] = replace(piece, start=start, end=end)
    return pieces


def _trace_table(parsed: ParsedDocument, index: int) -> list[TracedText]:
    """보이는 칸마다 덩이 하나 — 덮인 칸은 나무처럼 건너뛰고, 칸이 다 덮인 줄은 빈 덩이 하나로 줄 사이를 지킨다."""
    table = parsed.tokens[index]
    first, grid = _get_first_line(table), table.meta["grid"]
    traced: list[TracedText] = []
    cells: list[tuple[int, str]] = []
    row = column = -1
    row_end = 0
    lead = ""
    headless = is_headless(grid)  # 나무가 싣지 않는 빈 머리 줄은 글에도 없다
    shown = 0  # 지금까지 낸 줄 수 — 줄 앞의 줄바꿈은 이것으로 정한다
    for at in range(index + 1, len(parsed.tokens)):
        token = parsed.tokens[at]
        if token.type == "table_close":
            break
        if token.type == "tr_open":
            row, column = row + 1, 0
            lead = "\n" if shown else ""
            shown += 0 if headless and row == 0 else 1
            line = _get_first_line(token)
            text = table.meta["rows"][line - first]
            row_end = parsed.line_starts[line] + len(parsed.lines[line])
            cells = _find_cells(text, row_end - len(text))
        elif token.type in ("th_open", "td_open"):
            if not grid.rows[row][column].covered and not (headless and row == 0):
                base, piece = cells[column] if column < len(cells) else (row_end, "")  # 모자란 칸은 파서가 채운 빈 칸이다
                traced.append(_trace_cell(lead, base, piece, parsed.tokens[at + 1]))
                lead = "\t"
            column += 1
        elif token.type == "tr_close" and lead != "\t" and not (headless and row == 0):
            traced.append(TracedText(lead, (), row_end, row_end))
    return traced


def _find_cells(row: str, base: int) -> list[tuple[int, str]]:
    """줄 글의 날 조각마다 (원문 시작, 글) — 가르는 판정은 split_table_row 한 곳이고 여기는 자리만 센다."""
    trimmed = mdTrim(row)
    at = base + row.find(trimmed) + (1 if trimmed.startswith("|") else 0)
    cells: list[tuple[int, str]] = []
    for piece in split_table_row(row):
        cells.append((at, piece))
        at += len(piece) + 1
    return cells


def _trace_cell(lead: str, base: int, piece: str, inline: Token) -> TracedText:
    if not inline.content:
        return TracedText(lead, (), base, base + len(piece))
    spots = _map_cell(base, piece, inline.content)
    tracer = _InlineTracer(inline.content, in_cell=True)
    spans = tracer.trace(inline.children or [])
    return TracedText(lead, _place(spans, spots), spots.starts[0], spots.get_end(len(inline.content) - 1), _place_links(tracer.traced_links, spots))


def _map_cell(base: int, piece: str, content: str) -> _Spots:
    r"""칸의 인라인 원문은 날 조각에서 "\|"를 "|"로 바꾸고 앞뒤 빈칸을 뗀 글이다."""
    plain = piece.replace("\\|", "|")
    skipped = plain.find(content)  # 앞뒤 빈칸만 뗐으니 처음 나온 곳이 제자리다
    if skipped < 0:
        raise _TraceMismatch
    starts: list[int] = []
    ends: dict[int, int] = {}
    at = base
    for index in range(skipped + len(content)):
        width = 2 if piece.startswith("\\|", at - base) else 1
        if index >= skipped:
            if width == 2:
                ends[len(starts)] = at + 2
            starts.append(at)
        at += width
    return _Spots(starts, ends)


def _get_first_line(token: Token) -> int:
    if token.map is None:  # 블록을 여는 토큰은 늘 줄을 갖는다
        raise _TraceMismatch
    return token.map[0]


def _cut_line_tail(line: str, *, is_atx: bool) -> str:
    """제목의 닫는 #(파서가 먼저 뗀다)과 줄 끝 표지를 뗀 줄."""
    if is_atx:
        line = line.rstrip(" \t")
        closing = ATX_CLOSING_RE.search(line)
        line = line[: closing.start()] if closing else line
    return TRAILING_MARKER_RE.sub("", line)


def _map_lines(parsed: ParsedDocument, first: int, lines: Sequence[str], texts: Sequence[str]) -> _Spots:
    """파서가 읽은 줄 글(texts)을 원문 줄(lines) 끝에 맞춘다 — 파서는 줄 머리(들여쓰기 · 목록 · ">")와 줄 끝 빈칸만 뗀다."""
    starts: list[int] = []
    ends: dict[int, int] = {}
    for number, line, text in zip(range(first, first + len(texts)), lines, texts, strict=True):
        column, blank = _find_column(line, text)
        at = parsed.line_starts[number] + column
        if number > first:
            ends[len(starts)] = at
            starts.append(parsed.line_starts[number] - 1)
        for _ in range(blank):
            ends[len(starts)] = at
            starts.append(at)
        starts.extend(range(at, at + len(text) - blank))
    return _Spots(starts, ends)


def _find_column(line: str, text: str) -> tuple[int, int]:
    """(글이 시작하는 칸, 제 자리가 없는 앞 빈칸 수) — 줄 머리에 걸친 탭은 파서가 빈칸으로 풀어 원문과 글자가 다르다."""
    bare = text.lstrip(" ")
    for tail in (line, line.rstrip(" \t")):
        for shown in (text, bare):
            if tail.endswith(shown):
                return len(tail) - len(shown), len(text) - len(shown)
    raise _TraceMismatch


def _place(spans: Sequence[SourceSpan], spots: _Spots) -> tuple[SourceSpan, ...]:
    """인라인 원문 위치를 원문 위치로 — 글자 그대로인 조각도 원문 한 글자가 아닌 곳(역슬래시가 붙은 "|" · 풀린 탭)에서 가른다."""
    cuts = list(spots.ends)
    placed: list[SourceSpan] = []
    for span in spans:
        if not span.is_verbatim:
            placed.append(SourceSpan(span.text, spots.starts[span.start], spots.get_end(span.end - 1), False))
            continue
        start = span.start
        for cut in [*cuts[bisect_left(cuts, span.start) : bisect_left(cuts, span.end)], span.end]:
            if start < cut:
                text = span.text[start - span.start : cut - span.start]
                placed.append(SourceSpan(text, spots.starts[start], spots.get_end(cut - 1), True))
            if cut < span.end:
                placed.append(SourceSpan(span.text[cut - span.start], spots.starts[cut], spots.ends[cut], False))
            start = cut + 1
    return tuple(placed)


def _place_links(links: Sequence[TracedLink], spots: _Spots) -> tuple[TracedLink, ...]:
    return tuple(
        replace(link, spans=_place(link.spans, spots), start=spots.starts[link.start], label_end=spots.starts[link.label_end], end=spots.get_end(link.end - 1)) for link in links
    )


class _InlineTracer:
    """인라인 원문 하나를 토큰 차례로 걷는다 — pos는 다음에 읽을 자리, limit은 지금 겹(링크 이름표 안이면 그 끝)의 끝. 조각의 위치는 이 원문 안이다."""

    def __init__(self, content: str, *, in_cell: bool = False) -> None:
        self.content = content
        self.in_cell = in_cell
        self.pos = 0
        self.limit = len(content)
        self.spans: list[SourceSpan] = []
        self.links: list[tuple[TracedLink, int, int]] = []  # 열린 링크(조각은 아직 비었다)와 이름표의 첫 조각 차례, 바깥 limit
        self.traced_links: list[TracedLink] = []
        self.state: StateInline | None = None

    def trace(self, children: Sequence[Token]) -> list[SourceSpan]:
        if len(children) == 1 and children[0].type == "text" and children[0].content == self.content:
            return [SourceSpan(self.content, 0, self.limit, True)]  # 표시 없는 글 — 대부분의 칸 · 제목
        index = 0
        while index < len(children):
            token = children[index]
            if token.type == "link_open" and token.markup == "autolink":
                self.read_autolink(children[index : index + 3])
                index += 3
            else:
                self.read_token(token)
                index += 1
        if self.pos != len(self.content) or self.links:
            raise _TraceMismatch
        return self.spans

    def read_token(self, token: Token) -> None:
        kind = token.type
        if kind in ("text", "text_special"):
            self.spans.extend(self.read_text(token.content))
        elif kind == "icon":
            self.read_text(token.content)  # 이스케이프가 낀 ":icon[…]"도 아이콘이 되므로 글처럼 지난다
        elif kind == "code_inline":
            self.read_code(token)
        elif kind == "softbreak":
            self.read_break(_SOFT_BREAK_RE, " ")
        elif kind == "hardbreak":
            self.read_break(_HARD_BREAK_RE, "\n")
        elif kind == "link_open":
            label_end, end = self.find_link_end(is_image=False)
            opened = TracedLink(str(token.attrs.get("href", "")), (), self.pos, label_end, end)
            self.links.append((opened, len(self.spans), self.limit))
            self.pos, self.limit = self.pos + 1, label_end
        elif kind == "link_close":
            opened, first, limit = self.links.pop()
            if self.pos != opened.label_end:
                raise _TraceMismatch
            self.traced_links.append(replace(opened, spans=tuple(self.spans[first:])))
            self.pos, self.limit = opened.end, limit
        elif kind == "image":
            self.pos = self.find_link_end(is_image=True)[1]
        elif kind == "html_inline":
            start = self.pos
            self.skip(token.content)
            if self.in_cell and BR_RE.fullmatch(token.content):
                self.spans.append(SourceSpan("\n", start, self.pos, False))
        elif token.markup:  # 굵게 · 기울임 · 지움을 여닫는 표시
            self.skip(token.markup)
        else:
            raise _TraceMismatch

    def skip(self, markup: str) -> None:
        if not self.content.startswith(markup, self.pos):
            raise _TraceMismatch
        self.pos += len(markup)

    def read_break(self, pattern: re.Pattern[str], text: str) -> None:
        found = pattern.match(self.content, self.pos)
        if found is None:
            raise _TraceMismatch
        self.spans.append(SourceSpan(text, self.pos, found.end(), False))
        self.pos = found.end()

    def read_text(self, expected: str) -> list[SourceSpan]:
        """글 토큰 하나 — 원문 글자 그대로인 덩이와, 원문 여러 글자가 글이 된 자리(이스케이프 · 글자 참조)로 가른다."""
        spans: list[SourceSpan] = []
        done = 0
        while done < len(expected):
            limit = min(self.limit, self.pos + len(expected) - done)  # 이 토큰의 글까지만 — 문단 끝까지 찾으면 토큰 수의 제곱이 든다
            special = _SPECIAL_RE.search(self.content, self.pos, limit)
            end = special.start() if special else limit
            text = self.content[self.pos : end]
            if not text:
                text, end = self.read_special()
            if not expected.startswith(text, done):
                raise _TraceMismatch
            is_verbatim = self.content[self.pos : end] == text
            spans.append(SourceSpan(text if is_verbatim else _flatten_breaks(text), self.pos, end, is_verbatim))
            self.pos = end
            done += len(text)
        return spans

    def read_special(self) -> tuple[str, int]:
        """역슬래시나 "&" 자리의 (글, 끝) — 파서의 이스케이프 · 글자 참조 규칙이 읽지 않으면 그 글자 그대로다."""
        if self.pos >= self.limit:
            raise _TraceMismatch
        for rule in (escape, entity):
            state = self.point_state()
            if rule(state, False) and state.tokens[-1].type == "text_special":
                return state.tokens[-1].content, state.pos
        return self.content[self.pos], self.pos + 1

    def read_code(self, token: Token) -> None:
        """코드 조각 — 안의 줄바꿈은 빈칸 하나가 되고, 양 끝이 다 빈칸이면 하나씩 떨어진다."""
        state = self.point_state()
        if not backtick(state, True):
            raise _TraceMismatch
        start, end = self.pos + len(token.markup), state.pos - len(token.markup)
        if end - start == len(token.content) + 2:
            start, end = start + 1, end - 1
        code = self.content[start:end]
        if code.replace("\n", " ") != token.content:
            raise _TraceMismatch
        for number, line in enumerate(code.split("\n")):
            if number:
                self.spans.append(SourceSpan(" ", start - 1, start, False))
            if line:
                self.spans.append(SourceSpan(line, start, start + len(line), True))
            start += len(line) + 1
        self.pos = state.pos

    def read_autolink(self, tokens: Sequence[Token]) -> None:
        """<주소> — 토큰 셋(링크 열기 · 글 · 닫기)이고 안에서는 이스케이프를 읽지 않는다. 글은 주소를 읽기 좋게 푼 것이라 원문과 다를 수 있다."""
        state = self.point_state()
        if [token.type for token in tokens] != ["link_open", "text", "link_close"] or not autolink(state, True):
            raise _TraceMismatch
        start, end, text = self.pos + 1, state.pos - 1, tokens[1].content
        self.spans.append(SourceSpan(text, start, end, self.content[start:end] == text))
        self.pos = state.pos

    def find_link_end(self, *, is_image: bool) -> tuple[int, int]:
        """(이름표를 닫는 "]" 자리, 주소까지 지난 끝). [글](주소)는 파서의 링크 규칙이 끝을 준다 — 참조 정의를 주지 않으니 [글][이름] · [이름] 꼴에서는
        거짓이고, 그때는 바로 뒤에 붙은 [이름]까지다."""
        state = self.point_state()
        parse_label = _MARKDOWN.helpers.parseLinkLabel
        label_end = parse_label(state, self.pos + 1, False) if is_image else parse_label(state, self.pos, True)
        if label_end < 0:
            raise _TraceMismatch
        if (image if is_image else link)(state, True):
            return label_end, state.pos
        if label_end + 1 < self.limit and self.content[label_end + 1] == "[":
            name_end = parse_label(state, label_end + 1)
            if name_end >= 0:
                return label_end, name_end + 1
        return label_end, label_end + 1

    def point_state(self) -> StateInline:
        """파서 규칙에 물을 상태를 지금 자리로 — 표시가 있는 글에서만 만든다."""
        if self.state is None:
            self.state = StateInline(self.content, _MARKDOWN, {}, [])
        self.state.pos, self.state.posMax = self.pos, self.limit
        self.state.tokens.clear()
        return self.state
