"""연습 문서 — 사람마다 하나이고, 다시 시작하면 처음 글로 돌아가며, 회사의 목록 · 할 일 · 사용량 · 메일 · EQUIS 어디에도 들지 않는다."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db import SessionLocal
from app.directory import PRACTICE_PARTNER
from app.documents.models import Document, Revision, RevisionSource
from app.equis.service import load_document_numbers
from app.mail.models import MailOutbox
from app.media.icons import count_icon_documents
from app.review.mail_jobs import send_review_due_mails
from app.review.models import ReviewNotice, ReviewRound, ReviewThread
from app.settings import settings
from app.usage.counter import write_uses
from tests.documents import DocIds, as_user, get_source, post_doc, put_source, run_async
from tests.equis import FakeEquis
from tests.equis.conftest import webhook  # noqa: F401 -- 고정물
from tests.practice import LEARNER, read_revision, start_practice
from tests.review import OTHER, days_from_today, get_overview, list_threads, post_accept, post_round
from tests.usage import FakeClock, read_rows
from tests.usage.conftest import usage_clock  # noqa: F401 -- 고정물

NUMBER = "SOP-PRACTICE"


def count_rows(client: TestClient, *queries: Any) -> list[int]:
    async def count() -> list[int]:
        async with SessionLocal() as session:
            return [await session.scalar(query) or 0 for query in queries]

    return run_async(client, count)


def turn_on_mail(monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in {"smtp_host": "127.0.0.1", "mail_from": "sop@example.test", "mail_domain": "example.test", "app_public_url": "http://localhost:3787"}.items():
        monkeypatch.setattr(settings, name, value)
    assert settings.is_mail_configured()


def test_the_author_practice_is_ready_to_work_on(client: TestClient) -> None:
    ids = start_practice(client)
    revision = read_revision(client, ids)
    assert (revision["document"]["title"], revision["document"]["doc_no"], revision["rev"]) == ("저울 점검 (연습)", NUMBER, "1.0")
    assert [source["author_login"] for source in revision["sources"]] == [LEARNER, LEARNER]
    assert "freeze" in revision["actions"]
    assert get_source(client, ids, LEARNER)["can_write"] and get_source(client, ids, LEARNER, "en")["source"].count(".ai-draft") == 3

    threads = list_threads(client, ids, LEARNER)["threads"]
    assert [(thread["kind"], thread["anchor"]["state"], thread["created_by"]["korean_name"]) for thread in threads] == [
        ("suggestion", "ok", "연습 동료"), ("comment", "ok", "연습 동료"),
    ]  # fmt: skip
    [suggestion, _] = threads
    assert "accept" in suggestion["actions"] and suggestion["apply_blocked"] is None
    assert post_accept(client, suggestion, 1, LEARNER).status_code == 200


def test_the_reviewer_practice_can_only_be_commented_on(client: TestClient) -> None:
    ids = start_practice(client, OTHER, role="reviewer", lang="en")
    revision = read_revision(client, ids, OTHER)
    assert [source["author_name"] for source in revision["sources"]] == ["연습 동료", "연습 동료"]
    assert not get_source(client, ids, OTHER, "en")["can_write"]
    overview = get_overview(client, ids.revision_id, OTHER)
    assert overview["actions"] == ["comment", "suggest"]
    assert "done" in overview["rounds"][0]["actions"] and overview["rounds"][0]["sent_by"]["name"] == "Practice colleague"


def test_starting_again_brings_back_the_first_text_under_new_ids(client: TestClient) -> None:
    first = start_practice(client)
    before = get_source(client, first, LEARNER)["source"]
    assert put_source(client, first, LEARNER, before + "\n덧붙인 글\n", base=1).status_code == 200

    second = start_practice(client)
    assert second.document_id != first.document_id and second.revision_id != first.revision_id
    assert get_source(client, second, LEARNER)["source"] == before
    assert client.get(f"/api/revisions/{first.revision_id}", headers=as_user(LEARNER)).status_code == 404
    assert count_rows(
        client,
        select(func.count()).select_from(Document).where(Document.practice_of == LEARNER),
        select(func.count()).select_from(Revision).where(Revision.id == first.revision_id),
        select(func.count()).select_from(RevisionSource).where(RevisionSource.revision_id == first.revision_id),
        select(func.count()).select_from(ReviewThread).where(ReviewThread.revision_id == first.revision_id),
        select(func.count()).select_from(ReviewRound).where(ReviewRound.revision_id == first.revision_id),
    ) == [1, 0, 0, 0, 0]

    start_practice(client, OTHER)
    assert read_revision(client, second)["id"] == second.revision_id  # 다른 사람이 시작해도 그대로다


def test_a_practice_document_is_in_no_list_of_the_company(client: TestClient) -> None:
    for role in ("author", "reviewer"):
        ids = start_practice(client, role=role)
        rows = client.get("/api/documents", headers=as_user(LEARNER)).json()
        todos = client.get("/api/me/todos", headers=as_user(LEARNER)).json()
        assigned = client.get("/api/review/assigned", headers=as_user(LEARNER)).json()
        assert ids.document_id not in [row["id"] for row in rows]
        assert ids.document_id not in [item["document"]["id"] for item in (*todos, *assigned)]
    assert client.get("/api/documents/by-number", params={"doc_no": NUMBER}, headers=as_user(LEARNER)).json() is None

    async def read_company() -> tuple[dict[str, bool], dict[str, int]]:
        async with SessionLocal() as session:
            return await load_document_numbers(session), await count_icon_documents(session)

    numbers, _ = run_async(client, read_company)
    assert NUMBER not in numbers


def test_a_company_document_with_the_same_number_stops_neither_side(client: TestClient) -> None:
    body = {"kind": "SOP", "lang": "ko", "title": "같은 번호", "doc_no": NUMBER, "rev": "1.0"}
    start_practice(client)
    created = client.post("/api/documents", headers=as_user(OTHER), json=body)
    assert created.status_code == 201, created.text

    ids = start_practice(client)
    preview = client.post(f"/api/revisions/{ids.revision_id}/preview", headers=as_user(LEARNER), json={"lang": "ko", "source": get_source(client, ids, LEARNER)["source"]})
    assert "doc_no_taken" not in [issue["code"] for issue in preview.json()["checks"]]
    refused = client.post(f"/api/revisions/{ids.revision_id}/freeze", headers=as_user(LEARNER))
    assert refused.status_code == 409 and {issue["code"] for issue in refused.json()["detail"]["issues"]} == {"typed_numbers", "ai_draft"}


def post_numbered(client: TestClient, doc_no: str) -> DocIds:
    created = client.post("/api/documents", headers=as_user(LEARNER), json={"kind": "SOP", "lang": "ko", "title": "번호 있는 글", "doc_no": doc_no, "rev": "1.0"})
    assert created.status_code == 201, created.text
    return DocIds(created.json()["document_id"], created.json()["revision_id"])


def test_equis_is_not_asked_about_a_practice_document(client: TestClient, webhook: FakeEquis) -> None:  # noqa: F811
    assert read_revision(client, post_numbered(client, "SOP-QA-9901"))["equis"]["state"] == "pending"  # 켜져 있다
    ids = start_practice(client)
    revision = read_revision(client, ids)
    assert (revision["equis"], revision["equis_match"]) == (None, None)


def test_practice_work_is_not_counted_as_use(client: TestClient, usage_clock: FakeClock) -> None:  # noqa: F811
    ids = start_practice(client)
    source = get_source(client, ids, LEARNER)["source"]
    assert put_source(client, ids, LEARNER, source + "\n글\n", base=1).status_code == 200
    thread = list_threads(client, ids, LEARNER)["threads"][1]
    assert client.post(f"/api/review/threads/{thread['id']}/messages", headers=as_user(LEARNER), json={"body": "네"}).status_code == 201
    assert client.get(f"/api/revisions/{ids.revision_id}/pdf", headers=as_user(LEARNER)).status_code == 200
    run_async(client, write_uses)
    assert read_rows(client) == {}

    real = post_doc(client, LEARNER)
    assert put_source(client, real, LEARNER, get_source(client, real, LEARNER)["source"] + "\n글\n", base=1).status_code == 200
    run_async(client, write_uses)
    assert list(read_rows(client)) == [(usage_clock.at.date(), LEARNER, "write")]


def test_the_usage_screen_does_not_see_practice_documents(client: TestClient, sysadmin: None) -> None:
    def read_tiles() -> tuple[int, int]:
        tiles = client.get("/api/admin/usage", params={"days": 7}, headers=as_user("dev.admin")).json()["tiles"]
        return tiles["documents"]["count"], tiles["confirmed"]["count"]

    before = read_tiles()
    freeze_practice(client, start_practice(client, role="author"))
    assert read_tiles() == before


def freeze_practice(client: TestClient, ids: DocIds) -> None:
    assert client.post("/api/practice/settle", headers=as_user(LEARNER)).status_code == 204
    frozen = client.post(f"/api/revisions/{ids.revision_id}/freeze", headers=as_user(LEARNER))
    assert frozen.status_code == 200, frozen.text


def test_settling_clears_what_blocks_the_confirmation_and_keeps_what_was_written(client: TestClient) -> None:
    ids = start_practice(client)
    source = get_source(client, ids, LEARNER)["source"]
    written = source.replace("# 일반 요구사항 {#b-gen1}\n", "# 일반 요구사항 {#b-gen1}\n\n저울의 수평을 확인한다.\n").replace("## 영점 확인", "## 수평 조정\n\n## 영점 확인")
    assert put_source(client, ids, LEARNER, written, base=1).status_code == 200  # 한국어에만 있는 문단과 조항

    freeze_practice(client, ids)

    ko, en = (get_source(client, ids, LEARNER, lang)["source"] for lang in ("ko", "en"))
    assert "저울의 수평을 확인한다." in ko and "## 기준을 벗어난 저울" in ko
    assert "저울의 수평을 확인한다." in en and "## 수평 조정" in en and ".ai-draft" not in en
    assert client.post("/api/practice/settle", headers=as_user(LEARNER)).status_code == 204  # 확정한 뒤에는 할 일이 없다
    assert get_source(client, ids, LEARNER)["source"] == ko


def test_settling_falls_back_to_the_whole_text_when_there_is_no_fix(client: TestClient) -> None:
    ids = start_practice(client, lang="en")
    assert put_source(client, ids, LEARNER, "지운 글\n", base=1, lang="ko").status_code == 200  # 머리까지 지웠다 — 고침이 없는 오류다
    freeze_practice(client, ids)
    assert "# 목적" in get_source(client, ids, LEARNER)["source"]


def test_there_is_nothing_to_settle_in_the_reviewer_practice(client: TestClient) -> None:
    start_practice(client, role="reviewer")
    refused = client.post("/api/practice/settle", headers=as_user(LEARNER))
    assert (refused.status_code, refused.json()["detail"]["code"]) == (404, "practice_not_found")


def test_no_mail_and_no_colleague_is_reached(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    turn_on_mail(monkeypatch)
    mails, notices = select(func.count()).select_from(MailOutbox), select(func.count()).select_from(ReviewNotice)
    before = count_rows(client, mails, notices)
    ids = start_practice(client)
    thread = list_threads(client, ids, LEARNER)["threads"][1]
    assert client.post(f"/api/review/threads/{thread['id']}/messages", headers=as_user(LEARNER), json={"body": "네"}).status_code == 201
    round_id = get_overview(client, ids.revision_id, LEARNER)["rounds"][0]["id"]
    due = client.patch(f"/api/review/rounds/{round_id}", headers=as_user(LEARNER), json={"due_on": days_from_today(0)})
    assert due.status_code == 200, due.text

    async def send_due() -> int:
        async with SessionLocal() as session:
            return await send_review_due_mails(session)

    run_async(client, send_due)
    assert count_rows(client, mails, notices) == before

    added = client.patch(f"/api/review/rounds/{round_id}", headers=as_user(LEARNER), json={"reviewers": [PRACTICE_PARTNER, OTHER]})
    assert (added.status_code, added.json()["detail"]["code"]) == (409, "practice_only")
    assert client.post(f"/api/review/rounds/{round_id}/close", headers=as_user(LEARNER)).status_code == 200
    assert post_round(client, ids.revision_id, LEARNER, reviewers=[OTHER]).json()["detail"]["code"] == "practice_only"
    handed = client.put(f"/api/revisions/{ids.revision_id}/sources/ko/author", headers=as_user(LEARNER), json={"login_id": OTHER})
    assert handed.json()["detail"]["code"] == "practice_only"


def test_a_wrong_role_or_language_is_refused(client: TestClient) -> None:
    for body in ({"role": "admin", "lang": "ko"}, {"role": "author", "lang": "fr"}, {"role": "author"}):
        assert client.post("/api/practice", headers=as_user(LEARNER), json=body).status_code == 422
