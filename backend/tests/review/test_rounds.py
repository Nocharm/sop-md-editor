"""Review round tests — draft, send, edit, close, discard, finish, who sees a draft, what freezing leaves behind."""

from collections.abc import Iterator
from dataclasses import replace
from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, update

from app.db import SessionLocal
from app.models import Employee
from app.review import rounds
from app.review.context import ReviewContext
from app.review.models import ReviewRound, ReviewRoundReviewer
from app.settings import settings
from tests.documents import as_user, post_doc, run_async
from tests.documents.test_lifecycle import create_clean_revision, post_freeze, post_unfreeze
from tests.pdf import freeze_revision
from tests.review import (
    AUTHOR,
    OTHER,
    REVIEWER,
    call_round,
    days_from_today,
    get_overview,
    get_revision,
    list_event_payloads,
    open_round,
    patch_round,
    post_round,
    read_refusal,
)

LEFT = "left.person"  # 떠난 사람


@pytest.fixture
def left_person(client: TestClient) -> Iterator[str]:
    async def add() -> None:
        async with SessionLocal() as session:
            session.add(Employee(login_id=LEFT, name="Left Person", korean_name="떠난이", active=False, source="dev"))
            await session.commit()

    async def remove() -> None:
        async with SessionLocal() as session:
            await session.execute(delete(Employee).where(Employee.login_id == LEFT))
            await session.commit()

    run_async(client, add)
    yield LEFT
    run_async(client, remove)


def set_due_on(client: TestClient, round_id: int, days: int) -> None:
    async def write() -> None:
        async with SessionLocal() as session:
            due_on = date.fromisoformat(days_from_today(days))
            await session.execute(update(ReviewRound).where(ReviewRound.id == round_id).values(due_on=due_on))
            await session.commit()

    run_async(client, write)


def list_reviewers(round_out: dict[str, Any]) -> list[str]:
    return [item["person"]["login_id"] for item in round_out["reviewers"]]


def test_a_draft_is_private_until_it_is_sent(client: TestClient) -> None:
    ids = post_doc(client, AUTHOR)
    assert get_overview(client, ids.revision_id)["actions"] == ["open_round"]

    draft = open_round(client, ids.revision_id, reviewers=[], due_on=None, message="", send=False)

    assert (draft["no"], draft["state"], draft["due_on"], draft["reviewers"]) == (1, "draft", None, [])
    assert draft["actions"] == ["edit", "send", "discard"]
    assert get_overview(client, ids.revision_id)["rounds"] == [draft] and get_overview(client, ids.revision_id)["actions"] == []
    assert get_revision(client, ids.revision_id)["review"] == {"round": {"no": 1, "state": "draft", "due_on": None}, "open_counts": {"ko": 0}, "closed_no": None}
    for login_id in (REVIEWER, OTHER):
        assert get_overview(client, ids.revision_id, login_id)["rounds"] == []
        assert get_revision(client, ids.revision_id, login_id)["review"]["round"] is None
    assert list_event_payloads(client, ids.revision_id, "review_round") == []

    due_on = days_from_today(3)
    filled = patch_round(client, draft["id"], reviewers=[REVIEWER, OTHER], due_on=due_on, message="봐 주세요")
    sent = call_round(client, draft["id"], "send")

    assert (filled.status_code, sent.status_code) == (200, 200), (filled.text, sent.text)
    body = sent.json()
    assert (body["state"], body["due_on"], body["message"], list_reviewers(body)) == ("open", due_on, "봐 주세요", [REVIEWER, OTHER])
    assert body["sent_by"]["login_id"] == AUTHOR and body["sent_at"].endswith("+09:00") and body["closed_at"] is None
    assert body["actions"] == ["edit", "close"]
    assert get_overview(client, ids.revision_id, REVIEWER)["rounds"][0]["actions"] == ["done"]
    assert get_overview(client, ids.revision_id, OTHER)["actions"] == ["comment", "suggest"]
    assert get_revision(client, ids.revision_id, "dev.admin")["review"]["round"] == {"no": 1, "state": "open", "due_on": due_on}
    assert list_event_payloads(client, ids.revision_id, "review_round") == [{"round_no": 1, "action": "sent"}]


