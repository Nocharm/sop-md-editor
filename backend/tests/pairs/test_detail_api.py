"""One paragraph at a time (design S17) — GET …/pairs/{block_id} shows where it stands, its texts piece by piece and what the app compared first; PUT …/pieces writes what a person changed in place, the
way a save does, and only over the two texts that person read."""

from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient

from app.ai import writing
from app.pairs import pieces
from app.settings import settings
from tests.ai.test_drafts import FRONT, get_pair_rows, get_state, make_revision, read_body, save_as, set_state
from tests.documents import DocIds, as_user, get_source, list_snapshots, post_doc, run_async, utf16_len
from tests.documents.test_languages import save_text
from tests.documents.test_lifecycle import read_code

KO = (
    "# 절차 {#b-h001}\n\n## 세척액 순환 {#b-h011}\n\n{#b-t001}\n| 이름 | 양 |\n|---|---|\n| 세척액 | 20 L |\n\n"
    "1. 😀 세척액을 20분 동안 순환한다. {#b-p001}\n\n한국어만. {#b-p002}\n\n두 줄\\\n문단. {#b-p003}\n"
)
EN = (
    "# Procedures {#b-h001}\n\n## Circulating {#b-h011}\n\n{#b-t001}\n| Name | Amount |\n|---|---|\n| Cleaning solution | 20 L |\n\n"
    "1. Circulate the :icon[step-2] cleaning solution for 20 minutes. {#b-p001 .ai-draft}\n\nTwo\\\nlines. {#b-p003}\n"
)
DRAFT = "Circulate the :icon[step-2] cleaning solution for 20 minutes."


def get_detail(client: TestClient, ids: DocIds, block_id: str, login_id: str = "qa.viewer") -> httpx2.Response:
    return client.get(f"/api/revisions/{ids.revision_id}/pairs/{block_id}", headers=as_user(login_id))


def read_detail(client: TestClient, ids: DocIds, block_id: str) -> dict[str, Any]:
    response = get_detail(client, ids, block_id)
    assert response.status_code == 200, response.text
    return response.json()


def put_pieces(
    client: TestClient, ids: DocIds, block_id: str, texts: list[str], *, lang: str = "en", confirm: bool = False, login_id: str = "qa.member", seen: tuple[str, str | None] | None = None
) -> httpx2.Response:
    """화면이 하듯 — 지금 행의 두 해시와 함께."""
    if seen is None:
        row = get_pair_rows(client, ids).get(block_id, {})
        mine, partner = (row.get(name) or {"hash": None} for name in ((lang, "ko") if lang == "en" else (lang, "en")))
        seen = mine["hash"] or "gone", partner["hash"]
    body = {"hash": seen[0], "partner_hash": seen[1], "texts": texts, "confirm": confirm}
    return client.put(f"/api/revisions/{ids.revision_id}/sources/{lang}/blocks/{block_id}/pieces", headers=as_user(login_id), json=body)


def read_answer(response: httpx2.Response) -> dict[str, Any]:
    assert response.status_code == 200, response.text
    return response.json()


# --- 한 문단 보기 --------------------------------------------------------------------------------------------------------------------


def test_a_paragraph_is_shown_with_its_clause_its_pieces_and_what_was_compared(client: TestClient) -> None:
    ids = make_revision(client, KO, EN)

    found = read_detail(client, ids, "b-p001")

    assert found["row"] == get_pair_rows(client, ids, "qa.viewer")["b-p001"]
    assert found["place"] == {"number": "1.1", "names": {"en": "Circulating", "ko": "세척액 순환"}}
    [en], [ko] = found["pieces"]["en"], found["pieces"]["ko"]
    assert (en["kind"], en["text"]) == ("text", DRAFT) and ko["text"] == "😀 세척액을 20분 동안 순환한다."
    start = DRAFT.index("20 minutes")
    assert en["marks"] == [[start, start + len("20 minutes")]]  # not the number in the key of the icon
    start = utf16_len("😀 세척액을 ")
    assert ko["marks"] == [[start, start + 3]]
    assert found["facts"] == [
        {"kind": "number", "en": "20", "ko": "20", "is_same": True}, {"kind": "unit", "en": "minutes", "ko": "분", "is_same": True},
        {"kind": "term", "en": "cleaning solution", "ko": "세척액", "is_same": True},
    ]


