"""흐름도 짝의 모양(D49) — 같은 표지의 두 흐름도를 상자 id와 화살표(어디서 → 어디로)로 짝지어 견주고, 다른 쪽 모양에 이쪽 글을 넣는 고침을 만든다.
글(숫자 · 단위 · 번역 안 한 글)은 check.py가 문단과 같은 함수로 본다. 순수 — stdlib · app.dialect만."""

from collections.abc import Mapping, Sequence
from typing import Any, TypeVar

from app.dialect import BlockRef, Issue, ParsedDocument, TextEdit
from app.dialect.flowchart.cells import place_boxes
from app.dialect.flowchart.change import ArrowKey, align_flowchart, get_written_text, index_arrows, list_lost_texts
from app.dialect.flowchart.check import name_box, shorten_label, sketch_box
from app.dialect.flowchart.fence import FenceLines, format_flowchart_block, split_fence_block
from app.dialect.flowchart.types import Arrow, Box, Cell, Direction, Flowchart
from app.dialect.flowchart.view import read_flowchart_text
from app.dialect.tree import is_flowchart_fence, read_fence_lines

SHOWN_NAMES = 3  # 문구에 쪽마다 보이는 상자 · 화살표 수 — 넘으면 남은 수를 "+2"로
SHOWN_LOST = 8  # 고침이 지울 글은 더 보인다 — 화면이 이것을 보이고 묻는다
EMPTY_VALUE = "—"  # 한쪽에만 다른 것이 있을 때 — 문구가 비지 않게(check.py와 같은 글자)

Node = dict[str, Any]
Key = TypeVar("Key", str, ArrowKey)
Part = TypeVar("Part", Box, Arrow)


def read_pair_chart(node: Node) -> Flowchart | None:
    """견줄 흐름도의 그래프 — 그리지 못했거나 읽지 못한 줄이 있으면 None이라 짝 검사가 쉰다(그쪽 방언 검사가 이미 막는다). 읽다 만 그래프를 견주면
    없는 차이를 알리고, 고침이 읽지 못한 줄을 지운다."""
    if node["svg"] is None:
        return None
    read = read_flowchart_text(node["v"])
    return None if any(issue.severity == "block" for issue in read.issues) else read.chart


def check_flowchart_shape(parsed: ParsedDocument, ref: BlockRef, mine: Flowchart, other: Flowchart) -> Issue | None:
    """모양이 다르면 이슈 하나 — 상자, 상자가 같으면 화살표, 둘 다 같으면 상자의 링크, 그다음 배치. 고침은 넷이 같아(다른 쪽 모양 + 이쪽 글) 한 번 얹으면 다 맞는다.
    고침이 이쪽 글을 지우면(이쪽에만 있던 상자 · 갈 곳이 정해지지 않은 답 · 같은 상자로 볼 수 없는 상자) lost에 그 글을 적는다 — 화면이 보이고 물은 뒤에만
    얹는다. 지우지 않으면 빈 글."""
    boxes = _find_different({box.id: box for box in mine.boxes}, {box.id: box for box in other.boxes})
    arrows = _find_different(index_arrows(mine), index_arrows(other))
    unlinked = _find_unlinked(mine, other)
    if not any(boxes) and not any(arrows) and not unlinked and _read_layout(mine) == _read_layout(other):
        return None
    fix = _build_fix(parsed, ref, align_flowchart(mine, other))
    lost = _join_names(_name_parts(mine, list_lost_texts(mine, other)), SHOWN_LOST) if fix else ""
    line, block_id = ref.line_start, ref.id
    if any(boxes):
        shown = _name_sides((mine, boxes[0]), (other, boxes[1]), with_id=_has_unpaired(boxes[0], other) and _has_unpaired(boxes[1], mine))
        return Issue("pair_flowchart_boxes", "block", line, {"mine": shown[0], "other": shown[1], "lost": lost}, block_id, fix)
    if any(arrows):
        shown = _name_sides((mine, arrows[0]), (other, arrows[1]), with_id=False)
        return Issue("pair_flowchart_arrows", "block", line, {"mine": shown[0], "other": shown[1], "lost": lost}, block_id, fix)
    if unlinked:
        names = format_flowchart_names([sketch_box(box) for box in unlinked])
        return Issue("pair_flowchart_links", "warn", line + 1 + unlinked[0].line, {"boxes": names}, block_id, fix)
    return Issue("pair_flowchart_layout", "warn", line, block_id=block_id, fix=fix)


def format_flowchart_names(names: Sequence[str]) -> str:
    """문구에 낼 상자 · 화살표 이름 — 셋까지, 넘으면 남은 수."""
    return _join_names(names, SHOWN_NAMES) or EMPTY_VALUE


