"""Snapshot tests — autosave records coalesce per person, restore keeps the text it replaces."""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.clock import now
from app.db import SessionLocal
from app.documents import service
from app.documents.models import RevisionSource, SourceSnapshot
from tests.documents import (
    FRONT,
    SRC,
    DocIds,
    apply_utf16_edits,
    as_user,
    get_source,
    list_events,
    list_snapshots,
    post_doc,
    record_loop_use,
    run_async,
    save_and_read,
    source_url,
    utf16_len,
)


@pytest.mark.parametrize(
    ("minutes", "counts"),
    [
        ((0, 5, 9, 11), [1, 1, 1, 2]),  # 창은 첫 기록 때 고정 — 쉬지 않고 써도 10분이 지나면 새 기록
        ((0, 5, 16), [1, 1, 2]),
    ],
)
def test_snapshots_coalesce(client: TestClient, monkeypatch: pytest.MonkeyPatch, minutes: tuple[int, ...], counts: list[int]) -> None:
    ids = post_doc(client, "qa.member")
    t0 = now() - timedelta(days=1)  # 지난 시각 — 목록의 updated_at 차례를 다른 시험보다 앞으로 끌어오지 않는다
    seen: list[int] = []

    for minute in minutes:
        monkeypatch.setattr(service, "now", lambda m=minute: t0 + timedelta(minutes=m))
        save_and_read(client, ids, SRC + f"{minute}분 뒤 글\n")
        seen.append(sum(1 for s in list_snapshots(client, ids) if s["reason"] == "autosave"))

    snapshots = list_snapshots(client, ids)
    last, before_last = len(minutes) + 1, len(minutes)  # version은 만들 때 1, 저장마다 1씩
    assert seen == counts
    assert set(snapshots[0]) == {"id", "version", "reason", "saved_by", "saved_by_name", "saved_at"}
    assert [(s["reason"], s["version"], s["saved_by"]) for s in snapshots] == [
        ("created", 1, "qa.member"),
        ("autosave", last, "qa.member"),
        ("autosave", before_last, "qa.member"),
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
    assert set(detail) == {"id", "version", "reason", "saved_by", "saved_by_name", "saved_at", "source"}
    assert (detail["source"], detail["version"], detail["saved_by"], detail["saved_by_name"]) == (edited, 2, "qa.member", "품질담당")
    assert {"kind": "restore", "actor": "qa.member", "payload": {"snapshot_id": created["id"]}} in [
        {key: event[key] for key in ("kind", "actor", "payload")} for event in list_events(client, ids)
    ]


async def add_unmarked_snapshot(ids: DocIds, text: str) -> int:
    """표지가 없는 기록 — 되돌리기가 표지를 달아 id_edits를 낸다."""
    async with SessionLocal() as session:
        query = select(RevisionSource).where(RevisionSource.revision_id == ids.revision_id, RevisionSource.lang == "ko")
        source = (await session.execute(query)).scalar_one()
        snapshot = SourceSnapshot(source_id=source.id, version=source.version, source=text, reason="author", saved_by="qa.member", saved_at=now())
        session.add(snapshot)
        await session.commit()
        return snapshot.id


def test_restore_marks_blocks_off_the_event_loop_and_returns_utf16_id_edits(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    ids = post_doc(client, "qa.member")
    unmarked = FRONT + "😀 새 문단\n"
    snapshot_id = run_async(client, lambda: add_unmarked_snapshot(ids, unmarked))
    seen = record_loop_use(monkeypatch)

    r = client.post(source_url(ids) + "/restore", headers=as_user("qa.member"), json={"snapshot_id": snapshot_id, "base_version": 1})

    assert r.status_code == 200, r.text
    assert seen == {"parse_document": [False], "ensure_block_ids": [False], "apply_edits": [False]}
    edits = r.json()["id_edits"]
    assert apply_utf16_edits(unmarked, edits) == get_source(client, ids, "qa.member")["source"]
    assert edits[0]["start"] == utf16_len(unmarked.rstrip("\n"))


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
