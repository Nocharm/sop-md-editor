"""Mermaid flowchart 부분 집합 읽기 · 쓰기 — 진짜 Mermaid가 읽는 꼴만 쓴다(문법 근거: mermaid-js/mermaid packages/diagram-flowchart/grammar/flowchart.ebnf, v13).

쓰는 꼴은 하나다: 머리 → 자리 줄(%% grid) → 상자마다 한 줄(글은 늘 "…") → 화살표마다 한 줄 → 링크가 있는 상자마다 한 줄(click n4 href "#b-xxxx").
읽는 꼴은 조금 넓다: 화살표 안 상자 정의, 이어 쓰기(A --> B --> C), "&", "-- 글 -->", ";". 다른 모양 · 다른 선은 처리 상자 · 보통 화살표로 읽고 이슈를 낸다(그림은
보이고 얼림은 막힌다). 문서 안의 표지가 아닌 주소로 가는 click은 읽지 못한 줄이다.
이슈의 줄(line)은 울타리 안 줄(0부터)이다 — 문서 줄로 옮기는 것은 부르는 쪽(여는 울타리 줄 + 1 + line).
"""

import html
import re
import unicodedata
from dataclasses import replace

from app.dialect.flowchart.types import (
    MAX_ARROWS,
    MAX_BOXES,
    MAX_COMMENTS,
    MAX_FLOWCHART_CHARS,
    MAX_ID_CHARS,
    MAX_LABEL_CHARS,
    Arrow,
    Box,
    BoxKind,
    Cell,
    Direction,
    Flowchart,
    Span,
)
from app.dialect.types import BLOCK_ID_PATTERN, Issue

