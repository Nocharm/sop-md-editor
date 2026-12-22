"""도형 흐름도 → 흐름도 초안 — Word 도형(상자 · 연결선 · 글상자)을 4단계의 Flowchart로 옮긴다(5단계 W4, 계획 D63).

순수 — stdlib · app.word · app.dialect만. 늘 초안이다: 선이 도형에 붙어 있지 않으면 끝점에서 가까운 도형으로 짐작하고, 짐작한 것(선 · 글상자의 자리)은 이름까지
FlowDraft가 적는다(보고 flow_draft의 글). 틀린 화살표나 바뀐 글이 조용히 들어가지 않는 것이 원칙이다 — 애매하면 선을 만들지 않고(못 이은 선으로 센다)
글은 rest로 돌려줘 원문에 글로 남긴다. 흐름도로 보기 어려운 그림(상자 셋 미만 · 선 없음 · 한도 초과 · 절반 넘게 못 이음 · 사진이 든 그림)은 None이고
부르는 쪽이 지금처럼 도형 자리와 글로 둔다. 상자 글은 W2의 읽기(첨자 · 기호 · 각주 · 줄바꿈)로 읽어야 해서 부르는 쪽이 읽는 함수를 준다.
"""

import math
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from statistics import median

from app.dialect.flowchart.labels import clean_label_part
from app.dialect.flowchart.mermaid import format_flowchart
from app.dialect.flowchart.types import MAX_ARROWS, MAX_BOXES, MAX_LABEL_CHARS, Arrow, Box, BoxKind, Cell, Direction, Flowchart
from app.dialect.flowchart.view import read_flowchart_block
from app.word.text import Finding, Piece, read_plain
from app.word.types import Shape, ShapeDrawing, get_shape_text

ReadShape = Callable[[Shape], tuple[list[list[Piece]], list[Finding]]]  # 도형 안 글의 줄들 · 그 까닭 — W2의 읽기(blocks.py)

DECISION = frozenset({"flowChartDecision", "diamond"})
TERMINAL = frozenset({"flowChartTerminator", "roundRect", "ellipse", "flowChartAlternateProcess", "round2SameRect", "flowChartConnector"})
LINE_PREFIXES = ("straightConnector", "bentConnector", "curvedConnector")  # 순서도 연결 기호(flowChartConnector, 원 "A")는 선이 아니다
NOT_HEADS = frozenset({"", "none", "oval"})  # 점 끝은 화살촉이 아니다
SNAP = 0.12  # 촉이 있거나 도형이 붙은 선의 끝이 도형에서 그림 대각선의 이 비율 안이면 그 도형으로 짐작한다 — 키우면 먼 도형까지 이으니 틀린 선이 는다
TOUCH = SNAP / 6  # 촉도 붙은 도형도 없는 선은 상자에 실제로 닿을 때(이 비율 안)만 이 선으로 본다 — 도형 사이의 구분선 · 밑줄이 화살표가 되지 않게
LABEL_NEAR = 0.6  # 선 위 글상자가 선 시작 · 가운데에서 SNAP 거리의 이 배 안이어야 그 선의 글이다 — 넓히면 예/아니오가 이웃 화살표로 밀린다
AMBIGUOUS = 1.3  # 가장 가까운 선 다음으로 가까운 선이 이 배 안이면 어느 선의 글인지 가릴 수 없어 글로 돌려준다 — 틀린 화살표 글보다 글이 낫다
DECISION_FIRST = 1.5  # 판단에서 나가는 선이 가장 가까운 선보다 이 배까지 멀어도 먼저 고른다("예" · "아니오"는 판단의 출구 곁에 있다)
MIN_BOXES = 3  # 상자 둘은 흐름도가 아니라 그림 속 표시일 때가 많다
ROW_TOLERANCE = 0.5  # 가운데 높이가 상자 높이 중앙값의 이 비율 안이면 한 행, 폭도 같게 한 열 — 부딪치면 반씩 줄여 다시 센다(MAX_SPLITS번)
MAX_SPLITS = 3
PANEL_INSIDE = 2  # 붙은 선 없는 도형이 다른 상자의 가운데를 이만큼 품으면 바탕판(부서 틀 · 바깥 틀)이다
NAME_CHARS = 14  # 보고에 적는 상자 이름의 길이 — 넘으면 줄임표
YES_WORDS = frozenset({"예", "yes", "y", "ok", "적합", "합격", "있음", "pass"})
NO_WORDS = frozenset({"아니오", "아니요", "no", "n", "부적합", "불합격", "없음", "fail"})
MATCH_MIN = 1.0  # match_flow_boxes에서 짝으로 받을 최소 점수

