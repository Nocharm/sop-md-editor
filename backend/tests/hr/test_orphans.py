"""고아 부서 — HR 맞추기가 지운 부서를 가리키는 문서는 dept_code를 지키고 관리자 목록에 보인다, 그 코드로는 새 문서를 못 만든다."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.hr import service
from app.hr.orphans import count_orphan_documents, find_orphan_codes
from app.settings import settings
from tests.documents import post_doc, run_async
from tests.hr import FakeHr, department_row, employee_row

ADMIN = {"X-Dev-User": "dev.admin"}


def test_orphan_codes_are_document_codes_without_a_department() -> None:
    assert find_orphan_codes(["B", "A", "C", "A"], {"C"}) == ["A", "B"]
    assert count_orphan_documents({"A": 2, "B": 1, "C": 5}, {"C"}) == 3


def run_sync(client: TestClient) -> None:
    async def work() -> None:
        async with SessionLocal() as session:
            await service.run_full_sync(session, "schedule")

    run_async(client, work)


def test_a_deleted_hr_department_leaves_its_documents_as_orphans(client: TestClient, sysadmin: None, hr: FakeHr) -> None:
    tag = uuid4().hex[:6].upper()
    gone = f"HR-O-{tag}-GONE"
    hr.employees = [employee_row(f"hr.o{index}") for index in range(5)]
    hr.departments = [department_row(f"HR-O-{tag}-{index}") for index in range(4)] + [department_row(gone)]
    run_sync(client)
    second = post_doc(client, "qa.member", title="나중 문서", dept_code=gone)
    first = post_doc(client, "qa.member", title="가 문서", dept_code=gone)
    before = client.get("/api/admin/hr-sync/preview", headers=ADMIN).json()["orphan_documents_after"]
    hr.departments = hr.departments[:-1]

    preview = client.get("/api/admin/hr-sync/preview", headers=ADMIN).json()
    run_sync(client)
    orphans = client.get("/api/admin/hr-sync/orphans", headers=ADMIN).json()

    assert (preview["delete_dept_codes"], preview["orphan_documents_after"]) == ([gone], before + 2)
    entry = next(orphan for orphan in orphans if orphan["dept_code"] == gone)
    assert entry["documents"] == [
        {"id": first.document_id, "title": "가 문서", "doc_no": None},
        {"id": second.document_id, "title": "나중 문서", "doc_no": None},
    ]
    assert [orphan["dept_code"] for orphan in orphans] == sorted(orphan["dept_code"] for orphan in orphans)
    listed = client.get("/api/documents", headers={"X-Dev-User": "qa.member"}).json()
    assert {doc["id"]: doc["dept_code"] for doc in listed if doc["id"] in (first.document_id, second.document_id)} == {
        first.document_id: gone, second.document_id: gone,
    }


def test_a_new_document_cannot_use_a_deleted_department(client: TestClient, hr: FakeHr) -> None:
    tag = uuid4().hex[:6].upper()
    gone = f"HR-O-{tag}-GONE"
    hr.employees = [employee_row(f"hr.o{index}") for index in range(5)]
    hr.departments = [department_row(f"HR-O-{tag}-{index}") for index in range(4)] + [department_row(gone)]
    run_sync(client)
    hr.departments = hr.departments[:-1]
    run_sync(client)

    body = {"kind": "SOP", "lang": "ko", "title": "t", "dept_code": gone}
    response = client.post("/api/documents", headers={"X-Dev-User": "qa.member"}, json=body)

    assert response.status_code == 422 and response.json()["detail"]["code"] == "unknown_department"


def test_orphans_need_no_webhook(client: TestClient, sysadmin: None, hr: FakeHr, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "n8n_hr_url", "")

    response = client.get("/api/admin/hr-sync/orphans", headers=ADMIN)

    assert response.status_code == 200 and isinstance(response.json(), list)
