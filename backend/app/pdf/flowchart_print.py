"""흐름도 인쇄 크기 판정 — 그림이 한 쪽에 맞게 줄어든 뒤의 글자 크기가 너무 작으면 경고(D47, flowchart_small).

식은 styles/lib.typ `render-flowchart`의 배율과 같다(tests/pdf/test_flowchart_print.py가 PDF의 실제 글자 크기로 묶는다).
쪽 틀은 인쇄 꼴 파일(sop.typ · wi.typ — A4, 위 30 · 나머지 20 mm)의 일이라 여기 상수는 그 가정이다 — 회사 인쇄 꼴이 오면 함께 바꾼다.
목록 · 상자 안은 칸이 더 좁아 실제 배율이 이보다 작을 수 있다(그 경우는 알리지 못한다 — 쪽에 놓이는 자리는 조판 때만 안다).
"""

from app.dialect import DocTree, Issue
from app.dialect.flowchart.text import FONT_SIZE
from app.dialect.tree import iter_flowchart_nodes

MM = 72 / 25.4  # mm → pt
BODY_WIDTH_PT = (210 - 20 - 20) * MM  # A4 본문 폭 481.89pt — Typst layout이 주는 칸 폭과 같다(2026-12-22 측정)
BODY_HEIGHT_PT = (297 - 30 - 20) * MM  # 본문 높이 700.16pt — layout이 주는 높이는 남은 높이가 아니라 쪽 전체다
GAP_PT = 12.0  # 그림 위아래 여백(lib.typ flow-gap) — 새 쪽 맨 위에도 들어가게 쪽 높이에서 두 번 뺀다
MIN_PRINT_SIZE = 7.0  # pt — 이보다 작게 찍히면 flowchart_small. 본문은 10pt, 그림 글은 9pt


def calc_print_scale(width: float, height: float) -> float:
    """그림(pt)이 한 쪽에 들어가게 줄어드는 배율 — 커지지는 않는다(1이 최대)."""
    return min(1.0, BODY_WIDTH_PT / width, (BODY_HEIGHT_PT - 2 * GAP_PT) / height)


def check_flowchart_print(tree: DocTree) -> list[Issue]:
    """그려진 흐름도마다, 인쇄 글자가 MIN_PRINT_SIZE보다 작아지면 경고 하나. 그리는 중에야 알게 된 크기 초과(길 찾기 예산)는 읽기 이슈에 없어 여기서 막음으로 알린다."""
    issues: list[Issue] = []
    for node in iter_flowchart_nodes(tree):
        if node["over_budget"]:
            issues.append(Issue("flowchart_too_big", "block", node["line"], {"boxes": len(node["boxes"]), "arrows": len(node["arrows"])}, node["id"]))
        if node["svg"] is None:
            continue
        size = FONT_SIZE * calc_print_scale(node["w"], node["h"])
        if size < MIN_PRINT_SIZE:
            issues.append(Issue("flowchart_small", "warn", node["line"], {"size": f"{size:.1f}"}, node["id"]))
    return issues
