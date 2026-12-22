"""도형 흐름도 → 흐름도 초안 — Word 도형(상자 · 연결선 · 글상자)을 4단계의 Flowchart로 옮긴다(5단계 W4, 계획 D63).

순수 — stdlib · app.word · app.dialect만. 늘 초안이다: 선이 도형에 붙어 있지 않으면 끝점에서 가장 가까운 도형으로 짐작하고, 몇 개를 짐작했는지 · 못 이었는지를
FlowDraft가 센다(보고 flow_draft의 재료). 흐름도로 보기 어려운 그림(상자 셋 미만 · 선 없음 · 한도 초과 · 절반 넘게 못 이음 · 사진이 든 그림)은 None이고
부르는 쪽이 지금처럼 도형 자리와 글로 둔다. 시제품 .dev/drafts/phase5/proto/conv/flow.py가 세 흐름도(상자 17 · 화살표 16)를 모두 맞혔다.
"""

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from statistics import median

from app.dialect.flowchart.labels import clean_label_part
from app.dialect.flowchart.mermaid import format_flowchart
from app.dialect.flowchart.types import MAX_ARROWS, MAX_BOXES, MAX_LABEL_CHARS, Arrow, Box, BoxKind, Cell, Direction, Flowchart
from app.dialect.flowchart.view import read_flowchart_block
from app.word.types import Shape, ShapeDrawing, get_shape_text

DECISION = frozenset({"flowChartDecision", "diamond"})
TERMINAL = frozenset({"flowChartTerminator", "roundRect", "ellipse", "flowChartAlternateProcess", "round2SameRect", "flowChartConnector"})
SNAP = 0.12  # 선 끝이 도형에서 그림 대각선의 이 비율 안이면 그 도형에 붙은 것으로 본다 — 키우면 먼 도형까지 짐작해 이으니 틀린 선이 는다
LABEL_REACH = 2.0  # 선 위 글상자가 선 시작 · 가운데에서 SNAP 거리의 이 배 안이어야 그 선의 글이다
DECISION_FIRST = 1.5  # 판단에서 나가는 선이 가장 가까운 선보다 이 배까지 멀어도 먼저 고른다("예" · "아니오"는 판단의 출구 곁에 있다)
MIN_BOXES = 3  # 상자 둘은 흐름도가 아니라 그림 속 표시일 때가 많다
ROW_TOLERANCE = 0.5  # 가운데 높이가 상자 높이 중앙값의 이 비율 안이면 한 행, 폭도 같게 한 열 — 부딪치면 반씩 줄여 다시 센다(MAX_SPLITS번)
MAX_SPLITS = 3

_SPACE_RE = re.compile(r"[^\S\n]+")


@dataclass(frozen=True)
class FlowDraft:
    """도형 그림 하나에서 읽은 흐름도 초안 — 센 것은 보고(flow_draft)로 간다."""

    chart: Flowchart
    rest: tuple[str, ...]  # 흐름도에 넣지 못한 도형 글(자리를 못 정한 글상자) — 부르는 쪽이 원문에 글로 둔다
    guessed: int  # 붙은 도형 없이 끝점으로 이었거나 화살촉이 없어 방향을 짐작한 선
    loose: int  # 어느 쪽이든 도형을 찾지 못해 버린 선

    def get_report_text(self) -> str:
        return f"boxes {len(self.chart.boxes)} / arrows {len(self.chart.arrows)} / guessed {self.guessed} / unlinked {self.loose}"


@dataclass
class _Edge:
    source: int
    target: int
    start: tuple[float, float]
    middle: tuple[float, float]
    text: str = ""
    is_guessed: bool = False


def find_flows(drawings: Sequence[ShapeDrawing]) -> list["FlowDraft | list[ShapeDrawing]"]:
    """한 자리의 도형 그림들 → 차례대로 흐름도 초안 또는 그대로 둘 그림 묶음. 낱개로 띄운 도형들(그림마다 도형 하나)은 한 그림으로 보고 붙은 도형 id로만 잇는다."""
    out: list[FlowDraft | list[ShapeDrawing]] = []
    plain: list[ShapeDrawing] = []
    for unit in _split_units(drawings):
        draft = read_flow(unit) if len(unit) > 1 else read_flow(unit[0])
        if draft is None:
            plain.extend(unit)
            continue
        if plain:
            out.append(plain)
            plain = []
        out.append(draft)
    if plain:
        out.append(plain)
    return out


