"""그림에 쓰이는 글 — 상자 · 화살표 글을 SVG가 쓰는 차례로 늘어놓고(검토의 블록 글이 이 차례다), 글의 일부를 고칠 때 원문에 적을 글을 만든다(순수)."""

import re
from dataclasses import dataclass

from app.dialect.flowchart.change import list_arrow_keys
from app.dialect.flowchart.mermaid import clean_label_text, escape_label, trace_label
from app.dialect.flowchart.types import Flowchart, Span

_BREAK_RE = re.compile(r"[^\S\n]*\n[^\S\n]*")  # 줄바꿈과 그 옆의 빈칸


@dataclass(frozen=True)
class FlowLabel:
    """상자나 화살표의 글 하나."""

    name: str  # 상자 id, 화살표는 "나간>들어간"(같은 둘 사이의 둘째부터 "#2") — 한 흐름도에 하나뿐이고 글을 고쳐도 그대로다
    text: str
    span: Span | None  # 글이 온 자리(울타리 안) — 글을 적지 않은 상자는 그 id
    is_written: bool = True  # 거짓이면 글을 적지 않아 id가 곧 글이다 — 글만 고칠 길이 없다
    is_arrow: bool = False


def list_labels(chart: Flowchart) -> list[FlowLabel]:
    """원문 차례의 상자 글, 이어서 원문 차례의 화살표 글 — svg.py가 <g>를 쓰는 차례와 같다. 글 없는 상자는 빈 글로 들고, 글 없는 화살표는 그림에도 글이 없어 뺀다."""
    boxes = [FlowLabel(box.id, box.text, box.span or box.id_span, box.span is not None) for box in chart.boxes]
    arrows = [
        FlowLabel(f"{source}>{target}" + (f"#{nth + 1}" if nth else ""), arrow.text, arrow.span, is_arrow=True)
        for (source, target, nth), arrow in zip(list_arrow_keys(chart.arrows), chart.arrows, strict=True)
        if arrow.text
    ]
    return [*boxes, *arrows]


def clean_label_part(text: str) -> str:
    """글에 넣을 조각을 적었다가 다시 읽은 꼴로 — 제어 글자는 버리고 탭은 빈칸, 줄바꿈 옆의 빈칸은 읽을 때 사라진다."""
    return _BREAK_RE.sub("\n", clean_label_text(text))


def write_label_part(text: str, low: int, high: int) -> str | None:
    """상자 글이 text일 때 원문에 적을 글(escape_label)에서 text[low:high]에 해당하는 만큼. 적는 법이 옆 글자에 달려("<"는 뒤가 글자일 때만 #lt;) 조각만 따로 쓰면 틀린다.
    그대로 적히지 않는 글(줄 양 끝 빈칸 · 제어 글자)이면 None."""
    written = escape_label(text)
    if not text:
        return written  # 빈칸 하나 — Mermaid는 빈 따옴표를 읽지 못한다
    starts: list[int] = []  # 글자마다 적은 글의 시작
    shown = ""
    for piece, start, end, is_verbatim in trace_label(written, 0):
        shown += piece
        starts.extend(range(start, end) if is_verbatim else [start] * len(piece))
    starts.append(len(written))
    return written[starts[low] : starts[high]] if shown == text else None
