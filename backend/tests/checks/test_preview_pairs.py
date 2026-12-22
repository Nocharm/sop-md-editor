"""Preview pair-check tests — this side's typed text against the other language's saved text (D25), cached by (source id, version) (D30)."""

from fastapi.testclient import TestClient

from app.pairs import partner
from tests.checks import post_preview
from tests.documents import DocIds, apply_utf16_edits, post_doc, save_and_read
from tests.documents.test_languages import post_source, save_text

KO_SRC = (
    '---\ndoc_no: ""\ntitle: "원료 칭량"\ntype: SOP\nlang: ko\nrev: ""\ndept: ""\n---\n\n'
    "# 1 목적\n\n칭량은 한다.\n"
)


def make_two_language_revision(client: TestClient) -> tuple[DocIds, str]:
    ids = post_doc(client, "qa.member")
    ko = save_and_read(client, ids, KO_SRC)
    assert post_source(client, ids.revision_id, "qa.member", "en").status_code == 201
    return ids, ko


def read_codes(response) -> list[str]:  # noqa: ANN001
    assert response.status_code == 200, response.text
    return [check["code"] for check in response.json()["checks"]]


def test_preview_lists_pair_issues_against_the_saved_partner(client: TestClient) -> None:
    ids, ko = make_two_language_revision(client)
    en = client.get(f"/api/revisions/{ids.revision_id}/sources/en", headers={"X-Dev-User": "qa.member"}).json()["source"]
    save_text(client, ids, en + "\nAn extra paragraph.\n", lang="en")

    response = post_preview(client, ids, ko, lang="ko")

    missing = [check for check in response.json()["checks"] if check["code"] == "pair_missing"]
    assert len(missing) == 1 and missing[0]["severity"] == "block" and missing[0]["block_id"] is not None
    assert missing[0]["args"] == {"lang": "en"} and len(missing[0]["fix"]) == 1
    fixed = apply_utf16_edits(ko, missing[0]["fix"])
    assert "pair_missing" not in read_codes(post_preview(client, ids, fixed, lang="ko"))


def test_preview_has_no_pair_checks_for_one_language(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")

    codes = read_codes(post_preview(client, ids, KO_SRC))

    assert not [code for code in codes if code.startswith("pair_")]


def test_partner_parse_is_cached_by_version(client: TestClient, monkeypatch) -> None:  # noqa: ANN001
    ids, ko = make_two_language_revision(client)
    partner.clear_partner_cache()
    calls: list[str] = []
    real = partner.build_pair_side

    def counting(lang: str, source: str):  # noqa: ANN202
        calls.append(lang)
        return real(lang, source)

    monkeypatch.setattr(partner, "build_pair_side", counting)

    post_preview(client, ids, ko)
    post_preview(client, ids, ko)
    assert calls == ["en"]
    en = client.get(f"/api/revisions/{ids.revision_id}/sources/en", headers={"X-Dev-User": "qa.member"}).json()["source"]
    save_text(client, ids, en + "\nMore.\n", lang="en")
    post_preview(client, ids, ko)

    assert calls == ["en", "en"]


def test_duplicate_marker_in_one_language_shows_as_missing_in_the_other(client: TestClient) -> None:
    ids, ko = make_two_language_revision(client)
    paragraph = ko.rstrip("\n").split("\n\n")[-1]
    save_text(client, ids, ko + "\n" + paragraph + "\n", lang="ko")  # 같은 표지 블록을 둘 — 서버가 둘째를 새 표지로 바꾼다
    en = client.get(f"/api/revisions/{ids.revision_id}/sources/en", headers={"X-Dev-User": "qa.member"}).json()["source"]

    codes = read_codes(post_preview(client, ids, en, lang="en"))

    assert codes.count("pair_missing") == 1
