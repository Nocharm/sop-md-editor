"""그림 값 검사 도우미 — 상자 가로지름 · 다른 화살표와 겹침 · 글 넘침(글꼴 파일로 다시 잼) · 글과 상자/선 겹침. 시제품 tools/check_geometry.py를 옮겼다."""

import math
from collections import Counter
from functools import lru_cache
from pathlib import Path

from fontTools.ttLib import TTFont

from app.dialect.flowchart.draw import DrawnBox, FlowDrawing
from app.dialect.flowchart.types import Arrow

FONT_DIR = Path(__file__).resolve().parents[3] / "app" / "pdf" / "fonts"
FONT_FILES = ("Pretendard-Regular.otf", "NanumGothic-Regular.ttf", "NotoSansKR-Variable.ttf")  # PDF 글꼴 차례 — 앞 글꼴에 없는 글자는 다음 글꼴
SHAPE_FAULTS = ("line through box", "text over box", "text over diamond", "boxes overlap", "slanted", "out of picture", "no shaft before head", "label text over", "link mark outside", "link mark on text")  # 아무렇게나 이은 것에도 0이어야 하는 것


@lru_cache(maxsize=1)
def load_fonts() -> tuple[tuple[int, dict[int, str], dict[str, tuple[int, int]]], ...]:
    fonts = []
    for name in FONT_FILES:
        font = TTFont(FONT_DIR / name, lazy=True)
        fonts.append((font["head"].unitsPerEm, font.getBestCmap(), font["hmtx"].metrics))
    return tuple(fonts)


def measure_real_width(text: str, size: float) -> float:
    """글꼴 파일의 폭으로 잰 글 한 줄의 폭(pt)."""
    total = 0.0
    for char in text:
        for upm, cmap, hmtx in load_fonts():
            if ord(char) in cmap:
                total += hmtx[cmap[ord(char)]][0] / upm
                break
    return total * size


def hits_segment(p: tuple[float, float], q: tuple[float, float], rect: tuple[float, float, float, float], eps: float = 0.4) -> bool:
    x0, y0, x1, y1 = rect[0] + eps, rect[1] + eps, rect[0] + rect[2] - eps, rect[1] + rect[3] - eps
    if x0 >= x1 or y0 >= y1:
        return False
    return max(min(p[0], q[0]), x0) < min(max(p[0], q[0]), x1) + 1e-9 and max(min(p[1], q[1]), y0) < min(max(p[1], q[1]), y1) + 1e-9


def hits_rect(a: tuple[float, float, float, float], b: tuple[float, float, float, float], eps: float = 0.4) -> bool:
    return min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]) > eps and min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]) > eps


def list_faults(found: Counter[str]) -> dict[str, int]:
    """흠만 — 0인 칸과 참고("(")는 뺀다."""
    return {kind: count for kind, count in found.items() if count and not kind.startswith("(")}


