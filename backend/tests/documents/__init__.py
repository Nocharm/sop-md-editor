"""Document API test helpers — make a document, read and save its source through the HTTP API."""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, TypeVar

import httpx2
import pytest
from fastapi.testclient import TestClient

from app.documents import service

# 표지가 없는 짧은 원문 — 저장이 제목 · 문단에 표지를 단다
FRONT = '---\ndoc_no: ""\ntitle: "원료 칭량"\ntype: SOP\nlang: ko\nrev: ""\ndept: ""\n---\n\n'
SRC = FRONT + "# 1 목적\n\n칭량은 ±0.5% 이내로 한다.\n"


Result = TypeVar("Result")


@dataclass(frozen=True)
class DocIds:
    document_id: int
    revision_id: int


def as_user(login_id: str) -> dict[str, str]:
    return {"X-Dev-User": login_id}


def post_doc(
    client: TestClient, login_id: str, *, kind: str = "SOP", lang: str = "ko", title: str = "원료 칭량", dept_code: str | None = None
) -> DocIds:
    body: dict[str, Any] = {"kind": kind, "lang": lang, "title": title}
    if dept_code is not None:
        body["dept_code"] = dept_code
    response = client.post("/api/documents", headers=as_user(login_id), json=body)
    assert response.status_code == 201, response.text
    return DocIds(response.json()["document_id"], response.json()["revision_id"])


def source_url(ids: DocIds, lang: str = "ko") -> str:
    return f"/api/revisions/{ids.revision_id}/sources/{lang}"


def get_source(client: TestClient, ids: DocIds, login_id: str, lang: str = "ko") -> dict[str, Any]:
    response = client.get(source_url(ids, lang), headers=as_user(login_id))
    assert response.status_code == 200, response.text
    return response.json()


def put_source(client: TestClient, ids: DocIds, login_id: str, source: str, *, base: int, lang: str = "ko") -> httpx2.Response:
    return client.put(source_url(ids, lang), headers=as_user(login_id), json={"source": source, "base_version": base})


def save_and_read(client: TestClient, ids: DocIds, source: str, login_id: str = "qa.member") -> str:
    base = get_source(client, ids, login_id)["version"]
    response = put_source(client, ids, login_id, source, base=base)
    assert response.status_code == 200, response.text
    return get_source(client, ids, login_id)["source"]


def list_docs(client: TestClient, **params: str) -> list[dict[str, Any]]:
    response = client.get("/api/documents", params=params, headers=as_user("qa.member"))
    assert response.status_code == 200, response.text
    return response.json()


def list_snapshots(client: TestClient, ids: DocIds, lang: str = "ko") -> list[dict[str, Any]]:
    response = client.get(source_url(ids, lang) + "/snapshots", headers=as_user("prod.member"))
    assert response.status_code == 200, response.text
    return response.json()


def list_events(client: TestClient, ids: DocIds) -> list[dict[str, Any]]:
    response = client.get(f"/api/revisions/{ids.revision_id}/events", headers=as_user("prod.member"))
    assert response.status_code == 200, response.text
    return response.json()


def run_async(client: TestClient, work: Callable[[], Awaitable[Result]]) -> Result:
    """앱의 이벤트 루프에서 DB 일을 돌린다 — 시험이 API 밖에서 행을 세거나 고칠 때."""
    return client.portal.call(work)  # type: ignore[union-attr]


def utf16_len(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def apply_utf16_edits(text: str, edits: list[dict[str, Any]]) -> str:
    """UTF-16 위치의 고침을 얹는다 — 브라우저 편집기가 하는 일과 같은 단위."""
    data = text.encode("utf-16-le")
    for edit in sorted(edits, key=lambda e: (e["start"], e["end"]), reverse=True):
        data = data[: edit["start"] * 2] + edit["text"].encode("utf-16-le") + data[edit["end"] * 2 :]
    return data.decode("utf-16-le")


MARKING_STEPS = ("parse_document", "ensure_block_ids", "apply_edits")  # 저장 · 되돌리기가 원문마다 도는 해석 · 표지 달기


def _is_on_event_loop() -> bool:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


def record_loop_use(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[bool]]:
    """service의 해석 · 표지 달기가 불릴 때마다 이벤트 루프 위였는지 적는다 — 스레드 풀이면 False."""
    seen: dict[str, list[bool]] = {name: [] for name in MARKING_STEPS}
    for name in MARKING_STEPS:
        real = getattr(service, name)

        def recording(*args: Any, _name: str = name, _real: Callable[..., Any] = real) -> Any:
            seen[_name].append(_is_on_event_loop())
            return _real(*args)

        monkeypatch.setattr(service, name, recording)
    return seen