def read_flow(drawing: ShapeDrawing | Sequence[ShapeDrawing]) -> FlowDraft | None:
    """도형 그림 하나(또는 낱개 도형 그림들) → 흐름도 초안, 흐름도로 보기 어려우면 None. 낱개 도형은 자리를 읽지 못해 붙은 도형 id만 믿는다."""
    if isinstance(drawing, ShapeDrawing):
        return _read_shapes(drawing.shapes, drawing.width, drawing.height, is_placed=True)
    shapes = tuple(shape for part in drawing for shape in part.shapes)
    return _read_shapes(shapes, max(part.width for part in drawing), max(part.height for part in drawing), is_placed=False)


def match_flow_boxes(ko: Flowchart, en: Flowchart) -> Flowchart:
    """영어 흐름도의 상자 id를 한국어 흐름도의 같은 자리 상자 id로 맞춘 흐름도 — 짝 검사는 상자를 id로 견주므로 두 언어의 같은 자리 상자가 같은 id여야 한다.

    같은 칸의 상자끼리 먼저 짝짓고, 남은 상자는 두 쪽 수가 같을 때만 읽는 차례(행 → 열)로 짝짓는다. 짝이 없는 상자는 한국어 id와 겹치지 않는 새 id를 받는다.
    """
    pairs: dict[str, str] = {}  # 영어 id → 한국어 id
    ko_by_cell = {cell: box.id for box in ko.boxes if (cell := ko.cells.get(box.id)) is not None}
    for box in en.boxes:
        cell = en.cells.get(box.id)
        target = ko_by_cell.get(cell) if cell is not None else None
        if target is not None and target not in pairs.values():
            pairs[box.id] = target
    rest_en = [box.id for box in _sort_boxes(en) if box.id not in pairs]
    rest_ko = [box.id for box in _sort_boxes(ko) if box.id not in pairs.values()]
    if len(rest_en) == len(rest_ko):
        pairs.update(zip(rest_en, rest_ko, strict=True))
    taken = {box.id for box in ko.boxes} | {pairs.get(box.id, "") for box in en.boxes}
    renamed: dict[str, str] = {}
    for number, box in enumerate(en.boxes, 1):
        if box.id in pairs:
            renamed[box.id] = pairs[box.id]
            continue
        fresh = f"x{number}"
        while fresh in taken:
            fresh += "x"
        taken.add(fresh)
        renamed[box.id] = fresh
    return Flowchart(
        en.direction,
        tuple(replace(box, id=renamed[box.id]) for box in en.boxes),
        tuple(replace(arrow, source=renamed[arrow.source], target=renamed[arrow.target]) for arrow in en.arrows),
        {renamed[box_id]: cell for box_id, cell in en.cells.items()},
        en.comments,
    )


def _sort_boxes(chart: Flowchart) -> list[Box]:
    return sorted(chart.boxes, key=lambda box: chart.cells.get(box.id, (0, 0)))  # 칸이 없으면 적힌 차례(정렬은 차례를 지킨다)


def _split_units(drawings: Sequence[ShapeDrawing]) -> list[list[ShapeDrawing]]:
    """연달아 오는 도형 하나짜리 그림들은 한 덩이, 나머지는 그림마다 한 덩이."""
    units: list[list[ShapeDrawing]] = []
    for drawing in drawings:
        if len(drawing.shapes) == 1 and units and all(len(part.shapes) == 1 for part in units[-1]):
            units[-1].append(drawing)
        else:
            units.append([drawing])
    return units


