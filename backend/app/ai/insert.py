"""초안을 원문에 넣기 · 버리기, 사람이 고친 조각 얹기 — 글 조각만 바꾼 원문을 만들고 **다시 해석해 확인한다**(D77): 초안 블록 밖은 그대로이고, 초안 블록은 짝과 종류 · 모양이 같고, 새 막음이 없을 때만 넣는다.
블록은 통째로 넣거나 안 넣는다. 한꺼번에 얹어 보고 어긋나면 탓인 블록을 나눠 찾는데, 해석하는 횟수에 상한이 있다(MAX_REPARSES). 순수(DB 없음) — **잠그기 전에** 스레드에서 돌리고, 쓰기는
drafts.py가 저장과 같은 길로 한다."""

import bisect
from collections import Counter
from collections.abc import Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field, replace
from itertools import pairwise
from typing import TypeVar

from app.ai.replies import PieceProblem, check_typed_text, encode_text, fit_cell
from app.ai.segments import Segment, read_segments
from app.ai.targets import DraftTarget, read_spots
from app.dialect import TextEdit, apply_edits, build_confirm_edits, build_draft_edit, check_dialect, find_draft_mark, remove_draft_marks
from app.dialect.markers import find_draft_marks
from app.pairs.check import (
    MissingBlock,
    PairBlock,
    PairSide,
    build_missing_block,
    build_missing_inserts,
    check_pairs,
    find_block_range,
    list_insert_anchors,
    read_block_text,
    rewrite_block_text,
)
from app.pdf.glyphs import check_glyphs

MAX_REPARSES = 16  # 계획 하나에서 원문을 다시 해석하는 횟수 — 20만 자에서 한 번이 0.1~0.2초다. 탓인 블록 하나를 40개 가운데서 찾을 만큼이고, 넘으면 아직 못 정한 블록은 손대지 않고 돌려준다

DEAD_LINK = "link_target_missing"  # 갈 곳이 없는 문서 안 링크의 검사 코드

Item = TypeVar("Item")


@dataclass(frozen=True)
class Draft:
    """넣을 블록 하나."""

    target: DraftTarget
    texts: Mapping[int, str] = field(default_factory=dict)  # 조각 번호 → 옮긴 글. 없는 조각은 다른 언어의 글 그대로("10" · 아이콘)
    is_ai: bool = True  # 거짓이면 AI가 쓴 글이 없다(장 이름 · 옮길 글자가 없는 블록) — 초안 표시를 달지 않는다

    @property
    def block_id(self) -> str:
        return self.target.block_id


@dataclass(frozen=True)
class KnownProblems:
    """넣기 전부터 있던 것 — 새로 생긴 막음만 가른다."""

    pair_issues: AbstractSet[tuple[str, str | None]]  # (코드, 표지)
    dialect_issues: Counter[tuple[str, str | None]]
    unprintable: AbstractSet[str]


@dataclass(frozen=True)
class InsertPlan:
    side: PairSide  # 넣은 뒤의 이쪽 원문
    inserted: tuple[str, ...]
    refused: tuple[str, ...]  # 까닭 shape
    undecided: tuple[str, ...] = ()  # 해석할 횟수를 다 써서 탓인지 보지 못했다


def read_known_problems(mine: PairSide, other: PairSide) -> KnownProblems:
    return KnownProblems({(issue.code, issue.block_id) for issue in check_pairs(mine, other)}, _count_blocking(mine), _list_unprintable(mine))


def plan_insert(mine: PairSide, other: PairSide, drafts: Sequence[Draft]) -> InsertPlan:
    """한꺼번에 얹어 보고, 어긋나면 나눠서 탓인 블록만 뺀다 — 하나가 틀렸다고 나머지를 버리지 않는다."""
    order = {block_id: at for at, block_id in enumerate(other.blocks)}
    anchors = list_insert_anchors(mine, other)
    placed = {draft.block_id: _place(mine, other, draft, anchors) for draft in drafts}
    ready = [draft for draft in drafts if placed[draft.block_id] is not None]
    accepted: list[Draft] = []
    refused = [draft.block_id for draft in drafts if placed[draft.block_id] is None]
    side = mine
    if not ready:
        return InsertPlan(side, (), tuple(refused))
    known = read_known_problems(mine, other)
    waiting = [sorted(ready, key=lambda draft: order[draft.block_id])]
    for _ in range(MAX_REPARSES):
        if not waiting:
            break
        group = waiting.pop(0)
        trying = sorted([*accepted, *group], key=lambda draft: order[draft.block_id])  # 같은 자리에 넣는 블록들이 다른 언어의 차례로 놓이게
        tried = _apply(mine, _gather_edits(mine, other, [placed[draft.block_id] for draft in trying]))
        broken = _find_broken(mine, tried, other, {draft.block_id: draft for draft in trying}, known)
        if not broken:
            accepted, side = trying, tried
        elif len(group) == 1:
            refused.append(group[0].block_id)
        else:
            waiting = [*_split(group, [draft.block_id in broken for draft in group]), *waiting]
    undecided = tuple(draft.block_id for group in waiting for draft in group)
    return InsertPlan(side, tuple(draft.block_id for draft in accepted), tuple(refused), undecided)


