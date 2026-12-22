"""두 흐름도 견주기 — 다른 언어의 모양에 맞추기(짝 검사의 고침)와 판 비교의 표시(순수)."""

from collections import Counter
from collections.abc import Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, replace

from app.dialect.flowchart.types import Arrow, Box, Flowchart

ArrowKey = tuple[str, str, int]  # 나간 상자 · 들어간 상자 · 같은 둘 사이의 몇째


def align_flowchart(mine: Flowchart, other: Flowchart) -> Flowchart:
    """other의 모양(방향 · 상자 · 종류 · 화살표 · 자리)에 mine의 글 — mine에 없거나 글이 빈 상자 · 화살표만 other의 글로(번역할 것). %% 줄은 mine 것.

    other에 글이 없어도 mine의 같은 상자 · 화살표에 글이 있으면 그 글을 둔다(글은 이쪽 것이 먼저). mine에만 있는 상자 · 화살표의 글은 사라진다(list_lost_texts)."""
    texts = {box.id: get_written_text(box) for box in mine.boxes}
    ours, matched = index_arrows(mine), _match_arrows(mine, other)
    boxes = tuple(replace(box, text=texts.get(box.id) or box.text) for box in other.boxes)
    arrows = tuple(
        replace(arrow, text=(ours[matched[key]].text if key in matched else "") or arrow.text) for key, arrow in index_arrows(other).items()
    )
    return Flowchart(other.direction, boxes, arrows, other.cells, mine.comments)


def list_lost_texts(mine: Flowchart, other: Flowchart) -> list[Box | Arrow]:
    """align_flowchart가 지우는 mine의 글 — other에 없는 상자와, 글을 옮겨 줄 데가 없는 화살표."""
    kept_boxes, kept_arrows = {box.id for box in other.boxes}, set(_match_arrows(mine, other).values())
    lost: list[Box | Arrow] = [box for box in mine.boxes if get_written_text(box) and box.id not in kept_boxes]
    lost.extend(arrow for key, arrow in index_arrows(mine).items() if arrow.text and key not in kept_arrows)
    return lost


def get_written_text(part: Box | Arrow) -> str:
    """사람이 적은 글 — id만 적은 상자는 그림에 id가 보여도 빈 글이다(원문에서 상자 줄만 지우면 화살표의 id가 상자가 된다)."""
    return "" if isinstance(part, Box) and part.id_span is not None else part.text


def _match_arrows(mine: Flowchart, other: Flowchart) -> dict[ArrowKey, ArrowKey]:
    """other의 화살표 → 글을 물려줄 mine의 화살표. 틀리게 이으면 "예"와 "아니오"가 소리 없이 뒤바뀌므로 하나로 정해질 때만 잇는다.

    - 양 끝이 같은 것 — 같은 둘 사이의 화살표 수가 두 쪽에서 다르면 어느 것이 더해졌는지 몰라 잇지 않는다.
    - 화살표 가운데에 상자를 끼우거나 빼 끝만 바뀐 것 — "적합? → 끝 (Yes)"에 상자를 끼우면 "적합? → 새 상자"가 그 답이다. 한쪽은 두 쪽에 다 있는 상자로
      곧장 가고, 다른 쪽은 한쪽에만 있는 상자를 지나 그 상자에 닿아야 한다. 갈래를 통째로 바꾼 것 · 끝을 다른 상자로 옮긴 것은 답의 뜻도 바뀌었을 수 있다."""
    ours, theirs = index_arrows(mine), index_arrows(other)
    our_counts, their_counts = Counter(key[:2] for key in ours), Counter(key[:2] for key in theirs)
    matched = {key: key for key in theirs if our_counts[key[:2]] == their_counts[key[:2]]}
    shared = {box.id for box in mine.boxes} & {box.id for box in other.boxes}
    our_landings, their_landings = _find_landings(ours, matched, shared), _find_landings(theirs, matched, shared)
    moved = [
        (old, new)
        for old, old_ends in our_landings.items()
        for new, new_ends in their_landings.items()
        if old[0] == new[0] and (old[1] in shared) != (new[1] in shared) and old_ends & new_ends
    ]
    old_uses, new_uses = Counter(old for old, _ in moved), Counter(new for _, new in moved)
    matched.update({new: old for old, new in moved if old_uses[old] == new_uses[new] == 1})
    return matched


