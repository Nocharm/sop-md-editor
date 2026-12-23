"""이번 Word의 한 언어를 넣지 않기(D66) — 지금 판에 없는 언어가 든 Word는 더할지 넣지 않을지 고른 것을 받아야 적용되고, 넣지 않으면 그 언어의 글 · 보고 · 표지 표 · 그림이 하나도 들어오지 않되
넣지 않았다고 알린다. 국문 판에 영문이, 영문 판에 국문이 새로 생기는 두 경우 모두."""

from dataclasses import replace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db import SessionLocal
from app.imports.compose import Draft
from app.imports.leave_out import leave_out_language
from app.media.models import Asset, Icon, IconAlias
from tests.documents import DocIds, get_source, list_events, run_async
from tests.documents.test_lifecycle import post_freeze, post_publish
from tests.imports import (
    apply,
    build_two_language_docx,
    call,
    confirm,
    find_snapshot,
    get_revision,
    icon_line,
    make_imported,
    make_picture,
    picture_line,
    read_reimport,
    read_versions,
    refuse_code,
    restore,
)
from tests.imports.test_original import get_marks, get_view
from tests.imports.test_reimport import read_blocks
from tests.imports.test_restore import read_state
from tests.word import docx_factory as f
from tests.word.shapes import cell, para, row, table

UNKNOWN_SYMBOL = '<w:r><w:sym w:font="Wingdings" w:char="F04A"/></w:r>'  # 뜻을 모르는 기호 — 꼭 볼 것 symbol_unknown
NEW = {"ko": "분동을 저울판 가운데에 올린다.", "en": "Put the weight on the centre of the pan."}
OTHER = {"ko": "en", "en": "ko"}
both_ways = pytest.mark.parametrize("lang", ["ko", "en"], ids=["a Korean draft", "an English draft"])


def build_revised(lang: str, **options: Any) -> bytes:
    """고친 두 언어 Word — 판의 언어에는 문단 하나가 늘었고, 새로 생기는 언어에는 꼭 볼 것이 있다."""
    extra = {lang: f.p(NEW[lang]), OTHER[lang]: f.p(NEW[OTHER[lang]]) + para("? ", UNKNOWN_SYMBOL)}
    changes = {"30분 동안 예열한다": "60분 동안 예열한다", "warm up for 30 minutes": "warm up for 60 minutes"}
    return build_two_language_docx(extra["ko"], extra["en"], changes=changes, **options)


def make_one_language(client: TestClient, lang: str) -> tuple[dict[str, Any], DocIds]:
    return make_imported(client, build_two_language_docx(langs=(lang,)))


def leave_out(client: TestClient, ids: DocIds, data: bytes) -> dict[str, Any]:
    reading = read_reimport(client, ids, data)
    response = apply(client, reading, new_lang="leave_out")
    assert response.status_code == 200, response.text
    return reading


@both_ways
def test_a_language_is_never_added_without_being_asked_about(client: TestClient, lang: str) -> None:
    view, ids = make_one_language(client, lang)
    before = get_source(client, ids, "qa.member", lang)
    reading = read_reimport(client, ids, build_revised(lang))

    refused = apply(client, reading)

    assert (reading["target"]["added_langs"], reading["target"]["refusal"]) == ([OTHER[lang]], None)
    assert refuse_code(refused) == (409, {"code": "import_new_lang"})
    assert get_source(client, ids, "qa.member", lang) == before and read_versions(client, ids) == {lang: 1}
    assert call(client, "GET", f"/{reading['id']}").json()["state"] == "read" and read_state(client, ids) == (view["id"], False)
    assert call(client, "POST", f"/{reading['id']}/apply", json={"versions": {lang: 1}, "layout": reading["layout"], "mode": "replace", "new_lang": "maybe"}).status_code == 422