def test_people_are_shown_with_their_names_and_departments(client: TestClient) -> None:
    """직원 행이 없는 작성자(HR 동기화 전에 로그인한 사람)도 id로는 보인다."""
    ids = post_doc(client, "not.in.hr")

    body = open_round(client, ids.revision_id, "not.in.hr")

    assert body["reviewers"][0]["person"] == {
        "login_id": REVIEWER, "name": "Production Member", "korean_name": "생산담당", "department": "Production Team 1", "korean_dept": "생산1팀"
    }
    assert body["reviewers"][0]["requested_at"] is None and body["reviewers"][0]["done_at"] is None
    assert body["created_by"] == {"login_id": "not.in.hr", "name": "", "korean_name": "", "department": "", "korean_dept": ""}


@pytest.mark.parametrize(
    ("changes", "refusal"),
    [
        ({"reviewers": []}, {"code": "review_no_reviewers"}),
        ({"due_on": None}, {"code": "review_due_required"}),
        ({"due_on": days_from_today(-1)}, {"code": "review_due_past"}),
        ({"reviewers": ["nobody.here"]}, {"code": "review_reviewer_invalid", "login_id": "nobody.here", "reason": "unknown"}),
        ({"reviewers": [REVIEWER, LEFT]}, {"code": "review_reviewer_invalid", "login_id": LEFT, "reason": "inactive"}),
        ({"reviewers": [AUTHOR]}, {"code": "review_reviewer_invalid", "login_id": AUTHOR, "reason": "author"}),
    ],
)
def test_what_a_round_needs_before_it_goes_out(client: TestClient, left_person: str, changes: dict[str, Any], refusal: dict[str, str]) -> None:
    ids = post_doc(client, AUTHOR)

    response = post_round(client, ids.revision_id, **changes)

    assert read_refusal(response) == (422, refusal)
    assert get_overview(client, ids.revision_id)["rounds"] == []


def test_a_round_can_be_due_today(client: TestClient) -> None:
    ids = post_doc(client, AUTHOR)

    assert open_round(client, ids.revision_id, due_on=days_from_today(0))["due_on"] == days_from_today(0)


def test_a_draft_keeps_what_is_missing_but_not_people_who_cannot_review(client: TestClient) -> None:
    ids = post_doc(client, AUTHOR)

    refused = post_round(client, ids.revision_id, reviewers=[AUTHOR], send=False)
    draft = open_round(client, ids.revision_id, due_on=days_from_today(-1), send=False)
    sent = call_round(client, draft["id"], "send")

    assert read_refusal(refused)[1] == {"code": "review_reviewer_invalid", "login_id": AUTHOR, "reason": "author"}
    assert read_refusal(sent) == (422, {"code": "review_due_past"})


def test_sending_a_draft_checks_its_reviewers_again(client: TestClient) -> None:
    """초안을 둔 사이 검토자가 이 판의 작성자가 됐다."""
    ids = post_doc(client, AUTHOR)
    draft = open_round(client, ids.revision_id, send=False)
    handed = client.put(f"/api/revisions/{ids.revision_id}/sources/ko/author", headers=as_user(AUTHOR), json={"login_id": REVIEWER})
    assert handed.status_code == 200, handed.text

    response = call_round(client, draft["id"], "send", REVIEWER)

    assert read_refusal(response) == (422, {"code": "review_reviewer_invalid", "login_id": REVIEWER, "reason": "author"})