_SPACE_RE = re.compile(r"[^\S\n]+")


@dataclass(frozen=True)
class FlowDraft:
    """도형 그림 하나에서 읽은 흐름도 초안 — 센 것과 짐작한 것은 보고(flow_draft · flow_guessed · flow_loose)로 간다."""

    chart: Flowchart
    rest: tuple[str, ...]  # 흐름도에 넣지 못한 도형 글(자리를 못 정한 글상자 · 바탕판 이름) — 부르는 쪽이 원문에 글로 둔다
    guesses: tuple[str, ...]  # 짐작한 것의 이름 — "시료 채취 → 시험"(선), "예: 합격? → 출고"(글상자 자리)
    loose: int  # 도형을 찾지 못해 이은 선으로 만들지 못한 선 · 못 읽는 화살표 도형
    findings: tuple[Finding, ...] = ()  # 도형 글을 읽다 생긴 까닭(첨자 · 기호 · 각주 …) — 흐름도 블록에 단다
    inner: tuple[Piece, ...] = ()  # 도형 글 속 그림 · 아이콘 — 부르는 쪽이 그림으로 꺼낸다

    @property
    def guessed(self) -> int:
        return len(self.guesses)

    def list_findings(self) -> list[Finding]:
        """흐름도 블록에 달 까닭 — 도형 글의 것, 초안이라는 것, 짐작한 선 · 글의 이름(길면 audit가 줄인다), 못 이은 선의 수."""
        found = [*self.findings, Finding("flow_draft")]
        if self.guesses:
            found.append(Finding("flow_guessed", " / ".join(self.guesses), len(self.guesses)))
        if self.loose:
            found.append(Finding("flow_loose", "", self.loose))
        return found

    def get_stats(self) -> tuple[int, int, int, int]:
        """(상자, 화살표, 짐작, 못 이음) — 글 없는 수라 counts로 간다."""
        return len(self.chart.boxes), len(self.chart.arrows), self.guessed, self.loose


@dataclass
class _Edge:
    source: int
    target: int
    start: tuple[float, float]
    middle: tuple[float, float]
    text: str = ""
    is_guessed: bool = False


@dataclass
class _Info:
    text: str
    inner: tuple[Piece, ...]
    findings: tuple[Finding, ...]


class _Texts:
    """도형 글을 한 번만 읽는다 — 읽는 함수는 부르는 쪽(W2)의 것이다."""

    def __init__(self, read_shape: ReadShape | None) -> None:
        self.read_shape = read_shape or _read_plain_shape
        self._cache: dict[int, _Info] = {}
        self._used: dict[int, Shape] = {}

    def get(self, shape: Shape) -> _Info:
        found = self._cache.get(id(shape))
        if found is None:
            lines, findings = self.read_shape(shape)
            text = _clean_text("\n".join(read_plain(line) for line in lines))
            inner = tuple(piece for line in lines for piece in line if piece.kind != "text")
            found = self._cache[id(shape)] = _Info(text, inner, tuple(findings))
        self._used[id(shape)] = shape
        return found

    def list_used(self) -> list[_Info]:
        return [self._cache[key] for key in self._used]


def _read_plain_shape(shape: Shape) -> tuple[list[list[Piece]], list[Finding]]:
    text = get_shape_text(shape)
    return ([[Piece("text", line)] for line in text.split("\n")] if text else []), []


