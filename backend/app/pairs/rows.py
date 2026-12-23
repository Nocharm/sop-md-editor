"""짝 줄 · 짝 행(D26 · D27) — 같은 자리 전환이 갈 줄과 짝 보기의 행. 판정은 app.pairs.check 하나를 쓰고 여기는 그것을 줄 · 행으로 늘어놓는다.
HTML을 그리려 documents.compare를 들이므로 순수 app.pairs 밖에 두고 __init__이 다시 내보내지 않는다."""

import bisect
import hashlib
from collections.abc import Iterator, Mapping
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field
from typing import NamedTuple

from app.dialect import IconView, Issue
from app.documents.compare import FRONT_MATTER_ID, render_blocks_html, render_front_matter_html
from app.pairs.check import PRIMARY_LANG, TEXT_HASH_CHARS, PairBlock, PairSide, _find_text_start, check_pairs, find_insert_spot
from app.pairs.verdicts import HashKey, PairVerdict, pick_suspect

SECONDARY_LANG = "ko"  # 짝 보기의 둘째 쪽 — 영어 → 한국어 차례(U13)


class PairCell(NamedTuple):
    """한 행의 한 언어."""

    line: int
    html: str  # 미리보기 HTML(목록 · 인용 · 상자 안이면 감싸개째)
    text_hash: str  # 적어 둔 조항 번호를 뺀 블록 글의 해시 — 화면이 본 글을 확인 · 버리기에 돌려보낸다
    is_draft: bool = False  # AI가 쓰고 사람이 아직 확인하지 않음
    can_draft: bool = False  # 번역하지 않은 블록이고 이 사람이 쓸 수 있다


@dataclass(frozen=True)
class PairRow:
    block_id: str
    sides: Mapping[str, PairCell | None]  # 언어 → 칸, 그 언어에 없으면 None
    issues: tuple[tuple[str, Issue], ...]  # (검사를 돌린 쪽 언어, 이슈) — 줄 · 고침은 그 언어 원문 기준
    chapter: str | None = None  # 이 행이 든 장 — 바로 위(제 자신 포함) 1단계 제목의 표지, 첫 장 앞이면 None
    suspect: PairVerdict | None = None  # 지금 두 글의 해시에 남은 AI 의심(닫은 것도) — 의심이 없는 짝은 None(D81)


def find_pair_line(source: PairSide, target: PairSide, line: int) -> tuple[int, bool]:
    """source의 line(0부터)에 있는 블록의 target 짝 줄과 짝을 찾았는지. 블록 밖이면 — 머리 · 첫 블록 앞은 (0, True), 빈 줄 · 글 끝 너머는
    바로 앞 블록의 짝으로. 짝이 없으면 그 블록을 target에 넣을 자리의 줄과 False."""
    blocks = source.blocks
    starts = [_find_text_start(block.ref) for block in blocks.values()]
    index = bisect.bisect_right(starts, line) - 1  # 블록은 원문 차례 — 줄이 시작한 마지막 블록(그 블록 끝 너머의 빈 줄도 이 블록에 붙는다)
    if index < 0:
        return 0, True
    block_id = list(blocks)[index]
    partner = target.blocks.get(block_id)
    if partner is not None:
        return partner.ref.line_start, True
    return find_insert_spot(target, source, block_id)[1], False


def build_pair_rows(
    en: PairSide,
    ko: PairSide,
    *,
    icons: Mapping[str, Mapping[str, IconView]],
    draftable: Mapping[str, AbstractSet[str]] | None = None,
    verdicts: Mapping[HashKey, PairVerdict] | None = None,
    only: AbstractSet[str] | None = None,
) -> list[PairRow]:
    """머리 행 + 짝 블록 행. 차례는 영어 차례이고 한국어에만 있는 블록은 한국어에서 바로 앞 짝 블록의 행 뒤에(짝 블록이 앞에 없으면 머리 행 뒤). draftable은 언어마다 AI 초안을
    받을 수 있는 블록(app.ai.targets), verdicts는 저장된 번역 확인 결과(해시 열쇠), only가 있으면 그 표지의 행만 — **짝 보기 전체와 AI가 바꾼 몇 행이 같은 함수에서 나온다.**"""
    sides = {PRIMARY_LANG: en, SECONDARY_LANG: ko}
    html = {lang: render_blocks_html(side.parsed, side.tree, icons=icons[lang], only=only) for lang, side in sides.items()}
    issues = _group_issues(en, ko)
    rows = [_build_front_matter_row(en, ko, issues)] if only is None or FRONT_MATTER_ID in only else []
    for block_id, place in read_places(sides).items():
        if only is not None and block_id not in only:
            continue
        cells = {
            lang: _build_cell(side.blocks.get(block_id), html[lang], can_draft=block_id in (draftable or {}).get(lang, ())) for lang, side in sides.items()
        }
        suspect = pick_suspect(en.blocks.get(block_id), ko.blocks.get(block_id), verdicts, lang=PRIMARY_LANG) if verdicts else None
        rows.append(PairRow(block_id, cells, tuple(issues.get(block_id, ())), place.chapter, suspect))
    return rows


