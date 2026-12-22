"""검토 권한 표 — 누가(작성자 둘 · 지금 검토자 · 앞 차수 검토자 · 초안에만 든 사람 · 검토자였다가 작성자가 된 사람 · 관리자 · 남) × 무엇을 × 어떤 상태에."""

import pytest

from app.clock import now
from app.documents.models import Revision
from app.review.access import ReviewAccess, RoundMembers, build_access
from app.review.models import ReviewMessage, ReviewRound, ReviewRoundReviewer, ReviewThread

AUTHORS = {"ko": "ko.author", "en": "en.author"}
PEOPLE = ("ko.author", "en.author", "reviewer", "former", "drafted", "admin", "outsider")
MANAGERS = ("ko.author", "en.author", "admin")


def make_round(state: str, *reviewers: str, no: int = 1, done: tuple[str, ...] = ()) -> RoundMembers:
    members = tuple(ReviewRoundReviewer(login_id=login_id, done_at=now() if login_id in done else None) for login_id in reviewers)
    return RoundMembers(ReviewRound(no=no, state=state), members)


CLOSED_ROUND = make_round("closed", "former")
ROUNDS = {
    "none": (CLOSED_ROUND,),
    "draft": (make_round("draft", "drafted", no=2), CLOSED_ROUND),
    "open": (make_round("open", "reviewer", no=2), CLOSED_ROUND),
}


def access_of(login_id: str, *, state: str = "draft", rounds: str = "open", authors: dict[str, str] | None = None) -> ReviewAccess:
    return build_access(Revision(state=state), authors or AUTHORS, ROUNDS[rounds], login_id=login_id, sysadmin=login_id == "admin")


def make_thread(kind: str = "suggestion", state: str = "open", lang: str = "ko") -> ReviewThread:
    return ReviewThread(kind=kind, state=state, lang=lang)


def table(read: dict[str, list[str]]) -> dict[str, list[str]]:
    """할 수 있는 것이 있는 사람만 — 표에 없는 사람은 아무것도 못 한다."""
    return {who: actions for who, actions in read.items() if actions}


@pytest.mark.parametrize(
    ("rounds", "expected"),
    [
        ("none", {who: ["open_round"] for who in MANAGERS}),
        ("draft", {}),  # 이미 하나 있다 — 새로 열지 못하고, 아직 열리지 않아 의견도 없다
        ("open", {"ko.author": ["comment"], "en.author": ["comment"], "reviewer": ["comment", "suggest"]}),  # 관리자는 참여자가 아니면 새 의견을 못 단다
    ],
)
def test_who_can_open_a_round_and_leave_comments(rounds: str, expected: dict[str, list[str]]) -> None:
    assert table({who: access_of(who, rounds=rounds).list_review_actions() for who in PEOPLE}) == expected


@pytest.mark.parametrize(
    ("rounds", "expected"),
    [
        ("draft", {who: ["edit", "send", "discard"] for who in MANAGERS}),
        ("open", {**{who: ["edit", "close"] for who in MANAGERS}, "reviewer": ["done"]}),
        ("none", {}),  # 닫힌 차수
    ],
)
def test_who_can_change_a_round(rounds: str, expected: dict[str, list[str]]) -> None:
    assert table({who: access_of(who, rounds=rounds).list_round_actions(ROUNDS[rounds][0]) for who in PEOPLE}) == expected


def test_finish_turns_into_undo_for_that_reviewer_only() -> None:
    members = make_round("open", "reviewer", "former", done=("reviewer",))

    assert access_of("reviewer").list_round_actions(members) == ["undo_done"]
    assert access_of("former").list_round_actions(members) == ["done"]


def test_a_draft_round_is_seen_only_by_those_who_can_open_and_close_it() -> None:
    draft, closed = ROUNDS["draft"]

    assert [who for who in PEOPLE if access_of(who, rounds="draft").can_see_round(draft.round)] == list(MANAGERS)
    assert all(access_of(who, rounds="draft").can_see_round(closed.round) for who in PEOPLE)


REPLIERS = ("ko.author", "en.author", "reviewer", "former", "admin")  # 참여자 — 초안에만 든 사람은 아직 아니다