def _find_landings(arrows: Mapping[ArrowKey, Arrow], matched: Mapping[ArrowKey, ArrowKey], shared: AbstractSet[str]) -> dict[ArrowKey, set[str]]:
    """양 끝으로 짝을 못 찾은 글 있는 화살표마다(나간 상자는 두 쪽에 다 있는 것만) — 한쪽에만 있는 상자들만 지나 처음 닿는, 두 쪽에 다 있는 상자들."""
    targets: dict[str, set[str]] = {}
    for source, target, _ in arrows:
        targets.setdefault(source, set()).add(target)
    landings: dict[ArrowKey, set[str]] = {}
    for key, arrow in arrows.items():
        if key in matched or not arrow.text or key[0] not in shared:
            continue
        seen, waiting = {key[1]}, [key[1]]
        while waiting:
            box_id = waiting.pop()
            if box_id not in shared:
                ahead = targets.get(box_id, set()) - seen
                seen |= ahead
                waiting.extend(ahead)
        landings[key] = seen & shared
    return landings


def index_arrows(chart: Flowchart) -> dict[ArrowKey, Arrow]:
    return dict(zip(list_arrow_keys(chart.arrows), chart.arrows, strict=True))


def list_arrow_keys(arrows: Sequence[Arrow]) -> list[ArrowKey]:
    """화살표마다 (나간 상자, 들어간 상자, 같은 둘 사이의 몇째) — 같은 둘 사이 화살표 둘도 가른다."""
    seen: Counter[tuple[str, str]] = Counter()
    keys: list[ArrowKey] = []
    for arrow in arrows:
        keys.append((arrow.source, arrow.target, seen[(arrow.source, arrow.target)]))
        seen[(arrow.source, arrow.target)] += 1
    return keys


@dataclass(frozen=True)
class FlowchartDiff:
    """한쪽 그림에 표시할 것 — boxes는 상자 id, arrows는 그쪽 화살표 차례. 옛 그림에는 지운 것, 새 그림에는 더한 것, 글 · 종류가 바뀐 것은 둘 다."""

    only: frozenset[str]
    changed: frozenset[str]
    only_arrows: frozenset[int]
    changed_arrows: frozenset[int]


def diff_flowchart(side: Flowchart, against: Flowchart) -> FlowchartDiff:
    """side 쪽 그림의 표시. 자리 · 방향만 다르면 모두 비어 있다."""
    theirs = {box.id: (box.kind, box.text) for box in against.boxes}
    only_arrows, changed_arrows = _pair_arrows(side, against)
    return FlowchartDiff(
        frozenset(box.id for box in side.boxes if box.id not in theirs),
        frozenset(box.id for box in side.boxes if box.id in theirs and theirs[box.id] != (box.kind, box.text)),
        only_arrows,
        changed_arrows,
    )


def _pair_arrows(side: Flowchart, against: Flowchart) -> tuple[frozenset[int], frozenset[int]]:
    """같은 두 상자 사이의 화살표는 같은 글끼리 먼저 짝짓고 남은 것만 차례로 — 나란한 화살표의 차례가 바뀌어도 "예"와 "아니오"가 뒤섞여 보이지 않는다.
    (align_flowchart의 열쇠 짝짓기는 글을 물려주는 일이라 따로 둔다 — 여기는 표시만.)"""
    ours: dict[tuple[str, str], list[int]] = {}
    for n, arrow in enumerate(side.arrows):
        ours.setdefault((arrow.source, arrow.target), []).append(n)
    theirs: dict[tuple[str, str], list[str]] = {}
    for arrow in against.arrows:
        theirs.setdefault((arrow.source, arrow.target), []).append(arrow.text)
    only: set[int] = set()
    changed: set[int] = set()
    for ends, indexes in ours.items():
        waiting = theirs.get(ends, [])
        unpaired = []
        for n in indexes:
            text = side.arrows[n].text
            if text in waiting:
                waiting.remove(text)  # 앞의 것부터 하나
            else:
                unpaired.append(n)
        for position, n in enumerate(unpaired):
            (changed if position < len(waiting) else only).add(n)
    return frozenset(only), frozenset(changed)
