"""검토 판정 한 곳(D33) — 이 사람이 판의 차수 · 의견 · 글에 무엇을 할 수 있는지. 순수: 부르는 쪽이 읽은 행만 본다(DB 없음).
쓰기(rounds · threads)는 여기 목록에 있을 때만 하고 응답의 actions도 이 목록 그대로다 — 화면은 이것만 보고 단추를 그린다.

사람은 셋으로 갈린다: 작성자(그 판 원문 가운데 하나라도 — 검토자였다가 작성자가 된 사람은 둘 다) · 여닫는 사람(작성자나 관리자 —
얼림과 같은 사람) · 참여자(여닫는 사람과, 보낸 적 있는 모든 차수의 검토자). 초안 차수는 아직 부탁하지 않은 것이라 여닫는 사람에게만 보이고
그 검토자도 참여자가 아니다. 판이 초안이 아니면(얼림 · 발행) 모두 읽기만 한다."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from app.documents.models import Revision
from app.review.models import ReviewMessage, ReviewRound, ReviewRoundReviewer, ReviewThread

ReviewAction = Literal["open_round", "comment", "suggest"]
RoundAction = Literal["edit", "send", "discard", "close", "done", "undo_done"]
ThreadAction = Literal["accept", "unaccept", "reject", "resolve", "reopen", "reply"]
MessageAction = Literal["edit", "delete"]


@dataclass(frozen=True)
class RoundMembers:
    """차수 하나와 그 검토자(넣은 차례)."""

    round: ReviewRound
    reviewers: tuple[ReviewRoundReviewer, ...]

    def find_reviewer(self, login_id: str) -> ReviewRoundReviewer | None:
        return next((reviewer for reviewer in self.reviewers if reviewer.login_id == login_id), None)


@dataclass(frozen=True)
class ReviewAccess:
    login_id: str
    is_admin: bool
    is_draft: bool  # 판이 초안
    written_langs: frozenset[str]  # 이 사람이 작성자인 원문의 언어
    active: RoundMembers | None  # 초안이거나 열린 차수 — 한 판에 하나뿐이다
    has_reviewed: bool  # 보낸 적 있는 차수 어느 하나의 검토자

    @property
    def is_author(self) -> bool:
        return bool(self.written_langs)

    @property
    def is_manager(self) -> bool:
        """차수를 여닫고 의견을 거절 · 닫기 · 다시 열기 하는 사람."""
        return self.is_author or self.is_admin

    @property
    def is_participant(self) -> bool:
        return self.is_manager or self.has_reviewed

    def can_see_round(self, review_round: ReviewRound) -> bool:
        return review_round.state != "draft" or self.is_manager

    def list_review_actions(self) -> list[ReviewAction]:
        """판에 할 수 있는 것 — 새 차수 열기, 새 의견 · 고침 제안(제안은 검토자만 — 작성자는 원문을 바로 고친다)."""
        if not self.is_draft:
            return []
        if self.active is None:
            return ["open_round"] if self.is_manager else []
        if self.active.round.state != "open":
            return []
        if self.active.find_reviewer(self.login_id) is not None:
            return ["comment", "suggest"]
        return ["comment"] if self.is_author else []  # 관리자라도 참여자가 아니면 새 의견은 달지 않는다

    def list_round_actions(self, members: RoundMembers) -> list[RoundAction]:
        state = members.round.state
        if not self.is_draft or state == "closed":
            return []
        if state == "draft":
            return ["edit", "send", "discard"] if self.is_manager else []
        actions: list[RoundAction] = ["edit", "close"] if self.is_manager else []
        mine = members.find_reviewer(self.login_id)
        if mine is not None:
            actions.append("done" if mine.done_at is None else "undo_done")
        return actions

    def list_thread_actions(self, thread: ReviewThread, *, is_applicable: bool = True, is_revertable: bool = True) -> list[ThreadAction]:
        """is_applicable — 서버가 그 제안을 지금 원문에 넣을 수 있는지. 못 넣으면 받기를 빼 작성자가 직접 고치고 닫게 한다. is_revertable — 받은 글이 원문에
        그대로 있는지. 사라졌으면(저장 기록으로 되돌렸거나 손으로 고쳤다) 취소할 것이 없으니 그냥 다시 연다 — 받은 채로 갇히지 않게."""
        if not self.is_draft:
            return []
        actions: list[ThreadAction] = []
        is_writer = thread.lang in self.written_langs
        if thread.state == "open":
            if thread.kind == "suggestion" and is_writer and is_applicable:
                actions.append("accept")
            if self.is_manager:
                # 거절은 제안에만 — 의견 · 따라 고칠 것은 "반영함"이거나 그냥 닫기다
                actions += ["reject", "resolve"] if thread.kind == "suggestion" else ["resolve"]
        elif thread.state == "accepted" and is_revertable:
            if is_writer:
                actions.append("unaccept")
        elif self.is_manager:
            actions.append("reopen")
        if self.is_participant:
            actions.append("reply")
        return actions

    def list_message_actions(
        self, thread: ReviewThread, messages: Sequence[ReviewMessage], message: ReviewMessage, *, has_follow_up: bool
    ) -> list[MessageAction]:
        """참여자의 자기 글이고 뒤에 글이 없을 때만 — 답을 받은 글이 뒤에서 바뀌지 않게, 차수에서 뺀 검토자가 남긴 글을 나중에 바꾸지 않게.
        messages는 그 의견의 글 모두(쓴 차례)."""
        if not self.is_draft or not self.is_participant or thread.state != "open":
            return []
        if message.author != self.login_id or message is not messages[-1]:
            return []
        # 받았다가 취소했거나 다시 연 의견 — 다른 언어의 따라 고칠 것이 이 의견을 가리키는 동안은 남겨 둔다
        return ["edit"] if has_follow_up and is_opening_message(thread, messages, message) else ["edit", "delete"]


def is_opening_message(thread: ReviewThread, messages: Sequence[ReviewMessage], message: ReviewMessage) -> bool:
    """의견의 본문인지 — 지우면 의견째 사라지고, 제안이면 제안 글도 함께 고친다. 따라 고칠 것에는 본문이 없다(글은 모두 답글)."""
    return thread.kind != "follow_up" and message is messages[0]


def build_access(
    revision: Revision, authors: Mapping[str, str], rounds: Sequence[RoundMembers], *, login_id: str, sysadmin: bool
) -> ReviewAccess:
    """authors — 판에 있는 언어마다 그 원문의 작성자, rounds — 그 판의 모든 차수(초안까지)."""
    return ReviewAccess(
        login_id=login_id,
        is_admin=sysadmin,
        is_draft=revision.state == "draft",
        written_langs=frozenset(lang for lang, author in authors.items() if author == login_id),
        active=next((members for members in rounds if members.round.state != "closed"), None),
        has_reviewed=any(members.round.state != "draft" and members.find_reviewer(login_id) is not None for members in rounds),
    )
