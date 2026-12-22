"""짝 줄 · 짝 행(D26 · D27) — 같은 자리 전환이 갈 줄과 짝 보기의 행. 판정은 app.pairs.check 하나를 쓰고 여기는 그것을 줄 · 행으로 늘어놓는다.
HTML을 그리려 documents.compare를 들이므로 순수 app.pairs 밖에 두고 __init__이 다시 내보내지 않는다."""

import bisect
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from app.dialect import IconView, Issue
from app.documents.compare import FRONT_MATTER_ID, render_blocks_html, render_front_matter_html
from app.pairs.check import PRIMARY_LANG, PairSide, _find_text_start, check_pairs, find_insert_spot

SECONDARY_LANG = "ko"  # 짝 보기의 둘째 쪽 — 영어 → 한국어 차례(U13)


@dataclass(frozen=True)
class PairRow:
    block_id: str
    sides: Mapping[str, tuple[int, str] | None]  # 언어 → (줄, 미리보기 HTML), 그 언어에 없으면 None
    issues: tuple[tuple[str, Issue], ...]  # (검사를 돌린 쪽 언어, 이슈) — 줄 · 고침은 그 언어 원문 기준


def find_pair_line(source: PairSide, target: PairSide, line: int) -> tuple[int, bool]:
    """source의 line(0부터)에 있는 블록의 target 짝 줄과 짝을 찾았는지. 블록 밖이면 — 머리 · 첫 블록 앞은 (0, True), 빈 줄 · 글 끝 너머는
    바로 앞 블록의 짝으로. 짝이 없으면 그 블록을 target에 넣을 자리의 줄과 False."""
    blocks = source._blocks
    starts = [_find_text_start(block.ref) for block in blocks.values()]
    index = bisect.bisect_right(starts, line) - 1  # 블록은 원문 차례 — 줄이 시작한 마지막 블록(그 블록 끝 너머의 빈 줄도 이 블록에 붙는다)
    if index < 0:
        return 0, True
    block_id = list(blocks)[index]
    partner = target._blocks.get(block_id)
    if partner is not None:
        return partner.ref.line_start, True
    return find_insert_spot(target, source, block_id)[1], False


def build_pair_rows(en: PairSide, ko: PairSide, *, icons: Mapping[str, Mapping[str, IconView]]) -> list[PairRow]:
    """머리 행 + 짝 블록 행. 차례는 영어 차례이고 한국어에만 있는 블록은 한국어에서 바로 앞 짝 블록의 행 뒤에(짝 블록이 앞에 없으면 머리 행 뒤)."""
    en_html = render_blocks_html(en.parsed, icons=icons[en.lang])
    ko_html = render_blocks_html(ko.parsed, icons=icons[ko.lang])
    en_blocks, ko_blocks = en._blocks, ko._blocks
    issues = _group_issues(en, ko)
    ko_after: dict[str | None, list[str]] = {}  # 한국어의 앞 짝 블록(없으면 None) → 그 뒤의 한국어만 있는 블록
    anchor: str | None = None
    for block_id in ko_blocks:
        if block_id in en_blocks:
            anchor = block_id
        else:
            ko_after.setdefault(anchor, []).append(block_id)
    rows = [_build_front_matter_row(en, ko, issues)]
    rows.extend(_build_row(block_id, en_blocks, ko_blocks, en_html, ko_html, issues) for block_id in ko_after.get(None, []))
    for block_id in en_blocks:
        rows.append(_build_row(block_id, en_blocks, ko_blocks, en_html, ko_html, issues))
        rows.extend(_build_row(extra, en_blocks, ko_blocks, en_html, ko_html, issues) for extra in ko_after.get(block_id, []))
    return rows


def _group_issues(en: PairSide, ko: PairSide) -> dict[str | None, list[tuple[str, Issue]]]:
    grouped: dict[str | None, list[tuple[str, Issue]]] = {}
    for side, other in ((en, ko), (ko, en)):
        for issue in check_pairs(side, other):
            grouped.setdefault(issue.block_id, []).append((side.lang, issue))
    return grouped


def _build_front_matter_row(en: PairSide, ko: PairSide, issues: Mapping[str | None, list[tuple[str, Issue]]]) -> PairRow:
    sides = {side.lang: (0, render_front_matter_html(side.parsed.front_matter)) for side in (en, ko)}
    return PairRow(FRONT_MATTER_ID, sides, tuple(issues.get(None, ())))


def _build_row(
    block_id: str,
    en_blocks: Mapping[str, Any],
    ko_blocks: Mapping[str, Any],
    en_html: Mapping[str, str],
    ko_html: Mapping[str, str],
    issues: Mapping[str | None, list[tuple[str, Issue]]],
) -> PairRow:
    sides: dict[str, tuple[int, str] | None] = {PRIMARY_LANG: None, SECONDARY_LANG: None}
    for lang, blocks, html in ((PRIMARY_LANG, en_blocks, en_html), (SECONDARY_LANG, ko_blocks, ko_html)):
        block = blocks.get(block_id)
        if block is not None:
            sides[lang] = (block.ref.line_start, html.get(block_id, ""))
    return PairRow(block_id, sides, tuple(issues.get(block_id, ())))
