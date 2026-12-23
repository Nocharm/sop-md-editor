"""조각 고치기 — 한 문단 보기(설계 §15 S17)에서 사람이 고친 글과 점검 보고서의 수정안을 원문의 제자리에 쓴다. 표 모양 · 상자 · 번호는 조각에 없어 바뀌지 않고, 쓰는 길은 저장과 같다
(ai/writing.py — 그 언어의 작성자만, 초안 판에서만, 사람이 친 저장처럼 자동 저장 기록). 모델을 부르지 않아 AI가 꺼져도 된다."""

from collections.abc import Sequence
from dataclasses import dataclass

from app.ai.insert import plan_texts
from app.ai.views import PairView
from app.ai.writing import Seen, WritePlan, is_as_seen, write_plan
from app.documents.models import Lang
from app.errors import raise_rule
from app.text_input import MAX_SOURCE_CHARS


@dataclass(frozen=True)
class PieceOutcome:
    view: PairView  # 쓴 뒤의 두 언어
    changed: tuple[str, ...]  # 화면이 본 뒤로 두 글 가운데 하나가 바뀌어 쓰지 않은 문단


async def change_pieces(
    *, revision_id: int, lang: Lang, block_id: str, seen: Seen, texts: Sequence[str], is_confirmed: bool, actor: str
) -> PieceOutcome:
    """texts는 read_segments의 차례대로 하나씩 — 달라진 것만 바꾼다. is_confirmed면 확인 안 한 초안의 표시도 함께 뗀다(글이 그대로면 확인만)."""
    view, plan = await write_plan(
        revision_id, lang, actor, [block_id], lambda latest: _plan_change(latest, lang, block_id, seen, texts, is_confirmed=is_confirmed)
    )
    return PieceOutcome(view, tuple(plan.lost))


def _plan_change(view: PairView, lang: Lang, block_id: str, seen: Seen, texts: Sequence[str], *, is_confirmed: bool) -> WritePlan:
    mine = view.get_side(lang)
    if not is_as_seen(view, lang, block_id, seen):
        return WritePlan(mine, lost={block_id: "changed"})
    plan = plan_texts(mine, view.get_other(lang), block_id, texts, is_confirmed=is_confirmed)
    if plan is None:
        raise_rule(409, "pieces_changed_shape")
    is_too_long = len(plan.side.parsed.source) > max(MAX_SOURCE_CHARS, len(mine.parsed.source))  # 넘겨 쓰면 그 뒤로 작성자가 저장하지 못한다
    if plan.problem is not None or is_too_long:
        raise_rule(422, "piece_text_invalid", reason=plan.problem or "too_long")
    return WritePlan(plan.side, (block_id,))
