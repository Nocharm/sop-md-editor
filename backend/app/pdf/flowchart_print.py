"""흐름도 인쇄 크기 판정 — 그림이 한 쪽에 맞게 줄어든 뒤의 글자 크기가 너무 작으면 경고(D47, flowchart_small).

식은 styles/lib.typ `render-flowchart`의 배율과 같다(tests/pdf/test_flowchart_print.py가 PDF의 실제 글자 크기로 묶는다).
쪽 틀은 인쇄 꼴 파일(sop.typ · wi.typ — A4, 위 30 · 나머지 20 mm)의 일이라 여기 상수는 그 가정이다 — 회사 인쇄 꼴이 오면 함께 바꾼다.
목록 · 상자 · 인용 안은 겹마다 칸이 좁아져(아래 INDENT 상수 — Typst의 실제 칸 폭으로 잰 값, 시험이 PDF 글자 크기로 묶는다) 그만큼 좁은 폭으로 배율을 센다.
"""

import math
from collections.abc import Iterator, Sequence
from typing import Any

from app.dialect import DocTree, Issue
from app.dialect.flowchart.text import FONT_SIZE

MM = 72 / 25.4  # mm → pt
BODY_WIDTH_PT = (210 - 20 - 20) * MM  # A4 본문 폭 481.89pt — Typst layout이 주는 칸 폭과 같다(2026-12-22 측정)
BODY_HEIGHT_PT = (297 - 30 - 20) * MM  # 본문 높이 700.16pt — layout이 주는 높이는 남은 높이가 아니라 쪽 전체다
GAP_PT = 12.0  # 그림 위아래 여백(lib.typ flow-gap) — 새 쪽 맨 위에도 들어가게 쪽 높이에서 두 번 뺀다
ROOM_PT = 48.0  # 그림 앞 제목 셋까지 한 쪽에 놓이게 쪽 높이에서 더 빼는 몫(lib.typ flow-room) — 제목만 홀로 남은 쪽을 막는다
BULLET_INDENT_PT = 10.1  # 겹마다 칸 폭이 줄어드는 몫 — 글머리 목록
ORDERED_INDENT_PT = 11.5  # 번호 목록(한 자리 번호). 번호가 한 자리 늘 때마다 ORDERED_DIGIT_PT를 더한다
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


def _iter_flowchart_widths(blocks: Sequence[dict[str, Any]], width: float) -> Iterator[tuple[dict[str, Any], float]]:
    """나무의 흐름도 노드와 그것이 놓이는 칸 폭 — 목록 · 상자 · 인용 겹마다 좁아진다."""
    for block in blocks:
        kind = block["t"]
        if kind == "flowchart":
            yield block, width
        elif kind == "list":
            if block["ordered"]:
                last = (block["start"] or 1) + len(block["items"]) - 1
                indent = ORDERED_INDENT_PT + ORDERED_DIGIT_PT * (len(str(max(last, 1))) - 1)
            else:
                indent = BULLET_INDENT_PT
            for item in block["items"]:
                yield from _iter_flowchart_widths(item["blocks"], width - indent)
        elif kind == "quote":
            yield from _iter_flowchart_widths(block["blocks"], width - QUOTE_INDENT_PT)
        elif kind == "box":
            yield from _iter_flowchart_widths(block["blocks"], width - BOX_INDENT_PT)