ID = r"[A-Za-z0-9_]+(?:-[A-Za-z0-9_]+)*"
# Mermaid가 낱말로 읽는 것 — "end-1"도 "end"에서 끊겨 읽힌다(_는 낱말 글자라 "end_1"은 된다)
_RESERVED_RE = re.compile(
    r"[0-9]*(?:end|graph|flowchart|subgraph|style|default|linkStyle|classDef|class|click|interpolate|call|href|swimlane|_self|_blank|_parent|_top)\b"
)
_ID_RE = re.compile(ID)
_HEADER_RE = re.compile(r"(?:flowchart|graph)(?:[ \t]+(TD|TB|LR|RL|BT))?[ \t]*(?:;|$)")
_GRID_LINE_RE = re.compile(r"%%[ \t]*grid(?:[ \t]+(?P<items>.*))?")
_GRID_ITEM_RE = re.compile(rf"({ID}):(\d{{1,2}}),(\d{{1,2}})")  # 칸은 1~99(API 계약 bad_cell과 같다)
MAX_CELL = 99
_DIRECTIVE_RE = re.compile(r"%%\{")
_STYLE_WORD_RE = re.compile(r"style|classDef")
_CODE_AFTER_COLON_RE = re.compile(r":[^\s:#]*#")
_DIRECTION_WORD_RE = re.compile(r"direction(?=[^\S\n]+(?:TB|TD|BT|RL|LR))", re.IGNORECASE)  # 진짜 Mermaid는 글 속에서도 방향 지시로 읽는다 — 문법(/.*direction\s+TB[^\n]*/)에 낱말 경계가 없어 "direction TBD" · "direction TB로"도
_RAW_LABEL_LIMIT = MAX_LABEL_CHARS * 10  # 글자 참조 하나(#1114111; 10자)가 글자 하나가 되니 날 글이 이보다 길면 풀기 전에 줄을 막는다
# 따옴표 글, 아니면 양 끝이 빈칸이 아닌 글 — 끝을 빈칸 아닌 글자로 못 박아 닫는 글 앞 빈칸 되돌림이 이차로 늘지 않게(2만 자 한 줄)
_TEXT = r'(?:"(?P<quoted>[^"]*)"|(?P<bare>[^"\[\](){}|\s](?:[^"\[\](){}|]*[^"\[\](){}|\s])?))'
_LINK_RE = re.compile(r"[ \t]*(?P<arrow>--+>)[ \t]*")
_PIPE_RE = re.compile(rf"\|[ \t]*{_TEXT}[ \t]*\|[ \t]*")
# 따옴표 없는 글은 끝이 빈칸이 아닌 글자 — 느긋한 되돌이가 빈칸 덩이마다 닫는 화살표를 다시 찾지 않게(2만 자 한 줄)
_INLINE_LABEL_RE = re.compile(
    r'[ \t]*--[ \t]*(?:"(?P<quoted>[^"]*)"|(?P<bare>[^\s>"-](?:(?:[^"-]|-(?!-))*(?:[^\s"-]|-(?!-)))?))[ \t]*--+>[ \t]*'
)
_LINK_HEADS = "xo<"  # 선의 앞머리 — "-->" 바로 앞에 붙은 이 글자는 진짜 Mermaid가 선의 것으로 읽는다
_HEAD_ID_RE = re.compile(r"[0-9]*[xo](?=--)")  # 그래서 "x-->B" · "1o-->B"의 상자 id도 읽지 못한다
_OTHER_LINK_RE = re.compile(r"[ \t]*(?:[xo<]?--+[-xo>]|[xo<]?==+[=xo>]|[xo<]?-?\.+-[xo>]?|~~~+)[ \t]*")
_LINK_ID_RE = re.compile(r'[^\s"\[\](){}|]+@(?=[^{"])')  # 선의 이름(e1@-->) — "--"에 붙여 적은 글에 "@"가 있으면 진짜 Mermaid는 거기까지를 이것으로 읽는다
_CLASS_RE = re.compile(rf":::{ID}")
_JOIN_RE = re.compile(r"[ \t]+&[ \t]+")
_TRAILING_RE = re.compile(r"[ \t]*(?=;|$)")
# 상자의 링크(S13) — 진짜 Mermaid는 id와 href 뒤에 빈칸을 하나씩만 받고, 풍선 글 · 여는 창(_blank)이 뒤따를 수 있다. 우리는 문서 안의 표지로 가는 것만 읽는다
_CLICK_RE = re.compile(rf'click[ \t]+(?P<box>{ID})[ \t](?:href[ \t])?"#(?P<block>{BLOCK_ID_PATTERN})"(?=;|$)')
_BLOCK_ID_RE = re.compile(BLOCK_ID_PATTERN)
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
BOX_WRAPS: dict[BoxKind, tuple[str, str]] = {"process": ("[", "]"), "decision": ("{", "}"), "terminal": ("([", "])")}  # 상자 종류마다 쓰는 괄호 — 문구의 상자 이름(check.py sketch_box)도 이것
_BREAK_RE = re.compile(r"<br\s*/?>|\\n", re.IGNORECASE)  # v13은 글자로 적은 \n도 줄바꿈으로 읽는다
_HASH_CODE_RE = re.compile(r"#(\w+);")
# 글자 참조 하나 — #이름; · #숫자; · &이름 · &#숫자; · &#x16진수; . 숫자는 우리 도우미가 풀고(html.unescape는 자릿수 상한이 없다), 이름만 html이 푼다
_AMP_REFERENCE = r"&(?:#[xX](?P<hex>[0-9a-fA-F]+);?|#(?P<dec>[0-9]+);?|(?P<named>[^\t\n\f <&#;]{1,32};?))"
_REFERENCE_RE = re.compile(rf"#(?P<hash>\w+);|{_AMP_REFERENCE}")
_AMP_REFERENCE_RE = re.compile(_AMP_REFERENCE)
MAX_REFERENCE_DIGITS = 7  # 숫자 참조의 자릿수 — 유니코드 끝(1114111)이 7자리. 넘으면 글자 그대로 둔다
_HEX_NAME_RE = re.compile(r"[xX][0-9a-fA-F]+")
_UNDRAWABLE = chr(0xFFFE) + chr(0xFFFF)  # XML에 못 담아 그림에서는 대체 글자가 되는 비문자(svg.py) — 글과 그림의 글이 달라지지 않게 제어 글자처럼 버린다
_BOX_OPENER_RE = re.compile(r'[\[({>]"')
_TAG_RE = re.compile(r"</?[A-Za-z!]")
SNIPPET_CHARS = 40  # flowchart_syntax 문구에 싣는 줄의 길이 — 넘으면 줄임표