def _read_shapes(shapes: Sequence[Shape], width: int, height: int, *, is_placed: bool) -> FlowDraft | None:
    if any(shape.geom == "pic" or shape.geom.startswith("unknown:") for shape in shapes):
        return None  # 사진 · 차트 위의 표시는 흐름도가 아니다(그림은 그림으로, 도형은 marks_on_picture_lost로)
    lines = [shape for shape in shapes if _is_line(shape)]
    others = [shape for shape in shapes if not _is_line(shape)]
    labels = [shape for shape in others if get_shape_text(shape).strip() and not shape.has_line]
    nodes = [shape for shape in others if shape not in labels and (get_shape_text(shape).strip() or shape.geom in DECISION | TERMINAL)]
    if len(nodes) < MIN_BOXES or not lines or len(nodes) > MAX_BOXES:
        return None
    texts = [_clean_text(get_shape_text(node)) for node in nodes]
    if any(len(text) > MAX_LABEL_CHARS for text in texts):
        return None
    cells = _place_cells(nodes) if is_placed else None
    if cells is not None:
        order = sorted(range(len(nodes)), key=lambda i: (cells[i][0], _center(nodes[i])[0]))  # 읽는 차례 — 행마다 왼쪽부터
    elif is_placed:
        order = sorted(range(len(nodes)), key=lambda i: (nodes[i].y, nodes[i].x))
    else:
        order = list(range(len(nodes)))  # 자리를 모르니 문서에 나온 차례
    names = {index: f"n{rank}" for rank, index in enumerate(order, 1)}
    by_id = {node.shape_id: index for index, node in enumerate(nodes) if node.shape_id}
    reach = SNAP * math.hypot(width, height)
    edges: list[_Edge] = []
    rest: list[str] = []
    guessed = loose = 0
    for line in lines:
        edge = _read_edge(line, nodes, by_id, reach, is_placed=is_placed)
        text = _clean_text(get_shape_text(line))  # 선에 글이 든 도형도 있다 — 그 선의 글로
        if edge is None:
            loose += 1
            rest.extend([text] if text else [])
            continue
        edge.text = text
        guessed += edge.is_guessed
        edges.append(edge)
    if not edges or loose * 2 > len(lines) or len(edges) > MAX_ARROWS:
        return None
    rest += _put_labels(edges, labels, nodes, reach, is_placed=is_placed)
    chart = Flowchart(
        _pick_direction(edges, nodes),
        tuple(Box(names[index], _pick_kind(nodes[index]), texts[index]) for index in order),
        tuple(Arrow(names[edge.source], names[edge.target], edge.text) for edge in edges),
        {names[index]: (cells[index][0] + 1, cells[index][1] + 1) for index in range(len(nodes))} if cells is not None else {},
    )
    return _check_draft(FlowDraft(chart, tuple(rest), guessed, loose))


def _check_draft(draft: FlowDraft) -> FlowDraft | None:
    """쓰고 다시 읽어 같은 그래프이고 그릴 수 있어야 초안이다 — 4단계 읽기가 이슈 없이 읽고, 다시 쓰면 같은 글."""
    chart = draft.chart
    try:
        written = format_flowchart(chart)
    except ValueError:
        return None
    view = read_flowchart_block(written)  # 글이 같으면 캐시라 원문을 쓴 뒤 해석에서 다시 그리지 않는다
    back = view.chart
    if back is None or view.drawing is None or any(issue.severity == "block" for issue in view.issues):
        return None
    same = (
        [(b.id, b.kind, b.text) for b in back.boxes] == [(b.id, b.kind, b.text) for b in chart.boxes]
        and [(a.source, a.target, a.text) for a in back.arrows] == [(a.source, a.target, a.text) for a in chart.arrows]
        and dict(back.cells) == dict(chart.cells)
    )
    return draft if same and format_flowchart(back) == written else None


def _is_line(shape: Shape) -> bool:
    return shape.is_connector or shape.geom == "line" or "onnector" in shape.geom


def _pick_kind(shape: Shape) -> BoxKind:
    return "decision" if shape.geom in DECISION else "terminal" if shape.geom in TERMINAL else "process"


def _clean_text(text: str) -> str:
    """문단마다 한 줄 — 안쪽 빈칸은 하나로, 빈 줄은 버린다. 다시 읽은 꼴로 맞춰 쓰고 읽어도 같은 글이게."""
    lines = (_SPACE_RE.sub(" ", line).strip() for line in text.split("\n"))
    return clean_label_part("\n".join(line for line in lines if line))


def _center(shape: Shape) -> tuple[float, float]:
    return shape.x + shape.w / 2, shape.y + shape.h / 2


def _read_ends(line: Shape) -> tuple[tuple[float, float], tuple[float, float]]:
    """연결선의 시작 · 끝점 — 뒤집기를 적용한 뒤 도(rot)만큼 가운데를 중심으로 돌린다(꺾인 선은 흔히 90도 · 270도로 놓인다)."""
    center_x, center_y = _center(line)
    half_w, half_h = line.w / 2, line.h / 2
    points = [(-half_w, -half_h), (half_w, half_h)]
    if line.flip_h:
        points = [(-x, y) for x, y in points]
    if line.flip_v:
        points = [(x, -y) for x, y in points]
    angle = math.radians(line.rot)
    cos, sin = math.cos(angle), math.sin(angle)
    start, end = ((center_x + x * cos - y * sin, center_y + x * sin + y * cos) for x, y in points)
    return start, end


def _find_nearest(point: tuple[float, float], nodes: Sequence[Shape], reach: float) -> int | None:
    best, far = None, reach
    for index, node in enumerate(nodes):
        gap_x = max(node.x - point[0], 0, point[0] - node.x - node.w)
        gap_y = max(node.y - point[1], 0, point[1] - node.y - node.h)
        if math.hypot(gap_x, gap_y) < far:
            best, far = index, math.hypot(gap_x, gap_y)
    return best