def discard_drafts(mine: PairSide, other: PairSide, block_ids: Sequence[str]) -> tuple[PairSide, list[str]]:
    """초안을 다른 언어의 사본으로 되돌리고 표시를 뗀다(D74) — 되돌린 원문과, 되돌리지 못한 블록(다른 언어에서 그 블록이 사라졌거나, 되돌리면 다른 블록이 바뀌거나, 해석할 횟수를 다
    씀). 글 조각만 되돌려 보고, 그것으로 사본이 되지 않으면(그 뒤에 사람이 모양을 바꿈) 블록을 통째로."""
    edits: dict[str, list[TextEdit]] = {}
    whole: set[str] = set()  # 통째로 되돌리는 블록
    for block_id in block_ids:
        if block_id in other.blocks:
            pieces = _build_discard_edits(mine, other, block_id)
            edits[block_id] = pieces if pieces is not None else _build_copy_edits(mine, other, block_id)  # 통째로 바꾸는 고침은 하나라 겹치지 않는다
            if pieces is None:
                whole.add(block_id)
    side = mine
    done: list[str] = []
    kept = [block_id for block_id in block_ids if block_id not in edits]
    waiting = [list(edits)] if edits else []
    for _ in range(MAX_REPARSES):
        if not waiting:
            break
        group = waiting.pop(0)
        trying = [*done, *group]
        tried = _apply(mine, [edit for block_id in trying for edit in edits[block_id]])
        broken = _find_suspects(mine, tried, set(trying)) | {block_id for block_id in trying if not _is_copy(tried, other, block_id)}
        guilty = {block_id for block_id in group if block_id in broken or len(group) == 1}
        if not broken:
            done, side = trying, tried
        elif guilty - whole:  # 조각으로 안 되는 것만 통째로 바꿔 같은 묶음을 다시
            edits.update({block_id: _build_copy_edits(mine, other, block_id) for block_id in guilty - whole})
            whole |= guilty
            waiting.insert(0, group)
        elif len(group) == 1:
            kept.append(group[0])
        else:
            waiting = [*_split(group, [block_id in guilty for block_id in group]), *waiting]
    return side, [*kept, *(block_id for group in waiting for block_id in group)]


@dataclass(frozen=True)
class TextPlan:
    side: PairSide  # 고친 뒤의 이쪽 원문 — 고칠 것이 없거나 쓰지 못하면 그대로
    problem: PieceProblem | None = None


def plan_texts(
    mine: PairSide, other: PairSide, block_id: str, texts: Sequence[str], *, is_confirmed: bool = False, known: KnownProblems | None = None
) -> TextPlan | None:
    """사람이 고친 글 조각을 제자리에 — texts는 read_segments(keeps_labels)의 차례대로 하나씩이고 달라진 것만 바꾼다. 다시 해석해 블록 밖이 그대로 · 이 블록의 종류와 모양과 조각이 그대로 · 새 막음이 없을
    때만 쓴다. is_confirmed면 초안 표시도 함께 뗀다. 조각이 texts와 하나씩 맞지 않으면 None. 같은 원문에 여럿을 얹어 볼 때는 known(read_known_problems)을 한 번만 읽어 준다."""
    spots = read_segments(mine, block_id, keeps_labels=True)
    if spots is None or len(spots) != len(texts):
        return None
    typed = [text.replace("\t", " ").strip() for text in texts]
    changed = {number: text for number, (text, spot) in enumerate(zip(typed, spots, strict=True)) if text != spot.text.strip()}
    problem = next((found for number, text in changed.items() if (found := check_typed_text(text, spots[number])) is not None), None)
    if problem is not None:
        return TextPlan(mine, problem)
    written = {number: encode_text(text, spots[number]) for number, text in changed.items()}
    edits = [TextEdit(spots[number].start, spots[number].end, text) for number, text in written.items()]
    if is_confirmed and mine.blocks[block_id].ref.is_draft:
        edits += build_confirm_edits(mine.parsed, {block_id})
    if not edits:
        return TextPlan(mine)
    if not _are_apart(edits):
        return TextPlan(mine, "markup")
    after = _apply(mine, edits)
    is_as_written = _reads_back(after, block_id, [written.get(number, spot.raw) for number, spot in enumerate(spots)])
    problem = _find_text_problem(mine, after, other, block_id, known or read_known_problems(mine, other)) if is_as_written else "markup"
    return TextPlan(after) if problem is None else TextPlan(mine, problem)