def _find_different(ours: Mapping[Key, Part], theirs: Mapping[Key, Part]) -> tuple[list[Part], list[Part]]:
    """두 쪽에서 서로 다른 것 — 글은 언어마다 다르니 보지 않되, 다른 쪽에 있는 글이 이쪽에 비었으면 다른 것이다(짝 없는 블록처럼 빠진 쪽에만 —
    이쪽 글이 더 있는 것은 이쪽에서 고칠 것이 없다)."""
    keys = {key for key in (*ours, *theirs) if _is_different(ours.get(key), theirs.get(key))}
    return [part for key, part in ours.items() if key in keys], [part for key, part in theirs.items() if key in keys]


def _is_different(ours: Box | Arrow | None, theirs: Box | Arrow | None) -> bool:
    if ours is None or theirs is None:
        return True
    if isinstance(ours, Box) and isinstance(theirs, Box) and ours.kind != theirs.kind:
        return True
    return bool(get_written_text(theirs)) and not get_written_text(ours)


def _find_unlinked(mine: Flowchart, other: Flowchart) -> list[Box]:
    """다른 언어의 같은 상자에 있는 링크가 이쪽에 없거나 다른 곳을 가리키는 상자 — 두 언어가 같은 표지를 쓰니 링크는 같아야 한다. 글처럼 빠진 쪽에만 알린다: 이쪽에만
    있는 링크를 여기서 알리면 고침이 방금 단 링크를 지운다."""
    theirs = {box.id: box.link for box in other.boxes}
    return [box for box in mine.boxes if theirs.get(box.id) is not None and box.link != theirs[box.id]]


def _read_layout(chart: Flowchart) -> tuple[Direction, dict[str, Cell]]:
    """그려진 배치 — 원문의 자리 줄이 아니라 놓인 칸으로 본다. 자리를 적은 쪽과 자동인 쪽이 같은 그림이면 같고, 줄 차례가 달라 자동 배치가 갈리면 다르다."""
    return chart.direction, place_boxes(chart)


def _build_fix(parsed: ParsedDocument, ref: BlockRef, aligned: Flowchart) -> tuple[TextEdit, ...]:
    """울타리의 안쪽 줄만 바꾸는 고침 하나 — 여닫는 줄과 줄 머리(목록의 들여쓰기 · ">")는 이쪽 것 그대로. 쓴 글이 흐름도의 글자 한도를 넘으면 고침이 없다."""
    token = next(token for token in parsed.tokens if is_flowchart_fence(token) and token.map is not None and token.map[0] == ref.line_start)
    rows = parsed.lines[ref.line_start : ref.line_end]
    fence = split_fence_block("\n".join(rows), FenceLines(0, read_fence_lines(token).size, len(rows)))
    if fence is None:  # 파서가 울타리로 읽은 줄이라 오지 않는다
        return ()
    try:
        written = format_flowchart_block(aligned, fence).split("\n")
    except ValueError:
        return ()
    below = len(fence.after) + (fence.closing is not None)
    first, last = ref.line_start + 1, ref.line_end - below - 1
    start, end = parsed.line_starts[first], parsed.line_starts[last] + len(parsed.lines[last])
    return (TextEdit(start, end, "\n".join(written[1 : len(written) - below])),)


def _has_unpaired(boxes: Sequence[Box], against: Flowchart) -> bool:
    return bool({box.id for box in boxes} - {box.id for box in against.boxes})


def _name_sides(mine: tuple[Flowchart, Sequence[Part]], other: tuple[Flowchart, Sequence[Part]], *, with_id: bool) -> tuple[str, str]:
    """두 쪽의 다른 것. with_id는 id까지 — 저마다 짝 없는 상자가 있으면 다른 것은 id인데, 글만 보이면 "[Quarantine] ↔ [격리]"가 맞는 번역으로 읽힌다. 두 쪽에
    똑같은 이름이 나와도 id를 적는다."""
    names = [_name_parts(*side, with_id=with_id) for side in (mine, other)]
    if set(names[0]) & set(names[1]):
        names = [_name_parts(*side, with_id=True) for side in (mine, other)]
    return format_flowchart_names(names[0]), format_flowchart_names(names[1])


def _name_parts(chart: Flowchart, parts: Sequence[Box | Arrow], *, with_id: bool = False) -> list[str]:
    """상자는 [격리], 화살표는 "적합한가? → 격리 (아니오)"."""
    boxes = {box.id: box for box in chart.boxes}
    names: list[str] = []
    for part in parts:
        if isinstance(part, Box):
            names.append(sketch_box(part, with_id=with_id))
            continue
        ends = (sketch_box(boxes[end], with_id=True) if with_id else name_box(boxes[end]) for end in (part.source, part.target))
        text = shorten_label(part.text)
        names.append(" → ".join(ends) + (f" ({text})" if text else ""))
    return names


def _join_names(names: Sequence[str], shown: int) -> str:
    left = len(names) - shown
    return ", ".join(names[:shown]) + (f" +{left}" if left > 0 else "")
