"""Mermaid flowchart 부분 집합 읽기 · 쓰기 — 진짜 Mermaid가 읽는 꼴만 쓴다(문법 근거: mermaid-js/mermaid packages/diagram-flowchart/grammar/flowchart.ebnf, v13).

쓰는 꼴은 하나다: 머리 → 자리 줄(%% grid) → 상자마다 한 줄(글은 늘 "…") → 화살표마다 한 줄. 읽는 꼴은 조금 넓다: 화살표 안 상자 정의,
이어 쓰기(A --> B --> C), "&", "-- 글 -->", ";". 다른 모양 · 다른 선은 처리 상자 · 보통 화살표로 읽고 이슈를 낸다(그림은 보이고 얼림은 막힌다).
이슈의 줄(line)은 울타리 안 줄(0부터)이다 — 문서 줄로 옮기는 것은 부르는 쪽(여는 울타리 줄 + 1 + line).
"""

import html
import re

from app.dialect.flowchart.types import Arrow, Box, BoxKind, Cell, Direction, Flowchart, Span
from app.dialect.types import Issue

ID = r"[A-Za-z0-9_]+(?:-[A-Za-z0-9_]+)*"
# Mermaid가 낱말로 읽는 것 — "end-1"도 "end"에서 끊겨 읽힌다(_는 낱말 글자라 "end_1"은 된다)
_RESERVED_RE = re.compile(
    r"[0-9]*(?:end|graph|flowchart|subgraph|style|default|linkStyle|classDef|class|click|interpolate|call|href|swimlane|_self|_blank|_parent|_top)\b"
)
_ID_RE = re.compile(ID)
_HEADER_RE = re.compile(r"(?:flowchart|graph)(?:[ \t]+(TD|TB|LR|RL|BT))?[ \t]*(?:;|$)")
_GRID_RE = re.compile(rf"%%[ \t]*grid((?:[ \t]+{ID}:\d{{1,3}},\d{{1,3}})+)[ \t]*")
_GRID_ITEM_RE = re.compile(rf"({ID}):(\d+),(\d+)")
# 따옴표 글, 아니면 양 끝이 빈칸이 아닌 글 — 끝을 빈칸 아닌 글자로 못 박아 닫는 글 앞 빈칸 되돌림이 이차로 늘지 않게(2만 자 한 줄)
_TEXT = r'(?:"(?P<quoted>[^"]*)"|(?P<bare>[^"\[\](){}|\s](?:[^"\[\](){}|]*[^"\[\](){}|\s])?))'
_LINK_RE = re.compile(r"[ \t]*(?P<arrow>--+>)[ \t]*")
_PIPE_RE = re.compile(rf"\|[ \t]*{_TEXT}[ \t]*\|[ \t]*")
_INLINE_LABEL_RE = re.compile(r'[ \t]*--[ \t]*(?:"(?P<quoted>[^"]*)"|(?P<bare>[^\s>"-](?:[^"-]|-(?!-))*?))[ \t]*--+>[ \t]*')
_OTHER_LINK_RE = re.compile(r"[ \t]*(?:[xo<]?--+[-xo>]|[xo<]?==+[=xo>]|[xo<]?-?\.+-[xo>]?|~~~+)[ \t]*")
_CLASS_RE = re.compile(rf":::{ID}")
_JOIN_RE = re.compile(r"[ \t]+&[ \t]+")
_TRAILING_RE = re.compile(r"[ \t]*(?=;|$)")
# 여는 글 · 닫는 글 · 종류 · 부분 집합인지 — 긴 여는 글부터
_SHAPES: tuple[tuple[str, tuple[str, ...], BoxKind, bool], ...] = (
    ("(((", (")))",), "terminal", False),
    ("([", ("])",), "terminal", True),
    ("((", ("))",), "terminal", False),
    ("(", (")",), "process", False),
    ("[[", ("]]",), "process", False),
    ("[(", (")]",), "process", False),
    ("[/", ("/]", "\\]"), "process", False),
    ("[\\", ("\\]", "/]"), "process", False),
    ("[", ("]",), "process", True),
    ("{{", ("}}",), "process", False),
    ("{", ("}",), "decision", True),
    (">", ("]",), "process", False),
)
_SHAPE_PATTERNS = {
    (opener, closer): re.compile(rf"[ \t]*{_TEXT}[ \t]*{re.escape(closer)}") for opener, closers, _, _ in _SHAPES for closer in closers
}
_WRAPS: dict[BoxKind, tuple[str, str]] = {"process": ("[", "]"), "decision": ("{", "}"), "terminal": ("([", "])")}
_BREAK_RE = re.compile(r"<br\s*/?>|\\n", re.IGNORECASE)  # v13은 글자로 적은 \n도 줄바꿈으로 읽는다
_HASH_CODE_RE = re.compile(r"#(\w+);")
_CODE_RE = re.compile(r"#\w+;|&#?\w+;?")  # 글자 코드 하나
_TAG_RE = re.compile(r"</?[A-Za-z!]")
SNIPPET_CHARS = 40  # flowchart_syntax 문구에 싣는 줄의 길이 — 넘으면 줄임표


