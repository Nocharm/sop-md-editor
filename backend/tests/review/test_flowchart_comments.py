"""Comments on flowchart texts through the API — a box is picked as the screen sends it, taken into the source without touching the drawing, and undone."""

import pytest
from fastapi.testclient import TestClient

from tests.documents import FRONT, as_user, get_source, save_and_read
from tests.review import (
    AUTHOR,
    REVIEWER,
    cut_utf16,
    get_thread,
    list_threads,
    make_review,
    post_accept,
    post_thread,
    read_refusal,
    select_text,
    suggest,
    write_source,
)

DRAWING = """```mermaid
flowchart TD
    %% grid n1:1,1 n2:2,1 n3:3,1 n4:4,1 n5:4,2
    n1(["😀 시작"])
    n2["온도 25℃ (±2℃)<br>확인"]
    n3{"기준에 적합한가?"}
    n4["확인"]
    n5[확인]
    n1 --> n2
    n2 --> n3
    n3 -->|"예"| n4
    n3 -->|"아니오"| n5
```"""
SOURCE = FRONT + "1. 순서대로 한다. {#b-s001}\n\n   {#b-f001}\n" + "\n".join("   " + line for line in DRAWING.split("\n")) + "\n\n뒤 문단 {#b-p001}\n"


def test_a_box_suggestion_changes_that_box_and_comes_out_again(client: TestClient) -> None:
    ids = make_review(client, SOURCE)
    before = get_source(client, ids, AUTHOR)
    thread = suggest(client, ids, "온도 25℃ (±2℃)\n확인", '온도 "30℃" (±2℃) 확인', "b-f001")
    text = "😀 시작\n온도 25℃ (±2℃)\n확인\n기준에 적합한가?\n확인\n확인\n예\n아니오"

    anchor = thread["anchor"]
    assert cut_utf16(text, anchor["text_start"], anchor["text_end"]) == thread["quote"]
    assert cut_utf16(before["source"], anchor["source_from"], anchor["source_to"]) == "온도 25℃ (±2℃)<br>확인"
    assert (thread["apply_blocked"], anchor["state"]) == (None, "ok")
    for _ in range(3):  # 되풀이해도 원문이 조금도 어긋나지 않는다
        accepted = write_source(client, ids, thread["id"], "accept")
        taken = get_source(client, ids, AUTHOR)["source"]
        assert taken == before["source"].replace("온도 25℃ (±2℃)<br>확인", "온도 #quot;30℃#quot; (±2℃)<br>확인")
        shown = accepted["thread"]["anchor"]
        assert cut_utf16(taken, shown["source_from"], shown["source_to"]) == "온도 #quot;30℃#quot; (±2℃)<br>확인"
        undone = write_source(client, ids, thread["id"], "unaccept")
        assert get_source(client, ids, AUTHOR)["source"] == before["source"] and undone["thread"]["anchor"] == anchor


def test_each_of_the_same_texts_keeps_its_own_suggestion(client: TestClient) -> None:
    ids = make_review(client, SOURCE)
    before = get_source(client, ids, AUTHOR)["source"]
    second, third = suggest(client, ids, "확인", "검토", "b-f001", nth=1), suggest(client, ids, "확인", "승인", "b-f001", nth=2)
    answer = suggest(client, ids, "아니오", "아니오(재확인)", "b-f001")

    for thread in (third, answer, second):
        write_source(client, ids, thread["id"], "accept")
    taken = get_source(client, ids, AUTHOR)["source"]
    for thread in (third, second, answer):
        write_source(client, ids, thread["id"], "unaccept")

    assert taken == before.replace('n4["확인"]', 'n4["검토"]').replace("n5[확인]", "n5[승인]").replace('"아니오"', '"아니오(재확인)"')
    assert get_source(client, ids, AUTHOR)["source"] == before


def test_a_comment_follows_its_box_and_waits_when_the_box_is_gone(client: TestClient) -> None:
    ids = make_review(client, SOURCE)
    thread = suggest(client, ids, "확인", "검토", "b-f001", nth=1)
    moved = SOURCE.replace("n4:4,1 n5:4,2", "n4:2,2 n5:4,1").replace("시작", "먼저")

    save_and_read(client, ids, moved)
    source, anchor = get_source(client, ids, AUTHOR)["source"], get_thread(client, ids, thread["id"])["anchor"]
    save_and_read(client, ids, "\n".join(line for line in moved.split("\n") if " n4" not in line or "grid" in line).replace("n4:2,2 ", ""))
    gone = get_thread(client, ids, thread["id"])

    assert cut_utf16(source, anchor["source_from"] - 4, anchor["source_to"] + 2) == 'n4["확인"]'
    assert (gone["anchor"]["state"], gone["anchor"]["reason"], gone["apply_blocked"]) == ("stale", "text_changed", "stale")  # n2 · n5에 아직 "확인"이 있다