def test_one_round_at_a_time_and_numbers_go_on(client: TestClient) -> None:
    ids = post_doc(client, AUTHOR)
    draft = open_round(client, ids.revision_id, send=False)

    during_draft = post_round(client, ids.revision_id)
    assert call_round(client, draft["id"], "discard").status_code == 204
    first = open_round(client, ids.revision_id)
    during_open = post_round(client, ids.revision_id, send=False)
    closed = call_round(client, first["id"], "close").json()
    second = open_round(client, ids.revision_id)

    assert read_refusal(during_draft) == (409, {"code": "review_round_active"}) == read_refusal(during_open)
    assert (first["no"], second["no"]) == (1, 2)  # 버린 초안의 번호는 다시 쓴다
    assert (closed["state"], closed["closed_reason"], closed["closed_by"]["login_id"], closed["actions"]) == ("closed", "closed", AUTHOR, [])
    assert [item["no"] for item in get_overview(client, ids.revision_id, OTHER)["rounds"]] == [2, 1]
    actions = [payload["action"] for payload in list_event_payloads(client, ids.revision_id, "review_round")]
    assert actions == ["sent", "closed", "sent"]


def test_a_race_for_the_same_round_is_refused_by_the_index(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """sqlite에는 FOR UPDATE가 없다 — 읽은 뒤 남이 먼저 연 차수는 부분 유일 색인이 막는다."""
    ids = post_doc(client, AUTHOR)
    open_round(client, ids.revision_id)
    load_context = rounds.load_context

    async def miss_the_open_round(*args: Any) -> ReviewContext:
        context = await load_context(*args)
        return replace(context, access=replace(context.access, active=None))

    monkeypatch.setattr(rounds, "load_context", miss_the_open_round)

    assert read_refusal(post_round(client, ids.revision_id)) == (409, {"code": "review_round_active"})


def test_editing_an_open_round_keeps_who_finished(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[list[str]] = []

    async def record_request(_session: object, _round: ReviewRound, reviewers: list[ReviewRoundReviewer], *, actor: str) -> None:
        asked.append([reviewer.login_id for reviewer in reviewers])

    monkeypatch.setattr(rounds, "request_review_mail", record_request)
    ids = post_doc(client, AUTHOR)
    opened = open_round(client, ids.revision_id, reviewers=[REVIEWER, OTHER, REVIEWER])
    call_round(client, opened["id"], "done", REVIEWER)

    swapped = patch_round(client, opened["id"], reviewers=["dev.admin", REVIEWER]).json()
    same = patch_round(client, opened["id"], reviewers=["dev.admin", REVIEWER], due_on=opened["due_on"], message=opened["message"])
    empty = patch_round(client, opened["id"])
    message = patch_round(client, opened["id"], message="표만 봐 주세요").json()

    assert list_reviewers(opened) == [REVIEWER, OTHER]  # 겹친 사람은 하나로
    assert list_reviewers(swapped) == [REVIEWER, "dev.admin"]  # 넣은 차례
    assert swapped["reviewers"][0]["done_at"] is not None
    assert (same.status_code, empty.status_code, message["message"]) == (200, 200, "표만 봐 주세요")
    assert asked == [[REVIEWER, OTHER], ["dev.admin"]]  # 요청 메일은 보낼 때 모두에게, 그 뒤로는 더한 사람에게만
    actions = [payload["action"] for payload in list_event_payloads(client, ids.revision_id, "review_round")]
    assert actions == ["sent", "edited", "edited"]  # 바뀐 것이 없으면 사건도 없다


def test_an_open_round_cannot_lose_its_people_or_due_date(client: TestClient) -> None:
    ids = post_doc(client, AUTHOR)
    opened = open_round(client, ids.revision_id)

    refusals = [
        read_refusal(patch_round(client, opened["id"], **changes))
        for changes in ({"reviewers": []}, {"due_on": None}, {"due_on": days_from_today(-1)}, {"reviewers": [REVIEWER, AUTHOR]})
    ]

    assert [(status, detail["code"]) for status, detail in refusals] == [
        (422, "review_no_reviewers"),
        (422, "review_due_required"),
        (422, "review_due_past"),
        (422, "review_reviewer_invalid"),
    ]
    assert get_overview(client, ids.revision_id)["rounds"][0] == opened


def test_an_overdue_round_can_still_be_edited(client: TestClient) -> None:
    """마감이 지난 뒤 사람을 더하려고 마감일까지 옮기지 않아도 된다 — 바꾸지 않은 마감일은 다시 따지지 않는다."""
    ids = post_doc(client, AUTHOR)
    opened = open_round(client, ids.revision_id)
    set_due_on(client, opened["id"], -3)

    kept = patch_round(client, opened["id"], reviewers=[REVIEWER, OTHER], due_on=days_from_today(-3))
    moved_back = patch_round(client, opened["id"], due_on=days_from_today(-2))

    assert kept.status_code == 200 and list_reviewers(kept.json()) == [REVIEWER, OTHER]
    assert read_refusal(moved_back) == (422, {"code": "review_due_past"})


def test_only_authors_and_admins_open_and_change_rounds(client: TestClient, sysadmin: None) -> None:
    ids = post_doc(client, AUTHOR)

    by_other = post_round(client, ids.revision_id, OTHER)
    draft = open_round(client, ids.revision_id, "dev.admin", send=False)
    unseen = [
        patch_round(client, draft["id"], OTHER, message="x"),
        *(call_round(client, draft["id"], action, REVIEWER) for action in ("send", "discard", "close", "done")),
    ]
    sent = call_round(client, draft["id"], "send")
    refused = [patch_round(client, draft["id"], REVIEWER, message="x"), call_round(client, draft["id"], "close", REVIEWER)]

    assert read_refusal(by_other) == (403, {"code": "not_allowed"})
    assert [read_refusal(response) for response in unseen] == [(404, {"code": "review_round_closed"})] * 5  # 초안이 있다는 것도 알리지 않는다
    assert sent.status_code == 200 and sent.json()["created_by"]["login_id"] == "dev.admin" and sent.json()["sent_by"]["login_id"] == AUTHOR
    assert [read_refusal(response) for response in refused] == [(403, {"code": "not_allowed"})] * 2


def test_a_sent_round_is_not_a_draft_and_a_closed_one_is_over(client: TestClient) -> None:
    ids = post_doc(client, AUTHOR)
    opened = open_round(client, ids.revision_id)

    on_open = [call_round(client, opened["id"], action) for action in ("send", "discard")]
    assert call_round(client, opened["id"], "close").status_code == 200
    on_closed = [
        patch_round(client, opened["id"], message="x"),
        call_round(client, opened["id"], "close"),
        call_round(client, opened["id"], "done", REVIEWER),
    ]

    assert [read_refusal(response) for response in on_open] == [(409, {"code": "review_round_not_draft"})] * 2
    assert [read_refusal(response) for response in on_closed] == [(409, {"code": "review_round_closed"})] * 3


def test_a_round_that_is_gone_is_404(client: TestClient) -> None:
    ids = post_doc(client, AUTHOR)
    draft = open_round(client, ids.revision_id, send=False)
    assert call_round(client, draft["id"], "discard").status_code == 204

    gone = [patch_round(client, draft["id"], message="x"), *(call_round(client, draft["id"], action) for action in ("send", "close", "discard", "done"))]

    assert [read_refusal(response) for response in gone] == [(404, {"code": "review_round_closed"})] * 5
    assert read_refusal(post_round(client, 999_999)) == (404, {"code": "revision_not_found"})
    assert client.get("/api/revisions/999999/review", headers=as_user(AUTHOR)).status_code == 404

    async def count_reviewers() -> int:
        async with SessionLocal() as session:
            query = select(func.count()).select_from(ReviewRoundReviewer).where(ReviewRoundReviewer.round_id == draft["id"])
            return (await session.execute(query)).scalar_one()

    assert run_async(client, count_reviewers) == 0


def test_a_reviewer_finishes_and_takes_it_back(client: TestClient) -> None:
    ids = post_doc(client, AUTHOR)
    opened = open_round(client, ids.revision_id)

    first = call_round(client, opened["id"], "done", REVIEWER).json()
    again = call_round(client, opened["id"], "done", REVIEWER).json()
    undone = call_round(client, opened["id"], "undo_done", REVIEWER).json()
    by_author = call_round(client, opened["id"], "done", AUTHOR)

    assert first["actions"] == ["undo_done"] and first["reviewers"][0]["done_at"] is not None
    assert again["reviewers"][0]["done_at"] == first["reviewers"][0]["done_at"]  # 두 번 눌러도 처음 누른 때
    assert undone["actions"] == ["done"] and undone["reviewers"][0]["done_at"] is None
    assert read_refusal(by_author) == (403, {"code": "review_not_participant"})


def test_a_reviewer_who_took_over_the_text_keeps_both_roles(client: TestClient) -> None:
    ids = post_doc(client, AUTHOR)
    opened = open_round(client, ids.revision_id)
    handed = client.put(f"/api/revisions/{ids.revision_id}/sources/ko/author", headers=as_user(AUTHOR), json={"login_id": REVIEWER})
    assert handed.status_code == 200, handed.text

    overview = get_overview(client, ids.revision_id, REVIEWER)

    assert overview["actions"] == ["comment", "suggest"] and overview["rounds"][0]["actions"] == ["edit", "close", "done"]
    assert patch_round(client, opened["id"], REVIEWER, reviewers=[REVIEWER, OTHER]).status_code == 200  # 그대로 둔 사람은 다시 따지지 않는다


def test_freezing_closes_the_open_round(client: TestClient) -> None:
    ids, _ = create_clean_revision(client)
    opened = open_round(client, ids.revision_id)

    assert post_freeze(client, ids.revision_id, AUTHOR).status_code == 200
    overview = get_overview(client, ids.revision_id)

    [closed] = overview["rounds"]
    assert (closed["id"], closed["state"], closed["closed_reason"], closed["closed_by"]["login_id"]) == (opened["id"], "closed", "frozen", AUTHOR)
    assert closed["actions"] == [] and overview["actions"] == []
    assert get_revision(client, ids.revision_id)["review"]["round"] is None
    assert [payload["open_thread_ids"] for payload in list_event_payloads(client, ids.revision_id, "freeze")] == [[]]
    assert read_refusal(post_round(client, ids.revision_id)) == (409, {"code": "revision_not_draft"})
    assert read_refusal(patch_round(client, opened["id"], message="x")) == (409, {"code": "revision_not_draft"})

    assert post_unfreeze(client, ids.revision_id, AUTHOR, "반려").status_code == 200
    assert open_round(client, ids.revision_id)["no"] == 2  # 얼림을 풀어도 닫힌 차수는 그대로 — 새 차수를 연다


def test_freezing_drops_a_draft_round(client: TestClient) -> None:
    ids, _ = create_clean_revision(client)
    open_round(client, ids.revision_id, send=False)

    assert post_freeze(client, ids.revision_id, AUTHOR).status_code == 200

    assert get_overview(client, ids.revision_id)["rounds"] == []


def test_nobody_changes_a_round_of_a_frozen_revision(client: TestClient) -> None:
    """얼림 API를 거치지 않고 얼린 판(차수가 열린 채) — 상태만 보고도 막는다."""
    ids = post_doc(client, AUTHOR)
    opened = open_round(client, ids.revision_id)
    freeze_revision(ids.revision_id)

    refused = [call_round(client, opened["id"], "close"), call_round(client, opened["id"], "done", REVIEWER)]

    assert [read_refusal(response) for response in refused] == [(409, {"code": "revision_not_draft"})] * 2


def test_my_requests_put_what_is_left_first(client: TestClient) -> None:
    me = "dev.admin"
    late, soon, done, closed, draft = (post_doc(client, AUTHOR, title=f"검토 {name}") for name in ("late", "soon", "done", "closed", "draft"))
    open_round(client, late.revision_id, reviewers=[me], due_on=days_from_today(9))
    first = open_round(client, soon.revision_id, reviewers=[REVIEWER, me], due_on=days_from_today(2))
    finished = open_round(client, done.revision_id, reviewers=[me], due_on=days_from_today(1))
    call_round(client, finished["id"], "done", me)
    call_round(client, open_round(client, closed.revision_id, reviewers=[me])["id"], "close")
    open_round(client, draft.revision_id, reviewers=[me], send=False)
    assert client.post(f"/api/revisions/{soon.revision_id}/sources", headers=as_user(AUTHOR), json={"lang": "en"}).status_code == 201

    rows = client.get("/api/review/assigned", headers=as_user(me)).json()

    mine = {ids.revision_id for ids in (late, soon, done, closed, draft)}
    assert [row["revision_id"] for row in rows if row["revision_id"] in mine] == [soon.revision_id, late.revision_id, done.revision_id]
    row = next(row for row in rows if row["revision_id"] == soon.revision_id)
    assert row == {
        "revision_id": soon.revision_id,
        "document": {"id": soon.document_id, "doc_no": None, "title": "검토 soon", "kind": "SOP"},
        "seq": 1,
        "rev": None,
        "langs": ["en", "ko"],
        "round": {"id": first["id"], "no": 1, "due_on": days_from_today(2), "sent_at": first["sent_at"]},
        "requested_by": first["sent_by"],
        "done_at": None,
    }
    assert [row["done_at"] is not None for row in rows] == sorted(row["done_at"] is not None for row in rows)


def test_the_review_link_and_mail_state_come_from_the_settings(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    ids = post_doc(client, AUTHOR)
    monkeypatch.setattr(settings, "app_public_url", "")
    off = get_overview(client, ids.revision_id)
    for name, value in (("app_public_url", "http://app.test:4000/"), ("smtp_host", "127.0.0.1"), ("mail_from", "a@mail.test"), ("mail_domain", "mail.test")):
        monkeypatch.setattr(settings, name, value)
    on = get_overview(client, ids.revision_id)

    assert (off["is_mail_on"], off["review_url"]) == (False, None)
    assert (on["is_mail_on"], on["review_url"]) == (True, f"http://app.test:4000/documents/{ids.document_id}/revisions/{ids.revision_id}/review")


def test_round_input_limits(client: TestClient) -> None:
    ids = post_doc(client, AUTHOR)

    too_many = post_round(client, ids.revision_id, reviewers=[f"person.{number}" for number in range(51)])
    long_message = post_round(client, ids.revision_id, message="가" * 2001)
    nul = post_round(client, ids.revision_id, message="a" + chr(0))
    not_a_date = post_round(client, ids.revision_id, due_on="2026-13-40")
    null_people = patch_round(client, open_round(client, ids.revision_id, message="가" * 2000)["id"], reviewers=None)

    assert [response.status_code for response in (too_many, long_message, nul, not_a_date, null_people)] == [422] * 5


def test_the_document_page_reads_every_round_at_once(client: TestClient, count_queries: Any) -> None:
    """판이 늘어도 판 목록의 질의 수는 그대로다."""
    ids, doc_no = create_clean_revision(client)
    url = f"/api/documents/{ids.document_id}"
    one, first = count_queries(lambda: client.get(url, headers=as_user(AUTHOR)))
    open_round(client, ids.revision_id)
    assert post_freeze(client, ids.revision_id, AUTHOR).status_code == 200
    publish = {"approved_on": "2026-12-01", "effective_on": "2026-12-15"}
    assert client.post(f"/api/revisions/{ids.revision_id}/publish", headers=as_user(AUTHOR), json=publish).status_code == 200
    assert client.post(f"{url}/revisions", headers=as_user(AUTHOR)).status_code == 201
    two, second = count_queries(lambda: client.get(url, headers=as_user(AUTHOR)))

    assert (len(one.json()["revisions"]), len(two.json()["revisions"])) == (1, 2)
    assert first == second, doc_no