def read_flowchart(source: str) -> tuple[Flowchart | None, list[Issue]]:
    """울타리 안 글 → 그래프와 이슈. 머리가 없거나 상자가 하나도 없으면 None(그림 대신 원문을 보인다).

    읽지 못한 줄은 줄마다 flowchart_syntax 하나 — 조용히 버리지 않는다."""
    if len(source) > MAX_FLOWCHART_CHARS:  # 정규식을 돌리기 전에 — 큰 글을 읽느라 시간을 쓰지 않는다
        return None, [Issue("flowchart_too_big", "block", 0, {"boxes": len(_BOX_OPENER_RE.findall(source)), "arrows": source.count("-->")})]  # 읽지 않았으니 세어 볼 만큼만 — 상자는 여는 글 · 화살표는 -->
    return _Reader(source).read()


def probe_flowchart(source: str) -> tuple[Flowchart | None, int]:
    """그래프와 flowchart_syntax로 알릴 곳의 수 — 이슈는 줄마다 하나라, 이미 막힌 줄에 진짜 Mermaid가 다르게 읽을 곳이 더 생기는지는 이것으로 안다."""
    reader = _Reader(source)
    chart = reader.read()[0] if len(source) <= MAX_FLOWCHART_CHARS else None
    return chart, reader.report_count


class _LimitExceeded(Exception):
    def __init__(self, boxes: int, arrows: int) -> None:
        super().__init__("flowchart limit exceeded")
        self.boxes = boxes
        self.arrows = arrows


