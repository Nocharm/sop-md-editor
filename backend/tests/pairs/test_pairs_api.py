"""Pair API tests — GET pairs and GET pair-line over a two-language revision."""

from fastapi.testclient import TestClient

from tests.documents import DocIds, as_user, post_doc, save_and_read
from tests.documents.test_languages import post_source, save_text

KO_SRC = (
    '---\ndoc_no: ""\ntitle: "원료 칭량"\ntype: SOP\nlang: ko\nrev: ""\ndept: ""\n---\n\n'
    "# 1 목적\n\n칭량은 한다.\n"
)


def make_pair_revision(client: TestClient) -> DocIds:
    ids = post_doc(client, "qa.member")
    save_and_read(client, ids, KO_SRC)
    assert post_source(client, ids.revision_id, "qa.member", "en").status_code == 201
    return ids


def get_pairs(client: TestClient, ids: DocIds):  # noqa: ANN201
    return client.get(f"/api/revisions/{ids.revision_id}/pairs", headers=as_user("qa.viewer"))


def test_get_pairs_lists_rows(client: TestClient) -> None:
    ids = make_pair_revision(client)

    response = get_pairs(client, ids)

    assert response.status_code == 200, response.text
    rows = response.json()["rows"]
    assert rows[0]["block_id"] == "front-matter" and rows[0]["en"] is not None and rows[0]["ko"] is not None
    assert len(rows) == 3  # front matter, the heading, the paragraph
    assert all(row["en"] is not None and row["ko"] is not None for row in rows)
    assert {"line", "html"} <= set(rows[1]["en"])


def test_get_pairs_reports_issues_per_language(client: TestClient) -> None:
    ids = make_pair_revision(client)
    en = client.get(f"/api/revisions/{ids.revision_id}/sources/en", headers=as_user("qa.member")).json()["source"]
    save_text(client, ids, en + "\nAn extra paragraph.\n", lang="en")

    rows = get_pairs(client, ids).json()["rows"]

    missing = [issue for row in rows for issue in row["issues"] if issue["code"] == "pair_missing"]
    assert len(missing) == 1 and missing[0]["lang"] == "ko" and missing[0]["severity"] == "block"
    assert missing[0]["args"] == {"lang": "en", "text": "An extra paragraph."}


def test_get_pairs_needs_two_languages(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")

    response = get_pairs(client, ids)

    assert response.status_code == 409 and response.json()["detail"]["code"] == "pairs_need_two_langs"


def test_get_pair_line(client: TestClient) -> None:
    ids = make_pair_revision(client)
    url = f"/api/revisions/{ids.revision_id}/pair-line"

    ok = client.get(url, params={"from": "ko", "to": "en", "line": 9}, headers=as_user("qa.viewer"))
    same = client.get(url, params={"from": "ko", "to": "ko", "line": 9}, headers=as_user("qa.viewer"))
    negative = client.get(url, params={"from": "ko", "to": "en", "line": -1}, headers=as_user("qa.viewer"))
    missing = client.get("/api/revisions/999999/pair-line", params={"from": "ko", "to": "en", "line": 0}, headers=as_user("qa.viewer"))

    assert ok.status_code == 200 and ok.json() == {"line": 9, "found": True}
    assert same.status_code == 422 and same.json()["detail"]["code"] == "pair_same_lang"
    assert negative.status_code == 422
    assert missing.status_code == 404


def test_get_pair_line_needs_two_languages(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")

    response = client.get(f"/api/revisions/{ids.revision_id}/pair-line", params={"from": "ko", "to": "en", "line": 0}, headers=as_user("qa.viewer"))

    assert response.status_code == 409 and response.json()["detail"]["code"] == "pairs_need_two_langs"