def _reads_back(after: PairSide, block_id: str, written: Sequence[str]) -> bool:
    """조각마다 쓴 글 그대로 다시 읽히나 — 친 글이 문법으로 읽혀 조각이 갈리거나 사라지면 화면에서 본 글과 저장된 글이 달라진다."""
    spots = read_segments(after, block_id, keeps_labels=True)
    return spots is not None and [spot.raw.strip() for spot in spots] == [text.strip() for text in written]


def _find_text_problem(before: PairSide, after: PairSide, other: PairSide, block_id: str, known: KnownProblems) -> PieceProblem | None:
    block = after.blocks.get(block_id)
    if block is None or _find_suspects(before, after, {block_id}) or _read_shape(block) != _read_shape(before.blocks[block_id]):
        return "markup"
    if _list_unprintable(after) - known.unprintable:
        return "glyph"
    new = {issue.code for issue in check_pairs(after, other) if issue.severity == "block" and (issue.code, issue.block_id) not in known.pair_issues}
    if new:
        return "icons" if new == {"pair_icons"} else "markup"
    blocked = {code for code, _ in _count_blocking(after) - known.dialect_issues}
    return None if not blocked else "links" if blocked == {DEAD_LINK} else "markup"


def _split(group: list[Item], are_guilty: Sequence[bool]) -> list[list[Item]]:
    """[탓이 아닌 것, 탓인 것] — 어느 것 탓인지 모르면 반씩."""
    if all(are_guilty) or not any(are_guilty):
        return [group[: len(group) // 2], group[len(group) // 2 :]]
    return [[item for item, is_guilty in zip(group, are_guilty, strict=True) if is_guilty is wanted] for wanted in (False, True)]


def _is_copy(mine: PairSide, other: PairSide, block_id: str) -> bool:
    ours = mine.blocks.get(block_id)
    return ours is not None and not ours.ref.is_draft and _read_look(ours) == _read_look(other.blocks[block_id])


def _read_look(block: PairBlock) -> tuple[object, ...]:
    """사본이면 같아야 하는 것 — 보이는 글(링크 이름표의 번호는 빼고 — 두 언어의 짜임이 다른 동안은 어긋난다)과 모양."""
    return *_read_shape(block), block.steady, block.icons


def _read_shape(block: PairBlock) -> tuple[object, ...]:
    """글을 뺀 모양 — 흐름도는 상자의 종류 · 화살표 · 사람이 정한 자리까지(글 조각만 되돌리면 그 뒤에 사람이 고쳐 그린 것이 남는다)."""
    chart = block.chart
    drawn = None
    if chart is not None:
        drawn = (chart.direction, [(box.id, box.kind) for box in chart.boxes], [(arrow.source, arrow.target) for arrow in chart.arrows], dict(chart.cells))
    return block.kind, block.level, block.ref.is_unnumbered, block.table, drawn


def _apply(mine: PairSide, edits: Sequence[TextEdit]) -> PairSide:
    return mine.reparse(apply_edits(mine.parsed.source, edits))


def _place(mine: PairSide, other: PairSide, draft: Draft, anchors: Mapping[str, str | None]) -> list[TextEdit] | MissingBlock | None:
    """초안 하나를 얹는 길 — 서로 겹치거나 표지를 찾지 못하면 None이다. 블록 하나가 별나다고 함께 온 묶음이 모두 죽지 않게 여기서 거른다."""
    try:
        placed = _place_draft(mine, other, draft, anchors)
    except ValueError:
        return None
    return placed if isinstance(placed, MissingBlock) or _are_apart(placed) else None


def _gather_edits(mine: PairSide, other: PairSide, placed: Sequence[list[TextEdit] | MissingBlock | None]) -> list[TextEdit]:
    """함께 얹는 초안들의 고침 — 이쪽에 없는 블록은 모아서 넣는다: 한 상자(Why · 참고 · 주의)에 새로 드는 블록들이 상자 하나에 담기게."""
    edits = [edit for one in placed if isinstance(one, list) for edit in one]
    inserts = build_missing_inserts(mine, other, [one for one in placed if isinstance(one, MissingBlock)])
    return [*edits, *(TextEdit(insert.pos, insert.pos, insert.text) for insert in inserts)]


def _are_apart(edits: Sequence[TextEdit]) -> bool:
    return all(left.end <= right.start for left, right in pairwise(sorted(edits, key=lambda edit: (edit.start, edit.end))))


def _place_draft(mine: PairSide, other: PairSide, draft: Draft, anchors: Mapping[str, str | None]) -> list[TextEdit] | MissingBlock:
    """이쪽에 블록이 있으면 글 조각과 표지의 표시만, 없으면 그 블록의 사본(글만 바꾼)을 — 자리는 모아서 넣을 때 정한다."""
    target, block_id = draft.target, draft.block_id
    texts = {0: target.section_name} if target.section_name is not None else draft.texts
    if target.spots is None:
        moved = [
            TextEdit(segment.start, segment.end, encode_text(texts[n], segment) if n in texts else segment.copy)
            for n, segment in enumerate(target.segments)
            if n in texts or segment.copy != segment.raw
        ]
        text = rewrite_block_text(other.parsed, other.blocks[block_id].ref, moved)
        return build_missing_block(other, block_id, anchors[block_id], text=text, is_draft=draft.is_ai)
    edits = _build_text_edits(target.segments, target.spots, texts, target.kept)
    ref = mine.blocks[block_id].ref
    if draft.is_ai and find_draft_mark(mine.parsed, ref) is None:
        edits.append(build_draft_edit(mine.parsed, ref))
    return edits


def _build_text_edits(
    segments: Sequence[Segment], spots: Sequence[Segment], texts: Mapping[int, str], kept: AbstractSet[int] = frozenset()
) -> list[TextEdit]:
    """조각마다 이쪽 자리의 글을 — 옮긴 글이 없는 조각은 다른 언어의 글(copy)로 맞춘다(빈 칸의 "10 mg", 저쪽이 비운 칸의 옛 사본). kept는 사람이 쓴 글이라 그대로 둔다."""
    edits: list[TextEdit] = []
    for number, (segment, spot) in enumerate(zip(segments, spots, strict=True)):
        if number in kept:
            continue
        if number in texts:
            edits.append(TextEdit(spot.start, spot.end, encode_text(texts[number], spot)))
        elif (segment.text or spot.text) and segment.copy != spot.raw:
            edits.append(TextEdit(spot.start, spot.end, fit_cell(segment.copy, spot) if spot.kind == "cell" else segment.copy))
    return edits


def _build_discard_edits(mine: PairSide, other: PairSide, block_id: str) -> list[TextEdit] | None:
    """글 조각과 표시만 — 조각이 하나씩 맞지 않거나 고침이 겹치면(칸에 다른 문단의 표지가 듦) None."""
    segments = read_segments(other, block_id)
    spots = read_spots(mine, other, block_id, segments) if segments is not None else None
    if segments is None or spots is None:
        return None
    marks = [TextEdit(*mark, "") for mark in find_draft_marks(mine.parsed, mine.blocks[block_id].ref)]
    edits = [*_build_text_edits([replace(segment, copy=segment.raw) for segment in segments], spots, {}), *marks]  # 사본이니 링크의 이름표도 적힌 그대로
    return edits if _are_apart(edits) else None


def _build_copy_edits(mine: PairSide, other: PairSide, block_id: str) -> list[TextEdit]:
    """블록을 통째로 — 목록 · 인용 머리까지 다른 언어의 것."""
    start, end = find_block_range(mine.parsed, mine.blocks[block_id].ref)
    return [TextEdit(start, end, remove_draft_marks(read_block_text(other.parsed, other.blocks[block_id].ref)))]


def _find_broken(before: PairSide, after: PairSide, other: PairSide, drafted: Mapping[str, Draft], known: KnownProblems) -> set[str]:
    """얹은 원문에서 어긋난 초안 블록 — 어느 것 탓인지 모르면 모두(부르는 쪽이 나눠 본다)."""
    broken = _find_suspects(before, after, drafted.keys())
    broken |= {block_id for block_id, draft in drafted.items() if not _is_like_its_pair(after.blocks.get(block_id), other.blocks[block_id], draft)}
    broken |= {
        issue.block_id
        for issue in check_pairs(after, other)
        if issue.severity == "block" and issue.block_id in drafted and issue.code != "pair_missing" and (issue.code, issue.block_id) not in known.pair_issues
    }
    return broken | _find_newly_blocked(after, drafted.keys(), known) | _find_unprintable(after, other, drafted.keys(), known)


def _is_like_its_pair(ours: PairBlock | None, theirs: PairBlock, draft: Draft) -> bool:
    """넣은 블록이 짝과 같은 종류이고, AI가 쓴 글이면 표시가 있고, 링크의 수가 같은가 — 참조식 링크는 정의([std]: 주소)가 이쪽 원문에 없으면 글자로 남는다. 주소는 견주지 않는다(영어판
    지침서로 잇는 정의일 수 있다). 사람이 쓴 칸이 섞인 표는 링크도 그 사람의 것이라 세지 않는다."""
    if ours is None or ours.kind != theirs.kind or (draft.is_ai and not ours.ref.is_draft):
        return False
    return bool(draft.target.kept) or len(ours.links) == len(theirs.links)


def _find_suspects(before: PairSide, after: PairSide, changed: AbstractSet[str]) -> set[str]:
    """changed 밖의 블록이 하나라도 달라졌으면(차례 · 글 · 모양 · 둘러싼 겹) 그 탓일 수 있는 changed 블록 — 달라진 구간과 바로 앞뒤의 것. 그대로면 빈 것."""
    refs = after.parsed.blocks
    counts = Counter(ref.id for ref in refs if ref.id is not None)
    doubled = {block_id for block_id in changed if counts[block_id] > 1}  # 글자일 뿐이던 표지(들여쓴 코드 속)가 블록이 됐다 — 저장이 그 문단에 새 표지를 달아 버린다
    places = [at for at, ref in enumerate(refs) if ref.id not in changed]
    ours = [(ref.id, before.outline.get(ref.id or "")) for ref in before.parsed.blocks if ref.id not in changed]
    theirs = [(refs[at].id, after.outline.get(refs[at].id or "")) for at in places]
    if ours == theirs:
        return doubled
    shorter = min(len(ours), len(theirs))
    head = next((at for at in range(shorter) if ours[at] != theirs[at]), shorter)
    tail = next((at for at in range(shorter - head) if ours[-1 - at] != theirs[-1 - at]), shorter - head)
    start, stop = places[head - 1] + 1 if head else 0, places[-tail] if tail else len(refs)
    near = {ref.id for ref in refs[start:stop] if ref.id is not None and ref.id in changed}
    return near | doubled | {block_id for block_id in changed if block_id not in after.blocks} or set(changed)


def _find_newly_blocked(after: PairSide, drafted: AbstractSet[str], known: KnownProblems) -> set[str]:
    """새로 생긴 막는 방언 검사(원시 HTML · 앱 밖 그림 · 표 병합 · 흐름도 문법)가 있는 블록. 번호 · 장 검사와 갈 곳이 없는 문서 안 링크는 보지 않는다 — 번호는 다른 언어의 것이고 아직
    안 넣은 블록 때문에 튀어 보이거나 끊겨 보일 수 있다(주소는 답이 지켰는지 replies가 이미 봤다). 어느 블록의 것인지 모르는 새 막음이면 모두."""
    found = {block_id for code, block_id in _count_blocking(after) - known.dialect_issues if code != DEAD_LINK}
    return set(drafted) if found - drafted else {block_id for block_id in found if block_id is not None}


def _count_blocking(side: PairSide) -> Counter[tuple[str, str | None]]:
    refs = side.parsed.blocks
    starts = [ref.line_start for ref in refs]
    counts: Counter[tuple[str, str | None]] = Counter()
    for issue in check_dialect(side.parsed):
        if issue.severity == "block" and issue.code != "ai_draft":
            at = bisect.bisect_right(starts, issue.line) - 1
            counts[(issue.code, refs[at].id if at >= 0 and issue.line < refs[at].line_end else None)] += 1  # 블록 밖(들여쓰기 코드 · 원시 HTML 덩이)이면 표지가 없다
    return counts


def _find_unprintable(after: PairSide, other: PairSide, drafted: AbstractSet[str], known: KnownProblems) -> set[str]:
    """PDF 글꼴이 못 찍는 글자를 새로 들인 블록(glyph_missing, 막음) — 다른 언어의 글에 이미 있던 글자는 그 글의 일이다."""
    new = _list_unprintable(after) - known.unprintable
    if not new:
        return set()
    return {block_id for block_id in drafted if block_id in after.blocks and (set(after.blocks[block_id].plain) - set(other.blocks[block_id].plain)) & new}


def _list_unprintable(side: PairSide) -> set[str]:
    return {str(issue.args["char"]) for issue in check_glyphs(side.tree)}