class _Reader:
    def __init__(self, source: str) -> None:
        self.lines = source.split("\n")
        self.base = 0  # 지금 줄(앞 빈칸을 뗀)이 시작하는 글자 자리 — 글 자리(span)를 울타리 안 위치로
        self.direction: Direction | None = None
        self.boxes: dict[str, Box] = {}
        self.arrows: list[Arrow] = []
        self.cells: dict[str, Cell] = {}
        self.comments: list[str] = []
        self.links: dict[str, tuple[str, Span]] = {}  # 상자 id → (가리킨 표지, 그 click 문장의 자리)
        self.issues: list[Issue] = []
        self.reported: set[int] = set()  # flowchart_syntax를 낸 줄 — 줄마다 하나, 이슈가 많아도 줄 수에 비례하게
        self.report_count = 0
        self.grid_lines: dict[str, int] = {}  # 상자 id → %% grid를 적은 줄 — 없는 상자 id를 알릴 때
        self.number = 0

    def read(self) -> tuple[Flowchart | None, list[Issue]]:
        try:
            return self._read_lines()
        except _LimitExceeded as over:  # 한도를 넘으면 더 읽지 않는다 — 그리지 않고 원문을 보인다
            self.issues.append(Issue("flowchart_too_big", "block", 0, {"boxes": over.boxes, "arrows": over.arrows}))
            return None, self.issues

    def _read_lines(self) -> tuple[Flowchart | None, list[Issue]]:
        at = 0
        for number, raw in enumerate(self.lines):
            self.number = number
            line = raw.strip()
            self.base = at + len(raw) - len(raw.lstrip())
            at += len(raw) + 1
            if not line:
                continue
            if _DIRECTIVE_RE.match(line):  # %%{init: …}%% — 진짜 Mermaid는 설정으로 읽지만 우리는 쓰지 않는다. 알리고 건너뛴다(머리 앞에 있어도 나머지를 읽는다)
                self._report(line)
            elif line.startswith("%%"):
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
        cells = {}
        for box_id, cell in self.cells.items():
            if box_id in self.boxes:
                cells[box_id] = cell
            else:
                self._report_at(self.grid_lines[box_id], f"%% grid {box_id}:{cell[0]},{cell[1]}")  # 없는 상자의 칸 — 버리되 알린다
        boxes = tuple(replace(box, link=self.links[box.id][0], link_span=self.links[box.id][1]) if box.id in self.links else box for box in self.boxes.values())
        chart = Flowchart(self.direction, boxes, tuple(self.arrows), cells, tuple(self.comments))
        try:
            format_flowchart(chart)
        except ValueError:  # 쓰는 꼴이 읽기 한도를 넘으면(이스케이프 · 들여쓰기가 늘림) 열어도 다시 쓸 수 없다 — 읽힌 그래프는 늘 쓸 수 있게
            self.issues.append(Issue("flowchart_too_big", "block", 0, {"boxes": len(self.boxes), "arrows": len(self.arrows)}))
            return None, self.issues
        return chart, self.issues

    def _read_comment(self, line: str) -> None:
        grid = _GRID_LINE_RE.fullmatch(line)
        if grid is None:
            if not line.strip("% \t"):  # 글 없는 "%%"는 Mermaid가 주석으로 읽지 않는다 — 다시 쓰지 않는다
                return
            if len(line) > MAX_LABEL_CHARS or len(self.comments) >= MAX_COMMENTS:  # 너무 긴 · 너무 많은 주석은 버리고 알린다 — 읽힌 그래프가 API 한도 안이게
                self._report(line)
                return
            self.comments.append(line)
            return
        taken = set(self.cells.values())
        items = (grid.group("items") or "").split()
        if not items:
            self._report(line)  # 항목 없는 자리 줄
        for item in items:
            found = _GRID_ITEM_RE.fullmatch(item)
            cell = (int(found.group(2)), int(found.group(3))) if found else None
            if found is None or not (1 <= cell[0] <= MAX_CELL and 1 <= cell[1] <= MAX_CELL) or found.group(1) in self.cells or cell in taken:
                self._report(line)  # 틀린 항목 · 1~99 밖 · 이미 놓은 상자 · 같은 칸을 둘이 씀(먼저 적힌 상자가 지킨다) — 버리되 알린다
                continue
            taken.add(cell)
            self.cells[found.group(1)] = cell
            self.grid_lines[found.group(1)] = self.number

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
        if _loses_semicolon(line):
            self._report(line)
        while pos < len(line):
            if line[pos] in "; \t":
                pos += 1
                continue
            click = _CLICK_RE.match(line, pos)
            end = self._read_click(click, line) if click is not None else self._read_chain(line, pos)
            if end is None:
                self._report(line)
                return
            pos = end

    def _read_click(self, found: re.Match[str], line: str) -> int:
        """상자의 링크 — 여러 번 적으면 마지막 것(Mermaid와 같다). 상자보다 먼저 적은 것은 진짜 Mermaid가 버린다 — 상자가 뒤에 나오면 읽되 알린다."""
        if found.group("box") not in self.boxes:
            self._report(line)
        self.links[found.group("box")] = (found.group("block"), (self.base + found.start(), self.base + found.end()))
        return found.end()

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
            if len(self.arrows) + len(sources) * len(targets) > MAX_ARROWS:  # "A & B --> C & D"는 곱만큼 늘어난다 — 늘리기 전에 센다
                raise _LimitExceeded(len(self.boxes), len(self.arrows) + len(sources) * len(targets))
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
        if found is None or _RESERVED_RE.match(found.group()) or len(found.group()) > MAX_ID_CHARS:
            return None  # 너무 긴 id는 읽지 못한 줄(id가 글이 되는 상자의 글 길이를 막는다)
        box_id, pos = found.group(), found.end()
        if box_id not in self.boxes and len(self.boxes) >= MAX_BOXES:
            raise _LimitExceeded(len(self.boxes) + 1, len(self.arrows))
        shape = self._read_shape(line, pos)
        if shape is not None:
            kind, text, span, pos = shape
            self.boxes[box_id] = Box(box_id, kind, text, self.number, span)  # 여러 번 적으면 마지막 것 — Mermaid와 같다(차례는 처음 나온 곳)
        elif line[pos : pos + 1] in ("(", "[", "{", ">", "@"):
            return None  # 읽지 못한 모양 — id만 상자로 남기지 않는다
        elif box_id not in self.boxes:
            id_span = (self.base + found.start(), self.base + found.end())
            self.boxes[box_id] = Box(box_id, "process", box_id, self.number, id_span=id_span)  # 모양 없이 적은 id는 id가 글인 상자
        if _HEAD_ID_RE.match(line, found.start()):
            self._report(line)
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
                    if not is_known or _is_bare_misread(found.group("bare"), opener):
                        self._report(line)
                    return kind, *self._read_label(found, line), found.end()
        return None

    def _read_link(self, line: str, pos: int) -> tuple[str, Span | None, int] | None:
        found = _LINK_RE.match(line, pos)
        if found is None:
            found = _OTHER_LINK_RE.match(line, pos)
            if found is None:
                inline = _INLINE_LABEL_RE.match(line, pos)
                if inline is not None:
                    is_glued = not line[pos].isspace() and (line[pos - 1].isalnum() or line[pos - 1] in "_-")
                    end = inline.end("bare")  # 따옴표 글이면 -1
                    is_head_lost = end > 0 and line[end - 1] in _LINK_HEADS and line[end] == "-"
                    if is_glued or is_head_lost or _LINK_ID_RE.match(line, pos):
                        self._report(line)  # "A--글-->B"는 진짜 Mermaid가 id의 일부로 읽을 수 있고, "-- No-->"는 끝의 o가 선의 머리로 가 글이 "N"이 된다 — 읽되 알린다
                    return *self._read_label(inline, line), inline.end()
                return None
            self._report(line)  # 점선 · 굵은 선 · 화살촉 다른 선은 보통 화살표로 읽는다
        pos = found.end()
        label = _PIPE_RE.match(line, pos)
        if label is not None and _is_bare_misread(label.group("bare")):
            self._report(line)
        return (*self._read_label(label, line), label.end()) if label is not None else ("", None, pos)

    def _read_label(self, found: re.Match[str], line: str) -> tuple[str, Span]:
        """푼 글과 날 글의 자리(따옴표 안)."""
        name = "quoted" if found.group("quoted") is not None else "bare"
        raw = found.group(name)
        span = (self.base + found.start(name), self.base + found.end(name))
        if len(raw) > _RAW_LABEL_LIMIT:  # 풀기 전에 — 글자 참조 풀이가 긴 글에서 일하지 않게. 글은 풀지 않은 앞부분만 남기고 줄을 막음으로 알린다
            self._report(line)
            raw = raw[:_RAW_LABEL_LIMIT]
        if raw.startswith("`") or _TAG_RE.search(_BREAK_RE.sub(" ", raw)):  # 마크다운 글("`…`") · HTML 태그는 부분 집합 밖
            self._report(line)
        if found.group("quoted") == "" or _DIRECTIVE_RE.search(raw) or _DIRECTION_WORD_RE.search(raw):  # 빈 따옴표 · 글 속 %%{ · direction TB는 진짜 Mermaid가 다르게 읽는다
            self._report(line)
        text = unescape_label(raw)
        if len(text) > MAX_LABEL_CHARS:  # 푼 글로 잰다 — 앞부분만 남기고 줄을 막음으로 알린다
            self._report(line)
            text = text[:MAX_LABEL_CHARS].strip()
        return text, span

    def _report(self, line: str) -> None:
        self._report_at(self.number, line)

    def _report_at(self, number: int, line: str) -> None:
        self.report_count += 1
        if number in self.reported:  # 줄마다 하나
            return
        self.reported.add(number)
        text = line if len(line) <= SNIPPET_CHARS else line[: SNIPPET_CHARS - 1] + "…"
        self.issues.append(Issue("flowchart_syntax", "block", number, {"text": text}))


