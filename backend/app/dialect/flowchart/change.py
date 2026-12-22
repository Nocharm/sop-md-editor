"""두 흐름도 견주기 — 다른 언어의 모양에 맞추기(짝 검사의 고침)와 판 비교의 표시(순수)."""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, replace

from app.dialect.flowchart.types import Arrow, Flowchart

ArrowKey = tuple[str, str, int]  # 나간 상자 · 들어간 상자 · 같은 둘 사이의 몇째


def align_flowchart(mine: Flowchart, other: Flowchart) -> Flowchart:
    """other의 모양(방향 · 상자 · 종류 · 화살표 · 자리)에 mine의 글 — mine에 없는 상자와 화살표 글은 other의 글로(번역할 것). %% 줄은 mine 것.

    other 화살표에 글이 없어도 mine의 같은 화살표에 글이 있으면 그 글을 둔다(글은 이쪽 것이 먼저)."""
    texts = {box.id: box.text for box in mine.boxes}
    labels = dict(zip(list_arrow_keys(mine.arrows), (arrow.text for arrow in mine.arrows), strict=True))
    boxes = tuple(replace(box, text=texts.get(box.id, box.text)) for box in other.boxes)
    arrows = tuple(
        replace(arrow, text=(labels.get(key) or arrow.text) if arrow.text else labels.get(key, ""))
        for key, arrow in zip(list_arrow_keys(other.arrows), other.arrows, strict=True)
    )
    return Flowchart(other.direction, boxes, arrows, other.cells, mine.comments)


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
    labels = dict(zip(list_arrow_keys(against.arrows), (arrow.text for arrow in against.arrows), strict=True))
    keys = list_arrow_keys(side.arrows)
    return FlowchartDiff(
        frozenset(box.id for box in side.boxes if box.id not in theirs),
        frozenset(box.id for box in side.boxes if box.id in theirs and theirs[box.id] != (box.kind, box.text)),
        frozenset(n for n, key in enumerate(keys) if key not in labels),
        frozenset(n for n, key in enumerate(keys) if key in labels and labels[key] != side.arrows[n].text),
    )