def check_drawing(d: FlowDrawing, arrows: tuple[Arrow, ...]) -> Counter[str]:
    """그림의 흠을 종류별로 센다. "(" 로 시작하는 것(합류 · 갈림 · 가로지름)은 흠이 아니라 참고. arrows는 그림의 화살표와 같은 차례의 그래프 화살표(나간 · 들어간 상자를 알려고)."""
    bad: Counter[str] = Counter()
    boxes = {b.id: (b.x, b.y, b.w, b.h) for b in d.boxes}
    segs = []
    for n, a in enumerate(d.arrows):
        pts = [*a.points, a.head[0]]
        for p, q in zip(pts, pts[1:], strict=False):
            segs.append((n, p, q))
            if abs(p[0] - q[0]) > 0.05 and abs(p[1] - q[1]) > 0.05:
                bad["slanted"] += 1
            bad["line through box"] += sum(1 for r in boxes.values() if hits_segment(p, q, r))
        if any(x < -0.01 or y < -0.01 or x > d.w + 0.01 or y > d.h + 0.01 for x, y in pts):
            bad["out of picture"] += 1
        last = a.points[-1]
        prev = a.points[-2] if len(a.points) > 1 else last
        if abs(last[0] - prev[0]) + abs(last[1] - prev[1]) < 1.5:
            bad["no shaft before head"] += 1
    for i, (n, p, q) in enumerate(segs):
        for m, s, t in segs[i + 1 :]:
            if n != m:
                _count_segment_pair(bad, arrows, d, (n, p, q), (m, s, t))
    for b in d.boxes:
        bad.update(_check_link_mark(b, d.size))
        cy = b.y + b.h / 2
        for line in b.lines:
            w = measure_real_width(line.v.rstrip(), d.size)
            if b.kind == "decision":
                top, bottom = line.y - 0.76 * d.size, line.y + 0.12 * d.size
                worst = max(abs(top - cy), abs(bottom - cy))
                if (w / 2) / (b.w / 2) + worst / (b.h / 2) > 1.0:
                    bad["text over diamond"] += 1
            elif w > b.w - 6:
                bad["text over box"] += 1
        bad["boxes overlap"] += sum(1 for other in d.boxes if other.id > b.id and hits_rect(boxes[b.id], boxes[other.id]))
    bad["fork label on the wrong side"] += _count_wrong_fork_labels(arrows, d)
    labels = [(n, a.label) for n, a in enumerate(d.arrows) if a.label]
    for n, label in labels:
        r = (label.x, label.y, label.w, label.h)
        if any(measure_real_width(t.v.rstrip(), d.size) > label.w + 0.5 for t in label.lines):
            bad["label text over"] += 1
        if any(hits_rect(r, b) for b in boxes.values()):
            bad["label on box"] += 1
        if any(hits_segment(p, q, r, 0.8) for m, p, q in segs if m != n):
            bad["label on other line"] += 1
        if any(hits_segment(p, q, r, 0.8) for m, p, q in segs if m == n):
            bad["label on own line"] += 1
        if r[0] < -0.5 or r[1] < -0.5 or r[0] + r[2] > d.w + 0.5 or r[1] + r[3] > d.h + 0.5:
            bad["label out of picture"] += 1
        bad["labels overlap"] += sum(1 for m, k in labels if m > n and hits_rect(r, (k.x, k.y, k.w, k.h)))
    return bad


def _get_sign(value: float) -> int:
    return (value > 0) - (value < 0)


def _find_turn(points: tuple[tuple[float, float], ...], axis: int) -> int:
    """꺾은선이 처음으로 axis 방향으로 가는 쪽(-1 · 1), 곧게 가면 0."""
    return next((_get_sign(q[axis] - p[axis]) for p, q in zip(points, points[1:], strict=False) if abs(q[axis] - p[axis]) > 1), 0)


def _count_wrong_fork_labels(arrows: tuple[Arrow, ...], d: FlowDrawing) -> int:
    """같은 자리에서 나와 다른 상자로 가는 글 있는 선 둘(셋 이상이 나눠 쓰면 갈라진 뒤 토막 곁이라 여기서 안 본다) — 꺾이는 선의 글은 꺾이는 쪽, 곧은 선의 글은 반대쪽에 있어야 어느 선의 글인지 읽힌다."""
    count = 0
    for n, a in enumerate(d.arrows):
        mates = [m for m, b in enumerate(d.arrows) if m != n and arrows[m].source == arrows[n].source and arrows[m].target != arrows[n].target and b.points[0] == a.points[0]]
        if len(mates) != 1 or a.label is None or d.arrows[mates[0]].label is None or n > mates[0]:
            continue
        m = mates[0]
        first, second = a.points[:2], d.arrows[m].points[:2]
        if len(first) < 2 or len(second) < 2 or _get_sign(first[1][0] - first[0][0]) != _get_sign(second[1][0] - second[0][0]) or _get_sign(first[1][1] - first[0][1]) != _get_sign(second[1][1] - second[0][1]):
            continue  # 같은 쪽으로 나가지 않으면 한 선을 나눠 쓰지 않는다
        axis = 0 if abs(first[1][0] - first[0][0]) < 0.05 else 1  # 줄 위의 가로 · 세로 — 세로 선이면 x 쪽으로 꺾인다
        turns = [_find_turn(a.points, axis), _find_turn(d.arrows[m].points, axis)]
        if turns[0] == turns[1] or (turns[0] == 0 and turns[1] == 0):
            continue
        line = a.points[0][axis]
        sides = [_get_sign((lab.x + lab.w / 2 if axis == 0 else lab.y + lab.h / 2) - line) for lab in (a.label, d.arrows[m].label)]
        wanted = turns if all(turns) else [turns[0] or -turns[1], turns[1] or -turns[0]]
        count += sum(1 for side, want in zip(sides, wanted, strict=True) if side != want)
    return count