def _is_bare_misread(bare: str | None, opener: str = "") -> bool:
    """따옴표 없는 글을 진짜 Mermaid는 글로 읽지 않는지 — 맨 앞의 "~~~"는 어디서나 선이고, "[/" · "[\\"는 사다리꼴 상자를 연다."""
    return bare is not None and (bare.startswith("~~~") or (opener == "[" and bare.startswith(("/", "\\"))))


def _loses_semicolon(line: str) -> bool:
    """진짜 Mermaid가 글자 코드를 풀기 전에 이 줄의 마지막 ";"를 떼는지 — 색을 적는 줄(style · classDef)을 고치려는 규칙(/style.*:\\S*#.*;/)이 글도 가리지 않아
    "style:#quot;가#quot;"의 끝 코드가 깨진다. 같은 뜻을 줄 길이에 비례하는 시간에 본다."""
    word = _STYLE_WORD_RE.search(line)
    return word is not None and _CODE_AFTER_COLON_RE.search(line, word.end(), max(word.end(), line.rfind(";"))) is not None


def decode_numeric_reference(digits: str, base: int) -> str | None:
    """숫자 참조 하나를 글자로 — 자릿수가 MAX_REFERENCE_DIGITS를 넘거나 유니코드 밖 · 서로게이트 · 비문자 · 줄바꿈 아닌 제어 글자면 None(글자 그대로 둔다).

    풀기 · 되짚기 · 쓰기가 함께 쓰는 한 곳이다. 줄바꿈(10 · 13)은 풀리고, 다듬기(clean_label_text)가 \n 하나로 모은다."""
    if len(digits) > MAX_REFERENCE_DIGITS:
        return None
    code = int(digits, base)
    if code > 0x10FFFF or 0xFDD0 <= code <= 0xFDEF or code & 0xFFFE == 0xFFFE:
        return None
    char = chr(code)
    category = unicodedata.category(char)
    if category == "Cs" or (category == "Cc" and code not in (10, 13)):
        return None
    return char


