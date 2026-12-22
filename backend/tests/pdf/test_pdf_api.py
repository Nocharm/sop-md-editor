"""PDF API tests — drafts are typeset on request with the DRAFT mark, frozen revisions serve the stored copy, failures are 422.
A revision is one file: an English set then a Korean set when it has both languages."""

import logging

import pytest
from fastapi.testclient import TestClient

from app.pdf import service
from app.pdf.typst_process import CRASHED, KILLED, TIMEOUT, TypstFailed
from tests.documents import DocIds, as_user, post_doc, save_and_read
from tests.documents.test_languages import post_source, save_text
from tests.images import make_png
from tests.media import post_icon
from tests.pdf import FRONT, FRONT_EN, count_first_page_images, count_page_images, count_pages, freeze_revision, read_pdf_pages, read_pdf_text


def get_pdf(client: TestClient, revision_id: int, **params: str):  # noqa: ANN201
    return client.get(f"/api/revisions/{revision_id}/pdf", params=params, headers=as_user("prod.member"))


def make_two_language_draft(client: TestClient, ko_body: str = "원료 칭량\n", en_body: str = "Weigh the material.\n") -> DocIds:
    """한국어로 만든 판에 영어를 더하고 영어 원문을 영어 머리 · 글로 바꾼다 — 영어가 둘째로 더해져도 인쇄는 영어 세트가 먼저다."""
    ids = post_doc(client, "qa.member")
    save_and_read(client, ids, FRONT + ko_body)
    assert post_source(client, ids.revision_id, "qa.member", "en").status_code == 201
    save_text(client, ids, FRONT_EN + en_body, lang="en")
    return ids


def test_pdf_draft_header_and_watermark(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")
    save_and_read(client, ids, FRONT + "# 1 목적\n\n원료 칭량 절차를 정한다.\n")

    r = get_pdf(client, ids.revision_id)

    assert r.status_code == 200, r.text
    page = read_pdf_text(r.content)
    assert r.headers["content-type"] == "application/pdf" and all(s in page for s in ["SOP-QA-001", "Rev. 4", "DRAFT", "원료 칭량"])
    assert r.headers["content-disposition"] == "attachment; filename*=UTF-8''SOP-QA-001_Rev4_ko_DRAFT.pdf"


def test_pdf_two_language_draft_is_one_file_english_first(client: TestClient) -> None:
    ids = make_two_language_draft(client)

    r = get_pdf(client, ids.revision_id)

    assert r.status_code == 200, r.text
    pages = read_pdf_pages(r.content)
    english = next(i for i, page in enumerate(pages) if "Weighing SOP" in page)
    korean = next(i for i, page in enumerate(pages) if "칭량 SOP" in page)
    assert english < korean
    assert all("DRAFT" in page for page in pages)
    assert r.headers["content-disposition"] == "attachment; filename*=UTF-8''SOP-QA-001_Rev4_en-ko_DRAFT.pdf"


def test_pdf_embeds_media_used_only_by_the_korean_set(client: TestClient) -> None:
    assert post_icon(client, "pdf-ko-mark").status_code == 201
    ids = post_doc(client, "qa.member")
    upload = client.post(
        f"/api/documents/{ids.document_id}/assets", headers=as_user("qa.member"), files={"file": ("f.png", make_png(3, 2), "image/png")}
    )
    asset_id = upload.json()["id"]
    save_and_read(client, ids, FRONT + f"보호구 :icon[pdf-ko-mark] 착용\n\n![그림 1](asset:{asset_id})\n")
    assert post_source(client, ids.revision_id, "qa.member", "en").status_code == 201
    save_text(client, ids, FRONT_EN + "Wear the goggles.\n", lang="en")

    r = get_pdf(client, ids.revision_id)

    assert r.status_code == 200, r.text
    assert count_pages(r.content) == 2
    assert (count_page_images(r.content, 0), count_page_images(r.content, 1)) == (0, 2)  # 영어 세트(첫 쪽)는 그림을 쓰지 않는다
    assert "[pdf-ko-mark]" not in read_pdf_text(r.content)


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


def test_frozen_two_language_revision_serves_the_one_stored_copy(client: TestClient) -> None:
    ids = make_two_language_draft(client)
    freeze_revision(ids.revision_id, stored=b"%PDF-stored-copy")

    r = get_pdf(client, ids.revision_id)

    assert (r.status_code, r.content) == (200, b"%PDF-stored-copy")
    assert r.headers["content-disposition"] == "attachment; filename*=UTF-8''SOP-QA-001_Rev4_en-ko.pdf"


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


def test_pdf_missing_revision_and_an_old_lang_query(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")
    save_and_read(client, ids, FRONT + "본문\n")

    missing = get_pdf(client, 999999)
    other_lang = get_pdf(client, ids.revision_id, lang="en")  # 언어를 고르던 옛 질의 — 이제 판의 PDF 한 파일이라 무시된다
    bad_lang = get_pdf(client, ids.revision_id, lang="fr")

    assert (missing.status_code, missing.json()["detail"]["code"]) == (404, "revision_not_found")
    assert [r.status_code for r in (other_lang, bad_lang)] == [200, 200]
    assert all(r.headers["content-disposition"].endswith("SOP-QA-001_Rev4_ko_DRAFT.pdf") for r in (other_lang, bad_lang))


@pytest.mark.parametrize(("reason", "shown"), [("TypstError", {}), (KILLED, {"reason": "too_heavy"}), ("MemoryError", {"reason": "too_heavy"}), (TIMEOUT, {"reason": "timeout"}), (CRASHED, {})])
def test_pdf_failure_is_422(client: TestClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, reason: str, shown: dict[str, str]) -> None:
    ids = post_doc(client, "qa.member")
    save_and_read(client, ids, FRONT + "비밀 원문 글\n")

    def fail(*_args: object, **_kwargs: object) -> bytes:
        raise TypstFailed(reason)  # 메시지에 원문 글이 없는 것은 tests/pdf/test_typst_process.py가 본다

    monkeypatch.setattr(service, "build_pdf", fail)
    with caplog.at_level(logging.WARNING, logger="app.pdf.service"):
        r = get_pdf(client, ids.revision_id)

    assert (r.status_code, r.json()["detail"]) == (422, {"code": "pdf_failed", **shown})
    [record] = [record for record in caplog.records if record.name == "app.pdf.service"]
    assert (record.revision_id, record.error) == (ids.revision_id, reason)
    assert "비밀" not in caplog.text


def test_pdf_kind_without_a_print_form_is_422(client: TestClient, sysadmin: None) -> None:
    current = client.get("/api/templates/WI", headers=as_user("dev.admin")).json()
    rules = {**current["rules"], "kind": "PDFX"}
    created = client.post("/api/admin/templates/PDFX/versions", headers=as_user("dev.admin"), json={"rules": rules, "skeleton": current["skeleton"]})
    assert created.status_code == 201, created.text
    ids = post_doc(client, "qa.member", kind="PDFX")

    r = get_pdf(client, ids.revision_id)

    assert (r.status_code, r.json()["detail"]) == (422, {"code": "pdf_failed", "reason": "no_print_form", "kind": "PDFX"})