def find_flows(drawings: Sequence[ShapeDrawing], read_shape: ReadShape | None = None) -> list["FlowDraft | list[ShapeDrawing]"]:
    """한 자리의 도형 그림들 → 차례대로 흐름도 초안 또는 그대로 둘 그림 묶음. 낱개로 띄운 도형들(그림마다 도형 하나)은 한 그림으로 보고 붙은 도형 id로만 잇는다."""
    out: list[FlowDraft | list[ShapeDrawing]] = []
    plain: list[ShapeDrawing] = []
    for unit in _split_units(drawings):
        draft = read_flow(unit if len(unit) > 1 else unit[0], read_shape)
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


def read_flow(drawing: ShapeDrawing | Sequence[ShapeDrawing], read_shape: ReadShape | None = None) -> FlowDraft | None:
    """도형 그림 하나(또는 낱개 도형 그림들) → 흐름도 초안, 흐름도로 보기 어려우면 None. 낱개 도형은 자리를 읽지 못해 붙은 도형 id만 믿는다."""
    texts = _Texts(read_shape)
    if isinstance(drawing, ShapeDrawing):
        return _read_shapes(drawing.shapes, drawing.width, drawing.height, texts, is_placed=True)
    shapes = tuple(shape for part in drawing for shape in part.shapes)
    return _read_shapes(shapes, max(part.width for part in drawing), max(part.height for part in drawing), texts, is_placed=False)


def _split_units(drawings: Sequence[ShapeDrawing]) -> list[list[ShapeDrawing]]:
    """연달아 오는 도형 하나짜리 그림들은 한 덩이, 나머지는 그림마다 한 덩이."""
    units: list[list[ShapeDrawing]] = []
    for drawing in drawings:
        if len(drawing.shapes) == 1 and units and all(len(part.shapes) == 1 for part in units[-1]):
            units[-1].append(drawing)
        else:
            units.append([drawing])
    return units


def _read_shapes(shapes: Sequence[Shape], width: int, height: int, texts: _Texts, *, is_placed: bool) -> FlowDraft | None:
    if any(shape.geom == "pic" or shape.geom.startswith("unknown:") for shape in shapes):
        return None  # 사진 · 차트 위의 표시는 흐름도가 아니다(그림은 그림으로, 도형은 marks_on_picture_lost로)
    lines = [shape for shape in shapes if _is_line(shape)]
    others = [shape for shape in shapes if not _is_line(shape)]
    glued = {end for line in lines for end in (line.start_id, line.end_id) if end}
    is_label = [bool(texts.get(shape).text) and not shape.has_line and shape.shape_id not in glued and shape.geom not in DECISION and not shape.geom.startswith("flowChart") for shape in others]
    labels = [shape for shape, flag in zip(others, is_label, strict=True) if flag]
    cands = [shape for shape, flag in zip(others, is_label, strict=True) if not flag and (texts.get(shape).text or shape.geom in DECISION | TERMINAL or shape.shape_id in glued)]
    lost_marks = [shape for shape, flag in zip(others, is_label, strict=True) if not flag and shape not in cands and not texts.get(shape).text and _is_unreadable_mark(shape)]
    rest: list[str] = []
    nodes = []
    for shape in cands:
        if is_placed and _is_panel(shape, cands, glued):  # 부서 틀 · 바깥 틀 — 상자가 아니다. 이름이 있으면 글로 남긴다
            if texts.get(shape).text:
                rest.append(texts.get(shape).text)
            continue
        nodes.append(shape)
    if len(nodes) < MIN_BOXES or not lines or len(nodes) > MAX_BOXES:
        return None
    node_texts = [texts.get(node).text for node in nodes]
    guesses: list[str] = []
    for label in list(labels):  # 글 없는 도형 위에 얹은 글상자는 그 도형의 글(마름모 안쪽 글 자리가 좁아 흔한 꼴)
        owner = _find_holder(label, nodes, node_texts) if is_placed else None
        if owner is not None:
            node_texts[owner] = texts.get(label).text
            guesses.append(texts.get(label).text)
            labels.remove(label)
    if any(len(text) > MAX_LABEL_CHARS for text in node_texts):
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
    strays: list[_Edge] = []
    loose = len(lost_marks)
    for line in lines:
        found = _read_edges(line, nodes, by_id, reach, is_placed=is_placed)
        text = texts.get(line).text  # 선에 글이 든 도형도 있다 — 그 선의 글로
        if not found:
            loose += 1
            rest.extend([text] if text else [])
            start, end = _read_ends(line)
            strays.append(_Edge(-1, -1, start, ((start[0] + end[0]) / 2, (start[1] + end[1]) / 2)))
            continue
        for edge in found:
            edge.text = text
            if edge.is_guessed:
                guesses.append(_name_edge(edge, node_texts, names))
        edges.extend(found)
    if not edges or loose * 2 > len(lines) + len(lost_marks) or len(edges) > MAX_ARROWS:
        return None
    rest += _put_labels(edges, strays, labels, nodes, node_texts, names, texts, reach, guesses, is_placed=is_placed)
    chart = Flowchart(
        _pick_direction(edges, nodes),
        tuple(Box(names[index], _pick_kind(nodes[index]), node_texts[index]) for index in order),
        tuple(Arrow(names[edge.source], names[edge.target], edge.text) for edge in edges),
        {names[index]: (cells[index][0] + 1, cells[index][1] + 1) for index in range(len(nodes))} if cells is not None else {},
    )
    infos = texts.list_used()
    draft = FlowDraft(chart, tuple(rest), tuple(guesses), loose, tuple(f for info in infos for f in info.findings), tuple(p for info in infos for p in info.inner))
    return _check_draft(draft)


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
    return shape.geom == "line" or shape.geom.startswith(LINE_PREFIXES)


