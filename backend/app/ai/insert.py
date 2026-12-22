"""초안을 원문에 넣기 · 버리기 — 글 조각만 바꾼 원문을 만들고 **다시 해석해 확인한다**(D77): 초안 블록 밖은 그대로이고, 초안 블록은 짝과 종류 · 모양이 같고, 새 막음이 없을 때만 넣는다.
블록은 통째로 넣거나 안 넣는다. 순수(DB 없음) — 잠그기 전에 스레드에서 돌리고, 쓰기는 drafts.py가 저장과 같은 길로 한다."""

import bisect
from collections import Counter
from collections.abc import Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field

from app.ai.replies import encode_text, fit_cell
from app.ai.segments import Segment, read_segments
from app.ai.targets import DraftTarget, read_spots
from app.dialect import DRAFT_MARK, TextEdit, apply_edits, check_dialect, find_draft_mark, remove_draft_marks
from app.pairs.check import (
    PairSide,
    build_missing_insert,
    build_pair_side,
    check_pairs,
    find_block_range,
    list_insert_anchors,
    read_block_text,
    rewrite_block_text,
)
from app.pdf.glyphs import check_glyphs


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
class _Known:
    """넣기 전부터 있던 막음 — 초안이 새로 만든 것만 가른다."""

    pair_issues: AbstractSet[tuple[str, str | None]]  # (코드, 표지)
    dialect_issues: Counter[tuple[str, str | None]]
    unprintable: AbstractSet[str]


@dataclass(frozen=True)
class InsertPlan:
    side: PairSide  # 넣은 뒤의 이쪽 원문
    inserted: tuple[str, ...]
    refused: tuple[str, ...]  # 까닭 shape


