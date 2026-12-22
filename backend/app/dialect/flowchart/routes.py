"""화살표 길 — 칸 사이의 통로만 지나는 꺾은선. 칸(짜임)만 보고 정하므로 글이 달라도 같은 길이다.

격자: 세로선 x = 0..2C(짝수 = 열 사이 통로, 홀수 = 열 가운데), 가로선 y = 0..2R(짝수 = 행 사이 통로, 홀수 = 행 가운데).
상자는 (홀수, 홀수)에 앉고 다른 화살표는 그 자리를 지나지 못한다 — 선이 상자를 가로지르는 일이 없다.
"""

import heapq
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from app.dialect.flowchart.types import Arrow, Cell, Direction

Point = tuple[int, int]
N, E, S, W = 0, 1, 2, 3
ARRIVED = 4  # 닿은 상태의 방향 = 방향 + 4 — 자기 자신으로 가는 화살표에서 떠날 때와 닿을 때를 가른다
STEPS = {N: (0, -1), E: (1, 0), S: (0, 1), W: (-1, 0)}
OPPOSITE = {N: S, S: N, E: W, W: E}
# 값은 대략 "10pt에 1" — 서로의 비가 모양을 정한다
STEP_COST = {N: 3, S: 3, E: 7, W: 7}
BEND_COST = 6  # 올리면 덜 꺾이고 멀리 돈다
CROSS_COST = 18  # 올리면 가로지르기보다 돌아간다
SHARE_COST = 4  # 다른 화살표와 같은 통로를 한 칸 나란히 — 차선이 갈라 주므로 작게
MERGE_STEP_COST = 1  # 같은 상자로 가는 화살표가 이미 지나는 칸 — 한 줄로 합류하게 싸게
SHARED_PORT_COST = 40  # 나가는 자리와 들어오는 자리가 같은 변 — 화살촉과 선이 겹친다
SAME_OUT_COST = 50  # 한 변에서 둘이 나감 — 판단의 "예" · "아니오"가 한 선에 붙으면 어느 쪽인지 읽을 수 없어 빈 변이 있으면 늘 갈라지게
OVERLAP_WEIGHT = 4  # 차선 차례를 고를 때 겹침 하나를 가로지름 몇 개로 치나
CONFLICT_COST = 30  # 차선으로도 못 가른 겹침이 난 칸 — 다시 찾을 때 피하게
REROUTES = 4  # 겹침을 풀려고 다시 찾는 횟수 — 가장 적게 겹친 것을 쓴다
MANY_ARROWS = 60  # 이보다 많으면 한 번만 찾는다 — 미리보기가 타자마다 도므로(상자 60 · 화살표 120 무작위 ≈ 1.2초 → 0.4초)
ROUTE_WORK_LIMIT = 110_000  # estimate_route_work가 이보다 크면 그리지 않는다 — 칸을 흩어 놓은 큰 그림이 7~10초 걸렸다. 한 번 찾기에 이 맥에서 1초쯤(4배 올리면 4초), 손으로 그린 계단 60상자(≈10만)는 그려진다
ROUTE_POP_BUDGET = 600_000  # 한 그림 전체(다시 찾기 포함)에서 힙을 꺼내는 횟수 — 어림이 놓친 입력의 실제 일을 끊는다. 이 맥에서 30만/초쯤이라 가장 나쁜 입력도 2초 안에 멈추고, 손으로 그린 계단 60상자(39만)는 여유 있게 든다. 올리면 느린 그림이 미리보기를 오래 잡는다
WORK_MARGIN = 5  # 작업량 어림 — 두 칸 사이를 훑는 통로 줄 수에 더하는 여유(상자 둘레를 도는 길)
WORK_SPREAD = 4  # 같은 어림에서 길이 비용 차이(옆으로 7 · 아래로 3 · 꺾임 · 가로지름)로 훑는 범위가 넓어지는 배수
OUT_COSTS = {"TD": {S: 0, E: 1, W: 2, N: 30}, "LR": {E: 0, S: 1, N: 2, W: 30}}  # 나가는 변
BACK_OUT_COSTS = {"TD": {N: 1, E: 1, W: 2, S: 30}, "LR": {W: 2, N: 1, S: 1, E: 30}}  # 되돌아가는 화살표는 흐름 반대쪽 변도 쓴다
IN_COSTS = {"TD": {N: 0, E: 3, W: 4, S: 30}, "LR": {W: 0, N: 3, S: 4, E: 30}}  # 들어오는 변