def _check_link_mark(box: DrawnBox, size: float) -> Counter[str]:
    """링크 표시(↗)의 흠 — 상자의 도형 밖으로 나갔거나 글 줄에 닿았는지. 표시는 링크가 있는 상자에만 있어야 한다."""
    bad: Counter[str] = Counter()
    points = [point for line in box.mark for point in line]
    if bool(points) != (box.link is not None) or not all(is_inside_shape(box, point, gap=1.0) for point in points):
        bad["link mark outside"] += 1
    if points:
        xs, ys = [x for x, _ in points], [y for _, y in points]
        mark = (min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))
        for line in box.lines:
            width = measure_real_width(line.v.rstrip(), size)
            if hits_rect(mark, (line.x - width / 2, line.y - 0.76 * size, width, 0.98 * size), 0.0):
                bad["link mark on text"] += 1
    return bad


def is_inside_shape(box: DrawnBox, point: tuple[float, float], *, gap: float) -> bool:
    """도형 안쪽으로 gap만큼 들어온 자리인가 — 네모 · 둥근 네모 · 마름모."""
    dx, dy = abs(point[0] - box.x - box.w / 2), abs(point[1] - box.y - box.h / 2)
    half_w, half_h = box.w / 2, box.h / 2
    if box.kind == "decision":
        return (half_w * half_h - dx * half_h - dy * half_w) / math.hypot(half_w, half_h) >= gap
    radius = min(half_h, 14) if box.kind == "terminal" else 0
    if dx > half_w - radius and dy > half_h - radius:
        return math.hypot(dx - half_w + radius, dy - half_h + radius) <= radius - gap
    return dx <= half_w - gap and dy <= half_h - gap


def _count_segment_pair(bad: Counter[str], arrows: tuple[Arrow, ...], d: FlowDrawing, first: tuple, second: tuple) -> None:
    (n, p, q), (m, s, t) = first, second
    for axis in (0, 1):
        other = 1 - axis
        if abs(p[axis] - q[axis]) < 0.05 and abs(s[axis] - t[axis]) < 0.05 and abs(p[axis] - s[axis]) < 2:
            low = max(min(p[other], q[other]), min(s[other], t[other]))
            high = min(max(p[other], q[other]), max(s[other], t[other]))
            if high - low > 1.0:
                same_target = arrows[n].target == arrows[m].target
                fork = arrows[n].source == arrows[m].source and d.arrows[n].points[0] == d.arrows[m].points[0]
                bad["(merge)" if same_target else "(fork)" if fork else "overlap other arrow"] += 1  # 한 변을 나눠 쓰는 갈림은 흠이 아니다 — 글이 어느 선인지 읽히는지는 아래에서
    if abs(p[0] - q[0]) < 0.05 and abs(s[1] - t[1]) < 0.05 and min(s[0], t[0]) + 0.5 < p[0] < max(s[0], t[0]) - 0.5 and min(p[1], q[1]) + 0.5 < s[1] < max(p[1], q[1]) - 0.5:
        bad["(crossing)"] += 1
    if abs(p[1] - q[1]) < 0.05 and abs(s[0] - t[0]) < 0.05 and min(p[0], q[0]) + 0.5 < s[0] < max(p[0], q[0]) - 0.5 and min(s[1], t[1]) + 0.5 < p[1] < max(s[1], t[1]) - 0.5:
        bad["(crossing)"] += 1
