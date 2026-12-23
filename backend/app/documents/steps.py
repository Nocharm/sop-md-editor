"""작성 → 검토 → 확정 → EQUIS 등록 · 승인 → 발행(설계 S18) — 판이 어디까지 왔는지. 판정은 여기 한 곳이고 문서 화면 · 편집 화면 · 내 할 일이 이것을 쓴다."""

from typing import Literal

StepKey = Literal["write", "review", "confirm", "register", "publish"]
StepState = Literal["done", "skipped", "now", "todo"]  # skipped — 검토 차수를 연 적 없이 지나왔다
STEP_KEYS: tuple[StepKey, ...] = ("write", "review", "confirm", "register", "publish")


def find_current_step(state: str, *, is_review_open: bool = False, has_closed_round: bool = False, is_approved: bool = False) -> StepKey | None:
    """지금 할 단계 — 발행이 끝났으면 None. is_approved는 EQUIS가 이 판의 Rev.를 현행으로 알린 것이다."""
    if state == "published":
        return None
    if state == "frozen":
        return "publish" if is_approved else "register"
    if is_review_open:
        return "review"
    return "confirm" if has_closed_round else "write"


def list_steps(state: str, *, is_review_open: bool = False, has_closed_round: bool = False, is_approved: bool = False) -> list[tuple[StepKey, StepState]]:
    """다섯 단계의 상태 — 늘 다섯이고 차례도 같다."""
    current = find_current_step(state, is_review_open=is_review_open, has_closed_round=has_closed_round, is_approved=is_approved)
    now_at = STEP_KEYS.index(current) if current is not None else len(STEP_KEYS)
    steps: list[tuple[StepKey, StepState]] = []
    for index, key in enumerate(STEP_KEYS):
        if index == now_at:
            steps.append((key, "now"))
        elif index > now_at:
            steps.append((key, "todo"))
        else:
            steps.append((key, "skipped" if key == "review" and not has_closed_round else "done"))
    return steps
