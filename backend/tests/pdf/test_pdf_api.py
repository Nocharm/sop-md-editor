"""PDF API tests — drafts are typeset on request with the DRAFT mark, frozen revisions serve the stored copy, failures are 422."""

import logging

import pytest
import typst
from fastapi.testclient import TestClient

from app.pdf import service
from tests.documents import as_user, post_doc, save_and_read
from tests.images import make_png
from tests.media import post_icon
from tests.pdf import FRONT, count_first_page_images, freeze_revision, read_pdf_text


def get_pdf(client: TestClient, revision_id: int, lang: str = "ko"):  # noqa: ANN201
    return client.get(f"/api/revisions/{revision_id}/pdf", params={"lang": lang}, headers=as_user("prod.member"))


def test_pdf_draft_header_and_watermark(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")
    save_and_read(client, ids, FRONT + "# 1 목적\n\n원료 칭량 절차를 정한다.\n")

    r = get_pdf(client, ids.revision_id)

    assert r.status_code == 200, r.text
    page = read_pdf_text(r.content)
    assert r.headers["content-type"] == "application/pdf" and all(s in page for s in ["SOP-QA-001", "Rev. 4", "DRAFT", "원료 칭량"])
    assert r.headers["content-disposition"] == "attachment; filename*=UTF-8''SOP-QA-001_Rev4_ko_DRAFT.pdf"


def test_pdf_filename_is_percent_encoded(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")
    save_and_read(client, ids, FRONT.replace("SOP-QA-001", "품질-001") + "본문\n")

    r = get_pdf(client, ids.revision_id)

    assert r.headers["content-disposition"] == "attachment; filename*=UTF-8''%ED%92%88%EC%A7%88-001_Rev4_ko_DRAFT.pdf"


def test_pdf_embeds_icons_and_assets(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")
    assert post_icon(client, "pdf-mark").status_code == 201
    upload = client.post(
        f"/api/documents/{ids.document_id}/assets", headers=as_user("qa.member"), files={"file": ("f.png", make_png(3, 2), "image/png")}
    )
    asset_id = upload.json()["id"]
    save_and_read(client, ids, FRONT + f"보호구 :icon[pdf-mark] 착용\n\n![그림 1](asset:{asset_id})\n")

    r = get_pdf(client, ids.revision_id)

    assert r.status_code == 200, r.text
    assert count_first_page_images(r.content) >= 2
    assert "[pdf-mark]" not in read_pdf_text(r.content)


def test_pdf_reads_merged_icons_and_skips_other_documents_assets(client: TestClient, sysadmin: None) -> None:
    other = post_doc(client, "qa.member")
    foreign = client.post(
        f"/api/documents/{other.document_id}/assets", headers=as_user("qa.member"), files={"file": ("f.png", make_png(4, 4), "image/png")}
    ).json()["id"]
    assert post_icon(client, "pdf-old").status_code == 201
    assert post_icon(client, "pdf-new", data=make_png(2, 2)).status_code == 201
    assert client.post("/api/admin/icons/pdf-new/promote", headers=as_user("dev.admin")).status_code == 200
    assert client.post("/api/admin/icons/pdf-old/merge", headers=as_user("dev.admin"), json={"into": "pdf-new"}).status_code == 200
    ids = post_doc(client, "qa.member")
    save_and_read(client, ids, FRONT + f":icon[pdf-old]\n\n![남의 그림](asset:{foreign})\n")

    r = get_pdf(client, ids.revision_id)

    text = read_pdf_text(r.content)
    assert count_first_page_images(r.content) == 1 and "[pdf-old]" not in text and "남의 그림" in text


def test_frozen_revision_serves_the_stored_copy(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")
    save_and_read(client, ids, FRONT + "본문\n")
    freeze_revision(ids.revision_id, stored=b"%PDF-stored-copy")

    r = get_pdf(client, ids.revision_id)

    assert (r.status_code, r.content) == (200, b"%PDF-stored-copy")
    assert r.headers["content-disposition"] == "attachment; filename*=UTF-8''SOP-QA-001_Rev4_ko.pdf"


def test_frozen_revision_without_a_stored_copy_is_typeset_without_the_mark(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")
    save_and_read(client, ids, FRONT + "원료 칭량\n")
    freeze_revision(ids.revision_id)

    r = get_pdf(client, ids.revision_id)

    assert r.status_code == 200 and "DRAFT" not in read_pdf_text(r.content) and "원료 칭량" in read_pdf_text(r.content)
    assert r.headers["content-disposition"].endswith("SOP-QA-001_Rev4_ko.pdf")


def test_store_revision_pdf_replaces_the_copy(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")
    freeze_revision(ids.revision_id, stored=b"%PDF-first")
    freeze_revision(ids.revision_id, stored=b"%PDF-second")

    assert get_pdf(client, ids.revision_id).content == b"%PDF-second"


def test_pdf_missing_revision_source_and_bad_lang(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")

    missing = get_pdf(client, 999999)
    no_source = get_pdf(client, ids.revision_id, "en")
    bad_lang = get_pdf(client, ids.revision_id, "fr")

    assert (missing.status_code, missing.json()["detail"]["code"]) == (404, "revision_not_found")
    assert (no_source.status_code, no_source.json()["detail"]["code"]) == (404, "source_not_found")
    assert bad_lang.status_code == 422


def test_pdf_failure_is_422(client: TestClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    ids = post_doc(client, "qa.member")
    save_and_read(client, ids, FRONT + "비밀 원문 글\n")

    def fail(*_args: object, **_kwargs: object) -> bytes:
        raise typst.TypstError("error near 비밀 원문 글")

    monkeypatch.setattr(service, "build_pdf", fail)
    with caplog.at_level(logging.WARNING, logger="app.pdf.service"):
        r = get_pdf(client, ids.revision_id)

    assert (r.status_code, r.json()["detail"]["code"]) == (422, "pdf_failed")
    [record] = [record for record in caplog.records if record.name == "app.pdf.service"]
    assert (record.revision_id, record.error) == (ids.revision_id, "TypstError")
    assert "비밀" not in caplog.text


def test_pdf_kind_without_a_print_form_is_422(client: TestClient, sysadmin: None) -> None:
    current = client.get("/api/templates/WI", headers=as_user("dev.admin")).json()
    rules = {**current["rules"], "kind": "PDFX"}
    created = client.post("/api/admin/templates/PDFX/versions", headers=as_user("dev.admin"), json={"rules": rules, "skeleton": current["skeleton"]})
    assert created.status_code == 201, created.text
    ids = post_doc(client, "qa.member", kind="PDFX")

    r = get_pdf(client, ids.revision_id)

    assert (r.status_code, r.json()["detail"]) == (422, {"code": "pdf_failed", "reason": "no_print_form", "kind": "PDFX"})
