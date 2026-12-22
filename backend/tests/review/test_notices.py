"""Review notices — who is told about what (one line per person and act), nothing while mail is off, nothing left of deleted words."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.db import SessionLocal
from app.review.models import ReviewNotice
from app.settings import settings
from tests.documents import DocIds, as_user, run_async
from tests.review import (
    AUTHOR,
    OTHER,
    REVIEWER,
    call_thread,
    comment,
    get_overview,
    list_threads,
    make_review,
    patch_round,
    suggest,
    write_source,
)

SECOND = "dev.admin"  # 둘째 검토자


@pytest.fixture
def mail_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """설정만 켠다 — 보내기 고리는 기동 때 정해져 돌지 않는다."""
    for name, value in (("smtp_host", "127.0.0.1"), ("mail_from", "a@mail.test"), ("mail_domain", "mail.test"), ("app_public_url", "http://app.test")):
        monkeypatch.setattr(settings, name, value)


@pytest.fixture(autouse=True)
def clean_notices(client: TestClient) -> Iterator[None]:
    async def clear() -> None:
        async with SessionLocal() as session:
            await session.execute(delete(ReviewNotice))
            await session.commit()

    run_async(client, clear)
    yield
    run_async(client, clear)


def take_notices(client: TestClient) -> list[tuple[str, str, str]]:
    """쌓인 알림 (받는 사람, 종류, 한 사람) — 읽고 비운다."""

    async def take() -> list[tuple[str, str, str]]:
        async with SessionLocal() as session:
            rows = list(await session.scalars(select(ReviewNotice).order_by(ReviewNotice.id)))
            assert all(row.sent_at is None for row in rows)
            await session.execute(delete(ReviewNotice))
            await session.commit()
            return sorted((row.to_login, row.kind, row.actor) for row in rows)

    return run_async(client, take)


def make_two_reviewers(client: TestClient) -> DocIds:
    return make_review(client, two_langs=True, reviewers=(REVIEWER, SECOND))


def test_new_comments_go_to_the_author_or_to_the_reviewers(client: TestClient, mail_on: None) -> None:
    ids = make_two_reviewers(client)

    comment(client, ids, "검토자의 의견")
    from_reviewer = take_notices(client)
    comment(client, ids, "작성자의 의견", AUTHOR)
    from_author = take_notices(client)
    comment(client, ids, "다른 언어 작성자의 의견", AUTHOR, lang="en")
    from_the_other_author = take_notices(client)

    assert from_reviewer == [(AUTHOR, "new", REVIEWER)]  # 그 언어의 작성자만 — 영어 작성자에게는 가지 않는다
    assert from_author == [(SECOND, "new", AUTHOR), (REVIEWER, "new", AUTHOR)]
    assert from_the_other_author == [(SECOND, "new", AUTHOR), (REVIEWER, "new", AUTHOR), (OTHER, "new", AUTHOR)]


def test_replies_go_to_everyone_in_the_conversation(client: TestClient, mail_on: None) -> None:
    ids = make_two_reviewers(client)
    thread = comment(client, ids, "질문")
    take_notices(client)

    call_thread(client, thread["id"], "messages", SECOND, body="저도 궁금합니다")
    from_the_second = take_notices(client)
    call_thread(client, thread["id"], "messages", AUTHOR, body="적겠습니다")
    from_the_author = take_notices(client)

    assert from_the_second == [(REVIEWER, "reply", SECOND), (AUTHOR, "reply", SECOND)]
    assert from_the_author == [(SECOND, "reply", AUTHOR), (REVIEWER, "reply", AUTHOR)]


def test_one_act_is_one_line_per_person(client: TestClient, mail_on: None) -> None:
    ids = make_two_reviewers(client)
    thread = suggest(client, ids, "±0.5%", "±0.3%")
    call_thread(client, thread["id"], "messages", SECOND, body="찬성")
    take_notices(client)

    call_thread(client, thread["id"], "reject", body="정밀도가 모자랍니다")
    rejected = take_notices(client)
    call_thread(client, thread["id"], "reopen")
    reopened = take_notices(client)
    call_thread(client, thread["id"], "resolve", applied=False)
    resolved = take_notices(client)

    assert rejected == [(SECOND, "reply", AUTHOR), (REVIEWER, "rejected", AUTHOR)]  # 까닭을 함께 적어도 의견을 단 사람에게는 한 줄
    assert reopened == [(REVIEWER, "reopened", AUTHOR)] and resolved == [(REVIEWER, "resolved", AUTHOR)]


def test_accepting_tells_the_reviewer_and_the_other_author(client: TestClient, mail_on: None) -> None:
    ids = make_two_reviewers(client)
    thread = suggest(client, ids, "±0.5%", "±0.3%")
    take_notices(client)

    write_source(client, ids, thread["id"], "accept")
    accepted = take_notices(client)
    write_source(client, ids, thread["id"], "unaccept")
    undone = take_notices(client)
    write_source(client, ids, thread["id"], "accept")
    take_notices(client)
    [follow_up] = [item for item in list_threads(client, ids)["threads"] if item["kind"] == "follow_up"]
    call_thread(client, follow_up["id"], "resolve", OTHER, applied=True)

    assert accepted == [(REVIEWER, "accepted", AUTHOR), (OTHER, "follow_up", AUTHOR)] and undone == [(REVIEWER, "reopened", AUTHOR)]
    assert take_notices(client) == [(AUTHOR, "resolved", OTHER)]


def test_a_follow_up_that_changed_its_meaning_is_told_again(client: TestClient, mail_on: None) -> None:
    ids = make_two_reviewers(client)
    thread = suggest(client, ids, "±0.5%", "±0.3%")
    write_source(client, ids, thread["id"], "accept")
    [follow_up] = [item for item in list_threads(client, ids)["threads"] if item["kind"] == "follow_up"]
    call_thread(client, follow_up["id"], "messages", OTHER, body="곧 고칠게요")
    take_notices(client)

    write_source(client, ids, thread["id"], "unaccept")
    undone = take_notices(client)
    write_source(client, ids, thread["id"], "accept")

    assert undone == [(REVIEWER, "reopened", AUTHOR), (OTHER, "follow_up", AUTHOR)]  # "따라 고치세요"가 "되돌리세요"로
    assert take_notices(client) == [(REVIEWER, "accepted", AUTHOR), (OTHER, "follow_up", AUTHOR)]


def test_people_dropped_from_the_round_hear_nothing_more(client: TestClient, mail_on: None) -> None:
    """뺀 사람의 의견과 답글은 남는다 — 그 뒤의 일은 그 사람에게 알리지 않는다."""
    ids = make_two_reviewers(client)
    asked, suggested = comment(client, ids, "질문", SECOND), suggest(client, ids, "±0.5%", "±0.3%")
    call_thread(client, suggested["id"], "messages", SECOND, body="찬성")
    round_id = get_overview(client, ids.revision_id)["rounds"][0]["id"]
    assert patch_round(client, round_id, reviewers=[REVIEWER]).status_code == 200
    take_notices(client)

    call_thread(client, asked["id"], "resolve", applied=False)
    call_thread(client, suggested["id"], "messages", AUTHOR, body="받겠습니다")
    write_source(client, ids, suggested["id"], "accept")

    assert take_notices(client) == [(REVIEWER, "accepted", AUTHOR), (REVIEWER, "reply", AUTHOR), (OTHER, "follow_up", AUTHOR)]


def test_deleted_words_are_not_announced(client: TestClient, mail_on: None) -> None:
    ids = make_two_reviewers(client)
    thread = comment(client, ids, "질문")
    reply = call_thread(client, thread["id"], "messages", REVIEWER, body="덧붙임").json()["messages"][-1]["id"]
    assert client.delete(f"/api/review/messages/{reply}", headers=as_user(REVIEWER)).status_code == 200
    only_the_comment = take_notices(client)
    dropped = comment(client, ids, "잘못 단 의견")
    assert client.delete(f"/api/review/messages/{dropped['messages'][0]['id']}", headers=as_user(REVIEWER)).status_code == 200

    assert only_the_comment == [(AUTHOR, "new", REVIEWER)] and take_notices(client) == []


def test_nothing_piles_up_while_mail_is_off(client: TestClient) -> None:
    ids = make_two_reviewers(client)
    thread = suggest(client, ids, "±0.5%", "±0.3%")
    write_source(client, ids, thread["id"], "accept")

    assert take_notices(client) == []
