"""초안을 받을 블록 고르기와 묶기(D78 · D79) — **번역하지 않은 블록뿐이다. 사람이 쓴 글(반쯤 옮긴 것까지)은 대상이 되지 않는다.** 짝 보기의 can_draft · 상태의 묶음 · 초안 요청이
모두 list_targets 하나를 본다. 순수 — stdlib · 순수한 app.pairs · app.dialect · app.templates.rules만."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from functools import cached_property
from typing import TypeVar

from app.ai.segments import Segment, is_same_shape, is_translated, match_segments, needs_translation, read_segments
from app.pairs.check import PairBlock, PairSide, find_untranslated
from app.templates.rules import RuleSet, find_section_name

MAX_BATCH_CHARS = 2_000  # 한 번에 물을 글자 수 — 올리면 한 번이 길어져(답 ≈ 1,000토큰) 멈춤이 늦고, 내리면 부르는 수가 는다
MAX_BATCH_PIECES = 40  # 한 번에 물을 조각 수 — 짧은 칸이 많은 표에서 답의 JSON이 길어지지 않게
MAX_BLOCK_CHARS = 8_000  # 블록 하나의 상한(too_long) — 나눠 물어도 요청 하나의 240초 안에 다 모이지 않는다

Item = TypeVar("Item")


@dataclass(frozen=True)
class DraftTarget:
    """번역할 블록 하나 — 글은 다른 언어의 것, 자리는 이쪽 것."""

    block_id: str
    segments: tuple[Segment, ...]  # 다른 언어의 글 조각(원문 차례)
    spots: tuple[Segment, ...] | None  # 이쪽 블록의 같은 자리(segments의 차례) — 이쪽에 없는 블록이면 None
    asked: tuple[int, ...]  # 모델에 물을 조각의 번호 — 나머지는 다른 언어의 글을 그대로 베낀다
    kept: frozenset[int] = frozenset()  # 사람이 이미 옮긴 조각 — 거의 번역 안 한 표에서도 그 칸은 덮지 않는다
    section_name: str | None = None  # 장 제목이면 템플릿의 이쪽 언어 이름 — 모델에 묻지 않고 초안 표시도 달지 않는다

    @property
    def chars(self) -> int:
        return sum(len(self.segments[number].text) for number in self.asked)

    @property
    def is_too_long(self) -> bool:
        return self.chars > MAX_BLOCK_CHARS

    @property
    def is_split(self) -> bool:
        """한 번에 다 묻지 못하는 큰 블록인가."""
        return self.chars > MAX_BATCH_CHARS or len(self.asked) > MAX_BATCH_PIECES

    @cached_property
    def fingerprint(self) -> tuple[object, ...]:
        """두 쪽 글이 그대로인지 — 모델을 기다리는 사이 둘 가운데 하나라도 바뀌었으면 그 답을 넣지 않는다. 해시와 달리 원문 글(굵게 · 주소까지)로 보고, 자리와 조항 번호는 보지 않는다."""
        return (
            tuple((segment.kind, segment.name, _read_written(segment)) for segment in self.segments),
            None if self.spots is None else tuple(_read_written(spot) for spot in self.spots),
            self.section_name,
        )


def list_targets(mine: PairSide, other: PairSide, *, created_lang: str, rules: RuleSet) -> dict[str, DraftTarget]:
    """이쪽(mine) 언어로 옮길 블록들 — 다른 언어의 차례. 이쪽에 없는 블록, 문서를 만든 언어가 아닌 쪽에서 글이 똑같고 옮길 글자가 있는 블록, 글자의 절반 넘게 다른 언어로
    남은 블록(pair_wrong_lang). 확인하지 않은 초안에서는 옮기지 않고(사람이 읽지 않은 글이 두 언어로 번진다), 자리를 하나씩 맞출 수 없는 블록(종류 · 표 모양 · 상자가 다름,
    조각으로 못 뗌)은 뺀다 — 짝 검사가 그 까닭을 먼저 알린다."""
    targets: dict[str, DraftTarget] = {}
    for block_id, block in other.blocks.items():
        if block.ref.is_draft:
            continue
        target = _build_target(mine, other, block, block_id, created_lang, rules)
        if target is not None:
            targets[block_id] = target
    return targets


def build_batches(targets: Iterable[DraftTarget]) -> list[list[str]]:
    """화면이 한 요청에 하나씩 보낼 묶음 — 블록 표지의 목록. 큰 블록은 혼자 한 묶음이다."""
    return [[target.block_id for target in batch] for batch in pack(targets, lambda target: (target.chars, max(1, len(target.asked))))]


def pack(items: Iterable[Item], measure: Callable[[Item], tuple[int, int]]) -> list[list[Item]]:
    """앞에서부터 MAX_BATCH_CHARS자 · MAX_BATCH_PIECES조각까지 — 하나가 한도를 넘으면 그것만으로 한 묶음."""
    batches: list[list[Item]] = []
    chars = pieces = 0
    for item in items:
        more_chars, more_pieces = measure(item)
        if not batches or chars + more_chars > MAX_BATCH_CHARS or pieces + more_pieces > MAX_BATCH_PIECES:
            batches.append([])
            chars = pieces = 0
        batches[-1].append(item)
        chars, pieces = chars + more_chars, pieces + more_pieces
    return batches


def _build_target(mine: PairSide, other: PairSide, block: PairBlock, block_id: str, created_lang: str, rules: RuleSet) -> DraftTarget | None:
    ours = mine.blocks.get(block_id)
    untranslated = None
    if ours is not None:
        untranslated = find_untranslated(mine, other, block_id)
        if untranslated is None or (untranslated == "same_text" and mine.lang == created_lang):
            return None
    segments = read_segments(other, block_id)
    if segments is None:
        return None
    section_name = find_section_name(rules, segments[0].text, mine.lang) if block.kind == "heading" and block.level == 1 else None
    asked = () if section_name is not None else tuple(n for n, segment in enumerate(segments) if needs_translation(segment.text, mine.lang))
    if ours is None:
        return DraftTarget(block_id, segments, None, asked, section_name=section_name)
    spots = read_spots(mine, other, block_id, segments)
    if spots is None:
        return None
    if untranslated == "same_text" and (spots[0].text == section_name if section_name is not None else not asked):
        return None  # 두 언어가 같아도 되는 글이다
    kept = frozenset(n for n in asked if spots[n].text != segments[n].text and is_translated(spots[n].text, mine.lang))
    return DraftTarget(block_id, segments, spots, tuple(n for n in asked if n not in kept), kept, section_name)


def read_spots(mine: PairSide, other: PairSide, block_id: str, segments: tuple[Segment, ...]) -> tuple[Segment, ...] | None:
    """이쪽 블록에서 글을 바꿔 쓸 자리(segments의 차례) — 하나씩 맞지 않거나, 글이 들어갈 칸이 원문에 없으면(모자란 칸은 파서가 채웠다) None."""
    ours, theirs = mine.blocks[block_id], other.blocks[block_id]
    if ours.kind != theirs.kind or ours.table != theirs.table:
        return None
    spots = read_segments(mine, block_id)
    if spots is None or not is_same_shape(spots, segments):
        return None
    matched = match_segments(spots, segments)
    if any(spot.start == spot.end and segment.text for spot, segment in zip(matched, segments, strict=True)):
        return None
    return matched


def _read_written(segment: Segment) -> str:
    return segment.raw if segment.text else ""  # 빈 칸의 빈칸 수는 글이 아니다(표 창이 줄을 다시 맞춘다)
