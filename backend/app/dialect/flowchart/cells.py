"""칸 배치 — 상자마다 (행, 열). 짜임(상자 차례 · 화살표)만 보고 글은 보지 않으므로 두 언어 · 다시 열기 · PDF가 같은 칸을 쓴다.

자동: 가장 긴 길을 본줄로 한 열에 세우고, 갈래는 그 상자와 같은 행의 옆 열에서 시작해 아래로 잇는다(Word SOP 흐름도의 꼴).
고정: 사람이 정한 칸은 그대로 두고 자리 없는 상자만 앞 상자 아래의 빈 칸에 놓는다. LR은 같은 셈을 행 · 열만 바꿔서.
"""

from collections import defaultdict, deque
from collections.abc import Mapping, Sequence

from app.dialect.flowchart.types import Arrow, Cell, Flowchart

Spot = tuple[int, int]  # (흐름 방향 차례, 옆 줄) — LR이면 마지막에 바꾼다


def place_boxes(chart: Flowchart) -> dict[str, Cell]:
    """모든 상자의 칸(1부터, 빈 행 · 열은 접음)."""
    ids = [box.id for box in chart.boxes]
    if chart.cells:
        spots = {i: _turn_cell(cell, chart.direction) for i, cell in chart.cells.items()}
        spots = _fill_spots(ids, chart.arrows, spots)
    else:
        spots = _arrange_spots(ids, chart.arrows)
    return _pack_cells({i: _turn_cell(spots[i], chart.direction) for i in ids})


def _turn_cell(cell: tuple[int, int], direction: str) -> tuple[int, int]:
    return cell if direction == "TD" else (cell[1], cell[0])


def _pack_cells(cells: Mapping[str, Cell]) -> dict[str, Cell]:
    rows = {row: n for n, row in enumerate(sorted({row for row, _ in cells.values()}), 1)}
    columns = {column: n for n, column in enumerate(sorted({column for _, column in cells.values()}), 1)}
    return {box_id: (rows[row], columns[column]) for box_id, (row, column) in cells.items()}


def _fill_spots(ids: Sequence[str], arrows: Sequence[Arrow], fixed: Mapping[str, Spot]) -> dict[str, Spot]:
    """자리 없는 상자를 적힌 차례로 — 들어오는 화살표의 상자 바로 아래, 없으면 나가는 화살표의 상자 바로 위, 둘 다 없으면 맨 아래.
    그 칸이 차 있으면 같은 줄에서 가까운 빈 칸(오른쪽 먼저). 이미 놓인 상자는 움직이지 않는다."""
    spots = dict(fixed)
    taken = set(spots.values())
    waiting = [i for i in ids if i not in spots]
    while waiting:
        for box_id in waiting:
            before = next((spots[a.source] for a in arrows if a.target == box_id and a.source in spots), None)
            after = next((spots[a.target] for a in arrows if a.source == box_id and a.target in spots), None)
            if before is not None or after is not None:
                layer, lane = (before[0] + 1, before[1]) if before is not None else (after[0] - 1, after[1])
                break
        else:
            box_id = waiting[0]
            layer, lane = max(layer for layer, _ in taken) + 1, min(lane for _, lane in taken)
        spot = next((layer, lane + step) for step in _iter_steps() if (layer, lane + step) not in taken)
        spots[box_id] = spot
        taken.add(spot)
        waiting.remove(box_id)
    return spots


def _iter_steps():
    yield 0
    step = 1
    while True:
        yield step
        yield -step
        step += 1


def find_back_arrows(ids: Sequence[str], arrows: Sequence[Arrow]) -> set[int]:
    """되돌아가는 화살표(arrows의 자리) — 적힌 차례로 깊이 먼저 훑어 아직 끝나지 않은 상자로 가는 것. 자기 자신으로 가는 것도."""
    out: dict[str, list[int]] = defaultdict(list)
    has_in: set[str] = set()
    for n, arrow in enumerate(arrows):
        out[arrow.source].append(n)
        if arrow.source != arrow.target:
            has_in.add(arrow.target)
    state: dict[str, int] = {}  # 1 = 훑는 중, 2 = 끝
    back: set[int] = set()
    for root in [*(i for i in ids if i not in has_in), *ids]:
        if root in state:
            continue
        state[root] = 1
        stack = [(root, iter(out[root]))]
        while stack:
            node, rest = stack[-1]
            n = next(rest, None)
            if n is None:
                state[node] = 2
                stack.pop()
                continue
            target = arrows[n].target
            if state.get(target) == 1:
                back.add(n)
            elif target not in state:
                state[target] = 1
                stack.append((target, iter(out[target])))
    return back


class _Chain:
    def __init__(self, nodes: list[str], parent: str | None, joins: str | None) -> None:
        self.nodes = nodes
        self.parent = parent  # 이 갈래가 나온 상자
        self.joins = joins  # 들어오는 것만 있는 갈래(앞 상자 없음)가 닿는 상자


