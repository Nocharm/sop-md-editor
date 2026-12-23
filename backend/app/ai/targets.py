"""초안을 받을 블록 고르기와 묶기(D78 · D79) — **번역하지 않은 블록뿐이다. 사람이 쓴 글(반쯤 옮긴 것까지)은 대상이 되지 않는다.** 대상인 표 안에서도 사람이 쓴 칸은 건드리지 않는다
(segments.can_replace). 짝 보기의 can_draft · 상태의 묶음 · 초안 요청이 모두 list_targets 하나를 본다. 순수 — stdlib · 순수한 app.pairs · app.dialect · app.templates.rules만."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from functools import cached_property
from typing import TypeVar

from app.ai.segments import Segment, can_replace, is_same_shape, match_segments, needs_translation, read_segments
from app.pairs.check import PairBlock, PairSide, find_untranslated
from app.pairs.verdicts import CheckPair
from app.templates.rules import RuleSet, find_section_name

MAX_BATCH_CHARS = 2_000  # 한 번에 물을 글자 수 — 올리면 한 번이 길어져(답 ≈ 1,000토큰) 멈춤이 늦고, 내리면 부르는 수가 는다
MAX_BATCH_PIECES = 40  # 한 번에 물을 조각 수 — 짧은 칸이 많은 표에서 답의 JSON이 길어지지 않게
MAX_CHECK_CHARS = 4_000  # 번역 확인 한 번에 물을 두 쪽 글자 수의 합 — 짝마다 두 글이 가니 초안(2,000)의 두 배. 답은 짝마다 한 줄이라 길어지지 않는다
MAX_CHECK_PAIRS = 20  # 번역 확인 한 번에 물을 짝 수 — 한 요청의 block_ids 상한이기도 하다
MAX_BLOCK_CHARS = 8_000  # 블록 하나의 상한(too_long) — 나눠 물어도 요청 하나의 240초 안에 다 모이지 않는다

_MANY_TEXTS = frozenset({"table", "flowchart"})  # 글이 여럿인 블록 — 하나하나 누가 썼는지 본다. 문단 · 제목은 블록 하나로 정한다(find_untranslated)

Item = TypeVar("Item")


@dataclass(frozen=True)
class DraftTarget:
    """번역할 블록 하나 — 글은 다른 언어의 것, 자리는 이쪽 것."""

    block_id: str
    segments: tuple[Segment, ...]  # 다른 언어의 글 조각(원문 차례)
    spots: tuple[Segment, ...] | None  # 이쪽 블록의 같은 자리(segments의 차례) — 이쪽에 없는 블록이면 None
    asked: tuple[int, ...]  # 모델에 물을 조각의 번호 — 나머지는 다른 언어의 글을 그대로 베낀다
    kept: frozenset[int] = frozenset()  # 사람이 쓴 조각 — 거의 번역 안 한 표에서도 그 칸은 물을 것이 있든 없든 그대로 둔다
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
    """이쪽(mine) 언어로 옮길 블록들 — 다른 언어의 차례. 이쪽에 없는 블록, 그리고 문서를 만든 언어가 아닌 쪽에서 글이 똑같고 옮길 글자가 있는 블록과 글자의 절반 넘게 다른 언어로
    남은 블록(pair_wrong_lang). **만든 언어 쪽은 없는 블록뿐이다** — 거기 있는 글은 원본이라, 그 안의 다른 언어 문장(지침서 제목)도 사람이 쓴 것이다. 확인하지 않은 초안에서는 옮기지
    않고(사람이 읽지 않은 글이 두 언어로 번진다), 자리를 하나씩 맞출 수 없는 블록(종류 · 표 모양 · 상자가 다름, 조각으로 못 뗌)은 뺀다 — 짝 검사가 그 까닭을 먼저 알린다."""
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


def build_check_batches(pairs: Iterable[CheckPair]) -> list[list[str]]:
    """번역 확인으로 화면이 한 요청에 하나씩 보낼 묶음 — 안 본 짝의 블록 표지 목록(MAX_CHECK_CHARS자 · MAX_CHECK_PAIRS짝). 큰 짝은 혼자 한 묶음이다."""
    return [[pair.block_id for pair in batch] for batch in pack(pairs, lambda pair: (pair.chars, 1), max_chars=MAX_CHECK_CHARS, max_pieces=MAX_CHECK_PAIRS)]


def pack(
    items: Iterable[Item], measure: Callable[[Item], tuple[int, int]], *, max_chars: int = MAX_BATCH_CHARS, max_pieces: int = MAX_BATCH_PIECES
) -> list[list[Item]]:
    """앞에서부터 max_chars자 · max_pieces조각까지(기본은 초안의 한도, 번역 확인은 제 한도를 준다) — 하나가 한도를 넘으면 그것만으로 한 묶음."""
    batches: list[list[Item]] = []
    chars = pieces = 0
    for item in items:
        more_chars, more_pieces = measure(item)
        if not batches or chars + more_chars > max_chars or pieces + more_pieces > max_pieces:
            batches.append([])
            chars = pieces = 0
        batches[-1].append(item)
        chars, pieces = chars + more_chars, pieces + more_pieces
    return batches


def _build_target(mine: PairSide, other: PairSide, block: PairBlock, block_id: str, created_lang: str, rules: RuleSet) -> DraftTarget | None:
    ours = mine.blocks.get(block_id)
    if ours is not None and (mine.lang == created_lang or find_untranslated(mine, other, block_id) is None):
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
    if section_name is not None:
        return DraftTarget(block_id, segments, spots, (), section_name=section_name) if spots[0].text != section_name else None
    pairs = list(zip(spots, segments, strict=True))
    kept = frozenset(n for n, pair in enumerate(pairs) if block.kind in _MANY_TEXTS and not can_replace(*pair, mine.lang))
    asked = tuple(n for n in asked if n not in kept)
    if not asked and all(n in kept or _read_written(spot) == (segment.copy if segment.text else "") for n, (spot, segment) in enumerate(pairs)):
        return None  # 바꿀 것이 없다 — 두 언어가 같아도 되는 글이거나, 남은 칸이 모두 사람이 쓴 것이다
    return DraftTarget(block_id, segments, spots, asked, kept)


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
