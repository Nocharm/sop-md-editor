"""그림 값 — 칸과 길에 글 크기를 입혀 좌표로. 미리보기 SVG와 PDF(Typst)가 이 값 하나를 그린다(단위 pt, 왼쪽 위가 0)."""

import math
from dataclasses import dataclass
from typing import Any

from app.dialect.flowchart.cells import place_boxes
from app.dialect.flowchart.routes import ROUTE_WORK_LIMIT, E, N, S, W, Routes, Segment, estimate_route_work, find_routes
from app.dialect.flowchart.text import BASELINE_SHIFT, FONT_SIZE, LINE_HEIGHT, count_broken_words, measure_text, wrap_text
from app.dialect.flowchart.types import MAX_ARROWS, MAX_BOXES, MAX_ID_CHARS, MAX_LABEL_CHARS, Box, BoxKind, Cell, Flowchart

PRINT_WIDTH = 480.0  # A4 본문 폭(210 − 20 × 2 mm)보다 조금 좁게 — 열이 많으면 상자를 이 폭에 맞춰 좁힌다
MIN_BOX_WIDTH, WANTED_BOX_WIDTH, MAX_BOX_WIDTH = 64.0, 88.0, 156.0  # 자리가 있으면 WANTED부터 — 짧은 글뿐이어도 너무 좁지 않게
BOX_WIDTH_STEP = 6.0
WANTED_LINES = 3  # 상자 폭은 모든 글이 이 줄 수 안에 드는 가장 좁은 것
PAD_X, PAD_Y = 8.0, 5.0
MIN_BOX_HEIGHT = 22.0
MIN_DIAMOND_HEIGHT = 36.0
MAX_DIAMOND_RATIO = 0.6  # 마름모 높이 / 폭 — 넘으면 상자 폭을 넓힌다(뾰족한 마름모를 없앤다)
DIAMOND_RATIOS = (0.45, 0.5, 0.55, 0.6, 0.65)  # 마름모 안 글 폭 / 상자 폭 — 가장 낮은 마름모가 되는 것을 고른다
GUTTER = 26.0  # 열 사이 — 차선 · 옆 글이 없을 때
CHANNEL = 18.0  # 행 사이 — 화살표 하나가 곧게 내려가는 길이
LANE_GAP = 7.0
LANE_PAD = 9.0  # 차선과 상자 사이 — 화살촉이 들어가는 자리
MARGIN = 2.0  # 그림 가장자리 — 선 두께가 잘리지 않게
LABEL_WIDTH = 62.0
LABEL_GAP = 3.0
HEAD_LENGTH, HEAD_HALF = 5.5, 2.8
LINK_SIZE, LINK_GAP = 4.6, 2.2  # 링크가 있는 상자의 작은 화살표(↗) — 한 변과 상자 선까지의 틈. 둘을 합쳐도 PAD_X 안이라 글에 닿지 않는다
LINK_ROOM = 4.0  # 모서리가 둥근 시작/끝 상자는 화살표가 안으로 들어온 만큼 글의 폭을 양쪽에서 더 줄인다
LINK_BARB = 0.62  # 화살촉 두 변의 길이 / LINK_SIZE

Drawing = dict[str, Any]  # 그리는 동안의 값 — 끝나면 아래 frozen 자료형으로 굳힌다
Point = tuple[float, float]
Rect = tuple[float, float, float, float]  # x, y, w, h


# 아래 자료형의 칸 이름은 docs/architecture/flowchart-api.md의 FlowDrawing과 같다 — 고치면 계약과 화면도 같은 커밋에서.
@dataclass(frozen=True)
class FlowLine:
    v: str  # 줄의 글 — 줄을 이으면 원래 글(줄 끝 빈칸 · 줄바꿈은 앞줄에 남는다)
    x: float  # 상자 글은 가운데, 화살표 글은 왼쪽
    y: float  # 글자 밑줄