def _is_unreadable_mark(shape: Shape) -> bool:
    """글 없는 블록 화살표(downArrow …)와 자유형 — 선인지 꾸밈인지 모른다. 이은 선으로 읽지 못하니 못 이은 선으로 센다."""
    return shape.geom == "custGeom" or shape.geom.endswith("Arrow") or "Arrow" in shape.geom and not shape.geom.startswith("flowChart")


def _is_panel(shape: Shape, cands: Sequence[Shape], glued: set[str]) -> bool:
    if shape.shape_id in glued or shape.geom in DECISION:
        return False
    inside = sum(
        shape.x <= _center(other)[0] <= shape.x + shape.w and shape.y <= _center(other)[1] <= shape.y + shape.h
        for other in cands
        if other is not shape and other.w * other.h < shape.w * shape.h
    )
    return inside >= PANEL_INSIDE


def _find_holder(label: Shape, nodes: Sequence[Shape], node_texts: Sequence[str]) -> int | None:
    """글상자의 가운데를 품은 글 없는 상자 가운데 가장 작은 것."""
    cx, cy = _center(label)
    holders = [(node.w * node.h, i) for i, node in enumerate(nodes) if not node_texts[i] and node.x <= cx <= node.x + node.w and node.y <= cy <= node.y + node.h]
    return min(holders)[1] if holders else None


def _name_edge(edge: _Edge, node_texts: Sequence[str], names: dict[int, str]) -> str:
    """보고에 적는 선 이름 — 상자 글의 첫 줄(없으면 상자 id)."""
    return f"{_name_node(edge.source, node_texts, names)} → {_name_node(edge.target, node_texts, names)}"


def _name_node(index: int, node_texts: Sequence[str], names: dict[int, str]) -> str:
    first = next((line.strip() for line in node_texts[index].split("\n") if line.strip()), "")
    return names[index] if not first else first if len(first) <= NAME_CHARS else first[: NAME_CHARS - 1] + "…"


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
    """reach 안에서 가장 가까운 상자 — 같은 거리(겹친 도형)면 작은 것."""
    gaps = [(math.hypot(max(n.x - point[0], 0, point[0] - n.x - n.w), max(n.y - point[1], 0, point[1] - n.y - n.h)), n.w * n.h, i) for i, n in enumerate(nodes)]
    found = min((gap for gap in gaps if gap[0] < reach), default=None)
    return found[2] if found is not None else None