@dataclass
class Segment:
    """한 화살표의 곧은 토막 — 가로면 line은 y, 세로면 line은 x. offset은 차선(통로 가운데에서 몇 칸)."""

    arrow: int
    is_horizontal: bool
    line: int
    start: int  # line을 따라간 자리 — 시작 · 끝(차례대로, 거꾸로일 수 있다)
    end: int
    is_fixed: bool  # 상자 변 가운데에 붙은 토막은 옮기지 않는다
    joins: str | None  # 이 토막 다음이 상자로 들어가는 마지막 토막이면 그 상자 — 같은 상자로 가는 것끼리 한 차선을 쓴다
    offset: float = 0.0

    @property
    def low(self) -> int:
        return min(self.start, self.end)

    @property
    def high(self) -> int:
        return max(self.start, self.end)


@dataclass(frozen=True)
class Routes:
    rows: int
    columns: int
    paths: tuple[tuple[Segment, ...], ...]  # 화살표마다
    lanes: Mapping[tuple[bool, int], tuple[float, float]]  # (가로인가, 선) → 차선 offset의 (가장 작은 값, 가장 큰 값)


def estimate_route_work(cells: Mapping[str, Cell], arrows: Sequence[Arrow]) -> int:
    """길 한 번 찾기의 일 크기 — 화살표마다 두 상자 사이를 훑는 칸 수(통로 격자 전체가 상한)를 더한다. 계단처럼 가까운 것끼리 이으면 작고, 흩어 놓은 큰 그림에서 커진다."""
    if not arrows:
        return 0
    rows = max(row for row, _ in cells.values())
    columns = max(column for _, column in cells.values())
    full = (2 * rows + 1) * (2 * columns + 1)
    total = 0
    for arrow in arrows:
        (row1, column1), (row2, column2) = cells[arrow.source], cells[arrow.target]
        total += min(full, (2 * abs(row1 - row2) + WORK_MARGIN) * (2 * abs(column1 - column2) + WORK_MARGIN) * WORK_SPREAD)
    return total


