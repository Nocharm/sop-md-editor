"""Comments beside a link inside the document (S13) — when a save renumbers the label, the comment moves with the text it was made on instead of going stale."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.review import build_anchor, build_review_source, resolve_anchor
from app.review.anchors import follow_label_numbers, follow_suggestion_numbers
from tests.documents import FRONT, DocIds, get_source, save_and_read
from tests.review import AUTHOR, comment, cut_utf16, get_thread, list_threads, make_review, suggest, write_source

STEPS = "".join(f"1. 단계 {{#b-s{n:03d}}}\n" for n in range(9))  # 아홉 단계 — 하나를 더하면 1.9가 1.10이 된다
BODY = "# 절차 {#b-h001}\n\n" + STEPS + "\n[1.9](#b-s008)에 따라 3회 헹구고 [1.9](#b-s008)를 적는다. {#b-p001}\n"


def add_step(client: TestClient, ids: DocIds) -> str:
    source = get_source(client, ids, AUTHOR)["source"]
    return save_and_read(client, ids, source.replace("1. 단계 {#b-s000}", "1. 새 단계\n1. 단계 {#b-s000}"))


def read_marked(client: TestClient, ids: DocIds, thread_id: int) -> tuple[str, str, str | None]:
    """(닻의 상태, 고른 글, 원문에서 칠하는 글)."""
    thread: dict[str, Any] = get_thread(client, ids, thread_id)
    anchor = thread["anchor"]
    shown = None if anchor["source_from"] is None else cut_utf16(get_source(client, ids, AUTHOR)["source"], anchor["source_from"], anchor["source_to"])
    return anchor["state"], thread["quote"], shown


def test_comments_find_their_text_after_a_label_grew_by_a_character(client: TestClient) -> None:
    ids = make_review(client, FRONT + BODY)
    short, on_label, across = (comment(client, ids, "왜요?", quote=quote) for quote in ("3회", "1.9", "1.9에 따라 3회"))

    assert "[1.10](#b-s008)에 따라 3회" in add_step(client, ids)

    assert read_marked(client, ids, short["id"]) == ("ok", "3회", "3회")
    assert read_marked(client, ids, on_label["id"]) == ("ok", "1.10", "1.10")
    assert read_marked(client, ids, across["id"]) == ("ok", "1.10에 따라 3회", "1.10](#b-s008)에 따라 3회")
    assert list_threads(client, ids)["versions"]["ko"] == get_source(client, ids, AUTHOR)["version"]


def test_a_suggestion_over_a_link_keeps_meaning_the_same_clause(client: TestClient) -> None:
    ids = make_review(client, FRONT + BODY)
    thread = suggest(client, ids, "1.9에 따라 3회 헹구고", "1.9에 따라 5회 헹구고")

    add_step(client, ids)

    moved = get_thread(client, ids, thread["id"])
    assert (moved["quote"], moved["suggestion_text"], moved["apply_blocked"]) == ("1.10에 따라 3회 헹구고", "1.10에 따라 5회 헹구고", None)
    write_source(client, ids, thread["id"], "accept")
    assert "[1.10](#b-s008)에 따라 5회 헹구고" in get_source(client, ids, AUTHOR)["source"]


def test_an_accepted_suggestion_can_still_be_taken_back(client: TestClient) -> None:
    ids = make_review(client, FRONT + BODY)
    thread = suggest(client, ids, "3회", "5회")
    write_source(client, ids, thread["id"], "accept")

    add_step(client, ids)

    assert "unaccept" in get_thread(client, ids, thread["id"])["actions"]
    write_source(client, ids, thread["id"], "unaccept")
    assert "[1.10](#b-s008)에 따라 3회 헹구고" in get_source(client, ids, AUTHOR)["source"]


@pytest.mark.parametrize("quote", ["3회", "9", "1.9에", "헹구고 1", "9를", "적는다."])
def test_an_edge_inside_a_number_widens_to_the_whole_number(quote: str) -> None:
    before, after = (build_review_source(FRONT + text).get_block("b-p001") for text in (BODY, BODY.replace("1.9", "1.10")))
    assert before is not None and after is not None
    start = before.text.index(quote)

    followed = follow_label_numbers(before, after, build_anchor(before, start, start + len(quote)))

    whole = {"9": "1.10", "1.9에": "1.10에", "헹구고 1": "헹구고 1.10", "9를": "1.10를"}
    assert followed.quote == whole.get(quote, quote)
    found = resolve_anchor(build_review_source(FRONT + BODY.replace("1.9", "1.10")), followed)
    assert found.state == "ok" and found.text_range is not None and after.text[slice(*found.text_range)] == followed.quote


def test_a_text_that_changed_elsewhere_too_is_not_followed() -> None:
    before, after = (build_review_source(FRONT + text).get_block("b-p001") for text in (BODY, BODY.replace("1.9", "1.10").replace("헹구고", "씻고")))
    assert before is not None and after is not None
    anchor = build_anchor(before, 0, 3)

    assert follow_label_numbers(before, after, anchor) == anchor


def test_only_the_number_the_reviewer_copied_is_renumbered() -> None:
    assert follow_suggestion_numbers("1.9에 따라 11.9 mL, 1.9.1", "1.9에 따라", "1.10에 따라") == "1.10에 따라 11.9 mL, 1.9.1"
    assert follow_suggestion_numbers("다른 글", "1.9에 따라", "1.10에 따라") == "다른 글"