@both_ways
def test_only_the_language_of_the_revision_is_replaced_and_the_other_one_is_said_to_be_left_out(client: TestClient, lang: str) -> None:
    _, ids = make_one_language(client, lang)
    other = OTHER[lang]

    reading = leave_out(client, ids, build_revised(lang))

    revision = get_revision(client, ids)
    text = get_source(client, ids, "qa.member", lang)["source"]
    assert ([meta["lang"] for meta in revision["sources"]], revision["addable_langs"]) == ([lang], [other])
    assert NEW[lang] in text and NEW[other] not in text and "\N{REPLACEMENT CHARACTER}" not in text
    # 읽은 것에는 새 언어의 꼭 볼 것이 있지만, 이 판의 확인 목록에는 그 언어의 일이 "넣지 않았다"뿐이다
    assert ("symbol_unknown", other) in {(item["code"], item["lang"]) for item in reading["report"]}
    shown = call(client, "GET", f"/{reading['id']}").json()
    assert [(item["code"], item["level"], item["block_id"]) for item in shown["report"] if item["lang"] == other] == [("lang_left_out", "note", None)]
    assert not {"pair_check", "copied_to_both"} & {item["code"] for item in shown["report"]}
    must = [(item["code"], item["lang"]) for item in shown["report"] if item["level"] == "must"]
    assert must == [("head_kept_doc_no", lang)] and revision["imported"]["must_count"] == 1  # 번호가 다른 것은 이 판의 일이다
    assert (shown["langs"], list(shown["head"])) == ([lang], [lang])
    assert list_events(client, ids)[0]["payload"] == {
        "import_id": reading["id"], "layout": "sets_ko_en", "langs": [lang], "kept_langs": [], "mode": "replace", "versions": {lang: 2},
    }  # fmt: skip


@both_ways
def test_the_check_is_finished_with_the_languages_that_are_in_the_revision(client: TestClient, lang: str) -> None:
    _, ids = make_one_language(client, lang)
    reading = leave_out(client, ids, build_revised(lang))

    assert confirm(client, reading["id"], {lang: 2}).status_code == 200
    frozen = post_freeze(client, ids.revision_id, "qa.member")

    assert frozen.status_code == 200, frozen.text


@both_ways
def test_paragraphs_that_did_not_change_keep_their_markers(client: TestClient, lang: str) -> None:
    _, ids = make_one_language(client, lang)
    old = read_blocks(client, ids, lang)

    leave_out(client, ids, build_revised(lang))

    new = read_blocks(client, ids, lang)
    same = old.keys() & new.keys()
    assert len(same) == len(old) - 1 and {text: new[text] for text in same} == {text: old[text] for text in same}  # 예열 문단만 바뀌었다
    assert new[NEW[lang]] not in old.values()


@both_ways
def test_going_back_and_forth_works_for_the_one_language(client: TestClient, lang: str) -> None:
    view, ids = make_one_language(client, lang)
    before = get_source(client, ids, "qa.member", lang)["source"]
    reading = leave_out(client, ids, build_revised(lang))
    imported = find_snapshot(client, ids, "autosave", lang)

    assert restore(client, ids, find_snapshot(client, ids, "import", lang), lang).status_code == 200
    back = (read_state(client, ids), get_source(client, ids, "qa.member", lang)["source"])
    assert restore(client, ids, imported, lang).status_code == 200

    assert back == ((view["id"], False), before)
    assert read_state(client, ids) == (reading["id"], False) and NEW[lang] in get_source(client, ids, "qa.member", lang)["source"]


@both_ways
def test_the_original_pane_knows_the_paragraphs_of_that_language_only(client: TestClient, lang: str) -> None:
    """원래 Word는 통째로 보이지만, 표지 표에는 넣은 언어만 있다 — 넣지 않은 언어의 문단을 누르면 화면이 앞의 아는 문단으로 간다(W7)."""
    _, ids = make_one_language(client, lang)

    reading = leave_out(client, ids, build_revised(lang))

    marks = get_marks(client, reading["id"], lang)
    assert set(read_blocks(client, ids, lang).values()) == set(marks) and get_marks(client, reading["id"], OTHER[lang]) == {}
    assert get_view(client, reading["id"]).status_code == 200


