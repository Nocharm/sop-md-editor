"""Row ids at the API boundary — ids past the 32-bit integer id columns answer 422 (compare refs 404), they never reach the DB.

Postgres refuses such a value for an integer column with DataError, which was a 500. sqlite takes 64-bit integers, so the
fixture makes the test DB refuse them the same way.
"""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event

from app.db import engine
from tests.documents import as_user, post_doc, source_url

INT4_MAX = 2**31 - 1  # Postgres integer
TOO_BIG = [2**31, 10**18]
TODAY = {"approved_on": "2026-12-21", "effective_on": "2026-12-21"}

# (method, path with {id}, JSON body) — every route with an integer id in the path
ID_ROUTES: list[tuple[str, str, dict[str, Any] | None]] = [
    ("GET", "/api/documents/{id}", None),
    ("POST", "/api/documents/{id}/revisions", None),
    ("GET", "/api/revisions/{id}", None),
    ("POST", "/api/revisions/{id}/freeze", None),
    ("POST", "/api/revisions/{id}/unfreeze", {"reason": "why"}),
    ("POST", "/api/revisions/{id}/publish", TODAY),
    ("GET", "/api/revisions/{id}/sources/ko", None),
    ("PUT", "/api/revisions/{id}/sources/ko", {"source": "x", "base_version": 1}),
    ("PUT", "/api/revisions/{id}/sources/ko/author", {"login_id": "qa.member"}),
    ("GET", "/api/revisions/{id}/sources/ko/snapshots", None),
    ("POST", "/api/revisions/{id}/sources/ko/restore", {"snapshot_id": 1, "base_version": 1}),
    ("GET", "/api/revisions/{id}/events", None),
    ("GET", "/api/snapshots/{id}", None),
    ("POST", "/api/revisions/{id}/preview", {"lang": "ko", "source": "x"}),
    ("POST", "/api/revisions/{id}/renumber", {"lang": "ko", "source": "x"}),
    ("GET", "/api/revisions/{id}/pdf", None),
    ("GET", "/api/revisions/{id}/review", None),
    ("POST", "/api/revisions/{id}/review/rounds", {"reviewers": [], "due_on": None, "message": "", "send": False}),
    ("PATCH", "/api/review/rounds/{id}", {"message": "x"}),
    ("POST", "/api/review/rounds/{id}/send", None),
    ("POST", "/api/review/rounds/{id}/close", None),
    ("DELETE", "/api/review/rounds/{id}", None),
    ("POST", "/api/review/rounds/{id}/done", {"done": True}),
    ("GET", "/api/revisions/{id}/review/threads", None),
    ("POST", "/api/revisions/{id}/review/threads", {"lang": "ko", "kind": "comment", "anchor": None, "suggestion_text": None, "body": "x"}),
    ("POST", "/api/review/threads/{id}/messages", {"body": "x"}),
    ("PATCH", "/api/review/messages/{id}", {"body": "x"}),
    ("DELETE", "/api/review/messages/{id}", None),
    ("POST", "/api/review/threads/{id}/accept", {"version": 1, "suggestion_text": "x"}),
    ("POST", "/api/review/threads/{id}/unaccept", {"version": 1}),
    ("POST", "/api/review/threads/{id}/reject", {}),
    ("POST", "/api/review/threads/{id}/resolve", {"applied": False}),
    ("POST", "/api/review/threads/{id}/reopen", None),
    ("GET", "/api/revisions/{id}/pairs", None),
    ("GET", "/api/ai/revisions/{id}", None),
    ("POST", "/api/ai/revisions/{id}/draft", {"lang": "en", "block_ids": ["b-p001"], "run": "r"}),
    ("POST", "/api/revisions/{id}/sources/en/drafts", {"action": "confirm", "blocks": [{"block_id": "b-p001", "hash": "x", "partner_hash": None}]}),
]


def _refuse_wide_integers(_conn: object, _cursor: object, _statement: str, parameters: Any, _context: object, executemany: bool) -> None:
    rows = parameters if executemany else [parameters]
    for row in rows:
        values = row.values() if isinstance(row, dict) else (row or ())
        if any(isinstance(value, int) and not isinstance(value, bool) and not -INT4_MAX - 1 <= value <= INT4_MAX for value in values):
            raise OverflowError("integer out of range — Postgres answers DataError here")


@pytest.fixture
def int4_db() -> Iterator[None]:
    event.listen(engine.sync_engine, "before_cursor_execute", _refuse_wide_integers)
    try:
        yield
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", _refuse_wide_integers)


@pytest.mark.parametrize("row_id", TOO_BIG)
@pytest.mark.parametrize(("method", "path", "body"), ID_ROUTES, ids=[f"{method} {path}" for method, path, _ in ID_ROUTES])
def test_path_ids_past_the_integer_column_are_refused_at_the_boundary(
    client: TestClient, int4_db: None, method: str, path: str, body: dict[str, Any] | None, row_id: int
) -> None:
    response = client.request(method, path.format(id=row_id), headers=as_user("qa.member"), json=body)

    assert response.status_code == 422, response.text


@pytest.mark.parametrize("row_id", TOO_BIG)
def test_asset_upload_to_a_document_id_past_the_integer_column_is_refused(client: TestClient, int4_db: None, row_id: int) -> None:
    files = {"file": ("x.png", b"\x89PNG\r\n\x1a\n", "application/octet-stream")}

    response = client.post(f"/api/documents/{row_id}/assets", headers=as_user("qa.member"), files=files)

    assert response.status_code == 422, response.text


def test_the_largest_integer_id_is_still_looked_up(client: TestClient, int4_db: None) -> None:
    response = client.get(f"/api/revisions/{INT4_MAX}", headers=as_user("qa.member"))

    assert (response.status_code, response.json()["detail"]["code"]) == (404, "revision_not_found")


@pytest.mark.parametrize("row_id", TOO_BIG)
def test_restore_refuses_a_snapshot_id_past_the_integer_column(client: TestClient, int4_db: None, row_id: int) -> None:
    ids = post_doc(client, "qa.member")

    response = client.post(source_url(ids) + "/restore", headers=as_user("qa.member"), json={"snapshot_id": row_id, "base_version": 1})

    assert response.status_code == 422, response.text


@pytest.mark.parametrize(
    ("ref", "expected"),
    [
        (f"rev-{2**31}", (404, "revision_not_found")),
        (f"snap-{2**31}", (404, "snapshot_not_found")),
        (f"rev-{10**18}", (422, None)),
        (f"snap-{10**18}", (422, None)),
    ],
)
def test_compare_refs_past_the_integer_column_are_not_found_or_refused(
    client: TestClient, int4_db: None, ref: str, expected: tuple[int, str | None]
) -> None:
    ids = post_doc(client, "qa.member")

    response = client.get("/api/compare", params={"lang": "ko", "old": ref, "new": f"rev-{ids.revision_id}"}, headers=as_user("qa.member"))

    detail = response.json()["detail"]
    assert (response.status_code, detail.get("code") if isinstance(detail, dict) else None) == expected, response.text
