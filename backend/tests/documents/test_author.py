"""Author handover tests — current author or admin hands a source to an active employee, on drafts only."""

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.db import SessionLocal
from tests.documents import SRC, as_user, get_source, list_events, list_snapshots, post_doc, put_source, source_url


def test_change_author(client: TestClient, sysadmin: None) -> None:
    ids = post_doc(client, "qa.member")
    url = source_url(ids) + "/author"

    by_other = client.put(url, headers=as_user("prod.member"), json={"login_id": "qa.lead"})
    unknown = client.put(url, headers=as_user("qa.member"), json={"login_id": "nobody.here"})
    handed = client.put(url, headers=as_user("qa.member"), json={"login_id": "qa.lead"})

    assert by_other.status_code == 403 and by_other.json()["detail"]["code"] == "not_author"
    assert unknown.status_code == 422 and unknown.json()["detail"]["code"] == "unknown_employee"
    assert handed.status_code == 200
    assert set(handed.json()) == {"lang", "version", "author_login", "author_name", "updated_at", "updated_by"}
    assert (handed.json()["author_login"], handed.json()["author_name"], handed.json()["version"]) == ("qa.lead", "품질리드", 1)
    assert put_source(client, ids, "qa.member", SRC, base=1).status_code == 403
    assert put_source(client, ids, "qa.lead", SRC, base=1).status_code == 200

    by_admin = client.put(url, headers=as_user("dev.admin"), json={"login_id": "prod.member"})

    assert by_admin.status_code == 200 and get_source(client, ids, "prod.member")["can_write"] is True
    authors = [(e["actor"], e["payload"]) for e in list_events(client, ids) if e["kind"] == "author"]
    assert sorted(authors, key=lambda a: a[0]) == [
        ("dev.admin", {"from": "qa.lead", "to": "prod.member"}),
        ("qa.member", {"from": "qa.member", "to": "qa.lead"}),
    ]
    snapshots = list_snapshots(client, ids)
    assert [s["reason"] for s in snapshots].count("author") == 2
    assert [(s["saved_by"], s["version"]) for s in snapshots if s["reason"] == "autosave"] == [("qa.lead", 2)]


def test_change_author_on_drafts_only(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")

    async def freeze() -> None:
        async with SessionLocal() as session:
            await session.execute(text("UPDATE revisions SET state = 'frozen' WHERE id = :rid"), {"rid": ids.revision_id})
            await session.commit()

    client.portal.call(freeze)  # type: ignore[union-attr]
    r = client.put(source_url(ids) + "/author", headers=as_user("qa.member"), json={"login_id": "qa.lead"})

    assert r.status_code == 409 and r.json()["detail"]["code"] == "revision_not_draft"