def _read_edges(line: Shape, nodes: Sequence[Shape], by_id: dict[str, int], reach: float, *, is_placed: bool) -> list[_Edge]:
    """선 하나 → 화살표(양쪽 촉이면 둘, 이을 수 없으면 없음)."""
    start, end = _read_ends(line)
    source = by_id.get(line.start_id) if line.start_id else None
    target = by_id.get(line.end_id) if line.end_id else None
    is_guessed = source is None or target is None
    has_head, has_tail = line.head_end not in NOT_HEADS, line.tail_end not in NOT_HEADS
    if is_placed:
        near = reach if has_head or has_tail or line.start_id or line.end_id else reach * TOUCH / SNAP
        source = _find_nearest(start, nodes, near) if source is None else source
        target = _find_nearest(end, nodes, near) if target is None else target
    if source is None or target is None or source == target:
        return []
    middle = ((start[0] + end[0]) / 2, (start[1] + end[1]) / 2)
    if has_head and has_tail:  # 양쪽 촉 — 오가는 화살표 둘
        return [_Edge(source, target, start, middle, is_guessed=is_guessed), _Edge(target, source, end, middle, is_guessed=is_guessed)]
    if has_head:
        return [_Edge(target, source, end, middle, is_guessed=is_guessed)]
    if not has_tail:
        is_guessed = True  # 화살촉 없는 선 — 선을 그린 방향이 아니라 두 상자의 자리로, 위 → 아래(같은 높이면 왼 → 오른)로 본다
        if is_placed and _is_before(nodes[target], nodes[source]):
            return [_Edge(target, source, end, middle, is_guessed=True)]
    return [_Edge(source, target, start, middle, is_guessed=is_guessed)]


def _is_before(one: Shape, other: Shape) -> bool:
    """one이 other보다 앞(위, 같은 높이면 왼쪽)인가 — 가운데 높이 차가 낮은 쪽 상자 높이의 반 안이면 같은 높이."""
    (one_x, one_y), (other_x, other_y) = _center(one), _center(other)
    if abs(one_y - other_y) > min(one.h, other.h) * ROW_TOLERANCE:
        return one_y < other_y
    return one_x < other_x


def _put_labels(
    edges: list[_Edge],
    strays: list[_Edge],
    labels: Sequence[Shape],
    nodes: Sequence[Shape],
    node_texts: Sequence[str],
    names: dict[int, str],
    texts: _Texts,
    reach: float,
    guesses: list[str],
    *,
    is_placed: bool,
) -> list[str]:
    """테두리 없는 글상자를 가장 가까운 선의 글로 — 가까운 짝부터, 판단에서 나가는 쪽 먼저. 가장 가까운 것이 못 이은 선이거나 이미 다른 글이 가져갔으면
    다음으로 가까운 선에 넘기지 않고 글로 돌려준다(예/아니오가 이웃 화살표로 밀리면 뜻이 바뀐다)."""
    texts_of = [texts.get(label).text for label in labels]
    if not is_placed:
        return texts_of
    picks: list[tuple[float, int, _Edge]] = []
    for order, label in enumerate(labels):
        center = _center(label)
        found = sorted(((min(math.dist(center, edge.start), math.dist(center, edge.middle)), n, edge) for n, edge in enumerate([*edges, *strays])), key=lambda item: item[:2])
        far, _, owner = found[0]
        first = [(gap, n, edge) for gap, n, edge in found if edge.source >= 0 and nodes[edge.source].geom in DECISION and gap <= far * DECISION_FIRST]
        if first:
            far, _, owner = first[0]
        owner_is_decision = owner.source >= 0 and nodes[owner.source].geom in DECISION
        rivals = [  # 판단에서 나가는 선을 먼저 고른 것은 그 안에서만 겨룬다 — 같은 종류의 선이 비슷하게 가까울 때만 가릴 수 없다
            gap for gap, _, edge in found if edge is not owner and gap <= far * AMBIGUOUS and (edge.source >= 0 and nodes[edge.source].geom in DECISION) == owner_is_decision
        ]
        picks.append((far if not rivals else math.inf, order, owner))
    placed: set[int] = set()
    for far, order, owner in sorted(picks, key=lambda item: item[:2]):
        if far <= reach * LABEL_NEAR and owner.source >= 0 and not owner.text:
            owner.text = texts_of[order]
            placed.add(order)
            guesses.append(f"{texts_of[order]}: {_name_edge(owner, node_texts, names)}")
    return [text for order, text in enumerate(texts_of) if order not in placed]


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