@both_ways
def test_what_to_check_in_a_table_the_word_file_has_once_stays_with_the_language_put_in(client: TestClient, lang: str) -> None:
    """칸마다 두 언어인 표는 갈라서 두 원문에 넣지만 까닭은 한쪽에만 적힌다 — 그쪽을 넣지 않아도 넣은 표의 일로 남는다."""
    _, ids = make_one_language(client, lang)
    shared = table(2, row(cell(para("항목 Item")), cell(para("값 Value"))), row(cell(para("로터 Rotor ", UNKNOWN_SYMBOL)), cell(para("2"))), row(cell(para("영점 Zero")), cell(para("3"))))

    reading = leave_out(client, ids, build_two_language_docx("", shared))

    [read_as] = [item["lang"] for item in reading["report"] if item["code"] == "symbol_unknown"]
    [shown] = [item for item in call(client, "GET", f"/{reading['id']}").json()["report"] if item["code"] == "symbol_unknown"]
    text = get_source(client, ids, "qa.member", lang)["source"]
    own, other = {"ko": ("항목", "Item"), "en": ("Item", "항목")}[lang]
    assert (read_as, shown["lang"]) == ("ko", lang)
    assert own in text.splitlines()[shown["line"]] and other not in text  # 줄은 표의 머리 행


def test_nothing_of_the_language_left_out_reaches_the_document(client: TestClient) -> None:
    """그 언어에만 쓰인 그림 · 아이콘은 자산도 사전도 별칭도 되지 않는다 — 그 아이콘을 새로 만들겠다고 골랐어도."""
    media = {"mark.png": make_picture(), "photo.png": make_picture(200, 120)}
    _, ids = make_one_language(client, "ko")
    english = icon_line("mark.png", "Wear goggles.") + picture_line("photo.png") + f.p("Figure 1. Balance")
    reading = read_reimport(client, ids, build_two_language_docx(f.p(NEW["ko"]), english, media))
    [icon] = reading["icons"]
    chosen = call(client, "PUT", f"/{reading['id']}/icons", json={"choices": {icon["sha256"]: {"action": "new", "key": f"left-out-{icon['sha256'][:8]}"}}})
    assert chosen.status_code == 200, chosen.text

    assert apply(client, reading, new_lang="leave_out").status_code == 200

    async def count() -> list[int | None]:
        async with SessionLocal() as session:
            return [
                await session.scalar(select(func.count()).select_from(model).where(condition))
                for model, condition in ((Asset, Asset.document_id == ids.document_id), (Icon, Icon.sha256 == icon["sha256"]), (IconAlias, IconAlias.sha256 == icon["sha256"]))
            ]

    assert run_async(client, count) == [0, 0, 0]


def test_a_new_revision_can_leave_the_language_out_too_and_take_it_the_next_time(client: TestClient) -> None:
    view, ids = make_one_language(client, "ko")
    assert confirm(client, view["id"], {"ko": 1}).status_code == 200 and post_freeze(client, ids.revision_id, "qa.member").status_code == 200
    assert post_publish(client, ids.revision_id, "qa.member", "2026-12-20", "2026-12-24").status_code == 200
    reading = read_reimport(client, ids, build_revised("ko"))

    unasked = apply(client, reading)
    applied = apply(client, reading, new_lang="leave_out")

    assert reading["target"]["mode"] == "next" and refuse_code(unasked) == (409, {"code": "import_new_lang"})
    nxt = DocIds(ids.document_id, applied.json()["revision_id"])
    assert read_versions(client, nxt) == {"ko": 2}
    again = read_reimport(client, nxt, build_revised("ko"))
    assert apply(client, again, new_lang="add").status_code == 200 and read_versions(client, nxt) == {"ko": 3, "en": 1}
    # 두 언어가 다 있는 판에는 새로 생길 언어가 없다 — 고른 값이 있어도 없어도 같다
    for choice in ("leave_out", None):
        assert apply(client, read_reimport(client, nxt, build_revised("ko")), new_lang=choice).status_code == 200
    assert read_versions(client, nxt) == {"ko": 5, "en": 3}