@dataclass(frozen=True)
class DrawnBox:
    id: str
    kind: BoxKind
    row: int  # 실제로 놓인 칸(자동 배치 포함)
    col: int
    x: float
    y: float
    w: float
    h: float
    lines: tuple[FlowLine, ...]
    link: str | None = None  # 누르면 갈 블록의 표지
    mark: tuple[tuple[Point, ...], ...] = ()  # 링크가 있다는 표시 — 오른쪽 위의 작은 화살표를 이루는 꺾은선들, 링크가 없으면 빈 것


@dataclass(frozen=True)
class DrawnLabel:
    x: float
    y: float
    w: float
    h: float
    lines: tuple[FlowLine, ...]


@dataclass(frozen=True)
class DrawnArrow:
    points: tuple[tuple[float, float], ...]  # 꺾은선(화살촉 밑에서 끝난다)
    head: tuple[tuple[float, float], ...]  # 화살촉 세모
    label: DrawnLabel | None


@dataclass(frozen=True)
class FlowDrawing:
    w: float
    h: float
    size: float  # 글자 크기
    boxes: tuple[DrawnBox, ...]  # chart.boxes와 같은 차례
    arrows: tuple[DrawnArrow, ...]  # chart.arrows와 같은 차례
    rows: tuple[tuple[float, float], ...]  # 행마다 (처음, 끝) y — 끌어 놓은 자리 → 칸
    cols: tuple[tuple[float, float], ...]  # 열마다 (처음, 끝) x


def is_drawable(chart: Flowchart) -> bool:
    """한도 안인가 — 상자 · 화살표 수, 상자 id · 글, 화살표 글의 길이, 길 찾기의 일 크기. API로 직접 들어온 그래프도 읽기와 같은 상한을 받는다."""
    return _find_cells(chart) is not None


def _find_cells(chart: Flowchart) -> dict[str, Cell] | None:
    ids = {box.id for box in chart.boxes}
    if not (
        0 < len(chart.boxes) <= MAX_BOXES
        and len(chart.arrows) <= MAX_ARROWS
        and all(len(box.id) <= MAX_ID_CHARS and len(box.text) <= MAX_LABEL_CHARS for box in chart.boxes)
        and all(len(arrow.text) <= MAX_LABEL_CHARS and arrow.source in ids and arrow.target in ids for arrow in chart.arrows)
    ):
        return None
    cells = place_boxes(chart)
    return cells if estimate_route_work(cells, chart.arrows) <= ROUTE_WORK_LIMIT else None  # 칸을 흩어 놓은 큰 그림은 몇 초 걸린다


def draw_flowchart(chart: Flowchart) -> FlowDrawing:
    """그래프 → 그림 값. 칸 · 길은 짜임만 보고 정해 글이 달라도 같다. 한도를 넘으면 ValueError(부르는 쪽 경계가 먼저 is_drawable로 거른다)."""
    cells = _find_cells(chart)
    if cells is None:
        raise ValueError("flowchart is over the drawing limits")
    routes = find_routes(cells, chart.arrows, chart.direction)
    return _freeze_drawing(_Drawer(chart, cells, routes).draw())


def _freeze_drawing(drawing: Drawing) -> FlowDrawing:
    def freeze_lines(lines: list[Drawing]) -> tuple[FlowLine, ...]:
        return tuple(FlowLine(line["v"], line["x"], line["y"]) for line in lines)

    def freeze_label(label: Drawing | None) -> DrawnLabel | None:
        return None if label is None else DrawnLabel(label["x"], label["y"], label["w"], label["h"], freeze_lines(label["lines"]))

    boxes = tuple(
        DrawnBox(b["id"], b["kind"], b["row"], b["col"], b["x"], b["y"], b["w"], b["h"], freeze_lines(b["lines"]), b["link"], _draw_link_mark(b) if b["link"] else ())
        for b in drawing["boxes"]
    )
    arrows = tuple(
        DrawnArrow(tuple((x, y) for x, y in a["points"]), tuple((x, y) for x, y in a["head"]), freeze_label(a["label"])) for a in drawing["arrows"]
    )
    rows = tuple((low, high) for low, high in drawing["rows"])
    cols = tuple((low, high) for low, high in drawing["cols"])
    return FlowDrawing(drawing["w"], drawing["h"], drawing["size"], boxes, arrows, rows, cols)