def test_a_table_comes_cell_by_cell(client: TestClient) -> None:
    pieces_of = read_detail(client, make_revision(client, KO, EN), "b-t001")["pieces"]

    assert [(piece["kind"], piece["text"]) for piece in pieces_of["ko"]] == [("cell", "이름"), ("cell", "양"), ("cell", "세척액"), ("cell", "20 L")]
    assert pieces_of["en"][3]["marks"] == [[0, 4]]


def test_a_link_comes_as_it_is_written_and_its_number_is_not_marked(client: TestClient) -> None:
    ids = make_revision(client, KO, EN.replace("cleaning solution for", "solution of [clause 1.1](#b-h011), [1.1 Circulating](#b-h011) and [the table](#b-t001) for"))
    [piece] = read_detail(client, ids, "b-p001")["pieces"]["en"]

    assert piece["text"] == "Circulate the :icon[step-2] solution of [clause 1.1](#b-h011), [1.1 Circulating](#b-h011) and [the table](#b-t001) for 20 minutes."
    assert [piece["text"][start:end] for start, end in piece["marks"]] == ["1.1", "20 minutes"]  # words of a person, and the value


def test_a_side_without_the_paragraph_is_absent_and_one_that_cannot_be_taken_apart_is_null(client: TestClient) -> None:
    ids = make_revision(client, KO, EN)

    alone, broken, head = (read_detail(client, ids, block_id) for block_id in ("b-p002", "b-p003", "front-matter"))

    assert list(alone["pieces"]) == ["ko"] and alone["facts"] == [] and alone["row"]["en"] is None
    assert broken["pieces"] == head["pieces"] == {"en": None, "ko": None}
    assert (head["place"], head["facts"]) == ({"number": "", "names": {}}, [])


def test_the_original_is_the_side_that_is_not_a_draft(client: TestClient) -> None:
    """The document was made in English, and the Korean text is the original of this draft."""
    ids = make_revision(client, KO, EN, created_lang="en")

    assert {"kind": "term", "en": "cleaning solution", "ko": "세척액", "is_same": True} in read_detail(client, ids, "b-p001")["facts"]


def test_a_paragraph_that_is_gone_and_a_revision_with_one_language(client: TestClient) -> None:
    ids, single = make_revision(client, KO, EN), post_doc(client, "qa.member")

    assert read_code(get_detail(client, ids, "b-none")) == (404, "pair_block_gone")
    assert read_code(get_detail(client, single, "b-p001")) == (409, "pairs_need_two_langs")
    assert read_code(get_detail(client, DocIds(0, 999999), "b-p001")) == (404, "revision_not_found")
    assert get_detail(client, ids, "b" * 21).status_code == 422


# --- 조각 고치기 ---------------------------------------------------------------------------------------------------------------------


def test_a_changed_draft_stays_a_draft_and_the_answer_is_that_of_a_confirm(client: TestClient) -> None:
    ids = make_revision(client, KO, EN)
    assert not settings.ai_enabled
    text = DRAFT.replace("Circulate", "Run")

    answer = read_answer(put_pieces(client, ids, "b-p001", [text]))

    assert read_body(client, ids) == EN.replace(DRAFT, text)
    assert answer["rows"] == [get_pair_rows(client, ids)["b-p001"]] and answer["changed"] == [] and answer["state"] == get_state(client, ids)
    assert answer["rows"][0]["en"]["is_draft"] is True