def _decode_reference(found: re.Match[str]) -> str:
    whole = found.group()
    name = found.groupdict().get("hash")  # _AMP_REFERENCE_RE에는 hash 갈래가 없다
    if name is not None:
        if name.isascii() and name.isdigit():
            return decode_numeric_reference(name, 10) or whole
        if _HEX_NAME_RE.fullmatch(name):
            return decode_numeric_reference(name[1:], 16) or whole
        decoded = html.unescape(f"&{name};")
        return whole if decoded == f"&{name};" else decoded  # 모르는 이름은 글자 그대로
    if found.group("dec") is not None:
        return decode_numeric_reference(found.group("dec"), 10) or whole
    if found.group("hex") is not None:
        return decode_numeric_reference(found.group("hex"), 16) or whole
    return html.unescape(whole)


def decode_references(text: str) -> str:
    """#이름; · #숫자; · &이름; · &#숫자; · &#x16진수;를 한 번만 푼다(풀어 나온 글은 다시 풀지 않는다)."""
    return _REFERENCE_RE.sub(_decode_reference, text)


def _clean_pieces(texts: list[str]) -> list[str]:
    """줄바꿈 · 제어 글자 다듬기를 조각 여럿에 걸쳐 — 이어 붙이면 clean_label_text(이어 붙인 글)와 같다."""
    cleaned: list[str] = []
    after_cr = False
    for text in texts:
        kept: list[str] = []
        for char in text:
            if char == "\r":
                kept.append("\n")
                after_cr = True
                continue
            if char == "\n" and after_cr:  # "\r\n"은 줄바꿈 하나
                after_cr = False
                continue
            if char == "\t":
                char = " "  # 글자 사이 탭을 버리면 낱말이 붙는다
            elif char in _UNDRAWABLE or (unicodedata.category(char) == "Cc" and char != "\n"):
                continue
            after_cr = False
            kept.append(char)
        cleaned.append("".join(kept))
    return cleaned


def clean_label_text(text: str) -> str:
    """풀어 나온 글의 줄바꿈 · 제어 글자 — "\r\n" · "\r"은 "\n", 그 밖의 제어 글자는 버린다(탭은 빈칸). 날 CR이 원문 줄을 갈라 울타리를 벗어나지 않게 쓸 때도 쓴다."""
    return _clean_pieces([text])[0]


def unescape_label(raw: str) -> str:
    """<br> → 줄바꿈, #quot; · #35; → 글자. Mermaid처럼 한 번만 푼다. 앞뒤 빈칸은 풀기 전 글에서 뗀다(풀어 나온 빈칸은 남는다)."""
    return "\n".join(clean_label_text(decode_references(part.strip())) for part in _BREAK_RE.split(raw))


def trace_label(raw: str, start: int) -> list[tuple[str, int, int, bool]]:
    """푼 글의 조각마다 (글, 원문 시작, 끝, 글자마다 자리가 맞는지) — 이어 붙이면 unescape_label(raw)다. 검토 의견 · 고침 제안이 상자 글을 원문 자리로 옮긴다."""
    pieces: list[tuple[str, int, int, bool]] = []
    at = 0
    parts = [(found.start(), found.end()) for found in _BREAK_RE.finditer(raw)]
    for low, high in [*parts, (len(raw), len(raw))]:
        part = raw[at:low]
        left = at + len(part) - len(part.lstrip())
        right = at + len(part.rstrip())
        spans: list[tuple[int, int]] = []
        while left < right:
            found = _REFERENCE_RE.match(raw, left, right)
            end = found.end() if found is not None else next((m.start() for m in _REFERENCE_RE.finditer(raw, left + 1, right)), right)
            spans.append((left, end))
            left = end
        texts = _clean_pieces([decode_references(raw[low_:high_]) for low_, high_ in spans])
        pieces.extend((text, start + low_, start + high_, text == raw[low_:high_]) for text, (low_, high_) in zip(texts, spans, strict=True))
        if high > low:
            pieces.append(("\n", start + low, start + high, False))
        at = high
    return pieces