@pytest.mark.parametrize(
    ("kind", "state", "ko_author", "manager"),
    [
        ("suggestion", "open", ["accept", "reject", "resolve"], ["reject", "resolve"]),
        ("comment", "open", ["resolve"], ["resolve"]),
        ("follow_up", "open", ["resolve"], ["resolve"]),
        ("suggestion", "accepted", ["unaccept"], []),
        ("suggestion", "rejected", ["reopen"], ["reopen"]),
        ("comment", "resolved", ["reopen"], ["reopen"]),
        ("follow_up", "resolved", ["reopen"], ["reopen"]),
    ],
)
def test_who_can_do_what_with_a_korean_comment(kind: str, state: str, ko_author: list[str], manager: list[str]) -> None:
    """받기 · 받기 취소는 그 언어의 작성자만, 거절 · 닫기 · 다시 열기는 그 판의 작성자 누구나와 관리자, 답글은 참여자."""
    own = {"ko.author": ko_author, "en.author": manager, "admin": manager}

    read = {who: access_of(who).list_thread_actions(make_thread(kind, state)) for who in PEOPLE}

    assert table(read) == {who: [*own.get(who, []), "reply"] for who in REPLIERS}


def test_a_suggestion_that_cannot_go_in_has_no_accept() -> None:
    assert access_of("ko.author").list_thread_actions(make_thread(), is_applicable=False) == ["reject", "resolve", "reply"]


def test_reviewers_keep_replying_after_the_round_is_closed() -> None:
    assert access_of("former", rounds="none").list_thread_actions(make_thread()) == ["reply"]
    assert access_of("drafted", rounds="draft").list_thread_actions(make_thread()) == []


def test_a_reviewer_who_became_an_author_has_both_sides() -> None:
    access = access_of("reviewer", authors={"ko": "reviewer", "en": "en.author"})

    assert access.list_review_actions() == ["comment", "suggest"]
    assert access.list_round_actions(ROUNDS["open"][0]) == ["edit", "close", "done"]
    assert access.list_thread_actions(make_thread(lang="ko")) == ["accept", "reject", "resolve", "reply"]
    assert access.list_thread_actions(make_thread(lang="en")) == ["reject", "resolve", "reply"]


@pytest.mark.parametrize("state", ["frozen", "published"])
def test_nothing_can_be_done_once_the_revision_leaves_draft(state: str) -> None:
    for who in PEOPLE:
        access = access_of(who, state=state)
        assert access.list_review_actions() == []
        assert all(access.list_round_actions(members) == [] for members in ROUNDS["open"])
        assert access.list_thread_actions(make_thread()) == []
        assert access.list_message_actions(make_thread(), ReviewMessage(author=who), is_opening=True, is_last=True, has_follow_up=False) == []


@pytest.mark.parametrize(
    ("author", "thread_state", "is_opening", "is_last", "has_follow_up", "expected"),
    [
        ("reviewer", "open", True, True, False, ["edit", "delete"]),
        ("reviewer", "open", False, True, False, ["edit", "delete"]),
        ("reviewer", "open", True, False, False, []),  # 답을 받은 글
        ("former", "open", True, True, False, []),  # 남의 글
        ("reviewer", "accepted", True, True, False, []),
        ("reviewer", "rejected", False, True, False, []),
        ("reviewer", "resolved", False, True, False, []),
        ("reviewer", "open", True, True, True, ["edit"]),  # 따라 고칠 것이 가리키는 의견은 지우지 못한다
        ("reviewer", "open", False, True, True, ["edit", "delete"]),  # 그 의견의 답글은 지울 수 있다
    ],
)
def test_own_last_message_can_be_changed_while_the_comment_is_open(
    author: str, thread_state: str, is_opening: bool, is_last: bool, has_follow_up: bool, expected: list[str]
) -> None:
    message = ReviewMessage(author=author)

    actions = access_of("reviewer").list_message_actions(
        make_thread(state=thread_state), message, is_opening=is_opening, is_last=is_last, has_follow_up=has_follow_up
    )

    assert actions == expected


def test_admins_do_not_change_what_others_wrote() -> None:
    message = ReviewMessage(author="reviewer")

    assert access_of("admin").list_message_actions(make_thread(), message, is_opening=True, is_last=True, has_follow_up=False) == []