# --- 두 언어 흐름도의 상자 id 맞추기 ---


def match_flow_boxes(ko: Flowchart, en: Flowchart) -> Flowchart:
    """영어 흐름도의 상자 id를 한국어 흐름도의 같은 상자 id로 맞춘 흐름도 — 짝 검사는 상자를 id로 견주므로 두 언어의 같은 상자가 같은 id여야 한다.

    같은 종류만 짝이 되고, 점수는 같은 칸 · 이미 짝이 된 상자와의 이웃(앞뒤 화살표) · 예/Yes · 아니오/No 갈래로 매긴다. 점수가 높은 짝부터 놓고 그 이웃으로 번져 나가므로
    영어에 상자가 하나 모자라도 뒤가 한 칸씩 밀리지 않는다. 짝이 없는 상자는 한국어 id와 겹치지 않는 새 id를 받는다.
    """
    pairs: dict[str, str] = {}  # 영어 id → 한국어 id
    taken: set[str] = set()
    ranks = ({box.id: i for i, box in enumerate(ko.boxes)}, {box.id: i for i, box in enumerate(en.boxes)})  # 자리 줄이 없을 때의 읽는 차례
    while True:
        best: tuple[float, str, str] | None = None
        for e_box in en.boxes:
            if e_box.id in pairs:
                continue
            for k_box in ko.boxes:
                if k_box.id in taken or k_box.kind != e_box.kind:
                    continue
                score = _score_pair(ko, en, k_box.id, e_box.id, pairs) + max(0.0, 1.5 - 0.3 * abs(ranks[0][k_box.id] - ranks[1][e_box.id]))
                if score >= MATCH_MIN and (best is None or score > best[0]):
                    best = (score, k_box.id, e_box.id)
        if best is None:
            break
        pairs[best[2]] = best[1]
        taken.add(best[1])
    used = {box.id for box in ko.boxes}
    renamed: dict[str, str] = {}
    for number, box in enumerate(en.boxes, 1):
        if box.id in pairs:
            renamed[box.id] = pairs[box.id]
            continue
        fresh = f"x{number}"
        while fresh in used:
            fresh += "x"
        used.add(fresh)
        renamed[box.id] = fresh
    return Flowchart(
        en.direction,
        tuple(replace(box, id=renamed[box.id]) for box in en.boxes),
        tuple(replace(arrow, source=renamed[arrow.source], target=renamed[arrow.target]) for arrow in en.arrows),
        {renamed[box_id]: cell for box_id, cell in en.cells.items()},
        en.comments,
    )


def _score_pair(ko: Flowchart, en: Flowchart, ko_id: str, en_id: str, pairs: dict[str, str]) -> float:
    score = 0.0
    k_cell, e_cell = ko.cells.get(ko_id), en.cells.get(en_id)
    if k_cell is not None and e_cell is not None:
        score += 4.0 if k_cell == e_cell else -0.5 * (abs(k_cell[0] - e_cell[0]) + abs(k_cell[1] - e_cell[1])) + 1.0
    for k_arrow in ko.arrows:
        for e_arrow in en.arrows:
            if k_arrow.target == ko_id and e_arrow.target == en_id and pairs.get(e_arrow.source) == k_arrow.source:
                score += 3.0 + _answer_bonus(k_arrow.text, e_arrow.text)
            if k_arrow.source == ko_id and e_arrow.source == en_id and pairs.get(e_arrow.target) == k_arrow.target:
                score += 3.0 + _answer_bonus(k_arrow.text, e_arrow.text)
    return score


def _answer_bonus(ko_text: str, en_text: str) -> float:
    """예/Yes끼리 · 아니오/No끼리면 보태고, 서로 반대면 깎는다 — 판단의 답이 뒤바뀌는 것이 가장 위험하다."""
    k, e = ko_text.strip().casefold(), en_text.strip().casefold()
    k_kind = "y" if k in YES_WORDS else "n" if k in NO_WORDS else ""
    e_kind = "y" if e in YES_WORDS else "n" if e in NO_WORDS else ""
    if not k_kind or not e_kind:
        return 0.0
    return 2.0 if k_kind == e_kind else -6.0
