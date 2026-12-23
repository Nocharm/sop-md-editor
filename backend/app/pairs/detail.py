"""한 문단 보기(설계 §15 S17) — 짝 보기의 한 행에 든 조항, 언어마다의 글 조각과 칠할 수, 앱이 먼저 견준 것을 붙인다. 행은 짝 보기와 같은 함수로 만든다(ai/views.py)."""

from app.ai.segments import blank_opaque, read_segments
from app.ai.views import Icons, PairView, build_view_rows
from app.dialect import Utf16Index
from app.pairs.check import PairSide
from app.pairs.excerpts import find_number_marks
from app.pairs.facts import list_facts
from app.pairs.rows import name_heading, read_places
from app.pairs.schemas import PairDetailOut, PairFactOut, PairPieceOut, PairRowOut, PlaceOut


def build_pair_detail(view: PairView, icons: Icons, block_id: str) -> PairDetailOut | None:
    """그 행이 없으면(지워진 문단) None."""
    rows = build_view_rows(view, icons, {block_id})
    if not rows:
        return None
    sides = {lang: stored.side for lang, stored in view.stored.items()}
    place = read_places(sides).get(block_id)  # 문서 머리의 행은 어느 조항에도 들지 않는다
    heading = name_heading(sides, place.heading if place is not None else None, created_lang=view.created_lang)
    return PairDetailOut(
        row=rows[0],
        place=PlaceOut(number=heading.number, names=dict(heading.names)),
        pieces={lang: _read_pieces(side, block_id) for lang, side in sides.items() if getattr(rows[0], lang) is not None},
        facts=[PairFactOut(kind=fact.kind, en=fact.en, ko=fact.ko, is_same=fact.is_same) for fact in list_facts(sides, block_id, source_lang=_pick_source_lang(view, rows[0]))],
    )


def _pick_source_lang(view: PairView, row: PairRowOut) -> str:
    """어느 쪽을 보고 읽나 — 한쪽만 확인 안 한 초안이면 다른 쪽이 원문이고, 아니면 문서를 만든 언어."""
    drafts = [lang for lang, cell in (("en", row.en), ("ko", row.ko)) if cell is not None and cell.is_draft]
    return {"en": "ko", "ko": "en"}[drafts[0]] if len(drafts) == 1 else view.created_lang


def _read_pieces(side: PairSide, block_id: str) -> list[PairPieceOut] | None:
    """글 조각(원문 차례) — 조각으로 뗄 수 없는 문단(코드 · 읽지 못한 흐름도 · 굳은 줄바꿈)과 문서 머리는 None."""
    segments = read_segments(side, block_id, keeps_labels=True)
    if segments is None:
        return None
    pieces: list[PairPieceOut] = []
    for segment in segments:
        index = Utf16Index(segment.text)
        marks = find_number_marks(blank_opaque(segment.text, side.numbers))  # 아이콘 열쇠 · 주소 속의 수와 링크의 번호는 칠하지 않는다
        pieces.append(PairPieceOut(kind=segment.kind, text=segment.text, marks=[(index.to_utf16(start), index.to_utf16(end)) for start, end in marks]))
    return pieces