def read_flowchart(source: str) -> tuple[Flowchart | None, list[Issue]]:
    """울타리 안 글 → 그래프와 이슈. 머리가 없거나 상자가 하나도 없으면 None(그림 대신 원문을 보인다).

    읽지 못한 줄은 줄마다 flowchart_syntax 하나 — 조용히 버리지 않는다."""
    return _Reader(source).read()


class _Reader:
    def __init__(self, source: str) -> None:
        self.lines = source.split("\n")
        self.base = 0  # 지금 줄(앞 빈칸을 뗀)이 시작하는 글자 자리 — 글 자리(span)를 울타리 안 위치로
        self.direction: Direction | None = None
        self.boxes: dict[str, Box] = {}
        self.arrows: list[Arrow] = []
        self.cells: dict[str, Cell] = {}
        self.comments: list[str] = []
        self.issues: list[Issue] = []
        self.number = 0

    def read(self) -> tuple[Flowchart | None, list[Issue]]:
        at = 0
        for number, raw in enumerate(self.lines):
            self.number = number
            line = raw.strip()
            self.base = at + len(raw) - len(raw.lstrip())
            at += len(raw) + 1
            if not line:
                continue
            if line.startswith("%%") and not line.startswith("%%{"):
                self._read_comment(line)
            elif self.direction is None:
                end = self._read_header(line)
                if end is None:
                    self._report(line)
                    self.issues.append(Issue("flowchart_empty", "block", 0))
                    return None, self.issues
                self._read_statements(line, end)
            else:
                self._read_statements(line, 0)
        if self.direction is None or not self.boxes:
            self.issues.append(Issue("flowchart_empty", "block", 0))
            return None, self.issues
        cells = {box_id: cell for box_id, cell in self.cells.items() if box_id in self.boxes}
        return Flowchart(self.direction, tuple(self.boxes.values()), tuple(self.arrows), cells, tuple(self.comments)), self.issues

    def _read_comment(self, line: str) -> None:
        found = _GRID_RE.fullmatch(line)
        if found is None:
            if line.strip("% \t"):  # 글 없는 "%%"는 Mermaid가 주석으로 읽지 않는다 — 다시 쓰지 않는다
                self.comments.append(line)
            return
        taken = set(self.cells.values())
        for box_id, row, column in _GRID_ITEM_RE.findall(found.group(1)):
            cell = (int(row), int(column))
            if cell not in taken:  # 같은 칸을 둘이 쓰면 먼저 적힌 상자가 지킨다 — 나머지는 자리 없는 상자
                taken.add(cell)
                self.cells[box_id] = cell

    def _read_header(self, line: str) -> int | None:
        found = _HEADER_RE.match(line)
        if found is None:
            return None
        word = found.group(1) or "TD"
        if word in ("RL", "BT"):  # 거꾸로 가는 방향은 부분 집합 밖 — 그림은 TD · LR로 그린다
            self._report(line)
        self.direction = "LR" if word in ("LR", "RL") else "TD"
        return found.end()

    def _read_statements(self, line: str, pos: int) -> None:
        while pos < len(line):
            if line[pos] in "; \t":
                pos += 1
                continue
            end = self._read_chain(line, pos)
            if end is None:
                self._report(line)
                return
            pos = end

    def _read_chain(self, line: str, pos: int) -> int | None:
        """상자 묶음 { 화살표 상자 묶음 } — 읽지 못하면 None(그 줄에서 앞서 읽은 것은 남는다)."""
        found = self._read_group(line, pos)
        if found is None:
            return None
        sources, pos = found
        while pos < len(line) and line[pos] != ";":
            link = self._read_link(line, pos)
            if link is None:
                return None
            text, span, pos = link
            found = self._read_group(line, pos)
            if found is None:
                return None
            targets, pos = found
            self.arrows.extend(Arrow(a, b, text, self.number, span) for a in sources for b in targets)
            sources = targets
        return pos

    def _read_group(self, line: str, pos: int) -> tuple[list[str], int] | None:
        ids: list[str] = []
        while True:
            found = self._read_node(line, pos)
            if found is None:
                return None
            box_id, pos = found
            ids.append(box_id)
            joined = _JOIN_RE.match(line, pos)
            if joined is None:
                return ids, pos
            pos = joined.end()

    def _read_node(self, line: str, pos: int) -> tuple[str, int] | None:
        found = _ID_RE.match(line, pos)
        if found is None or _RESERVED_RE.match(found.group()):
            return None
        box_id, pos = found.group(), found.end()
        shape = self._read_shape(line, pos)
        if shape is not None:
            kind, text, span, pos = shape
            self.boxes[box_id] = Box(box_id, kind, text, self.number, span)  # 여러 번 적으면 마지막 것 — Mermaid와 같다(차례는 처음 나온 곳)
        elif line[pos : pos + 1] in ("(", "[", "{", ">", "@"):
            return None  # 읽지 못한 모양 — id만 상자로 남기지 않는다
        elif box_id not in self.boxes:
            self.boxes[box_id] = Box(box_id, "process", box_id, self.number)  # 모양 없이 적은 id는 id가 글인 상자
        classed = _CLASS_RE.match(line, pos)
        if classed is not None:
            self._report(line)
            pos = classed.end()
        blank = _TRAILING_RE.match(line, pos)
        return box_id, blank.end() if blank else pos

    def _read_shape(self, line: str, pos: int) -> tuple[BoxKind, str, Span, int] | None:
        for opener, closers, kind, is_known in _SHAPES:
            if not line.startswith(opener, pos):
                continue
            for closer in closers:
                found = _SHAPE_PATTERNS[(opener, closer)].match(line, pos + len(opener))
                if found is not None:
                    if not is_known:
                        self._report(line)
                    return kind, *self._read_label(found, line), found.end()
        return None

    def _read_link(self, line: str, pos: int) -> tuple[str, Span | None, int] | None:
        found = _LINK_RE.match(line, pos)
        if found is None:
            inline = _INLINE_LABEL_RE.match(line, pos)
            if inline is not None:
                return *self._read_label(inline, line), inline.end()
            found = _OTHER_LINK_RE.match(line, pos)
            if found is None:
                return None
            self._report(line)  # 점선 · 굵은 선 · 화살촉 다른 선은 보통 화살표로 읽는다
        pos = found.end()
        label = _PIPE_RE.match(line, pos)
        return (*self._read_label(label, line), label.end()) if label is not None else ("", None, pos)

    def _read_label(self, found: re.Match[str], line: str) -> tuple[str, Span]:
        """푼 글과 날 글의 자리(따옴표 안)."""
        name = "quoted" if found.group("quoted") is not None else "bare"
        raw = found.group(name)
        if raw.startswith("`") or _TAG_RE.search(_BREAK_RE.sub(" ", raw)):  # 마크다운 글("`…`") · HTML 태그는 부분 집합 밖
            self._report(line)
        return unescape_label(raw), (self.base + found.start(name), self.base + found.end(name))

    def _report(self, line: str) -> None:
        text = line if len(line) <= SNIPPET_CHARS else line[: SNIPPET_CHARS - 1] + "…"
        if not any(issue.line == self.number and issue.code == "flowchart_syntax" for issue in self.issues):  # 줄마다 하나
            self.issues.append(Issue("flowchart_syntax", "block", self.number, {"text": text}))


