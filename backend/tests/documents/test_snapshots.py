"""Snapshot tests — autosave records coalesce per person, restore keeps the text it replaces."""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.clock import now
from app.documents import service
from tests.documents import SRC, as_user, get_source, list_events, list_snapshots, post_doc, save_and_read, source_url


def test_snapshots_coalesce(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    ids = post_doc(client, "qa.member")
    t0 = now() - timedelta(days=1)  # 지난 시각 — 목록의 updated_at 차례를 다른 시험보다 앞으로 끌어오지 않는다
    counts: list[int] = []

    for minutes in (0, 5, 16):
        monkeypatch.setattr(service, "now", lambda m=minutes: t0 + timedelta(minutes=m))
        save_and_read(client, ids, SRC + f"{minutes}분 뒤 글\n")
        counts.append(sum(1 for s in list_snapshots(client, ids) if s["reason"] == "autosave"))

    snapshots = list_snapshots(client, ids)
    assert counts == [1, 1, 2]
    assert set(snapshots[0]) == {"id", "version", "reason", "saved_by", "saved_at"}
    assert [(s["reason"], s["version"], s["saved_by"]) for s in snapshots] == [
        ("created", 1, "qa.member"),
        ("autosave", 4, "qa.member"),
        ("autosave", 3, "qa.member"),
    ]


def test_restore_snapshot(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")
    first = get_source(client, ids, "qa.member")["source"]
    edited = save_and_read(client, ids, SRC)
    created = next(s for s in list_snapshots(client, ids) if s["reason"] == "created")

    r = client.post(source_url(ids) + "/restore", headers=as_user("qa.member"), json={"snapshot_id": created["id"], "base_version": 2})

    assert r.status_code == 200 and r.json()["version"] == 3 and r.json()["id_edits"] == []
    assert get_source(client, ids, "qa.member")["source"] == first
    restore = next(s for s in list_snapshots(client, ids) if s["reason"] == "restore")
    detail = client.get(f"/api/snapshots/{restore['id']}", headers=as_user("prod.member")).json()
    assert set(detail) == {"id", "version", "reason", "saved_by", "saved_at", "source"}
    assert (detail["source"], detail["version"], detail["saved_by"]) == (edited, 2, "qa.member")
    assert {"kind": "restore", "actor": "qa.member", "payload": {"snapshot_id": created["id"]}} in [
        {key: event[key] for key in ("kind", "actor", "payload")} for event in list_events(client, ids)
    ]


def test_restore_guards(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")
    other = post_doc(client, "qa.member")
    own = list_snapshots(client, ids)[0]["id"]
    foreign = list_snapshots(client, other)[0]["id"]
    url = source_url(ids) + "/restore"

    not_author = client.post(url, headers=as_user("prod.member"), json={"snapshot_id": own, "base_version": 1})
    stale = client.post(url, headers=as_user("qa.member"), json={"snapshot_id": own, "base_version": 9})
    elsewhere = client.post(url, headers=as_user("qa.member"), json={"snapshot_id": foreign, "base_version": 1})

    assert not_author.status_code == 403 and not_author.json()["detail"]["code"] == "not_author"
    assert stale.status_code == 409 and stale.json()["detail"] == {"code": "version_conflict", "current_version": 1}
    assert elsewhere.status_code == 404 and elsewhere.json()["detail"]["code"] == "snapshot_not_found"
    assert get_source(client, ids, "qa.member")["version"] == 1
    assert [s["reason"] for s in list_snapshots(client, ids)] == ["created"]
