"""두 흐름도 견주기 — 다른 언어의 모양에 맞추기(짝 검사의 고침)와 판 비교의 표시(순수)."""

import re
from collections import Counter
from collections.abc import Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, replace

from app.dialect.flowchart.types import Arrow, Box, Flowchart

ArrowKey = tuple[str, str, int]  # 나간 상자 · 들어간 상자 · 같은 둘 사이의 몇째
_PLACEHOLDER_ID_RE = re.compile(r"[A-Za-z][0-9]*")  # n4 · A — 그리기 창이 붙이는 번호 같은 자리 표시, 낱말이 아니다


def align_flowchart(mine: Flowchart, other: Flowchart) -> Flowchart:
    """other의 모양(방향 · 상자 · 종류 · 화살표 · 자리 · 링크)에 mine의 글 — 같은 것으로 볼 수 있는 상자 · 화살표에만 물려주고 나머지는 other의 글로(번역할 것). %% 줄은
    mine 것. other에 글이나 링크가 없어도 mine의 같은 상자 · 화살표에 있으면 그것을 둔다(글은 이쪽 것이 먼저). 물려주지 못한 글은 사라진다(list_lost_texts)."""
    same = _find_same_boxes(mine, other)
    texts = {box.id: get_written_text(box) for box in mine.boxes if box.id in same}
    links = {box.id: box.link for box in mine.boxes if box.id in same}
    ours, matched = index_arrows(mine), _match_arrows(mine, other, same)
    boxes = tuple(replace(box, text=texts.get(box.id) or box.text, link=box.link or links.get(box.id)) for box in other.boxes)
    arrows = tuple(
        replace(arrow, text=(get_written_text(ours[matched[key]]) if key in matched else "") or arrow.text) for key, arrow in index_arrows(other).items()
    )
    return Flowchart(other.direction, boxes, arrows, other.cells, mine.comments)


def list_lost_texts(mine: Flowchart, other: Flowchart) -> list[Box | Arrow]:
    """align_flowchart가 지우는 mine의 글 — 맞춘 그래프에서 거꾸로 찾아 하는 일과 어긋날 수 없다. 같은 글이 다른 쪽에서 들어오면(번역 전의 사본) 사라진 것이
    아니다 — 상자는 어디에 있든, 화살표는 같은 상자에서 나가는 것에."""
    aligned = align_flowchart(mine, other)
    left = Counter(_locate_text(part) for part in (*aligned.boxes, *aligned.arrows))
    lost: list[Box | Arrow] = []
    for part in (*mine.boxes, *mine.arrows):
        if not get_written_text(part):
            continue
        if left[_locate_text(part)]:
            left[_locate_text(part)] -= 1
        else:
            lost.append(part)
    return lost


def _locate_text(part: Box | Arrow) -> tuple[str, str]:
    return (part.source if isinstance(part, Arrow) else "", part.text)


def get_written_text(part: Box | Arrow) -> str:
    """사람이 적은 글 — 공백뿐이면(&nbsp;도) 빈 글이고, id가 자리 표시 꼴(n4 · A)인 상자의 글이 그 id면 역시 빈 글이다(원문에서 상자 줄만 지우면 화살표의 id가 글로
    찍힌다). id를 그대로 글로 쓴 상자(Weigh --> Dry)의 글은 글이다."""
    if isinstance(part, Box) and part.text == part.id and _PLACEHOLDER_ID_RE.fullmatch(part.id):
        return ""
    return part.text if part.text.strip() else ""


def _find_same_boxes(mine: Flowchart, other: Flowchart) -> set[str]:
    """글을 물려줄 상자의 id — id만 같다고 같은 상자가 아니다: 두 언어에서 상자를 따로 더하면 같은 번호가 다른 상자에 붙어, 고침이 "서명"의 자리에 "Date"를 넣는다.
    이웃(이어진 상자)이 하나도 겹치지 않거나 종류가 다르면 같은 상자로 보지 않는다. 다만 종류가 달라도 이웃이 모두 같고 종류가 바뀐 다른 상자와 이어져 있지 않으면 종류만
    바꾼 것이라 글을 물려준다 — 그것까지 버리면 종류를 바꿀 때마다 그 글을 다시 번역한다. 이웃은 한쪽에만 있는 상자를 지나서 본다: 상자를 끼우거나 뺀 것은 이웃이
    바뀐 것이 아니다."""
    kinds = {box.id: box.kind for box in other.boxes}
    shared = {box.id for box in mine.boxes} & kinds.keys()
    changed = {box.id for box in mine.boxes if box.id in shared and box.kind != kinds[box.id]}
    ours, theirs = _list_neighbors(mine, shared), _list_neighbors(other, shared)

    def is_same(box_id: str) -> bool:
        if box_id in changed:
            return ours[box_id] == theirs[box_id] and not {end for _, end in ours[box_id]} & changed
        return not ours[box_id] or not theirs[box_id] or bool(ours[box_id] & theirs[box_id])  # 한쪽에 이웃이 없으면 견줄 것이 없다

    return {box_id for box_id in shared if is_same(box_id)}