def test_changing_and_confirming_go_in_one_save(client: TestClient) -> None:
    ids = make_revision(client, KO, EN)
    version = get_source(client, ids, "qa.member", "en")["version"]
    text = DRAFT.replace("Circulate", "Run")

    answer = read_answer(put_pieces(client, ids, "b-p001", [text], confirm=True))

    assert read_body(client, ids) == EN.replace(DRAFT + " {#b-p001 .ai-draft}", text + " {#b-p001}") and answer["rows"][0]["en"]["is_draft"] is False
    assert get_source(client, ids, "qa.member", "en")["version"] == version + 1


def test_a_cell_changes_and_the_table_does_not(client: TestClient) -> None:
    ids = make_revision(client, KO, EN)

    read_answer(put_pieces(client, ids, "b-t001", ["Name", "Amount", "Cleaning solution", "25 L"]))

    assert read_body(client, ids) == EN.replace("| 20 L |", "| 25 L |")


def test_text_a_person_types_is_kept_like_a_save(client: TestClient) -> None:
    ids = make_revision(client, KO, EN)
    before = list_snapshots(client, ids, "en")

    read_answer(put_pieces(client, ids, "b-p001", [DRAFT.replace("Circulate", "Run")]))

    after = list_snapshots(client, ids, "en")
    assert [snapshot["reason"] for snapshot in after] == [snapshot["reason"] for snapshot in before] and after[0]["reason"] == "autosave"  # the open autosave takes it in, as in the editor
    assert after[0]["version"] == before[0]["version"] + 1


def test_nothing_changed_is_not_a_save(client: TestClient) -> None:
    ids = make_revision(client, KO, EN)
    version = get_source(client, ids, "qa.member", "en")["version"]

    answer = read_answer(put_pieces(client, ids, "b-p001", [DRAFT]))

    assert answer["changed"] == [] and [row["block_id"] for row in answer["rows"]] == ["b-p001"] and get_source(client, ids, "qa.member", "en")["version"] == version


@pytest.mark.parametrize(("lang", "old", "new"), [("en", "for 20 minutes", "for 25 minutes"), ("ko", "순환한다", "순환하지 않는다")])
def test_a_text_that_changed_after_it_was_read_is_not_written_over(client: TestClient, lang: str, old: str, new: str) -> None:
    ids = make_revision(client, KO, EN)
    row = get_pair_rows(client, ids)["b-p001"]
    seen = row["en"]["hash"], row["ko"]["hash"]
    run_async(client, lambda: save_as(ids, lang, lambda source: source.replace(old, new)))
    before = read_body(client, ids)

    answer = read_answer(put_pieces(client, ids, "b-p001", ["Mine."], confirm=True, seen=seen))

    assert answer["changed"] == ["b-p001"] and new in answer["rows"][0][lang]["html"] and read_body(client, ids) == before


def test_a_paragraph_deleted_meanwhile_is_reported_as_changed(client: TestClient) -> None:
    ids = make_revision(client, KO, EN)

    answer = read_answer(put_pieces(client, ids, "b-p002", ["Only in Korean."]))  # English does not have it

    assert answer["changed"] == ["b-p002"] and answer["rows"][0]["en"] is None
    assert read_answer(put_pieces(client, ids, "b-none", ["Gone."])) | {"state": {}} == {"rows": [], "changed": ["b-none"], "state": {}}