def _read_edge(line: Shape, nodes: Sequence[Shape], by_id: dict[str, int], reach: float, *, is_placed: bool) -> _Edge | None:
    start, end = _read_ends(line)
    source = by_id.get(line.start_id) if line.start_id else None
    target = by_id.get(line.end_id) if line.end_id else None
    is_guessed = source is None or target is None
    if is_placed:
        source = _find_nearest(start, nodes, reach) if source is None else source
        target = _find_nearest(end, nodes, reach) if target is None else target
    if source is None or target is None or source == target:
        return None
    has_head, has_tail = bool(line.head_end), bool(line.tail_end)
    if has_head and not has_tail:
        source, target, start, end = target, source, end, start
    elif not has_head and not has_tail:
        is_guessed = True  # 화살촉 없는 선 — 선을 그린 방향이 아니라 두 상자의 자리로, 위 → 아래(같은 높이면 왼 → 오른)로 본다
        if is_placed and _is_before(nodes[target], nodes[source]):
            source, target, start, end = target, source, end, start
    return _Edge(source, target, start, ((start[0] + end[0]) / 2, (start[1] + end[1]) / 2), is_guessed=is_guessed)


def _is_before(one: Shape, other: Shape) -> bool:
    """one이 other보다 앞(위, 같은 높이면 왼쪽)인가 — 가운데 높이 차가 낮은 쪽 상자 높이의 반 안이면 같은 높이."""
    (one_x, one_y), (other_x, other_y) = _center(one), _center(other)
    if abs(one_y - other_y) > min(one.h, other.h) * ROW_TOLERANCE:
        return one_y < other_y
    return one_x < other_x


def _put_labels(edges: list[_Edge], labels: Sequence[Shape], nodes: Sequence[Shape], reach: float, *, is_placed: bool) -> list[str]:
    """테두리 없는 글상자를 가장 가까운 선의 글로 — 판단에서 나가는 쪽 먼저. 놓을 곳이 없는 글은 돌려준다(글이 사라지지 않게)."""
    rest: list[str] = []
    for label in sorted(labels, key=lambda shape: (shape.y, shape.x)):
        text = _clean_text(get_shape_text(label))
        center = _center(label)
        found = [(min(math.dist(center, edge.start), math.dist(center, edge.middle)), edge) for edge in edges if not edge.text and is_placed]
        found = [(far, edge) for far, edge in found if far <= reach * LABEL_REACH]
        if not found:
            rest.append(text)
            continue
        far, owner = min(found, key=lambda item: item[0])
        first = [(gap, edge) for gap, edge in found if nodes[edge.source].geom in DECISION and gap <= far * DECISION_FIRST]
        if first:
            owner = min(first, key=lambda item: item[0])[1]
        owner.text = text
    return rest


def _pick_direction(edges: Sequence[_Edge], nodes: Sequence[Shape]) -> Direction:
    down = sum(abs(_center(nodes[e.target])[1] - _center(nodes[e.source])[1]) >= abs(_center(nodes[e.target])[0] - _center(nodes[e.source])[0]) for e in edges)
    return "TD" if down * 2 >= len(edges) else "LR"


def _place_cells(nodes: Sequence[Shape]) -> list[Cell] | None:
    """상자마다 (행, 열) 0부터 — 비슷한 높이는 한 행, 비슷한 가운데는 한 열. 두 상자가 같은 칸에 몰리면 기준을 줄여 다시 세고, 그래도 몰리면 자리 줄을 두지 않는다."""
    heights, widths = median(node.h for node in nodes) or 1, median(node.w for node in nodes) or 1
    ratio = ROW_TOLERANCE
    for _ in range(MAX_SPLITS + 1):
        rows = _cluster([_center(node)[1] for node in nodes], heights * ratio)
        columns = _cluster([_center(node)[0] for node in nodes], widths * ratio)
        spots = list(zip(rows, columns, strict=True))
        if len(set(spots)) == len(spots):
            return spots
        ratio /= 2
    return None


def _cluster(values: Sequence[float], tolerance: float) -> list[int]:
    """값마다 묶음 번호(작은 값부터 0) — 묶음의 첫 값에서 tolerance 안이면 같은 묶음."""
    out = [0] * len(values)
    group, anchor = -1, None
    for index in sorted(range(len(values)), key=lambda i: values[i]):
        if anchor is None or values[index] - anchor > tolerance:
            group, anchor = group + 1, values[index]
        out[index] = group
    return out
