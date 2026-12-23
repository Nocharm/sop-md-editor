"""그림 값 → SVG 글 하나(순수). 미리보기 HTML에 그대로 넣고 Typst가 image(bytes)로 같은 것을 읽는다 — 그리개가 하나라 화면과 PDF가 다를 수 없다.

색은 currentColor(화면은 문서 잉크, Typst는 검정), 글꼴 이름은 PDF 글꼴 — 화면은 미리보기 CSS가 덮는다.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from html import escape

from app.dialect.flowchart.draw import DrawnBox, FlowDrawing, FlowLine, get_corner_radius

FONT_FAMILIES = "Pretendard, NanumGothic, Noto Sans KR"
SCALE = 1.4  # 화면 px / 그림 pt — 본문 14px ↔ PDF 10pt와 같은 비
STROKE = 0.7
MARK_KINDS = frozenset({"added", "removed", "changed"})  # 판 비교 표시 — 클래스 md-flow-<값>, 색 · 점선은 비교 화면 CSS가 정한다(D51)
# XML에 못 담는 글자 → 대체 글자(U+FFFD) — 하나라도 있으면 Typst가 그림을 못 읽어 PDF 전체가 실패한다
_BAD_XML = dict.fromkeys([*range(0, 9), 11, 12, *range(14, 32), 0xFFFE, 0xFFFF], chr(0xFFFD))


@dataclass(frozen=True)
class FlowMarks:
    """판 비교의 표시 — 값은 added · removed · changed(MARK_KINDS)."""

    boxes: Mapping[str, str] = field(default_factory=dict)  # 상자 id → 표시
    arrows: Mapping[int, str] = field(default_factory=dict)  # 화살표 차례 → 표시(글도 같이)


def render_svg(drawing: FlowDrawing, marks: FlowMarks | None = None) -> str:
    """그림 값 → SVG 글. marks가 없으면 표시 없는 그림 그대로."""
    box_marks, arrow_marks = _check_marks(marks)
    d = drawing
    out = [
        f'<svg class="md-flow" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {d.w:g} {d.h:g}" width="{d.w * SCALE:.0f}" height="{d.h * SCALE:.0f}"'
        f' font-family="{FONT_FAMILIES}" font-size="{d.size:g}" fill="currentColor" stroke-width="{STROKE}">'
    ]
    for n, a in enumerate(d.arrows):
        mark = _find_mark_class(arrow_marks.get(n))
        line_class = f"md-flow-line{mark}"
        head_class = f' class="md-flow-head{mark}"' if mark else ""
        out.append(f'<path class="{line_class}" fill="none" stroke="currentColor" d="M{_join(a.points)}"/><path{head_class} d="M{_join(a.head)}Z"/>')
    for b in d.boxes:
        target = f' data-ref="{escape(b.link)}"' if b.link else ""  # 문서 안 링크(S13) — 화면이 이 상자를 누르면 그 블록으로 간다
        out.append(f'<g class="md-flow-box{_find_mark_class(box_marks.get(b.id))}" data-box-id="{escape(b.id)}"{target}>')
        out.append(_write_shape(b))
        out.extend(_write_text(t, ' text-anchor="middle"') for t in b.lines)
        if b.mark:
            out.append(f'<path class="md-flow-link" fill="none" stroke="currentColor" d="M{"M".join(_join(line) for line in b.mark)}"/>')
        out.append("</g>")
    for n, a in enumerate(d.arrows):
        if label := a.label:
            out.append(
                f'<g class="md-flow-label{_find_mark_class(arrow_marks.get(n))}"><rect fill="#fff" x="{label.x:g}" y="{label.y:g}" width="{label.w:g}" height="{label.h:g}"/>'
            )
            out.extend(_write_text(t, "") for t in label.lines)
            out.append("</g>")
    out.append("</svg>")
    return "".join(out)


def _check_marks(marks: FlowMarks | None) -> tuple[Mapping[str, str], Mapping[int, str]]:
    if marks is None:
        return {}, {}
    unknown = {kind for kind in (*marks.boxes.values(), *marks.arrows.values()) if kind not in MARK_KINDS}
    if unknown:
        raise ValueError(f"unknown flowchart mark: {sorted(unknown)}")  # 클래스 이름에 그대로 들어가므로 정한 낱말만
    return marks.boxes, marks.arrows


def _find_mark_class(kind: str | None) -> str:
    return f" md-flow-{kind}" if kind else ""


def _write_shape(box: DrawnBox) -> str:
    x, y, w, h = box.x, box.y, box.w, box.h
    if box.kind == "decision":
        points = [(x + w / 2, y), (x + w, y + h / 2), (x + w / 2, y + h), (x, y + h / 2)]
        return f'<path fill="#fff" stroke="currentColor" d="M{_join(points)}Z"/>'
    radius = get_corner_radius(h) if box.kind == "terminal" else 0
    return f'<rect fill="#fff" stroke="currentColor" x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="{radius:g}"/>'


def _join(points: Iterable[tuple[float, float]]) -> str:
    return "L".join(f"{x:g} {y:g}" for x, y in points)


def _write_text(line: FlowLine, attrs: str) -> str:
    return f'<text x="{line.x:g}" y="{line.y:g}"{attrs}>{escape(line.v.translate(_BAD_XML))}</text>'
