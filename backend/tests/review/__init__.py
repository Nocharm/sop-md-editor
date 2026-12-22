"""검토 API 시험 도우미 — 차수를 열고, 검토 응답을 읽고, 표에 직접 손대는 일."""

from datetime import timedelta
from typing import Any

import httpx2
from fastapi.testclient import TestClient

from app.clock import now
from tests.documents import as_user

AUTHOR = "qa.member"  # 시험 판의 작성자
REVIEWER = "prod.member"
OTHER = "qa.lead"  # 그 판과 상관없는 사람


def days_from_today(days: int) -> str:
    """KST 오늘에서 days일 뒤 — 음수면 지난 날."""
    return (now().date() + timedelta(days=days)).isoformat()


def post_round(client: TestClient, revision_id: int, login_id: str = AUTHOR, **changes: Any) -> httpx2.Response:
    """바로 보내는 차수가 기본 — 초안은 send=False."""
    body = {"reviewers": [REVIEWER], "due_on": days_from_today(7), "message": "6.2절 위주로 봐 주세요.", "send": True, **changes}
    return client.post(f"/api/revisions/{revision_id}/review/rounds", headers=as_user(login_id), json=body)


def open_round(client: TestClient, revision_id: int, login_id: str = AUTHOR, **changes: Any) -> dict[str, Any]:
    response = post_round(client, revision_id, login_id, **changes)
    assert response.status_code == 201, response.text
    return response.json()


def patch_round(client: TestClient, round_id: int, login_id: str = AUTHOR, **changes: Any) -> httpx2.Response:
    return client.patch(f"/api/review/rounds/{round_id}", headers=as_user(login_id), json=changes)


def call_round(client: TestClient, round_id: int, action: str, login_id: str = AUTHOR) -> httpx2.Response:
    """send · close · done · undo_done · discard."""
    url = f"/api/review/rounds/{round_id}"
    if action == "discard":
        return client.delete(url, headers=as_user(login_id))
    if action in ("done", "undo_done"):
        return client.post(f"{url}/done", headers=as_user(login_id), json={"done": action == "done"})
    return client.post(f"{url}/{action}", headers=as_user(login_id))


def get_overview(client: TestClient, revision_id: int, login_id: str = AUTHOR) -> dict[str, Any]:
    response = client.get(f"/api/revisions/{revision_id}/review", headers=as_user(login_id))
    assert response.status_code == 200, response.text
    return response.json()


def get_revision(client: TestClient, revision_id: int, login_id: str = AUTHOR) -> dict[str, Any]:
    response = client.get(f"/api/revisions/{revision_id}", headers=as_user(login_id))
    assert response.status_code == 200, response.text
    return response.json()


def read_refusal(response: httpx2.Response) -> tuple[int, dict[str, Any]]:
    return response.status_code, response.json()["detail"]


def list_event_payloads(client: TestClient, revision_id: int, kind: str) -> list[dict[str, Any]]:
    """그 종류의 사건 payload — 오래된 것부터."""
    response = client.get(f"/api/revisions/{revision_id}/events", headers=as_user(OTHER))
    assert response.status_code == 200, response.text
    return [event["payload"] for event in reversed(response.json()) if event["kind"] == kind]