def _arrange_spots(ids: Sequence[str], arrows: Sequence[Arrow]) -> dict[str, Spot]:
    back = find_back_arrows(ids, arrows)
    nexts: dict[str, list[str]] = {i: [] for i in ids}
    befores: dict[str, list[str]] = {i: [] for i in ids}
    for n, arrow in enumerate(arrows):
        if n not in back and arrow.target not in nexts[arrow.source]:
            nexts[arrow.source].append(arrow.target)
            befores[arrow.target].append(arrow.source)
    order = _sort_topologically(ids, nexts, befores)
    reach = {}  # 그 상자에서 끝까지 가장 긴 길의 상자 수
    for i in reversed(order):
        reach[i] = 1 + max((reach[j] for j in nexts[i]), default=0)

    chains: list[_Chain] = []
    chain_of: dict[str, int] = {}

    def add_chain(first: str, parent: str | None) -> None:
        nodes = [first]
        chain_of[first] = len(chains)
        while True:
            free = [j for j in nexts[nodes[-1]] if j not in chain_of]
            if not free:
                break
            best = max(free, key=lambda j: reach[j])  # 같으면 먼저 적힌 갈래
            nodes.append(best)
            chain_of[best] = len(chains)
        joins = next((j for j in nexts[nodes[-1]] if chain_of[j] != len(chains)), None) if parent is None else None
        chains.append(_Chain(nodes, parent, joins))

    roots = [i for i in ids if not befores[i]]
    roots.sort(key=lambda i: -reach[i])  # 가장 긴 길이 시작하는 상자가 본줄 — 같으면 먼저 적힌 것(sort는 차례를 지킨다)
    for root in roots:
        if root in chain_of:
            continue
        add_chain(root, None)
        queue = deque(chains[-1].nodes)
        while queue:
            node = queue.popleft()
            for j in nexts[node]:
                if j not in chain_of:
                    add_chain(j, node)
                    queue.extend(chains[-1].nodes)
    layers = _find_layers(order, nexts, befores, chains, chain_of)
    return _find_lanes(layers, chains, nexts)


def _sort_topologically(ids: Sequence[str], nexts: Mapping[str, list[str]], befores: Mapping[str, list[str]]) -> list[str]:
    left = {i: len(befores[i]) for i in ids}
    ready = deque(i for i in ids if left[i] == 0)
    order: list[str] = []
    while ready:
        i = ready.popleft()
        order.append(i)
        for j in nexts[i]:
            left[j] -= 1
            if left[j] == 0:
                ready.append(j)
    return order


def _find_layers(
    order: Sequence[str], nexts: Mapping[str, list[str]], befores: Mapping[str, list[str]], chains: Sequence[_Chain], chain_of: Mapping[str, int]
) -> dict[str, int]:
    """앞 상자보다 한 줄 아래 — 갈래의 첫 상자만 나온 상자와 같은 줄(옆으로 나간다, 상자마다 둘까지)."""
    side_heads: set[tuple[str, str]] = set()
    sides_used: dict[str, int] = defaultdict(int)
    for chain in chains:
        if chain.parent is not None and sides_used[chain.parent] < 2:
            sides_used[chain.parent] += 1
            side_heads.add((chain.parent, chain.nodes[0]))
    layers: dict[str, int] = {}
    for i in order:
        layers[i] = max((layers[u] + (0 if (u, i) in side_heads else 1) for u in befores[i]), default=0)
    for chain in chains:  # 앞 상자가 없는 옆 갈래는 닿는 상자 곁으로 내린다 — 맨 위에 두면 화살표가 길어진다
        if chain.joins is None:
            continue
        gap = layers[chain.joins] - layers[chain.nodes[-1]] - (0 if len(chain.nodes) == 1 else 1)
        for node in chain.nodes:
            layers[node] += gap
    return layers


def _find_lanes(layers: Mapping[str, int], chains: Sequence[_Chain], nexts: Mapping[str, list[str]]) -> dict[str, Spot]:
    """갈래마다 옆 줄 하나 — 나온 상자의 오른쪽, 차 있으면 왼쪽, 그다음 더 바깥. 옆으로 나가는 길에 상자가 없어야 한다."""
    spots: dict[str, Spot] = {}
    taken: set[Spot] = set()
    bottom = 0
    for number, chain in enumerate(chains):
        base = chain.parent or chain.joins
        rows = [layers[node] for node in chain.nodes]
        if base is None:
            shift = 0 if number == 0 else bottom + 1 - rows[0]  # 이어지지 않은 덩이는 아래에 따로
            lane = 0
            for node in chain.nodes:
                spots[node] = (layers[node] + shift, lane)
        else:
            base_layer, base_lane = spots[base]
            shift = base_layer - layers[base]
            span = range(min(rows) + shift, max(rows) + shift + 1)
            lane = _find_lane(taken, span, base_layer, base_lane)
            for node in chain.nodes:
                spots[node] = (layers[node] + shift, lane)
            taken.update((layer, lane) for layer in span)  # 갈래의 줄 사이도 비워 둔다 — 잇는 선이 지나간다
        taken.update(spots[node] for node in chain.nodes)
        bottom = max(bottom, *(spots[node][0] for node in chain.nodes))
    return spots


def _find_lane(taken: set[Spot], span: range, base_layer: int, base_lane: int) -> int:
    """곧게 나갈 수 있는 가까운 옆 줄, 없으면(양옆이 막힘) 돌아가더라도 비어 있는 가장 가까운 줄."""
    reach = len({lane for _, lane in taken}) + 1
    for step in range(1, reach + 1):
        for lane in (base_lane + step, base_lane - step):
            if _is_free(taken, span, base_layer, base_lane, lane):
                return lane
    return next(base_lane + step for step in _iter_steps() if step and not any((layer, base_lane + step) in taken for layer in span))


def _is_free(taken: set[Spot], span: range, base_layer: int, base_lane: int, lane: int) -> bool:
    if any((layer, lane) in taken for layer in span):
        return False
    if base_layer not in span:
        return True
    between = range(min(base_lane, lane) + 1, max(base_lane, lane))
    return not any((base_layer, other) in taken for other in between)