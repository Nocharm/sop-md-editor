"""Preview pair-check tests — this side's typed text against the other language's saved text (D25), cached by (source id, version) (D30)."""

from fastapi.testclient import TestClient

from app.pairs import partner
from tests.checks import post_preview
from tests.documents import DocIds, apply_utf16_edits, as_user, get_source, post_doc, save_and_read
from tests.documents.test_languages import post_source, save_text

KO_SRC = (
    '---\ndoc_no: ""\ntitle: "원료 칭량"\ntype: SOP\nlang: ko\nrev: ""\ndept: ""\n---\n\n'
    "# 목적\n\n칭량은 한다.\n"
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
    assert missing[0]["args"] == {"lang": "en", "text": "An extra paragraph."} and len(missing[0]["fix"]) == 1
    fixed = apply_utf16_edits(ko, missing[0]["fix"])
    assert "pair_missing" not in read_codes(post_preview(client, ids, fixed, lang="ko"))


def test_a_flowchart_changed_in_one_language_is_judged_the_same_everywhere(client: TestClient) -> None:
    """한국어에 상자 하나를 더함 → 영어 미리보기 · 짝 보기 · 얼림이 같은 검사(check_pairs)로 막고, 미리보기의 고침을 얹으면 번역할 상자만 남는다."""
    chart = '```mermaid\nflowchart TD\n    n1["😀 칭량"]\n    n2{"맞는가?"}\n    n1 --> n2\n%s```\n'
    ids = post_doc(client, "qa.member")
    ko = save_and_read(client, ids, KO_SRC + "\n" + chart % "")
    assert post_source(client, ids.revision_id, "qa.member", "en").status_code == 201
    en = get_source(client, ids, "qa.member", "en")["source"].replace("😀 칭량", "Weigh 😀").replace("맞는가?", "Right?")
    save_text(client, ids, en, lang="en")
    save_text(client, ids, ko.replace("    n1 --> n2\n", '    n3["격리"]\n    n1 --> n2\n    n2 -->|"아니오"| n3\n'))

    preview = [check for check in post_preview(client, ids, en, lang="en").json()["checks"] if check["code"].startswith("pair_flowchart")]
    rows = client.get(f"/api/revisions/{ids.revision_id}/pairs", headers=as_user("qa.viewer")).json()["rows"]
    freeze = client.post(f"/api/revisions/{ids.revision_id}/freeze", headers=as_user("qa.member"))

    [shape] = preview
    expected = ("pair_flowchart_boxes", {"mine": "—", "other": "[격리]", "lost": ""})
    assert (shape["code"], shape["args"]) == expected and shape["severity"] == "block"
    assert [(i["code"], i["args"]) for row in rows for i in row["issues"] if i["lang"] == "en" and i["code"].startswith("pair_flowchart")] == [expected]
    assert freeze.status_code == 409
    assert [(i["code"], i["args"]) for i in freeze.json()["detail"]["issues"] if i["lang"] == "en" and i["code"].startswith("pair_flowchart")] == [expected]
    fixed = apply_utf16_edits(en, shape["fix"])  # 고침의 위치는 UTF-16 — 앞 줄의 😀가 둘로 센다
    assert '    n1["Weigh 😀"]\n    n2{"Right?"}\n    n3["격리"]\n    n1 --> n2\n    n2 -->|"아니오"| n3\n```\n' in fixed
    left = [(check["code"], check["args"]) for check in post_preview(client, ids, fixed, lang="en").json()["checks"] if check["code"].startswith("pair_flowchart")]
    assert left == [("pair_flowchart_text", {"boxes": '[격리], "아니오"'})]


def test_preview_has_no_pair_checks_for_one_language(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")

    codes = read_codes(post_preview(client, ids, KO_SRC))

    assert not [code for code in codes if code.startswith("pair_")]


def test_partner_parse_is_cached_by_version(client: TestClient, monkeypatch) -> None:  # noqa: ANN001
    ids, ko = make_two_language_revision(client)
    partner.clear_partner_cache()
    calls: list[str] = []
    real = partner.build_pair_side

    def counting(lang: str, source: str, *, steps: str):  # noqa: ANN202
        calls.append(lang)
        return real(lang, source, steps=steps)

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
