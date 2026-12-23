"""흐름도 인쇄 크기 판정 — 그림이 한 쪽에 맞게 줄어든 뒤의 글자 크기가 너무 작으면 경고(D47, flowchart_small).

식은 styles/lib.typ `render-flowchart`의 배율과 같다(tests/pdf/test_flowchart_pdf.py가 PDF의 실제 글자 크기로 묶는다).
쪽 틀은 인쇄 꼴 파일(sop.typ · wi.typ — A4, 위 30 · 나머지 20 mm)의 일이라 여기 상수는 그 가정이다 — 회사 인쇄 꼴이 오면 함께 바꾼다.
절의 깊이는 흐름도의 폭을 줄이지 않는다 — 들인 자리에 안 들어가면 lib.typ가 왼쪽 끝부터 찍는다. 목록 · 상자 · 인용 안은 절을 따라 들인 자리에서 시작하고 겹마다 칸이 더 좁아져(아래
INDENT 상수 — Typst의 실제 칸 폭으로 잰 값, 시험이 PDF 글자 크기로 묶는다) 그만큼 좁은 폭으로 배율을 센다.
"""

import math
from collections.abc import Iterator, Sequence
from typing import Any

from app.dialect import DocTree, Issue
from app.dialect.flowchart.text import FONT_SIZE, measure_text

MM = 72 / 25.4  # mm → pt
BODY_WIDTH_PT = (210 - 20 - 20) * MM  # A4 본문 폭 481.89pt — Typst layout이 주는 칸 폭과 같다(2026-12-22 측정)
BODY_HEIGHT_PT = (297 - 30 - 20) * MM  # 본문 높이 700.16pt — layout이 주는 높이는 남은 높이가 아니라 쪽 전체다
GAP_PT = 12.0  # 그림 위아래 여백(lib.typ flow-gap) — 새 쪽 맨 위에도 들어가게 쪽 높이에서 두 번 뺀다
ROOM_PT = 48.0  # 그림 앞 제목 셋까지 한 쪽에 놓이게 쪽 높이에서 더 빼는 몫(lib.typ flow-room) — 제목만 홀로 남은 쪽을 막는다
BODY_FONT_PT = 10.0  # 본문 글자 크기 — 조항 번호의 폭을 셀 때(폭 표는 그림 글자 크기로 준다)
INDENT_PT = 5 * MM  # 절이 깊어질 때 한 걸음(lib.typ indent-step)
MAX_INDENT_PT = 5 * INDENT_PT  # 더 들이지 않는 자리(lib.typ max-indent)
NUMBER_GAP_PT = 5.0  # 단계의 번호와 글 사이(lib.typ number-gap)
BULLET_INDENT_PT = 10.1  # 겹마다 칸 폭이 줄어드는 몫 — 글머리 목록
ORDERED_INDENT_PT = 11.5  # 조항 번호를 잇지 않는 번호 목록(한 자리 번호). 번호가 한 자리 늘 때마다 ORDERED_DIGIT_PT를 더한다
ORDERED_DIGIT_PT = 6.1
BOX_INDENT_PT = 12.0  # 상자(안 여백 6pt 둘)
QUOTE_INDENT_PT = 8.0  # 인용(왼쪽 안 여백)
MIN_PRINT_SIZE = 7.0  # pt — 이보다 작게 찍히면 flowchart_small. 본문은 10pt, 그림 글은 9pt


def calc_print_scale(width: float, height: float, body_width: float = BODY_WIDTH_PT) -> float:
    """그림(pt)이 한 칸에 들어가게 줄어드는 배율 — 커지지는 않는다(1이 최대). body_width는 겹 안이면 좁아진 칸 폭."""
    return min(1.0, body_width / width, (BODY_HEIGHT_PT - 2 * GAP_PT - ROOM_PT) / height)


def check_flowchart_print(tree: DocTree) -> list[Issue]:
    """그려진 흐름도마다, 인쇄 글자가 MIN_PRINT_SIZE보다 작아지면 경고 하나. 그리는 중에야 알게 된 크기 초과(길 찾기 예산)는 읽기 이슈에 없어 여기서 막음으로 알린다."""
    issues: list[Issue] = []
    for node, body_width in _iter_flowchart_widths(tree["blocks"], BODY_WIDTH_PT):
        if node["over_budget"]:
            issues.append(Issue("flowchart_too_big", "block", node["line"], {"boxes": len(node["boxes"]), "arrows": len(node["arrows"])}, node["id"]))
        if node["svg"] is None:
            continue
        size = math.floor(FONT_SIZE * calc_print_scale(node["w"], node["h"], body_width) * 10) / 10  # 소수 한 자리로 내림 — 6.99가 "7.0"으로 보이지 않게
        if size < MIN_PRINT_SIZE:
            issues.append(Issue("flowchart_small", "warn", node["line"], {"size": f"{size:.1f}"}, node["id"]))
    return issues


def _get_indent(depth: int) -> float:
    """그 깊이의 절에서 내용이 시작하는 자리 — lib.typ get-indent와 같은 식."""
    return 0.0 if depth == 0 else INDENT_PT * max(min(depth, 6) - 1, 1)


def _iter_flowchart_widths(blocks: Sequence[dict[str, Any]], width: float) -> Iterator[tuple[dict[str, Any], float]]:
    """나무의 흐름도 노드와 그것이 놓이는 칸 폭 — 목록 · 상자 · 인용은 들인 자리에서 시작하고 겹마다 좁아진다."""
    for block in blocks:
        kind = block["t"]
        if kind == "flowchart":
            yield block, width
            continue
        indent = _get_indent(block.get("depth", 0))
        yield from _iter_nested_widths(block, width - indent, indent)


def _iter_step_widths(block: dict[str, Any], room: float, indent: float) -> Iterator[tuple[dict[str, Any], float]]:
    """조항 번호를 잇는 목록 — 글 칸은 가장 긴 번호만큼 좁고, 안쪽 목록은 글 칸이 아니라 바깥 번호에서 한 걸음 들인 자리다(lib.typ render-steps)."""
    column = room - max(measure_text(item["number"]) for item in block["items"]) * BODY_FONT_PT / FONT_SIZE - NUMBER_GAP_PT
    for item in block["items"]:
        for part in item["blocks"]:
            if part.get("steps"):
                inner = min(indent + INDENT_PT, MAX_INDENT_PT)
                yield from _iter_step_widths(part, room - (inner - indent), inner)
            else:
                yield from _iter_flowchart_widths([part], column)


def _iter_nested_widths(block: dict[str, Any], width: float, indent: float) -> Iterator[tuple[dict[str, Any], float]]:
    """다른 블록 안의 흐름도 — width는 그 블록이 놓인 자리의 폭, indent는 그 자리까지 들인 폭."""
    kind = block["t"]
    if block.get("steps"):
        yield from _iter_step_widths(block, width, indent)
    elif kind == "list":
        if block["ordered"]:
            last = (block["start"] or 1) + len(block["items"]) - 1
            inset = ORDERED_INDENT_PT + ORDERED_DIGIT_PT * (len(str(max(last, 1))) - 1)
        else:
            inset = BULLET_INDENT_PT
        for item in block["items"]:
            yield from _iter_flowchart_widths(item["blocks"], width - inset)
    elif kind == "quote":
        yield from _iter_flowchart_widths(block["blocks"], width - QUOTE_INDENT_PT)
    elif kind == "box":
        yield from _iter_flowchart_widths(block["blocks"], width - BOX_INDENT_PT)