def escape_label(text: str, lead: str = "") -> str:
    """따옴표로 감쌀 글 — Mermaid가 다르게 읽는 자리만 #코드;로. 괄호 · | · ; · 한글은 따옴표 안에서 그대로다. lead는 같은 줄에서 이 글 앞에 적히는 상자 id다."""
    written = _escape_text(text)
    return _escape_text(text, is_colon_coded=True) if _loses_semicolon(lead + written) else written


def _escape_text(text: str, *, is_colon_coded: bool = False) -> str:
    text = clean_label_text(text)  # 날 CR · 제어 글자가 원문에 나가면 줄이 갈리거나 울타리가 깨진다
    text = _HASH_CODE_RE.sub(r"#35;\1;", text)  # "#3;"이 글자 코드로 읽히지 않게
    text = text.replace('"', "#quot;")
    text = re.sub(r"<(?=[A-Za-z/!?])", "#lt;", text)  # 태그로 읽힐 때만 — "pH < 7"은 그대로
    text = re.sub(r"\\(?=[nN])", "#92;", text)
    text = text.replace("%%{", "#37;%{")  # 진짜 Mermaid는 글 속 %%{…}%%도 설정 지시로 떼어 낸다
    text = _DIRECTION_WORD_RE.sub(lambda found: f"#{ord(found.group()[0])};{found.group()[1:]}", text)  # "direction TB"도 방향 지시로 읽힌다
    if is_colon_coded:
        text = text.replace(":", "#58;")
    if _AMP_REFERENCE_RE.sub(_decode_reference, text) != text:  # "&lt;" · "&copy" · "&#13;"처럼 글자 참조로 읽힐 때만 — 위 치환이 만든 "#92;"가 앞 &와 붙는 것까지 본 뒤에
        text = text.replace("&", "#amp;")
    joined = "<br>".join(line.strip() for line in text.split("\n")) or " "  # Mermaid는 빈 따옴표("")를 읽지 못한다
    return "#96;" + joined[1:] if joined.startswith("`") else joined  # 빈칸을 뗀 뒤 맨 앞이 백틱이면 마크다운 글로 읽힌다 — 뗀 뒤에 본다


def format_flowchart(chart: Flowchart) -> str:
    """울타리 안 글(끝 줄바꿈 없이). 다시 읽으면 같은 그래프다. 다시 읽을 수 없는 그래프(한 줄이 아니거나 %%로 시작하지 않는 주석, 표지가 아닌 링크, 총 길이 MAX_FLOWCHART_CHARS
    초과)는 ValueError."""
    for comment in chart.comments:
        if not comment.startswith("%%") or comment.startswith("%%{") or "\n" in comment or "\r" in comment:  # 쓴 글이 다시 주석으로 읽히려면
            raise ValueError("flowchart comment must be one line starting with %%")
    lines = [f"flowchart {chart.direction}", *(f"    {comment}" for comment in chart.comments)]
    if chart.cells:
        lines.append("    %% grid " + " ".join(f"{b.id}:{chart.cells[b.id][0]},{chart.cells[b.id][1]}" for b in chart.boxes if b.id in chart.cells))
    for box in chart.boxes:
        opener, closer = BOX_WRAPS[box.kind]
        lines.append(f'    {box.id}{opener}"{escape_label(box.text, box.id)}"{closer}')
    for arrow in chart.arrows:
        label = f'|"{escape_label(arrow.text, arrow.source)}"|' if arrow.text else ""
        lines.append(f"    {arrow.source} -->{label} {arrow.target}")
    for box in chart.boxes:
        if box.link is not None:
            if not is_box_link(box.link):
                raise ValueError("flowchart link must be a block id")
            lines.append(f'    click {box.id} href "#{box.link}"')
    written = "\n".join(lines)
    if len(written) > MAX_FLOWCHART_CHARS:  # 쓴 글이 읽기 한도를 넘으면 다음에 열 때 읽히지 않는다
        raise ValueError("flowchart text is over the character limit")
    return written


def is_box_link(link: str) -> bool:
    """상자의 링크로 적을 수 있는 것 — 블록 표지 하나."""
    return _BLOCK_ID_RE.fullmatch(link) is not None