def test_a_suggestion_that_makes_the_drawing_appear_points_at_the_whole_flowchart(client: TestClient) -> None:
    """그리지 못한 흐름도는 원문이 보인다 — 오타를 고쳐 그림이 되면 넣은 글은 그림의 글이 아니다. 그래도 받은 채로 있고 취소도 된다."""
    ids = make_review(client, SOURCE.replace("flowchart TD", "flowchat TD"))
    before = get_source(client, ids, AUTHOR)["source"]
    typo, beside = suggest(client, ids, "flowchat", "flowchart", "b-f001"), suggest(client, ids, "아니오", "부적합", "b-f001")
    assert (typo["apply_blocked"], beside["apply_blocked"]) == (None, None)

    accepted = write_source(client, ids, typo["id"], "accept")["thread"]
    taken = get_source(client, ids, AUTHOR)["source"]
    whole = accepted["anchor"]
    assert taken == before.replace("flowchat", "flowchart")
    assert (whole["state"], whole["text_start"], "unaccept" in accepted["actions"]) == ("ok", None, True)
    assert cut_utf16(taken, whole["source_from"], whole["source_to"]).startswith("😀 시작")
    assert get_thread(client, ids, beside["id"])["apply_blocked"] == "stale"  # 원문에서 고른 글이라 그림에서는 어느 상자인지 모른다

    undone = write_source(client, ids, typo["id"], "unaccept")["thread"]
    assert get_source(client, ids, AUTHOR)["source"] == before
    assert (undone["anchor"], undone["state"]) == (typo["anchor"], "open")
    assert get_thread(client, ids, beside["id"])["anchor"] == beside["anchor"]


def test_an_undrawn_flowchart_mended_by_hand_still_lets_go_of_what_was_accepted(client: TestClient) -> None:
    """글로 보일 때 받은 제안 — 그 뒤 작성자가 머리를 고쳐 그림이 됐어도 취소할 수 있다."""
    ids = make_review(client, SOURCE.replace("flowchart TD", "flowchat TD"))
    thread = suggest(client, ids, "아니오", "부적합", "b-f001")
    write_source(client, ids, thread["id"], "accept")

    save_and_read(client, ids, get_source(client, ids, AUTHOR)["source"].replace("flowchat", "flowchart"))
    drawn = get_thread(client, ids, thread["id"])
    undone = write_source(client, ids, thread["id"], "unaccept")["thread"]

    assert (drawn["anchor"]["state"], drawn["anchor"]["text_start"]) == ("ok", None)
    assert get_source(client, ids, AUTHOR)["source"] == save_and_read(client, ids, SOURCE)
    assert (undone["state"], undone["anchor"]["state"], undone["apply_blocked"]) == ("open", "stale", "stale")


@pytest.mark.parametrize(
    ("quote", "suggestion", "nth"),
    [
        pytest.param("확인", "확인 (2회)", 2, id="brackets in a text written without quotes"),
        pytest.param("확인", "/확인", 2, id="a slash at the head of one"),
        pytest.param("아니오", "", 0, id="an arrow text taken away"),
    ],
)
def test_a_suggestion_that_would_change_the_drawing_is_blocked(client: TestClient, quote: str, suggestion: str, nth: int) -> None:
    ids = make_review(client, SOURCE)
    before = get_source(client, ids, AUTHOR)

    thread = suggest(client, ids, quote, suggestion, "b-f001", nth=nth)
    refused = post_accept(client, thread, before["version"])

    assert thread["apply_blocked"] == "markup" and "accept" not in get_thread(client, ids, thread["id"])["actions"]
    assert read_refusal(refused) == (409, {"code": "review_cannot_apply", "reason": "markup"})
    assert get_source(client, ids, AUTHOR) == before


def test_a_text_across_two_boxes_cannot_be_commented_on(client: TestClient) -> None:
    ids = make_review(client, SOURCE)

    refused = post_thread(client, ids, select_text(client, ids, "확인\n확인", "b-f001"), body="둘 다")
    whole = post_thread(client, ids, {"block_id": "b-f001", "quote": "", "prefix": "", "suffix": "", "start": 0}, body="순서를 바꾸세요")

    assert read_refusal(refused) == (422, {"code": "review_anchor_not_found"})
    assert whole.status_code == 201  # 모양에 대한 의견은 흐름도 전체에
    source, anchor = get_source(client, ids, REVIEWER)["source"], whole.json()["anchor"]
    assert cut_utf16(source, anchor["source_from"], anchor["source_to"]) == source[source.index("😀 시작") : source.index("아니오") + 3]
    assert [thread["id"] for thread in list_threads(client, ids)["threads"]] == [whole.json()["id"]]
    assert client.get(f"/api/revisions/{ids.revision_id}/review", headers=as_user(REVIEWER)).json()["open_counts"] == {"ko": 1}