def unescape_label(raw: str) -> str:
    """<br> → 줄바꿈, #quot; · #35; → 글자. Mermaid처럼 한 번만 푼다."""
    parts = [html.unescape(_HASH_CODE_RE.sub(_to_reference, part)) for part in _BREAK_RE.split(raw)]
    return "\n".join(part.strip() for part in parts)


def trace_label(raw: str, start: int) -> list[tuple[str, int, int, bool]]:
    """푼 글의 조각마다 (글, 원문 시작, 끝, 글자마다 자리가 맞는지) — 이어 붙이면 unescape_label(raw)다. 검토 의견 · 고침 제안이 상자 글을 원문 자리로 옮긴다."""
    pieces: list[tuple[str, int, int, bool]] = []
    at = 0
    parts = [(found.start(), found.end()) for found in _BREAK_RE.finditer(raw)]
    for low, high in [*parts, (len(raw), len(raw))]:
        part = raw[at:low]
        left = at + len(part) - len(part.lstrip())
        right = at + len(part.rstrip())
        while left < right:
            found = _CODE_RE.match(raw, left, right)
            end = found.end() if found is not None else next((m.start() for m in _CODE_RE.finditer(raw, left + 1, right)), right)
            text = html.unescape(_HASH_CODE_RE.sub(_to_reference, raw[left:end]))
            pieces.append((text, start + left, start + end, text == raw[left:end]))
            left = end
        if high > low:
            pieces.append(("\n", start + low, start + high, False))
        at = high
    return pieces


