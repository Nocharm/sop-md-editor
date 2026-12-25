"""Practice document test helpers — start one through the API."""

from typing import Any

from fastapi.testclient import TestClient

from tests.documents import DocIds, as_user

LEARNER = "qa.member"


def start_practice(client: TestClient, login_id: str = LEARNER, *, role: str = "author", lang: str = "ko") -> DocIds:
    response = client.post("/api/practice", headers=as_user(login_id), json={"role": role, "lang": lang})
    assert response.status_code == 201, response.text
    return DocIds(response.json()["document_id"], response.json()["revision_id"])


def read_revision(client: TestClient, ids: DocIds, login_id: str = LEARNER) -> dict[str, Any]:
    response = client.get(f"/api/revisions/{ids.revision_id}", headers=as_user(login_id))
    assert response.status_code == 200, response.text
    return response.json()
