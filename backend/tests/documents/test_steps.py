"""작성에서 발행까지 다섯 단계(S18) — 판 상태 · 검토 차수 · EQUIS에 따라 지금 할 단계가 하나이고, 판 응답(RevisionOut.steps)이 그대로 싣는지."""

import pytest
from fastapi.testclient import TestClient

from app.documents.steps import STEP_KEYS, list_steps
from tests.documents import as_user, run_async
from tests.equis import FakeEquis, make_document, make_effective, make_number, set_state
from tests.equis.conftest import equis, webhook  # noqa: F401 -- 고정물
from tests.review import AUTHOR, OTHER, call_round, get_overview, make_review


@pytest.mark.parametrize(
    ("state", "facts", "expected"),
    [
        ("draft", {}, "now todo todo todo todo"),
        ("draft", {"is_review_open": True}, "done now todo todo todo"),
        ("draft", {"is_review_open": True, "has_closed_round": True}, "done now todo todo todo"),
        ("draft", {"has_closed_round": True}, "done done now todo todo"),
        ("frozen", {}, "done skipped done now todo"),  # 검토를 열지 않고 확정했다
        ("frozen", {"has_closed_round": True}, "done done done now todo"),
        ("frozen", {"has_closed_round": True, "is_approved": True}, "done done done done now"),
        ("published", {"has_closed_round": True}, "done done done done done"),
        ("published", {}, "done skipped done done done"),
    ],
)
def test_one_step_at_most_is_the_one_to_do_now(state: str, facts: dict[str, bool], expected: str) -> None:
    steps = list_steps(state, **facts)
    assert [key for key, _ in steps] == list(STEP_KEYS)
    assert " ".join(step for _, step in steps) == expected


def read_revision(client: TestClient, revision_id: int, login_id: str = AUTHOR) -> dict:
    response = client.get(f"/api/revisions/{revision_id}", headers=as_user(login_id))
    assert response.status_code == 200, response.text
    return response.json()


def find_now(revision: dict) -> list[str]:
    return [step["key"] for step in revision["steps"] if step["state"] == "now"]


def test_an_open_round_is_the_step_for_everyone_and_its_number_stays_after_it_closes(client: TestClient) -> None:
    ids = make_review(client)
    assert find_now(read_revision(client, ids.revision_id)) == find_now(read_revision(client, ids.revision_id, OTHER)) == ["review"]
    round_id = get_overview(client, ids.revision_id)["rounds"][0]["id"]
    assert call_round(client, round_id, "close", AUTHOR).status_code == 200
    closed = read_revision(client, ids.revision_id)
    assert (find_now(closed), closed["review"]["round"], closed["review"]["closed_no"]) == (["confirm"], None, 1)


def test_a_confirmed_revision_moves_on_when_equis_has_it_in_use(client: TestClient, equis: FakeEquis) -> None:  # noqa: F811 -- 고정물
    number = make_number()
    ids = make_document(client, number, rev="5.0")
    run_async(client, lambda: set_state(ids.revision_id, "frozen"))
    assert find_now(read_revision(client, ids.revision_id)) == ["register"]

    equis.rows = [make_effective(number, "5.0")]
    assert client.get("/api/equis/lookup", params={"number": number, "fresh": "true"}, headers=as_user(AUTHOR)).status_code == 200
    assert find_now(read_revision(client, ids.revision_id)) == ["publish"]