def _to_reference(found: re.Match[str]) -> str:
    name = found.group(1)
    return f"&#{name};" if name.isascii() and name.isdigit() else f"&{name};"


def escape_label(text: str) -> str:
    """따옴표로 감쌀 글 — Mermaid가 다르게 읽는 자리만 #코드;로. 괄호 · | · ; · 한글은 따옴표 안에서 그대로다."""
    text = _HASH_CODE_RE.sub(r"#35;\1;", text)  # "#3;"이 글자 코드로 읽히지 않게
    if html.unescape(text) != text:  # "&lt;" · "&copy"처럼 글자 참조로 읽힐 때만
        text = text.replace("&", "#amp;")
    text = text.replace('"', "#quot;")
    text = re.sub(r"<(?=[A-Za-z/!?])", "#lt;", text)  # 태그로 읽힐 때만 — "pH < 7"은 그대로
    text = re.sub(r"\\(?=[nN])", "#92;", text)
    if text.startswith("`"):
        text = "#96;" + text[1:]
    return "<br>".join(line.strip() for line in text.split("\n")) or " "  # Mermaid는 빈 따옴표("")를 읽지 못한다


def format_flowchart(chart: Flowchart) -> str:
    """울타리 안 글(끝 줄바꿈 없이). 다시 읽으면 같은 그래프다."""
    lines = [f"flowchart {chart.direction}", *(f"    {comment}" for comment in chart.comments)]
    if chart.cells:
        lines.append("    %% grid " + " ".join(f"{b.id}:{chart.cells[b.id][0]},{chart.cells[b.id][1]}" for b in chart.boxes if b.id in chart.cells))
    for box in chart.boxes:
        opener, closer = _WRAPS[box.kind]
        lines.append(f'    {box.id}{opener}"{escape_label(box.text)}"{closer}')
    for arrow in chart.arrows:
        label = f'|"{escape_label(arrow.text)}"|' if arrow.text else ""
        lines.append(f"    {arrow.source} -->{label} {arrow.target}")
    return "\n".join(lines)