def find_routes(cells: Mapping[str, Cell], arrows: Sequence[Arrow], direction: Direction) -> Routes:
    rows = max(row for row, _ in cells.values())
    columns = max(column for _, column in cells.values())
    router = _Router(rows, columns, {box_id: (2 * column - 1, 2 * row - 1) for box_id, (row, column) in cells.items()}, arrows, direction)
    best: tuple[int, Routes] | None = None
    passes = min(REROUTES if len(arrows) <= MANY_ARROWS else 1, max(1, ROUTE_WORK_LIMIT // max(1, estimate_route_work(cells, arrows))))  # 일이 크면 겹침을 풀려는 다시 찾기를 줄인다
    for _ in range(passes):
        segments = tuple(tuple(_split_path(n, path, arrows[n].target)) for n, path in enumerate(router.find_paths()))
        lanes = _assign_lanes([segment for path in segments for segment in path])
        conflicts = _find_conflicts([segment for path in segments for segment in path], arrows)
        if best is None or len(conflicts) < best[0]:
            best = len(conflicts), Routes(rows, columns, segments, lanes)
        if not conflicts:
            break
        router.avoid(conflicts)
    assert best is not None
    return best[1]


class _Router:
    def __init__(self, rows: int, columns: int, spots: Mapping[str, Point], arrows: Sequence[Arrow], direction: Direction) -> None:
        self.width, self.height = 2 * columns, 2 * rows
        self.spots = spots
        self.boxes = set(spots.values())
        self.arrows = arrows
        self.direction = direction
        self.in_costs = IN_COSTS[direction]
        self.used: dict[tuple[bool, int, int], list[int]] = defaultdict(list)  # (가로인가, x, y)에서 오른쪽 · 아래로 한 칸
        self.passes: dict[Point, list[tuple[int, bool]]] = defaultdict(list)  # 그 자리를 곧게 지나는 화살표와 가로인지
        self.outs: dict[tuple[str, int], int] = defaultdict(int)
        self.ins: dict[tuple[str, int], int] = defaultdict(int)
        self.avoided: dict[tuple[int, bool, int, int], int] = defaultdict(int)
        self.pops = 0  # 한 그림 전체(다시 찾기 포함)에서 힙에서 꺼낸 횟수 — 어림(estimate_route_work)이 놓친 되풀이 · 자기 화살표의 실제 일을 센다

    def avoid(self, conflicts: Sequence[tuple[int, bool, int, int, int]]) -> None:
        """겹친 화살표마다 그 칸을 비싸게 하고 처음부터 다시 찾게 비운다."""
        for n, horizontal, line, low, high in conflicts:
            for place in range(low, high):
                self.avoided[(n, horizontal, *((place, line) if horizontal else (line, place)))] += CONFLICT_COST
        for used in (self.used, self.passes, self.outs, self.ins):
            used.clear()

    def find_paths(self) -> list[list[Point]]:
        paths: list[list[Point]] = [[] for _ in self.arrows]
        for n in sorted(range(len(self.arrows)), key=self._get_rank):
            paths[n] = self._find_path(n)
            self._record_path(n, paths[n])
        return paths

    def _get_rank(self, n: int) -> tuple[int, int, int]:
        """가까운 것부터, 되돌아가는 것은 나중에 — 짧은 본줄이 곧은 길을 먼저 갖는다."""
        (x1, y1), (x2, y2) = self.spots[self.arrows[n].source], self.spots[self.arrows[n].target]
        return (int(self._is_going_back(n)), abs(x1 - x2) + abs(y1 - y2), n)

    def _is_going_back(self, n: int) -> bool:
        axis = 1 if self.direction == "TD" else 0
        return self.spots[self.arrows[n].target][axis] < self.spots[self.arrows[n].source][axis]

    def _find_path(self, n: int) -> list[Point]:
        arrow = self.arrows[n]
        start, goal = self.spots[arrow.source], self.spots[arrow.target]
        heap: list[tuple[int, int, Point, int]] = []
        best: dict[tuple[Point, int], int] = {}
        came: dict[tuple[Point, int], tuple[Point, int] | None] = {}
        count = 0
        axis = 1 if self.direction == "TD" else 0
        for way, cost in (BACK_OUT_COSTS if goal[axis] <= start[axis] else OUT_COSTS)[self.direction].items():
            cost += SAME_OUT_COST * self.outs[(arrow.source, way)] + SHARED_PORT_COST * bool(self.ins[(arrow.source, way)])
            heapq.heappush(heap, (cost, count, start, way))
            best[(start, way)] = cost
            came[(start, way)] = None
            count += 1
        while heap:
            cost, _, point, way = heapq.heappop(heap)
            self.pops += 1
            if self.pops > ROUTE_POP_BUDGET:
                raise ValueError("route search is over the work budget")
            if cost > best[(point, way)]:
                continue
            if way >= ARRIVED:
                return self._trace_path(came, (point, way))
            for turn in (N, E, S, W):
                if turn == OPPOSITE[way] or (point == start and turn != way):
                    continue
                spot = (point[0] + STEPS[turn][0], point[1] + STEPS[turn][1])
                if not (0 <= spot[0] <= self.width and 0 <= spot[1] <= self.height) or (spot in self.boxes and spot != goal):
                    continue
                total = cost + self._get_step_cost(n, point, turn, way)
                if spot == goal:
                    side = OPPOSITE[turn]
                    is_same_side = spot == start and side == find_exit_way(came, (point, way))
                    total += self.in_costs[side] + SHARED_PORT_COST * (self.outs[(arrow.target, side)] + is_same_side)
                    turn += ARRIVED
                if total < best.get((spot, turn), 1 << 30):
                    best[(spot, turn)] = total
                    came[(spot, turn)] = (point, way)
                    count += 1
                    heapq.heappush(heap, (total, count, spot, turn))
        raise ValueError("no route")  # 바깥 통로가 늘 이어져 있어 오지 않는다

    def _get_step_cost(self, n: int, point: Point, turn: int, way: int) -> int:
        cost = BEND_COST if turn != way else 0
        horizontal = turn in (E, W)
        x, y = point
        key = (horizontal, x - (turn == W), y - (turn == N))
        cost += self.avoided.get((n, *key), 0)
        others = [self.arrows[m].target == self.arrows[n].target for m in self.used[key]]
        cost += MERGE_STEP_COST if others and all(others) else STEP_COST[turn] + SHARE_COST * others.count(False)
        if turn == way:
            cost += sum(CROSS_COST for m, other in self.passes[point] if other != horizontal and self.arrows[m].target != self.arrows[n].target)
        return cost

    def _trace_path(self, came: Mapping[tuple[Point, int], tuple[Point, int] | None], state: tuple[Point, int] | None) -> list[Point]:
        path: list[Point] = []
        while state is not None:
            path.append(state[0])
            state = came[state]
        path.reverse()
        return path

    def _record_path(self, n: int, path: Sequence[Point]) -> None:
        arrow = self.arrows[n]
        ways = [_find_way(a, b) for a, b in zip(path, path[1:], strict=False)]
        self.outs[(arrow.source, ways[0])] += 1
        self.ins[(arrow.target, OPPOSITE[ways[-1]])] += 1
        for (x, y), way in zip(path, ways, strict=False):
            self.used[(way in (E, W), x - (way == W), y - (way == N))].append(n)
        for point, before, after in zip(path[1:], ways, ways[1:], strict=False):
            if before == after:
                self.passes[point].append((n, before in (E, W)))


def find_exit_way(came: Mapping[tuple[Point, int], tuple[Point, int] | None], state: tuple[Point, int]) -> int:
    """이 길이 상자를 떠난 변 — 자기 자신으로 가는 화살표가 같은 변으로 돌아오지 않게."""
    while (before := came[state]) is not None:
        state = before
    return state[1]


def _find_way(a: Point, b: Point) -> int:
    if a[0] == b[0]:
        return S if b[1] > a[1] else N
    return E if b[0] > a[0] else W


def _split_path(n: int, path: Sequence[Point], target: str) -> list[Segment]:
    corners = [path[0]]
    for before, point, after in zip(path, path[1:], path[2:], strict=False):
        if _find_way(before, point) != _find_way(point, after):
            corners.append(point)
    corners.append(path[-1])
    segments: list[Segment] = []
    for k, (a, b) in enumerate(zip(corners, corners[1:], strict=False)):
        horizontal = a[1] == b[1]
        line, start, end = (a[1], a[0], b[0]) if horizontal else (a[0], a[1], b[1])
        is_end = k in (0, len(corners) - 2)
        segments.append(Segment(n, horizontal, line, start, end, is_end, target if k == len(corners) - 3 else None))
    return segments


def _assign_lanes(segments: Sequence[Segment]) -> dict[tuple[bool, int], tuple[float, float]]:
    """통로마다 겹치는 토막을 차선으로 — 이웃 토막이 뻗는 쪽을 보고 가로지름이 가장 적은 차례를 고른다."""
    ends = _find_end_sides(segments)
    by_line: dict[tuple[bool, int], list[Segment]] = defaultdict(list)
    for segment in segments:
        by_line[(segment.is_horizontal, segment.line)].append(segment)
    lanes: dict[tuple[bool, int], tuple[float, float]] = {}
    for key, group in by_line.items():
        for cluster in _find_clusters(group):
            _order_cluster(cluster, ends)
        offsets = [segment.offset for segment in group]
        lanes[key] = (min(offsets), max(offsets))
    return lanes


def _find_conflicts(segments: Sequence[Segment], arrows: Sequence[Arrow]) -> list[tuple[int, bool, int, int, int]]:
    """차선을 나눈 뒤에도 한 줄 위에 겹친 토막 — 뒤에 적힌 화살표가 비킨다. 같은 상자로 합류하는 것 · 같은 상자에서 갈라지는 첫 토막은 겹쳐도 된다."""
    spans = _find_fine_spans(segments)
    by_place: dict[tuple[bool, int, float], list[Segment]] = defaultdict(list)
    for segment in segments:
        by_place[(segment.is_horizontal, segment.line, segment.offset)].append(segment)
    conflicts: list[tuple[int, bool, int, int, int]] = []
    for (horizontal, line, _), group in by_place.items():
        for i, a in enumerate(group):
            for b in group[i + 1 :]:
                (low_a, high_a), (low_b, high_b) = spans[id(a)], spans[id(b)]
                if max(low_a, low_b) >= min(high_a, high_b) or arrows[a.arrow].target == arrows[b.arrow].target:
                    continue
                if arrows[a.arrow].source == arrows[b.arrow].source and a.is_fixed and b.is_fixed and a.start == b.start:
                    continue
                later = a if a.arrow > b.arrow else b
                conflicts.append((later.arrow, horizontal, line, later.low, later.high))
    return conflicts


def _find_fine_spans(segments: Sequence[Segment]) -> dict[int, tuple[float, float]]:
    """토막의 양 끝을 이웃 토막의 차선까지 넣어 — 통로 가운데에서 닿기만 하는 둘이 차선 때문에 겹치는지 보려고."""
    spans: dict[int, tuple[float, float]] = {}
    for before, segment, after in zip([None, *segments], segments, [*segments[1:], None], strict=False):
        start = segment.start + (before.offset * 0.01 if before is not None and before.arrow == segment.arrow else 0)
        end = segment.end + (after.offset * 0.01 if after is not None and after.arrow == segment.arrow else 0)
        spans[id(segment)] = (min(start, end), max(start, end))
    return spans


def _find_end_sides(segments: Sequence[Segment]) -> dict[int, tuple[int, int]]:
    """토막의 시작 · 끝에서 이웃 토막이 뻗는 쪽(-1 = 위 · 왼쪽, 1 = 아래 · 오른쪽, 0 = 상자)."""
    sides: dict[int, tuple[int, int]] = {}
    for before, segment, after in zip([None, *segments], segments, [*segments[1:], None], strict=False):
        first = _get_sign(before.start - before.end) if before is not None and before.arrow == segment.arrow else 0
        last = _get_sign(after.end - after.start) if after is not None and after.arrow == segment.arrow else 0
        sides[id(segment)] = (first, last)
    return sides


def _get_sign(value: int) -> int:
    return (value > 0) - (value < 0)


def _find_clusters(group: Sequence[Segment]) -> list[list[Segment]]:
    """줄을 따라 닿거나 겹치는 토막끼리 한 묶음."""
    clusters: list[list[Segment]] = []
    high = -1
    for segment in sorted(group, key=lambda s: (s.low, s.high, s.arrow)):
        if clusters and segment.low <= high:
            clusters[-1].append(segment)
        else:
            clusters.append([segment])
            high = -1
        high = max(high, segment.high)
    return clusters


def _order_cluster(cluster: Sequence[Segment], ends: Mapping[int, tuple[int, int]]) -> None:
    nets: dict[object, list[Segment]] = {}
    for segment in cluster:
        key = "fixed" if segment.is_fixed else (segment.joins or segment.arrow, segment.joins is not None)
        nets.setdefault(key, []).append(segment)
    if len(nets) == 1:
        return
    order = sorted(nets.values(), key=lambda net: (min(s.low for s in net), net[0].arrow))
    for _ in order:  # 이웃 자리바꿈 — 선호가 돌고 도는 묶음(a<b<c<a)이 있어 횟수를 묶음 수로 막는다
        for i in range(len(order) - 1):
            if _count_crossings(order[i + 1], order[i], ends) < _count_crossings(order[i], order[i + 1], ends):
                order[i], order[i + 1] = order[i + 1], order[i]
    levels: list[int] = []
    for i, net in enumerate(order):
        levels.append(max((levels[j] + 1 for j in range(i) if _has_overlap(order[j], net)), default=0))
    base = next((levels[i] for i, net in enumerate(order) if net[0].is_fixed), None)
    middle = base if base is not None else max(levels) / 2
    for level, net in zip(levels, order, strict=True):
        for segment in net:
            segment.offset = level - middle


def _has_overlap(a: Sequence[Segment], b: Sequence[Segment]) -> bool:
    return any(s.low <= t.high and t.low <= s.high for s in a for t in b)


def _count_crossings(first: Sequence[Segment], second: Sequence[Segment], ends: Mapping[int, tuple[int, int]]) -> int:
    """first가 위(왼쪽) 차선일 때 가로지르는 수 — 위 차선에서 아래로 뻗는 끝과 아래 차선에서 위로 뻗는 끝이 상대 토막에 닿으면."""
    count = 0
    for net, other, way in ((first, second, 1), (second, first, -1)):
        for segment in net:
            for place, side in zip((segment.start, segment.end), ends[id(segment)], strict=True):
                if side == way:
                    # 홀수 자리(행 · 열 가운데)에서 둘 다 끝나면 이웃 토막이 같은 줄 위에 겹친다 — 가로지름보다 나쁘다
                    count += sum(OVERLAP_WEIGHT if place % 2 == 1 and place in (t.low, t.high) else 1 for t in other if t.low <= place <= t.high)
    return count