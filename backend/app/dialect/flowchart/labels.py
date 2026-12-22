"""그림에 쓰이는 글 — 상자 · 화살표 글을 SVG가 쓰는 차례로 늘어놓고(검토의 블록 글이 이 차례다), 글의 일부를 고칠 때 원문에 적을 글을 만든다(순수)."""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from app.dialect.flowchart.change import list_arrow_keys
from app.dialect.flowchart.mermaid import clean_label_text, escape_label, trace_label
from app.dialect.flowchart.types import Flowchart, Span

_BREAK_RE = re.compile(r"[^\S\n]*\n[^\S\n]*")  # 줄바꿈과 그 옆의 빈칸

LabelChange = tuple[int, int, str]  # 글 [처음, 끝)을 이 글로


@dataclass(frozen=True)
class FlowLabel:
    """상자나 화살표의 글 하나."""

    name: str  # 상자 id, 화살표는 "나간>들어간"(같은 둘 사이의 둘째부터 "#2") — 한 흐름도에 하나뿐이고 글을 고쳐도 그대로다
    text: str
    span: Span | None  # 글이 온 자리(울타리 안) — 글을 적지 않은 상자는 그 id
    is_written: bool = True  # 거짓이면 글을 적지 않아 id가 곧 글이다 — 글만 고칠 길이 없다
    source: str | None = None  # 화살표의 글이면 그 화살표가 나가는 상자
    line: int = 0  # 울타리 안 줄(0부터) — 짝 검사가 그 글의 줄을 가리킨다

    @property
    def is_arrow(self) -> bool:
        return self.source is not None


def list_labels(chart: Flowchart) -> list[FlowLabel]:
    """원문 차례의 상자 글, 이어서 원문 차례의 화살표 글 — svg.py가 <g>를 쓰는 차례와 같다. 글 없는 상자는 빈 글로 들고, 글 없는 화살표는 그림에도 글이 없어 뺀다."""
    boxes = [FlowLabel(box.id, box.text, box.span or box.id_span, box.span is not None, line=box.line) for box in chart.boxes]
    arrows = [
        FlowLabel(f"{source}>{target}" + (f"#{nth + 1}" if nth else ""), arrow.text, arrow.span, source=source, line=arrow.line)
        for (source, target, nth), arrow in zip(list_arrow_keys(chart.arrows), chart.arrows, strict=True)
        if arrow.text
    ]
    return [*boxes, *arrows]


def clean_label_part(text: str) -> str:
    """글에 넣을 조각을 적었다가 다시 읽은 꼴로 — 제어 글자는 버리고 탭은 빈칸, 줄바꿈 옆의 빈칸은 읽을 때 사라진다."""
    return _BREAK_RE.sub("\n", clean_label_text(text))


def spell_label(text: str) -> list[str] | None:
    """상자 글을 원문에 적는 법(escape_label)을 글자마다 — 이으면 적은 글이다. 그대로 적히지 않는 글(줄 양 끝 빈칸 · 제어 글자)이면 None."""
    written = escape_label(text)
    pieces = trace_label(written, 0)
    spelled = [letters for piece, start, end, is_verbatim in pieces for letters in (piece if is_verbatim else (written[start:end],))]
    return spelled if "".join(piece[0] for piece in pieces) == text and len(spelled) == len(text) else None


def write_label_changes(text: str, changes: Sequence[LabelChange]) -> list[str] | None:
    """상자 글의 [처음, 끝)들을 새 글로 바꿀 때 원문에 적을 조각들. 적는 법이 옆 글자에 달려("<"는 뒤가 글자일 때만 #lt;, "#"은 뒤가 "3;" 꼴일 때만 #35;) 고친 글 전체를 적어 본
    것에서 그만큼씩 가져온다. 그대로 둔 글자를 이제 달리 적어야 하면 None이다 — 두면 Mermaid가 다르게 읽는다. "&"만은 따지지 않는다: escape_label은 하나가 걸리면 모두 바꾸고, 정말
    걸린 것은 다시 읽은 글이 달라져 안다."""
    changed, kept, places = _apply_changes(text, changes)
    if not changed:
        return [escape_label("")] if len(changes) == 1 else None  # 다 지웠다 — Mermaid는 빈 따옴표를 읽지 못해 빈칸 하나를 적는다
    before, after = spell_label(text), spell_label(changed)
    if after is None:
        return None
    for old, new in kept:
        is_coded = after[new] != changed[new] and changed[new] != "&"
        if is_coded and (before is None or before[old] == text[old]):
            return None
    return ["".join(after[start:end]) for start, end in places]


def _apply_changes(text: str, changes: Sequence[LabelChange]) -> tuple[str, list[tuple[int, int]], list[tuple[int, int]]]:
    """(고친 글, 그대로 둔 글자마다 옛 자리와 새 자리, 넣은 글마다 새 자리의 처음과 끝)."""
    pieces: list[str] = []
    kept: list[tuple[int, int]] = []
    places: list[tuple[int, int]] = []
    at = size = 0
    for low, high, new in [*changes, (len(text), len(text), "")]:
        kept.extend(zip(range(at, low), range(size, size + low - at), strict=True))
        size += low - at
        places.append((size, size + len(new)))
        size += len(new)
        pieces += (text[at:low], new)
        at = high
    return "".join(pieces), kept, places[:-1]