@dataclass(frozen=True)
class RowPlace:
    """행이 문서의 어디인지 — 바로 위(제 자신 포함) 제목의 표지. 첫 제목 앞이면 None."""

    chapter: str | None  # 1단계 제목
    heading: str | None  # 가장 가까운 제목


@dataclass(frozen=True)
class HeadingName:
    """제목 하나를 부르는 말."""

    number: str = ""  # 앱이 센 조항 번호
    names: Mapping[str, str] = field(default_factory=dict)  # 언어 → 제목 글, 그 제목이 없는 언어는 빠진다


def read_places(sides: Mapping[str, PairSide]) -> dict[str, RowPlace]:
    """행의 차례대로 블록 표지 → 그 자리. **어느 장 · 조항인지의 판정은 여기 한 곳** — 짝 보기의 행, 점검 보고서의 장마다 수, 한 행 보기가 같은 것을 쓴다. 한 언어뿐이면 그 원문의 차례."""
    en, ko = (sides[lang].blocks if lang in sides else {} for lang in (PRIMARY_LANG, SECONDARY_LANG))
    places: dict[str, RowPlace] = {}
    chapter = heading = None
    for block_id in _iter_row_ids(en, ko):
        block = en.get(block_id) or ko[block_id]
        if block.kind == "heading":
            heading = block_id
            chapter = block_id if block.level == 1 else chapter
        places[block_id] = RowPlace(chapter, heading)
    return places


def name_heading(sides: Mapping[str, PairSide], block_id: str | None, *, created_lang: str) -> HeadingName:
    """제목의 번호와 두 언어 이름 — 번호는 문서를 만든 언어의 것이 먼저다. 번역하는 동안 다른 언어에는 빠진 조항만큼 번호가 당겨져 있어, 두 조항이 같은 번호로 보인다."""
    found = {lang: side.blocks[block_id] for lang, side in sides.items() if block_id is not None and block_id in side.blocks}
    numbers = [found[lang].number for lang in sorted(found, key=lambda lang: lang != created_lang)]
    return HeadingName(next((number for number in numbers if number), ""), {lang: block.plain for lang, block in found.items()})


def _iter_row_ids(en: Mapping[str, PairBlock], ko: Mapping[str, PairBlock]) -> Iterator[str]:
    """행의 차례대로 블록 표지."""
    ko_after: dict[str | None, list[str]] = {}  # 한국어의 앞 짝 블록(없으면 None) → 그 뒤의 한국어만 있는 블록
    anchor: str | None = None
    for block_id in ko:
        if block_id in en:
            anchor = block_id
        else:
            ko_after.setdefault(anchor, []).append(block_id)
    yield from ko_after.get(None, [])
    for block_id in en:
        yield block_id
        yield from ko_after.get(block_id, [])


def _group_issues(en: PairSide, ko: PairSide) -> dict[str | None, list[tuple[str, Issue]]]:
    grouped: dict[str | None, list[tuple[str, Issue]]] = {}
    for side, other in ((en, ko), (ko, en)):
        for issue in check_pairs(side, other):
            grouped.setdefault(issue.block_id, []).append((side.lang, issue))
    return grouped


def _build_front_matter_row(en: PairSide, ko: PairSide, issues: Mapping[str | None, list[tuple[str, Issue]]]) -> PairRow:
    cells = {side.lang: PairCell(0, render_front_matter_html(side.parsed.front_matter), _hash_front_matter(side.parsed.front_matter)) for side in (en, ko)}
    return PairRow(FRONT_MATTER_ID, cells, tuple(issues.get(None, ())))


def _hash_front_matter(meta: Mapping[str, str]) -> str:
    return hashlib.sha256(repr(sorted(meta.items())).encode()).hexdigest()[:TEXT_HASH_CHARS]


def _build_cell(block: PairBlock | None, html: Mapping[str, str], *, can_draft: bool) -> PairCell | None:
    if block is None:
        return None
    return PairCell(block.ref.line_start, html.get(block.ref.id or "", ""), block.text_hash, block.ref.is_draft, can_draft)
