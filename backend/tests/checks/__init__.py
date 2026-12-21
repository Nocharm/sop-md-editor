"""Check and preview API test helpers — post a preview request and read the JSON."""

from typing import Any

import httpx2
from fastapi.testclient import TestClient

from tests.documents import DocIds, as_user


def post_preview(client: TestClient, ids: DocIds, source: str, *, lang: str = "ko") -> httpx2.Response:
    return client.post(f"/api/revisions/{ids.revision_id}/preview", headers=as_user("prod.member"), json={"lang": lang, "source": source})


def post_json(client: TestClient, url: str, body: dict[str, Any]) -> httpx2.Response:
    return client.post(url, headers=as_user("prod.member"), json=body)