def _list_neighbors(chart: Flowchart, shared: AbstractSet[str]) -> dict[str, set[tuple[str, str]]]:
    """두 쪽에 다 있는 상자마다 (방향, 이웃) — 나가는 쪽과 들어오는 쪽을 가른다."""
    ahead: dict[str, set[str]] = {}
    behind: dict[str, set[str]] = {}
    for arrow in chart.arrows:
        ahead.setdefault(arrow.source, set()).add(arrow.target)
        behind.setdefault(arrow.target, set()).add(arrow.source)
    return {
        box_id: {(way, end) for way, links in (("out", ahead), ("in", behind)) for end in _find_landings(links, links.get(box_id, set()), shared) - {box_id}}
        for box_id in shared
    }


def _find_landings(links: Mapping[str, AbstractSet[str]], starts: AbstractSet[str], shared: AbstractSet[str]) -> set[str]:
    """starts에서 한쪽에만 있는 상자들만 지나 처음 닿는, 두 쪽에 다 있는 상자들 — starts에 그런 상자가 있으면 그것도."""
    seen, waiting = set(starts), list(starts)
    while waiting:
        box_id = waiting.pop()
        if box_id not in shared:
            more = links.get(box_id, set()) - seen
            seen |= more
            waiting.extend(more)
    return seen & shared


def _match_arrows(mine: Flowchart, other: Flowchart, same: AbstractSet[str]) -> dict[ArrowKey, ArrowKey]:
    """other의 화살표 → 글을 물려줄 mine의 화살표. 틀리게 이으면 "예"와 "아니오"가 소리 없이 뒤바뀌므로 하나로 정해질 때만 잇는다.

    - 양 끝이 같은 것 — 같은 둘 사이의 화살표 수가 두 쪽에서 다르면 어느 것이 더해졌는지 몰라 잇지 않는다.
    - 화살표 가운데에 상자를 끼우거나 빼 끝만 바뀐 것 — "적합? → 끝 (Yes)"에 상자를 끼우면 "적합? → 새 상자"가 그 답이다. 한쪽은 두 쪽에 다 있는 상자로
      곧장 가고, 다른 쪽은 한쪽에만 있는 상자를 지나 그 상자에 닿아야 한다.
    - **한 상자에서 나가는 이쪽 답이 하나라도 갈 곳이 없으면 그 상자의 답은 하나도 잇지 않는다** — 갈래가 다시 짜였으니 양 끝이 같은 화살표도 같은 답이 아니다
      ("아니오"가 가던 상자를 지워 "아니오 → 끝"이 되면, 예전의 "Yes → 끝"과 양 끝이 같다).
    - 갈 곳이 둘이어도 마찬가지다 — "Yes → 끝"의 답이 "보류 → 끝"인지, 상자를 끼운 "예 → 서명 → 끝"인지는 모양으로 못 가린다."""
    ours, theirs = index_arrows(mine), index_arrows(other)
    our_counts, their_counts = Counter(key[:2] for key in ours), Counter(key[:2] for key in theirs)
    matched = {key: key for key in theirs if our_counts[key[:2]] == their_counts[key[:2]]}
    answered = {key[:2] for key in matched if get_written_text(ours[key])}
    shared = {box.id for box in mine.boxes} & {box.id for box in other.boxes}
    our_landings, their_landings = _list_loose_answers(ours, matched, shared), _list_loose_answers(theirs, matched, shared)
    moved = [
        (old, new)
        for old, old_ends in our_landings.items()
        for new, new_ends in their_landings.items()
        if old[0] == new[0] and (old[1] in shared) != (new[1] in shared) and old_ends & new_ends
    ]
    old_uses, new_uses = Counter(old for old, _ in moved), Counter(new for _, new in moved)
    matched.update({new: old for old, new in moved if old_uses[old] == new_uses[new] == 1})
    kept = set(matched.values())
    unsettled = {key[0] for key, arrow in ours.items() if get_written_text(arrow) and key not in kept}
    unsettled |= {new[0] for new, ends in their_landings.items() if new not in matched and any((new[0], end) in answered for end in ends)}
    return {new: old for new, old in matched.items() if new[0] in same and new[0] not in unsettled}


def _list_loose_answers(arrows: Mapping[ArrowKey, Arrow], matched: Mapping[ArrowKey, ArrowKey], shared: AbstractSet[str]) -> dict[ArrowKey, set[str]]:
    """양 끝으로 짝을 못 찾은 글 있는 화살표마다(나간 상자는 두 쪽에 다 있는 것만) 닿는 상자들."""
    links: dict[str, set[str]] = {}
    for source, target, _ in arrows:
        links.setdefault(source, set()).add(target)
    return {
        key: _find_landings(links, {key[1]}, shared)
        for key, arrow in arrows.items()
        if key not in matched and get_written_text(arrow) and key[0] in shared
    }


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
    """한쪽 그림에 표시할 것 — boxes는 상자 id, arrows는 그쪽 화살표 차례. 옛 그림에는 지운 것, 새 그림에는 더한 것, 글 · 종류 · 링크가 바뀐 것은 둘 다."""

    only: frozenset[str]
    changed: frozenset[str]
    only_arrows: frozenset[int]
    changed_arrows: frozenset[int]


def diff_flowchart(side: Flowchart, against: Flowchart) -> FlowchartDiff:
    """side 쪽 그림의 표시. 자리 · 방향만 다르면 모두 비어 있다."""
    theirs = {box.id: (box.kind, box.text, box.link) for box in against.boxes}
    only_arrows, changed_arrows = _pair_arrows(side, against)
    return FlowchartDiff(
        frozenset(box.id for box in side.boxes if box.id not in theirs),
        frozenset(box.id for box in side.boxes if box.id in theirs and theirs[box.id] != (box.kind, box.text, box.link)),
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