def test_a_save_in_between_is_kept(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    ids = make_revision(client, KO, EN)
    real, saved = writing.lock_source, []

    async def save_then_lock(*args: Any) -> Any:
        if not saved:
            saved.append(True)
            await save_as(ids, "en", lambda source: source.replace("# Procedures", "# The steps"))
        return await real(*args)

    monkeypatch.setattr(writing, "lock_source", save_then_lock)
    seen = tuple(get_pair_rows(client, ids)["b-p001"][lang]["hash"] for lang in ("en", "ko"))

    assert read_answer(put_pieces(client, ids, "b-p001", ["Run it for 20 minutes. :icon[step-2]"], seen=seen))["changed"] == []
    assert read_body(client, ids).startswith("# The steps {#b-h001}") and "Run it for 20 minutes." in read_body(client, ids)


@pytest.mark.parametrize(
    ("texts", "expected"),
    [
        (["One\ntwo"], (422, "piece_text_invalid", "line_break")), ([" "], (422, "piece_text_invalid", "empty")), (["<b>x</b>"], (422, "piece_text_invalid", "markup")),
        (["One", "two"], (409, "pieces_changed_shape", None)),
    ],
)
def test_what_cannot_be_written_is_refused_and_nothing_changes(client: TestClient, texts: list[str], expected: tuple[int, str, str | None]) -> None:
    ids = make_revision(client, KO, EN)

    response = put_pieces(client, ids, "b-p001", texts)

    assert (*read_code(response), response.json()["detail"].get("reason")) == expected and read_body(client, ids) == EN


def test_a_paragraph_with_a_hard_break_is_changed_in_the_editor(client: TestClient) -> None:
    assert read_code(put_pieces(client, make_revision(client, KO, EN), "b-p003", ["Two lines."])) == (409, "pieces_changed_shape")


def test_a_source_past_the_limit_is_not_written(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    ids = make_revision(client, KO, EN)
    monkeypatch.setattr(pieces, "MAX_SOURCE_CHARS", 100)

    response = put_pieces(client, ids, "b-p001", [DRAFT + " And more."])

    assert (*read_code(response), response.json()["detail"]["reason"]) == (422, "piece_text_invalid", "too_long")
    assert read_answer(put_pieces(client, ids, "b-p001", [DRAFT.replace("Circulate", "Run")]))["changed"] == []  # one that does not grow may still be corrected


def test_only_the_author_of_that_language_on_a_draft_revision(client: TestClient, sysadmin: None) -> None:
    ids, single = make_revision(client, KO, EN, second_author="qa.lead"), post_doc(client, "qa.member")
    save_text(client, single, FRONT % "ko" + "글 {#b-p001}\n")

    for login_id in ("qa.member", "dev.admin", "prod.member"):
        assert read_code(put_pieces(client, ids, "b-p001", ["Run it."], login_id=login_id)) == (403, "not_author")
    assert read_code(put_pieces(client, single, "b-p001", ["글"], lang="ko", seen=("x", None))) == (409, "pairs_need_two_langs")
    assert read_code(put_pieces(client, DocIds(0, 999999), "b-p001", ["Run it."], seen=("x", None))) == (404, "revision_not_found")
    run_async(client, lambda: set_state(ids, "frozen"))
    assert read_code(put_pieces(client, ids, "b-p001", ["Run it."], login_id="qa.lead")) == (409, "revision_not_draft")
    assert read_body(client, ids) == EN


def test_both_texts_that_were_read_have_to_be_named(client: TestClient) -> None:
    ids = make_revision(client, KO, EN)
    url = f"/api/revisions/{ids.revision_id}/sources/en/blocks/b-p001/pieces"
    whole = {"hash": "x", "partner_hash": "y", "texts": ["One"], "confirm": False}

    for missing in whole:
        assert client.put(url, headers=as_user("qa.member"), json={key: value for key, value in whole.items() if key != missing}).status_code == 422
    assert client.put(url, headers=as_user("qa.member"), json={**whole, "texts": ["\x00"]}).status_code == 422
    assert client.put(url, headers=as_user("qa.member"), json={**whole, "texts": []}).status_code == 422


def test_the_text_of_the_original_can_be_changed_too(client: TestClient) -> None:
    ids = make_revision(client, KO, EN)

    read_answer(put_pieces(client, ids, "b-h011", ["세척액 돌리기"], lang="ko"))
    read_answer(put_pieces(client, ids, "b-p002", ["한국어에만 있다."], lang="ko"))  # a paragraph the other language does not have

    assert read_body(client, ids, "ko") == KO.replace("세척액 순환 {", "세척액 돌리기 {").replace("한국어만.", "한국어에만 있다.") and read_body(client, ids) == EN
