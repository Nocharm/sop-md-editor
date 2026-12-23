"""홈의 내 할 일 — 누구에게 무엇이 왜 보이고 언제 사라지는지. 다른 시험의 문서가 같은 DB에 있어 이 시험의 문서만 골라 본다."""

from typing import Any

from fastapi.testclient import TestClient

from tests.documents import DocIds, as_user, get_source, run_async
from tests.equis import FakeEquis, make_document, make_effective, make_number, set_state
from tests.equis.conftest import equis, webhook  # noqa: F401 -- 고정물
from tests.imports import confirm, make_imported, read_versions
from tests.review import AUTHOR, OTHER, REVIEWER, call_round, days_from_today, get_overview, make_review, post_thread, select_text, suggest


def list_todos(client: TestClient, ids: DocIds, login_id: str) -> list[dict[str, Any]]:
    response = client.get("/api/me/todos", headers=as_user(login_id))
    assert response.status_code == 200, response.text
    return [todo for todo in response.json() if todo["document"]["id"] == ids.document_id]


def test_a_review_request_waits_until_the_reviewer_is_done(client: TestClient) -> None:
    ids = make_review(client)
    [todo] = list_todos(client, ids, REVIEWER)
    assert (todo["kind"], todo["revision_id"], todo["langs"], todo["due_on"]) == ("review", ids.revision_id, ["ko"], days_from_today(7))
    assert todo["person"]["login_id"] == AUTHOR
    assert list_todos(client, ids, AUTHOR) == list_todos(client, ids, OTHER) == []

    round_id = get_overview(client, ids.revision_id)["rounds"][0]["id"]
    assert call_round(client, round_id, "done", REVIEWER).status_code == 200
    assert list_todos(client, ids, REVIEWER) == []


def test_open_comments_on_my_text_are_one_todo_per_language(client: TestClient) -> None:
    ids = make_review(client, two_langs=True)
    suggest(client, ids, "5분", "10분")
    first = post_thread(client, ids, select_text(client, ids, "세척", "b-p002"), body="몇 도인가요?").json()
    assert post_thread(client, ids, None, AUTHOR, body="제가 남긴 메모").status_code == 201  # 내가 남긴 것은 내 할 일이 아니다

    [todo] = [todo for todo in list_todos(client, ids, AUTHOR) if todo["kind"] == "threads"]
    assert (todo["lang"], todo["count"], todo["suggestions"], todo["thread_id"]) == ("ko", 2, 1, first["id"])
    assert todo["person"]["login_id"] == REVIEWER and todo["at"] is not None
    assert [todo for todo in list_todos(client, ids, OTHER) if todo["kind"] == "threads"] == []  # 영어 글의 작성자 — 의견은 한국어에만 있다


def test_what_to_repeat_in_the_other_language_is_mine_even_if_i_accepted_it(client: TestClient) -> None:
    ids = make_review(client, two_langs=True)
    thread = suggest(client, ids, "5분", "10분")
    accepted = client.post(f"/api/review/threads/{thread['id']}/accept", headers=as_user(AUTHOR), json={"version": get_source(client, ids, AUTHOR)["version"], "suggestion_text": "10분"})
    assert accepted.status_code == 200, accepted.text

    [todo] = [todo for todo in list_todos(client, ids, OTHER) if todo["kind"] == "threads"]  # 영어 글의 작성자에게
    assert (todo["lang"], todo["count"], todo["follow_ups"], todo["suggestions"], todo["person"]) == ("en", 1, 1, 0, None)
    assert [todo for todo in list_todos(client, ids, AUTHOR) if todo["kind"] == "threads"] == []


def test_a_draft_from_word_waits_for_the_comparison(client: TestClient) -> None:
    view, ids = make_imported(client)
    [todo] = list_todos(client, ids, AUTHOR)
    assert (todo["kind"], todo["count"]) == ("import_check", sum(item["level"] == "must" for item in view["report"]))

    assert confirm(client, view["id"], read_versions(client, ids)).status_code == 200
    assert list_todos(client, ids, AUTHOR) == []


def test_a_confirmed_revision_waits_for_equis_and_then_for_publishing(client: TestClient, equis: FakeEquis) -> None:  # noqa: F811 -- 고정물
    number = make_number()
    ids = make_document(client, number, rev="5.0")
    run_async(client, lambda: set_state(ids.revision_id, "frozen"))
    assert [todo["kind"] for todo in list_todos(client, ids, AUTHOR)] == ["register"]
    assert list_todos(client, ids, REVIEWER) == []

    equis.rows = [make_effective(number, "5.0", approved="2026-12-23", effective="2027-01-04")]
    assert client.get("/api/equis/lookup", params={"number": number, "fresh": "true"}, headers=as_user(AUTHOR)).status_code == 200
    assert [todo["kind"] for todo in list_todos(client, ids, AUTHOR)] == ["publish"]

    run_async(client, lambda: set_state(ids.revision_id, "published"))
    assert list_todos(client, ids, AUTHOR) == []


def test_what_others_wait_for_comes_first(client: TestClient) -> None:
    make_review(client, reviewers=(OTHER,))
    make_imported(client, login_id=OTHER)
    kinds = [todo["kind"] for todo in client.get("/api/me/todos", headers=as_user(OTHER)).json()]
    assert kinds == sorted(kinds, key=["review", "publish", "threads", "import_check", "register"].index)
    assert {"review", "import_check"} <= set(kinds)