# --- 보고를 가려 빼기(순수) ---

DRAFT = Draft(
    sources={"en": "Check the scale. :icon[w-both] Only here. :icon[w-en]\n", "ko": ":icon[w-both] 눈금을 본다. :icon[w-both] 국문에만.\n"},
    report=[], pictures={}, choices={},
    icons=[{"sha256": "1" * 64, "key": "w-both", "count": 3, "alias_key": None}, {"sha256": "2" * 64, "key": "w-en", "count": 1, "alias_key": None}],
)  # fmt: skip
MARKS = {"en": {"b-pair": 11, "b-table": 20, "b-en": 12}, "ko": {"b-pair": 1, "b-table": 20, "b-ko": 2}}  # b-pair는 번역 짝(문단이 다르다), b-table은 Word에 하나뿐인 표


def line(code: str, lang: str, block_id: str, *, level: str = "must", text: str = "") -> dict[str, Any]:
    return {"code": code, "level": level, "lang": lang, "block_id": block_id, "text": text, "count": 1}


def leave_out_english(*report: dict[str, Any]) -> list[dict[str, Any]]:
    return list(leave_out_language(replace(DRAFT, report=report), "en", MARKS).report)


@pytest.mark.parametrize(
    ("item", "expected"),
    [
        (line("symbol_unknown", "en", "b-en"), None),  # 넣지 않은 글의 것
        (line("symbol_unknown", "en", "b-pair"), None),  # 표지가 같아도 번역은 다른 글이다
        (line("symbol_unknown", "ko", "b-pair"), line("symbol_unknown", "ko", "b-pair")),
        (line("table_reshaped", "en", "b-table"), line("table_reshaped", "ko", "b-table")),  # Word에 하나뿐인 표 — 까닭은 한 언어에만 적힌다
        (line("letter_list_plain", "en", "b-en", level="note"), line("letter_list_plain", "", "", level="note")),  # 알림은 두 언어의 것이 한 줄이다
        (line("text_lost", "en", "b-en", text="Only here, too."), None),
        (line("text_lost", "en", "b-en", text="국문의 잃은 글"), line("text_lost", "", "", text="국문의 잃은 글")),  # 옆 블록의 언어로 적혔다
        (line("text_lost", "en", "b-en", text="12.5"), line("text_lost", "", "", text="12.5")),  # 어느 언어의 것인지 모르는 수
        (line("pair_check", "ko", "b-pair"), None),  # 짝이 없는 판이다
        (line("copied_to_both", "", "", level="note"), None),
        (line("layout_guessed", "", ""), line("layout_guessed", "", "")),  # 배치가 틀렸으면 남은 글도 틀렸다
    ],
)
def test_what_is_only_about_the_language_left_out_is_not_asked_about(item: dict[str, Any], expected: dict[str, Any] | None) -> None:
    assert leave_out_english(item) == ([expected] if expected is not None else [])


def test_a_finding_written_on_both_languages_of_one_table_is_listed_once_but_two_losses_stay_two() -> None:
    lost = line("text_lost", "en", "b-en", text="12.5")

    assert leave_out_english(line("strike_lost", "en", "b-table"), line("strike_lost", "ko", "b-table")) == [line("strike_lost", "ko", "b-table")]
    assert len(leave_out_english(lost, {**lost, "block_id": "b-pair"})) == 2


def test_icons_are_counted_where_they_are_still_used() -> None:
    left = {lang: leave_out_language(DRAFT, lang, MARKS) for lang in ("en", "ko")}

    assert {lang: [(icon["key"], icon["count"]) for icon in draft.icons] for lang, draft in left.items()} == {"en": [("w-both", 2)], "ko": [("w-both", 1), ("w-en", 1)]}
    assert {lang: list(draft.sources) for lang, draft in left.items()} == {"en": ["ko"], "ko": ["en"]}
