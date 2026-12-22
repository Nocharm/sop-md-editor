"""Random people doing random things to a review — every listed action works, every other one is refused, and the counts add up."""

import random
import re
from collections import Counter
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.review import build_review_source
from tests.documents import DocIds, as_user, get_source, put_source
from tests.review import (
    AUTHOR,
    OTHER,
    REVIEW_SOURCE,
    REVIEWER,
    call_thread,
    get_overview,
    list_threads,
    make_review,
    post_thread,
    select_text,
    suggest,
    write_source,
)

PEOPLE = (AUTHOR, AUTHOR, OTHER, REVIEWER, REVIEWER, "dev.admin")  # 원문을 고치는 사람과 제안하는 사람이 자주 나오게
THREAD_ACTIONS = ("accept", "unaccept", "reject", "resolve", "reopen", "reply")
LATE_REFUSALS = {"review_cannot_apply", "review_unaccept_changed"}  # 목록은 넣어 보지 않고 판정한다 — 넣어 봐야 아는 까닭만 남는다
EDITS = (("30분", "40분"), ("40분", "30분"), ("세척", "헹굼"), ("헹굼", "세척"), ("확인", "점검"), ("점검", "확인"))
DRAWING = '\n{#b-f001}\n```mermaid\nflowchart TD\n    n1["세척 30분"]\n    n2{"확인"}\n    n3[확인 40분]\n    n1 --> n2\n    n2 -->|"예 (30분)"| n3\n    n2 -->|아니오| n1\n```\n'
SOURCE = REVIEW_SOURCE + "\n정제수로 30분 동안 세척한 뒤 세척 상태를 확인하고 30분 말린다. {#b-p003}\n" + DRAWING


def add_thread(client: TestClient, rng: random.Random, ids: DocIds, who: str, lang: str, listed: list[str]) -> None:
    block = build_review_source(get_source(client, ids, AUTHOR, lang)["source"]).get_block(rng.choice(("b-p001", "b-p002", "b-p003", "b-t001", "b-f001")))
    words = [found.group() for found in re.finditer(r"[^\s]+", block.text)] if block is not None else []
    if block is None or not words:
        return
    word = rng.choice(words)
    suggestion = word[: len(word) // 2] + rng.choice(("3회", "", "꼭 ", "0", "**굵게**", "|", "😀")) + rng.choice(("", word[len(word) // 2 :])) if rng.random() < 0.6 else None

    response = post_thread(client, ids, select_text(client, ids, word, block.id, lang=lang), who, suggestion=suggestion, body="글", lang=lang)

    is_listed = ("comment" if suggestion is None else "suggest") in listed
    assert response.status_code in ((201, 422) if is_listed else (403, 409, 422)), response.text  # 422 — 고른 글과 같은 제안


def call_action(client: TestClient, ids: DocIds, who: str, thread: dict[str, Any], action: str, *, applied: bool) -> tuple[int, str]:
    bodies: dict[str, dict[str, Any]] = {
        "accept": {"version": get_source(client, ids, AUTHOR, thread["lang"])["version"], "suggestion_text": thread["suggestion_text"] or ""},
        "unaccept": {"version": get_source(client, ids, AUTHOR, thread["lang"])["version"]},
        "resolve": {"applied": applied},
        "reply": {"body": "답글"},
    }
    response = call_thread(client, thread["id"], "messages" if action == "reply" else action, who, **bodies.get(action, {}))
    return response.status_code, "" if response.is_success else response.json()["detail"]["code"]


@pytest.mark.parametrize("seed", range(2))
def test_what_is_listed_works_and_nothing_else_does(client: TestClient, sysadmin: None, seed: int) -> None:
    rng = random.Random(seed)
    ids = make_review(client, SOURCE, two_langs=True, reviewers=(REVIEWER, "dev.admin"))
    done: Counter[str] = Counter()
    for quote, suggestion in (("±0.5%", "±0.3%"), ("5분", "10분"), ("섞는다", "젓는다")):  # 취소할 것이 처음부터 있게
        write_source(client, ids, suggest(client, ids, quote, suggestion)["id"], "accept")
    for step in range(150):
        who, lang = rng.choice(PEOPLE), rng.choice(("ko", "ko", "en"))
        overview, listed = get_overview(client, ids.revision_id, who), list_threads(client, ids, who)["threads"]
        waiting = Counter(thread["lang"] for thread in listed if thread["state"] == "open")
        assert overview["open_counts"] == {"en": waiting["en"], "ko": waiting["ko"]}
        action, choice = rng.choice(THREAD_ACTIONS), rng.random()
        able = [thread for thread in listed if action in thread["actions"]]
        thread = rng.choice(able if able and rng.random() < 0.7 else listed) if listed else None  # 되는 것은 드물어 골라 준다
        if choice < 0.3 or thread is None:
            add_thread(client, rng, ids, who, lang, overview["actions"])
        elif choice < 0.8:
            status, code = call_action(client, ids, who, thread, action, applied=rng.random() < 0.5)
            done[action] += status < 300
            assert (status < 300 or code in LATE_REFUSALS) if action in thread["actions"] else status in (403, 409), (who, action, thread, status, code)
        elif choice < 0.9 and thread["messages"]:
            message, change = rng.choice(thread["messages"]), rng.choice(("edit", "delete"))
            url = f"/api/review/messages/{message['id']}"
            response = client.patch(url, headers=as_user(who), json={"body": f"고침 {step}"}) if change == "edit" else client.delete(url, headers=as_user(who))
            assert response.is_success is (change in message["actions"]), (who, change, message, response.text)
        else:
            source = get_source(client, ids, AUTHOR, lang)
            text = source["source"].replace(*rng.choice(EDITS), rng.randint(1, 3))
            assert put_source(client, ids, source["author_login"], text, base=source["version"], lang=lang).status_code == 200
    assert all(done[action] for action in THREAD_ACTIONS), done
