"""Template API tests — seeding, doc kinds, active rules, admin-only new versions."""

import copy
from typing import Any

from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.templates.service import list_kinds, list_rule_sets, seed_default_rule_sets

ADMIN = {"X-Dev-User": "dev.admin"}
MEMBER = {"X-Dev-User": "qa.member"}


def test_seed_is_idempotent(client: TestClient) -> None:
    async def seed_again() -> tuple[list, list]:
        async with SessionLocal() as session:
            await seed_default_rule_sets(session)
            kinds = await list_kinds(session)
            rows = [(r.kind, r.version, r.created_by) for r in await list_rule_sets(session)]
        return kinds, rows

    kinds, rows = client.portal.call(seed_again)  # type: ignore[union-attr]
    kinds_after, rows_after = client.portal.call(seed_again)  # type: ignore[union-attr]

    assert {kind for kind, _ in kinds} >= {"SOP", "WI"} and (kinds, rows) == (kinds_after, rows_after)
    assert len([row for row in rows if row[1] == 1 and row[0] in ("SOP", "WI")]) == 2
    assert ("SOP", 1, "seed") in rows


def test_doc_kinds_and_active_template(client: TestClient) -> None:
    kinds = {row["kind"]: row["version"] for row in client.get("/api/doc-kinds", headers=MEMBER).json()}
    body = client.get("/api/templates/WI", headers=MEMBER).json()

    assert kinds["SOP"] >= 1 and kinds["WI"] >= 1
    assert set(body) == {"id", "kind", "version", "rules", "skeleton", "created_by", "created_by_name", "created_at", "default_guide"}
    assert body["rules"]["sections"]["items"] == [] and "# Instruction" in body["skeleton"]["en"]
    assert client.get("/api/templates/NOPE", headers=MEMBER).json()["detail"]["code"] == "template_not_found"


def test_admin_new_version(client: TestClient, sysadmin: None) -> None:
    current = client.get("/api/templates/SOP", headers=ADMIN).json()
    rules: dict[str, Any] = copy.deepcopy(current["rules"])
    rules["numbering"]["severity"] = "warn"

    created = client.post("/api/admin/templates/SOP/versions", headers=ADMIN, json={"rules": rules, "skeleton": current["skeleton"]})

    assert created.status_code == 201 and created.json()["version"] == current["version"] + 1
    assert (created.json()["created_by"], created.json()["created_by_name"]) == ("dev.admin", "개발관리자")
    assert client.get("/api/templates/SOP", headers=ADMIN).json()["version"] == current["version"] + 1
    assert client.get("/api/admin/templates", headers=ADMIN).status_code == 200


def test_admin_only_and_invalid_rules(client: TestClient, sysadmin: None) -> None:
    current = client.get("/api/templates/SOP", headers=ADMIN).json()
    payload = {"rules": current["rules"], "skeleton": current["skeleton"]}
    bad = copy.deepcopy(payload)
    bad["rules"]["sections"]["severity"] = "stop"

    denied = client.post("/api/admin/templates/SOP/versions", headers=MEMBER, json=payload)
    invalid = client.post("/api/admin/templates/SOP/versions", headers=ADMIN, json=bad)
    wrong_kind = client.post("/api/admin/templates/WI/versions", headers=ADMIN, json=payload)

    assert denied.status_code == 403 and denied.json()["detail"]["code"] == "not_admin"
    assert invalid.status_code == 422 and invalid.json()["detail"]["code"] == "rules_invalid"
    assert invalid.json()["detail"]["path"] == "sections.severity"
    assert wrong_kind.json()["detail"]["path"] == "kind"
    assert client.get("/api/admin/templates", headers=MEMBER).status_code == 403


def test_admin_adds_new_kind(client: TestClient, sysadmin: None) -> None:
    current = client.get("/api/templates/WI", headers=ADMIN).json()
    rules = {**current["rules"], "kind": "FORM"}

    created = client.post("/api/admin/templates/FORM/versions", headers=ADMIN, json={"rules": rules, "skeleton": current["skeleton"]})
    lower = client.post("/api/admin/templates/form/versions", headers=ADMIN, json={"rules": rules, "skeleton": current["skeleton"]})

    assert created.status_code == 201 and created.json()["version"] == 1 and lower.status_code == 422


def test_preview_shows_how_a_new_document_would_start(client: TestClient, sysadmin: None) -> None:
    current = client.get("/api/templates/SOP", headers=ADMIN).json()
    rules = copy.deepcopy(current["rules"])
    rules["sections"]["items"][0]["guide"] = {"ko": "목적을 쓰세요.", "en": "Say why."}
    head = "---\ntype: {kind}\ntitle: {title}\nlang: {lang}\n---\n\n"
    names = rules["sections"]["items"][0]["names"]
    skeleton = {lang: f"{head}# {names[lang]}\n\n# {rules['sections']['items'][1]['names'][lang]}\n\n1. 첫 단계\n" for lang in ("ko", "en")}

    drawn = client.post("/api/admin/templates/SOP/preview", headers=ADMIN, json={"rules": rules, "skeleton": skeleton}).json()
    rules["numbering"]["steps"] = "plain"
    plain = client.post("/api/admin/templates/SOP/preview", headers=ADMIN, json={"rules": rules, "skeleton": skeleton}).json()

    assert [[number["label"] for number in side["numbers"]] for side in (drawn["ko"], drawn["en"], plain["ko"])] == [["1", "2", "2.1"], ["1", "2", "2.1"], ["1", "2"]]
    assert [side["guides"] for side in (drawn["ko"], drawn["en"])] == [[{"line": 6, "text": "목적을 쓰세요."}], [{"line": 6, "text": "Say why."}]]
    assert names["ko"] in drawn["ko"]["html"] and names["en"] in drawn["en"]["html"] and "md-front" not in drawn["ko"]["html"]
    assert client.get("/api/templates/SOP", headers=ADMIN).json()["version"] == current["version"]  # nothing is saved


def test_preview_is_for_admins_and_says_what_is_wrong(client: TestClient, sysadmin: None) -> None:
    current = client.get("/api/templates/SOP", headers=ADMIN).json()
    payload = {"rules": current["rules"], "skeleton": current["skeleton"]}
    long = {**current["skeleton"], "ko": "가" * 100_001}

    assert client.post("/api/admin/templates/SOP/preview", headers=MEMBER, json=payload).status_code == 403
    for path, kind, body in (("kind", "WI", payload), ("skeleton.ko", "SOP", {**payload, "skeleton": long})):
        detail = client.post(f"/api/admin/templates/{kind}/preview", headers=ADMIN, json=body).json()["detail"]
        assert (detail["code"], detail["path"]) == ("rules_invalid", path)