class _Drawer:
    def __init__(self, chart: Flowchart, cells: dict[str, tuple[int, int]], routes: Routes) -> None:
        self.chart = chart
        self.cells = cells
        self.routes = routes
        self.labels = {n: wrap_text(arrow.text, LABEL_WIDTH) for n, arrow in enumerate(chart.arrows) if arrow.text}

    def draw(self) -> Drawing:
        gutters = self._measure_gutters()
        self.box_width = self._choose_box_width(sum(gutters))
        sizes = {box.id: self._measure_box(box, self.box_width) for box in self.chart.boxes}
        channels = self._measure_channels()
        heights = [MIN_BOX_HEIGHT] * self.routes.rows
        for box_id, (row, _) in self.cells.items():
            heights[row - 1] = max(heights[row - 1], sizes[box_id][1])
        self.xs = _stack_spans(gutters, [self.box_width] * self.routes.columns)
        self.ys = _stack_spans(channels, heights)
        self.sizes = sizes
        boxes = [self._draw_box(box) for box in self.chart.boxes]
        points = [self._find_points(n) for n in range(len(self.chart.arrows))]
        labels = self._place_labels(points, boxes)
        arrows = [self._draw_arrow(n, points[n], labels.get(n)) for n in range(len(self.chart.arrows))]
        bands = {"rows": [list(self.ys[k]) for k in range(1, len(self.ys), 2)], "cols": [list(self.xs[k]) for k in range(1, len(self.xs), 2)]}
        return _frame_drawing({"size": FONT_SIZE, "boxes": boxes, "arrows": arrows, **bands})

    # ── 크기

    def _measure_gutters(self) -> list[float]:
        """열 사이 폭 — 가장자리는 지나는 선이 있을 때만. 옆으로 나가는 화살표의 글 자리를 상자 쪽에 두고 차선은 그 바깥에 둔다."""
        count = self.routes.columns + 1
        widths = [self._measure_lanes(False, 2 * n, GUTTER, is_edge=n in (0, count - 1)) for n in range(count)]
        self.sides = [[0.0, 0.0] for _ in range(count)]  # 통로마다 왼쪽 상자 · 오른쪽 상자의 글 폭
        for n, lines in self.labels.items():
            way = _find_exit(self.routes.paths[n][0])
            if way in (E, W):
                column = self.cells[self.chart.arrows[n].source][1]
                gutter, side = (column, 0) if way == E else (column - 1, 1)
                self.sides[gutter][side] = max(self.sides[gutter][side], max(measure_text(line.rstrip()) for line in lines) + LABEL_GAP)
        for n, (left, right) in enumerate(self.sides):
            if self._has_lanes(False, 2 * n):
                widths[n] += max(0.0, left - LANE_PAD / 2) + max(0.0, right - LANE_PAD / 2)
            else:
                widths[n] = max(widths[n], left + right + HEAD_LENGTH + LABEL_GAP)
        return widths

    def _measure_channels(self) -> list[float]:
        heights = [self._measure_lanes(True, 2 * n, CHANNEL, is_edge=n in (0, self.routes.rows)) for n in range(self.routes.rows + 1)]
        zones = [0.0] * len(heights)
        for n, lines in self.labels.items():
            way = _find_exit(self.routes.paths[n][0])
            if way in (N, S):
                row = self.cells[self.chart.arrows[n].source][0]
                channel = row if way == S else row - 1
                zones[channel] = max(zones[channel], len(lines) * LINE_HEIGHT)
        self.zones = zones
        return [
            max(height, zone + HEAD_LENGTH + 4) if not self._has_lanes(True, 2 * n) else height + zone
            for n, (height, zone) in enumerate(zip(heights, zones, strict=True))
        ]

    def _has_lanes(self, horizontal: bool, line: int) -> bool:
        return (horizontal, line) in self.routes.lanes

    def _measure_lanes(self, horizontal: bool, line: int, base: float, *, is_edge: bool) -> float:
        lanes = self.routes.lanes.get((horizontal, line))
        if lanes is None:
            return MARGIN if is_edge else base
        needed = (lanes[1] - lanes[0]) * LANE_GAP + (LANE_PAD + MARGIN if is_edge else 2 * LANE_PAD)
        return needed if is_edge else max(base, needed)

    def _choose_box_width(self, gutters: float) -> float:
        limit = max(MIN_BOX_WIDTH, min(MAX_BOX_WIDTH, (PRINT_WIDTH - gutters) / self.routes.columns))
        width = MIN_BOX_WIDTH
        while width + BOX_WIDTH_STEP <= limit and (width < WANTED_BOX_WIDTH or not all(self._is_roomy(box, width) for box in self.chart.boxes)):
            width += BOX_WIDTH_STEP
        return width

    def _is_roomy(self, box: Box, width: float) -> bool:
        _, height, lines = self._measure_box(box, width)
        return len(lines) <= WANTED_LINES and (box.kind != "decision" or height <= MAX_DIAMOND_RATIO * width)

    def _measure_box(self, box: Box, width: float) -> tuple[float, float, list[str]]:
        if box.kind != "decision":
            lines = wrap_text(box.text, width - 2 * PAD_X - (2 * LINK_ROOM if box.link and box.kind == "terminal" else 0))
            return width, max(MIN_BOX_HEIGHT, len(lines) * LINE_HEIGHT + 2 * PAD_Y), lines
        best: tuple[tuple[int, float], list[str]] | None = None
        for ratio in DIAMOND_RATIOS:
            lines = wrap_text(box.text, width * ratio)
            text_width = max(measure_text(line.rstrip()) for line in lines) + 6
            height = max(MIN_DIAMOND_HEIGHT, (len(lines) * LINE_HEIGHT + 2) / (1 - min(text_width / width, 0.8)))  # 글 네모가 마름모 안에 들려면 w'/W + h'/H ≤ 1
            rank = (count_broken_words(lines), height)  # 낱말이 덜 끊기는 것 먼저, 그다음 낮은 것
            if best is None or rank < best[0]:
                best = rank, lines
        assert best is not None
        return width, best[0][1], best[1]

    # ── 자리

    def _find_x(self, line: int, offset: float) -> float:
        low, high = self.xs[line]
        if line % 2 == 1:
            return (low + high) / 2 + offset * LANE_GAP
        lanes = self.routes.lanes.get((False, line), (0.0, 0.0))
        left, right = (max(0.0, side - LANE_PAD / 2) for side in self.sides[line // 2])
        if line == 0:  # 바깥 통로는 상자에 가까운 쪽부터
            return high - right - LANE_PAD - (lanes[1] - offset) * LANE_GAP
        if line == 2 * self.routes.columns:
            return low + left + LANE_PAD + (offset - lanes[0]) * LANE_GAP
        return (low + left + high - right) / 2 + (offset - (lanes[0] + lanes[1]) / 2) * LANE_GAP

    def _find_y(self, line: int, offset: float) -> float:
        low, high = self.ys[line]
        if line % 2 == 1:
            return (low + high) / 2 + offset * LANE_GAP
        lanes = self.routes.lanes.get((True, line), (0.0, 0.0))
        if line == 0:
            return high - LANE_PAD - (lanes[1] - offset) * LANE_GAP
        return low + self.zones[line // 2] + LANE_PAD + (offset - lanes[0]) * LANE_GAP  # 글 자리 아래에 차선

    def _find_center(self, box_id: str) -> tuple[float, float]:
        row, column = self.cells[box_id]
        return self._find_x(2 * column - 1, 0), self._find_y(2 * row - 1, 0)

    # ── 그림

    def _draw_box(self, box: Box) -> Drawing:
        width, height, lines = self.sizes[box.id]
        x, y = self._find_center(box.id)
        row, column = self.cells[box.id]
        return {
            "id": box.id, "kind": box.kind, "row": row, "col": column, "x": _round_pt(x - width / 2), "y": _round_pt(y - height / 2), "w": _round_pt(width), "h": _round_pt(height),
            "lines": _place_lines(lines, x, y - len(lines) * LINE_HEIGHT / 2), "link": box.link,
        }

    def _find_points(self, n: int) -> list[Point]:
        arrow = self.chart.arrows[n]
        segments = self.routes.paths[n]
        points = [self._find_port(arrow.source, _find_exit(segments[0]))]
        for a, b in zip(segments, segments[1:], strict=False):
            horizontal, vertical = (a, b) if a.is_horizontal else (b, a)
            points.append((self._find_x(vertical.line, vertical.offset), self._find_y(horizontal.line, horizontal.offset)))
        points.append(self._find_port(arrow.target, _find_entry(segments[-1])))
        return points

    def _draw_arrow(self, n: int, points: list[Point], label: Drawing | None) -> Drawing:
        arrow = self.chart.arrows[n]
        (x1, y1), (x2, y2) = points[-2], points[-1]
        dx, dy = _get_sign(x2 - x1), _get_sign(y2 - y1)
        base = (x2 - dx * HEAD_LENGTH, y2 - dy * HEAD_LENGTH)
        head = [(x2, y2), (base[0] - dy * HEAD_HALF, base[1] + dx * HEAD_HALF), (base[0] + dy * HEAD_HALF, base[1] - dx * HEAD_HALF)]
        line = _remove_repeats([*points[:-1], base])
        return {
            "from": arrow.source, "to": arrow.target, "points": [[_round_pt(x), _round_pt(y)] for x, y in line], "head": [[_round_pt(x), _round_pt(y)] for x, y in head],
            "label": label,
        }

    def _find_port(self, box_id: str, way: int) -> tuple[float, float]:
        x, y = self._find_center(box_id)
        width, height, _ = self.sizes[box_id]
        return {N: (x, y - height / 2), S: (x, y + height / 2), E: (x + width / 2, y), W: (x - width / 2, y)}[way]

    def _prefers_second_spot(self, n: int, points: list[list[Point]], way: int) -> bool:
        arrow = self.chart.arrows[n]
        mates = [m for m, other in enumerate(self.chart.arrows) if m != n and other.source == arrow.source and other.target != arrow.target and points[m][0] == points[n][0]]
        if not mates:
            return False
        axis = 0 if way in (N, S) else 1
        def turn(k: int) -> float:
            return next((_get_sign(q[axis] - p[axis]) for p, q in zip(points[k], points[k][1:], strict=False) if abs(q[axis] - p[axis]) > 1), 0.0)
        mine = turn(n) or -next((t for t in map(turn, mates) if t), 0.0)  # 곧게 가는 것은 꺾이는 것의 반대쪽
        first = 1.0 if way in (N, S) else -1.0  # spots의 첫 자리 — 오른쪽 · 위
        return mine != 0 and mine != first

    def _find_anchor(self, n: int, points: list[list[Point]]) -> tuple[Point, int]:
        """글의 기준점과 그 자리의 선 방향 — 보통은 나가는 자리. 셋 이상이 같은 자리에서 나가면(한 줄을 나눠 씀) 갈라진 뒤 자기 토막 곁에 둔다."""
        exit_way = _find_exit(self.routes.paths[n][0])
        arrow = self.chart.arrows[n]
        mates = [m for m, other in enumerate(self.chart.arrows) if m != n and other.source == arrow.source and other.target != arrow.target and points[m][0] == points[n][0]]
        if len(mates) < 2:
            return points[n][0], exit_way
        split = max(_measure_common_length(points[n], points[m]) for m in mates)
        walked = 0.0
        for (x1, y1), (x2, y2) in zip(points[n], points[n][1:], strict=False):
            length = abs(x2 - x1) + abs(y2 - y1)
            if split < walked + length - 0.01:
                at = split - walked
                dx, dy = _get_sign(x2 - x1), _get_sign(y2 - y1)
                way = (E if dx > 0 else W) if dy == 0 else (S if dy > 0 else N)
                return (x1 + dx * at, y1 + dy * at), way
            walked += length
        return points[n][0], exit_way

    def _place_labels(self, points: list[list[Point]], boxes: list[Drawing]) -> dict[int, Drawing]:
        """글은 나가는 자리 곁에 — 아래 · 위로 나가면 선 오른쪽(다음은 왼쪽), 옆으로 나가면 선 위(다음은 아래). 다른 선 · 상자 · 글에 덜 닿는 쪽을 고른다."""
        lines = [(a, b) for path in points for a, b in zip(path, path[1:], strict=False)]
        blocks = [(box["x"], box["y"], box["w"], box["h"]) for box in boxes]
        placed: dict[int, Drawing] = {}
        for n, texts in self.labels.items():
            width = max(measure_text(line.rstrip()) for line in texts)
            height = len(texts) * LINE_HEIGHT
            anchors = [self._find_anchor(n, points), (points[n][0], _find_exit(self.routes.paths[n][0]))]  # 갈라진 뒤 토막 곁이 먼저, 막히면 나가는 자리
            spots = []
            for k, ((x, y), way) in enumerate(anchors):
                if k and anchors[0] == anchors[1]:
                    break
                if way in (N, S):
                    top = y + 1 if way == S else y - height - 1
                    options = [(x + LABEL_GAP, top), (x - LABEL_GAP - width, top)]
                else:
                    left = x + LABEL_GAP if way == E else x - LABEL_GAP - width
                    options = [(left, y - height - 1), (left, y + 1)]
                if k == 0 and self._prefers_second_spot(n, points, way):
                    options.reverse()
                spots.extend(options)
            left, top = min(spots, key=lambda spot: _count_hits((*spot, width, height), lines, blocks))  # 같으면 앞의 것
            placed[n] = {"x": _round_pt(left - 1), "y": _round_pt(top), "w": _round_pt(width + 2), "h": _round_pt(height), "lines": _place_lines(texts, left, top)}
            blocks.append((left, top, width, height))
        return placed


def _draw_link_mark(box: Drawing) -> tuple[tuple[Point, ...], ...]:
    """링크가 있는 상자의 화살표(↗) — 곧은 선 둘. 상자 안의 오른쪽 위, 글이 오지 않는 자리에 놓는다."""
    x, y, w, h = box["x"], box["y"], box["w"], box["h"]
    right, top = x + w - LINK_GAP, y + LINK_GAP
    if box["kind"] == "terminal":  # 둥근 모서리 안으로 — 모서리 원의 45도 자리에서 LINK_GAP만큼 안쪽
        radius = get_corner_radius(h)
        inset = radius - (radius - LINK_GAP) / math.sqrt(2)
        right, top = x + w - inset, y + inset
    elif box["kind"] == "decision":  # 글 네모 위의 세모 안에서 오른쪽 빗변에 붙인다
        top = y + h / 2 - len(box["lines"]) * LINE_HEIGHT / 2 - LINK_SIZE
        right = x + w / 2 + (top - y) * w / h - LINK_GAP * math.hypot(w, h) / h  # 빗변까지 수직으로 LINK_GAP
    left, bottom, barb = right - LINK_SIZE, top + LINK_SIZE, LINK_SIZE * LINK_BARB
    lines = (((left, bottom), (right, top)), ((right - barb, top), (right, top), (right, top + barb)))
    return tuple(tuple((_round_pt(px), _round_pt(py)) for px, py in line) for line in lines)


def get_corner_radius(height: float) -> float:
    """시작/끝 상자의 둥근 모서리 — 그리는 쪽(svg.py)과 표시를 놓는 쪽이 같은 값을 쓴다."""
    return min(height / 2, 14)


def _measure_common_length(a: list[Point], b: list[Point]) -> float:
    """두 꺾은선이 같은 자리에서 시작해 같은 길을 가는 길이 — 같은 쪽으로 가다 한쪽이 먼저 꺾이면 거기까지."""
    done = 0.0
    for (p, q), (r, s) in zip(zip(a, a[1:], strict=False), zip(b, b[1:], strict=False), strict=False):
        if (_get_sign(q[0] - p[0]), _get_sign(q[1] - p[1])) != (_get_sign(s[0] - r[0]), _get_sign(s[1] - r[1])):
            return done
        first, second = abs(q[0] - p[0]) + abs(q[1] - p[1]), abs(s[0] - r[0]) + abs(s[1] - r[1])
        if abs(first - second) > 0.01:
            return done + min(first, second)
        done += first
    return done


def _count_hits(rect: Rect, lines: list[tuple[Point, Point]], blocks: list[Rect]) -> int:
    x, y, w, h = rect
    count = sum(1 for (x1, y1), (x2, y2) in lines if min(x1, x2) < x + w and max(x1, x2) > x and min(y1, y2) < y + h and max(y1, y2) > y)
    return count + 2 * sum(1 for bx, by, bw, bh in blocks if bx < x + w and bx + bw > x and by < y + h and by + bh > y)


def _frame_drawing(drawing: Drawing) -> Drawing:
    """모든 것이 들어가게 왼쪽 위를 0으로 옮기고 크기를 적는다 — 가장자리로 나간 글도 잘리지 않게."""
    labels = [arrow["label"] for arrow in drawing["arrows"] if arrow["label"]]
    rects = [*drawing["boxes"], *labels]
    points = [point for arrow in drawing["arrows"] for point in arrow["points"]]
    left = min([rect["x"] for rect in rects] + [x for x, _ in points]) - MARGIN
    top = min([rect["y"] for rect in rects] + [y for _, y in points]) - MARGIN
    for item in [*rects, *(line for rect in rects for line in rect["lines"])]:
        item["x"], item["y"] = _round_pt(item["x"] - left), _round_pt(item["y"] - top)
    for arrow in drawing["arrows"]:
        for key in ("points", "head"):
            arrow[key] = [[_round_pt(x - left), _round_pt(y - top)] for x, y in arrow[key]]
    drawing["rows"] = [[_round_pt(low - top), _round_pt(high - top)] for low, high in drawing["rows"]]  # 행 · 열의 (처음, 끝) — 그리기 창이 끌어 놓은 자리를 칸으로 옮긴다
    drawing["cols"] = [[_round_pt(low - left), _round_pt(high - left)] for low, high in drawing["cols"]]
    right = max([rect["x"] + rect["w"] for rect in rects] + [x for arrow in drawing["arrows"] for x, _ in arrow["points"]])
    bottom = max([rect["y"] + rect["h"] for rect in rects] + [y for arrow in drawing["arrows"] for _, y in arrow["points"]])
    return {"w": _round_pt(right + MARGIN), "h": _round_pt(bottom + MARGIN), **drawing}


def _find_exit(segment: Segment) -> int:
    ahead = segment.end > segment.start
    return (E if ahead else W) if segment.is_horizontal else (S if ahead else N)


def _find_entry(segment: Segment) -> int:
    ahead = segment.end > segment.start
    return (W if ahead else E) if segment.is_horizontal else (N if ahead else S)


def _place_lines(lines: list[str], x: float, top: float) -> list[Drawing]:
    """줄마다 (글, 가운데 또는 왼쪽 x, 글자 밑줄 y) — 상자 글은 가운데 맞춤, 화살표 글은 왼쪽 맞춤으로 그린다."""
    return [{"v": line, "x": _round_pt(x), "y": _round_pt(top + LINE_HEIGHT * (k + 0.5) + BASELINE_SHIFT)} for k, line in enumerate(lines)]


def _stack_spans(gaps: list[float], sizes: list[float]) -> list[tuple[float, float]]:
    """통로 · 상자 줄이 번갈아 쌓인 자리 — 짝수는 통로, 홀수는 상자 줄의 (처음, 끝)."""
    spans: list[tuple[float, float]] = []
    at = 0.0
    for n, gap in enumerate(gaps):
        spans.append((at, at + gap))
        at += gap
        if n < len(sizes):
            spans.append((at, at + sizes[n]))
            at += sizes[n]
    return spans


def _remove_repeats(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    return [point for k, point in enumerate(points) if k == 0 or point != points[k - 1]]


def _get_sign(value: float) -> float:
    return 0.0 if abs(value) < 1e-9 else (1.0 if value > 0 else -1.0)


def _round_pt(value: float) -> float:
    return round(value, 2)