def plan_insert(mine: PairSide, other: PairSide, drafts: Sequence[Draft]) -> InsertPlan:
    """한꺼번에 얹어 보고, 어긋나면 나눠서 탓인 블록만 뺀다 — 하나가 틀렸다고 나머지를 버리지 않는다."""
    order = {block_id: at for at, block_id in enumerate(other.blocks)}
    accepted: list[Draft] = []
    refused: list[str] = []
    side = mine
    if not drafts:
        return InsertPlan(side, (), ())
    known = _Known({(issue.code, issue.block_id) for issue in check_pairs(mine, other)}, _count_blocking(mine), _list_unprintable(mine))
    waiting = [sorted(drafts, key=lambda draft: order[draft.block_id])]
    while waiting:
        group = waiting.pop(0)
        trying = sorted([*accepted, *group], key=lambda draft: order[draft.block_id])  # 같은 자리에 넣는 블록들이 다른 언어의 차례로 놓이게
        tried = _apply_drafts(mine, other, trying)
        broken = _find_broken(mine, tried, other, {draft.block_id: draft.is_ai for draft in trying}, known)
        if not broken:
            accepted, side = trying, tried
        elif len(group) == 1:
            refused.append(group[0].block_id)
        else:
            guilty = [draft for draft in group if draft.block_id in broken]
            innocent = [draft for draft in group if draft.block_id not in broken]
            if not guilty or not innocent:  # 어느 것 탓인지 모른다 — 반씩
                guilty, innocent = group[: len(group) // 2], group[len(group) // 2 :]
            waiting = [innocent, guilty, *waiting]
    return InsertPlan(side, tuple(draft.block_id for draft in accepted), tuple(refused))


def discard_drafts(mine: PairSide, other: PairSide, block_ids: Sequence[str]) -> tuple[PairSide, list[str]]:
    """초안을 다른 언어의 사본으로 되돌리고 표시를 뗀다(D74) — 되돌린 원문과, 되돌리지 못한 블록(다른 언어에서 그 블록이 사라졌거나 다른 블록이 바뀜)."""
    back = _copy_back(mine, other, block_ids)
    if back is not None:
        return back, []
    side, kept = mine, []
    for block_id in block_ids:  # 하나가 안 되면 하나씩 — 조각으로 안 되는 것(그 뒤에 사람이 모양을 바꿈)은 블록을 통째로
        back = _copy_back(side, other, [block_id]) or _copy_back(side, other, [block_id], is_whole=True)
        if back is None:
            kept.append(block_id)
        else:
            side = back
    return side, kept


def _copy_back(mine: PairSide, other: PairSide, block_ids: Sequence[str], *, is_whole: bool = False) -> PairSide | None:
    """그 블록들을 사본으로 되돌린 원문 — 하나라도 사본이 되지 않거나 다른 블록이 바뀌면 None."""
    edits: list[TextEdit] = []
    for block_id in block_ids:
        found = None
        if block_id in other.blocks:
            found = _build_copy_edits(mine, other, block_id) if is_whole else _build_discard_edits(mine, other, block_id)
        if found is None:
            return None
        edits += found
    side = build_pair_side(mine.lang, apply_edits(mine.parsed.source, edits))
    if _has_other_change(mine, side, set(block_ids)):
        return None
    pairs = [(side.blocks.get(block_id), other.blocks[block_id]) for block_id in block_ids]
    is_copy = all(
        ours is not None and not ours.ref.is_draft and (ours.kind, ours.plain, ours.icons, ours.table) == (theirs.kind, theirs.plain, theirs.icons, theirs.table)
        for ours, theirs in pairs
    )
    return side if is_copy else None


def _apply_drafts(mine: PairSide, other: PairSide, drafts: Sequence[Draft]) -> PairSide:
    anchors = list_insert_anchors(mine, other)
    edits = [edit for draft in drafts for edit in _build_edits(mine, other, draft, anchors)]
    return build_pair_side(mine.lang, apply_edits(mine.parsed.source, edits))


def _build_edits(mine: PairSide, other: PairSide, draft: Draft, anchors: Mapping[str, str | None]) -> list[TextEdit]:
    """이쪽에 블록이 있으면 글 조각과 표지의 표시만, 없으면 그 블록의 사본(글만 바꾼)을 짝 자리에."""
    target, block_id = draft.target, draft.block_id
    texts = {0: target.section_name} if target.section_name is not None else draft.texts
    if target.spots is None:
        moved = [TextEdit(segment.start, segment.end, encode_text(texts[n], segment)) for n, segment in enumerate(target.segments) if n in texts]
        text = rewrite_block_text(other.parsed, other.blocks[block_id].ref, moved)
        insert = build_missing_insert(mine, other, block_id, anchors[block_id], text=text)
        marker = "{#" + block_id  # 표시는 여기서 단다 — 밑줄로 쓴 제목(=== · ---)과 닫는 #이 있는 제목은 표지가 블록 글의 끝이 아니다
        marked = insert.text.replace(marker + "}", marker + DRAFT_MARK + "}") if draft.is_ai else insert.text
        return [TextEdit(insert.pos, insert.pos, marked)]
    edits = _build_text_edits(target.segments, target.spots, texts, target.kept)
    ref = mine.blocks[block_id].ref
    if draft.is_ai and ref.marker is not None and find_draft_mark(mine.parsed, ref) is None:
        at = mine.parsed.source.index("}", *ref.marker)
        edits.append(TextEdit(at, at, DRAFT_MARK))
    return edits


def _build_text_edits(
    segments: Sequence[Segment], spots: Sequence[Segment], texts: Mapping[int, str], kept: AbstractSet[int] = frozenset()
) -> list[TextEdit]:
    """조각마다 이쪽 자리의 글을 — 옮긴 글이 없는 조각은 다른 언어의 글로 맞춘다(사본을 만든 뒤 저쪽의 "15"가 "10"이 됐을 수 있다). kept는 사람이 옮긴 글이라 그대로 둔다."""
    edits: list[TextEdit] = []
    for number, (segment, spot) in enumerate(zip(segments, spots, strict=True)):
        if number in kept:
            continue
        if number in texts:
            edits.append(TextEdit(spot.start, spot.end, encode_text(texts[number], spot)))
        elif (segment.text or spot.text) and segment.raw != spot.raw:
            edits.append(TextEdit(spot.start, spot.end, fit_cell(segment.raw, spot) if spot.kind == "cell" else segment.raw))
    return edits


def _build_discard_edits(mine: PairSide, other: PairSide, block_id: str) -> list[TextEdit] | None:
    """글 조각과 표시만 — 조각이 하나씩 맞지 않으면 None."""
    segments = read_segments(other, block_id)
    spots = read_spots(mine, other, block_id, segments) if segments is not None else None
    if segments is None or spots is None:
        return None
    mark = find_draft_mark(mine.parsed, mine.blocks[block_id].ref)
    return [*_build_text_edits(segments, spots, {}), *([TextEdit(*mark, "")] if mark is not None else [])]


def _build_copy_edits(mine: PairSide, other: PairSide, block_id: str) -> list[TextEdit]:
    """블록을 통째로 — 목록 · 인용 머리까지 다른 언어의 것."""
    start, end = find_block_range(mine.parsed, mine.blocks[block_id].ref)
    return [TextEdit(start, end, remove_draft_marks(read_block_text(other.parsed, other.blocks[block_id].ref)))]


def _find_broken(before: PairSide, after: PairSide, other: PairSide, drafted: Mapping[str, bool], known: _Known) -> set[str]:
    """얹은 원문에서 어긋난 초안 블록 — 다른 블록이 바뀌었으면 어느 것 탓인지 몰라 모두(부르는 쪽이 나눠 본다)."""
    if _has_other_change(before, after, drafted.keys()):
        return set(drafted)
    broken = {
        block_id
        for block_id, is_ai in drafted.items()
        if block_id not in after.blocks or after.blocks[block_id].kind != other.blocks[block_id].kind or (is_ai and not after.blocks[block_id].ref.is_draft)
    }
    broken |= {
        issue.block_id
        for issue in check_pairs(after, other)
        if issue.severity == "block" and issue.block_id in drafted and issue.code != "pair_missing" and (issue.code, issue.block_id) not in known.pair_issues
    }
    return broken | _find_newly_blocked(after, drafted.keys(), known) | _find_unprintable(after, other, drafted.keys(), known)


def _has_other_change(before: PairSide, after: PairSide, changed: AbstractSet[str]) -> bool:
    """changed 밖의 블록이 하나라도 달라졌는지 — 차례 · 글 · 모양 · 둘러싼 겹."""

    def keep(side: PairSide) -> list[object]:
        return [(ref.id, side.outline.get(ref.id or "")) for ref in side.parsed.blocks if ref.id not in changed]

    return keep(before) != keep(after)


def _find_newly_blocked(after: PairSide, drafted: AbstractSet[str], known: _Known) -> set[str]:
    """새로 생긴 막는 방언 검사(원시 HTML · 앱 밖 그림 · 표 병합 · 흐름도 문법)가 있는 블록. 번호 · 장 검사는 보지 않는다 — 번호는 다른 언어의 것이고 아직 안 넣은 블록 때문에
    튀어 보일 수 있다. 어느 블록의 것인지 모르는 새 막음이면 모두."""
    found = {block_id for _, block_id in _count_blocking(after) - known.dialect_issues}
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


def _find_unprintable(after: PairSide, other: PairSide, drafted: AbstractSet[str], known: _Known) -> set[str]:
    """PDF 글꼴이 못 찍는 글자를 새로 들인 블록(glyph_missing, 막음) — 다른 언어의 글에 이미 있던 글자는 그 글의 일이다."""
    new = _list_unprintable(after) - known.unprintable
    if not new:
        return set()
    return {block_id for block_id in drafted if block_id in after.blocks and (set(after.blocks[block_id].plain) - set(other.blocks[block_id].plain)) & new}


def _list_unprintable(side: PairSide) -> set[str]:
    return {str(issue.args["char"]) for issue in check_glyphs(side.tree)}
