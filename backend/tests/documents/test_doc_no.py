"""One document per number — creating with a number that is used is refused, and a number typed later is told while writing."""

import itertools

import httpx2
import pytest
from fastapi.testclient import TestClient

from app.settings import settings
from tests.documents import FRONT, DocIds, as_user, post_doc, save_and_read
from tests.imports import build_korean_docx, call, post_document, read_import

_NUMBERS = itertools.count(1)


def make_number() -> str:
    return f"SOP-ONE-{next(_NUMBERS):04d}"


def post_numbered(client: TestClient, doc_no: str, title: str = "원료 칭량") -> httpx2.Response:
    body = {"kind": "SOP", "lang": "ko", "title": title, "doc_no": doc_no}
    return client.post("/api/documents", headers=as_user("qa.member"), json=body)


def find_by_number(client: TestClient, doc_no: str) -> dict[str, object] | None:
    response = client.get("/api/documents/by-number", params={"doc_no": doc_no}, headers=as_user("prod.member"))
    assert response.status_code == 200, response.text
    return response.json()


def list_head_issues(client: TestClient, ids: DocIds, source: str) -> list[str]:
    response = client.post(f"/api/revisions/{ids.revision_id}/preview", headers=as_user("qa.member"), json={"lang": "ko", "source": source})
    assert response.status_code == 200, response.text
    return [issue["code"] for issue in response.json()["checks"] if issue["severity"] == "block" and issue["line"] == 0]


@pytest.mark.parametrize("change", [str, str.lower, lambda number: f"  {number} "])
def test_a_second_document_with_the_number_is_refused_and_told_which_one_has_it(client: TestClient, change) -> None:  # type: ignore[no-untyped-def]
    number = make_number()
    first = post_numbered(client, number, "저울 사용").json()

    refused = post_numbered(client, change(number))

    assert (refused.status_code, refused.json()["detail"]) == (
        409, {"code": "doc_no_taken", "doc_no": change(number).strip(), "document_id": first["document_id"], "title": "저울 사용"},
    )  # fmt: skip
    assert find_by_number(client, change(number))["id"] == first["document_id"]  # type: ignore[index]


def test_documents_without_a_number_do_not_clash(client: TestClient) -> None:
    assert [post_numbered(client, "").status_code, post_numbered(client, "  ").status_code] == [201, 201]
    assert find_by_number(client, " ") is None and find_by_number(client, make_number()) is None


def test_a_number_is_free_again_when_its_document_takes_another(client: TestClient) -> None:
    number, other = make_number(), make_number()
    ids = DocIds(**post_numbered(client, number).json())
    save_and_read(client, ids, FRONT.replace('doc_no: ""', f'doc_no: "{other}"') + "# 목적\n")

    assert find_by_number(client, number) is None and post_numbered(client, number).status_code == 201


def test_a_word_file_with_a_used_number_makes_nothing_until_the_number_is_changed(client: TestClient) -> None:
    number = make_number()
    post_numbered(client, number)
    view = read_import(client, build_korean_docx("본문이다."))

    refused = post_document(client, view, doc_no=number)

    assert (refused.status_code, refused.json()["detail"]["code"]) == (409, "doc_no_taken")
    assert call(client, "GET", f"/{view['id']}").json()["state"] == "read"
    assert post_document(client, view, doc_no=make_number()).status_code == 201


def test_a_used_number_typed_into_the_text_is_told_while_writing(client: TestClient) -> None:
    number = make_number()
    post_numbered(client, number)
    ids = post_doc(client, "qa.member")
    text = FRONT.replace('doc_no: ""', f'doc_no: "{number.lower()}"') + "# 목적\n"

    assert "doc_no_taken" in list_head_issues(client, ids, text)
    assert "doc_no_taken" not in list_head_issues(client, ids, text.replace(number.lower(), make_number()))


def test_the_own_number_is_not_a_clash(client: TestClient) -> None:
    number = make_number()
    ids = DocIds(**post_numbered(client, number).json())

    assert "doc_no_taken" not in list_head_issues(client, ids, FRONT.replace('doc_no: ""', f'doc_no: "{number}"') + "# 목적\n")


def test_who_i_am_tells_whether_equis_can_be_asked_and_where_it_opens(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("n8n_query_url", "equis_edw_table", "equis_doc_url_base"):
        monkeypatch.setattr(settings, name, "")
    off = client.get("/api/me", headers=as_user("qa.member")).json()
    monkeypatch.setattr(settings, "n8n_query_url", "http://n8n.example.test/webhook/query")
    monkeypatch.setattr(settings, "equis_edw_table", "EDW.EQUIS_DOCUMENT")
    monkeypatch.setattr(settings, "equis_doc_url_base", "https://equis.example.test/")
    on = client.get("/api/me", headers=as_user("qa.member")).json()

    assert [(me["is_equis_on"], me["equis_url"]) for me in (off, on)] == [(False, None), (True, "https://equis.example.test/ui/")]
