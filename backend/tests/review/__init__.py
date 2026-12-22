"""검토 시험 도우미 — 블록에서 글을 골라 만든 닻(순수), 그리고 API로 차수를 열고 의견을 달고 응답을 읽는 일."""

from datetime import timedelta
from typing import Any

import httpx2
from fastapi.testclient import TestClient

from app.clock import now
from app.review import CONTEXT_CHARS, Anchor, ReviewSource, build_anchor, build_review_source
from tests.documents import FRONT, DocIds, as_user, get_source, post_doc, save_and_read, utf16_len

AUTHOR = "qa.member"  # 시험 판의 작성자
REVIEWER = "prod.member"
OTHER = "qa.lead"  # 그 판과 상관없는 사람 — 두 언어 판에서는 영어 원문의 작성자
REVIEW_SOURCE = FRONT + (
    "# 1 목적 {#b-h001}\n\n"
    "칭량은 **±0.5%** 이내로 하고 5분 동안 섞는다. {#b-p001}\n\n"
    "😀 정제수로 3회 세척한 뒤 건조한다. {#b-p002}\n\n"
    "{#b-t001}\n| 항목 | 기준 |\n|---|---|\n| 온도 | 2–8 ℃ |\n| 습도 | 60% 이하 |\n"
)  # 문단 둘 · 표 하나 — 줄은 머리(0 ~ 8) 다음 9 · 11 · 13 · 16


def pick(review: ReviewSource, quote: str, block_id: str = "b-p001", *, nth: int = 0) -> Anchor:
    """블록 글에서 nth번째로 나오는 quote를 고른 닻 — 화면에서 고른 것과 같다."""
    block = review.get_block(block_id)
    assert block is not None, f"no block {block_id}"
    start = find_nth(block.text, quote, nth)
    return build_anchor(block, start, start + len(quote))


def find_nth(text: str, quote: str, nth: int) -> int:
    start = -1
    for _ in range(nth + 1):
        start = text.index(quote, start + 1)
    return start


def days_from_today(days: int) -> str:
    """KST 오늘에서 days일 뒤 — 음수면 지난 날."""
    return (now().date() + timedelta(days=days)).isoformat()


def post_round(client: TestClient, revision_id: int, login_id: str = AUTHOR, **changes: Any) -> httpx2.Response:
    """바로 보내는 차수가 기본 — 초안은 send=False."""
    body = {"reviewers": [REVIEWER], "due_on": days_from_today(7), "message": "6.2절 위주로 봐 주세요.", "send": True, **changes}
    return client.post(f"/api/revisions/{revision_id}/review/rounds", headers=as_user(login_id), json=body)


def open_round(client: TestClient, revision_id: int, login_id: str = AUTHOR, **changes: Any) -> dict[str, Any]:
    response = post_round(client, revision_id, login_id, **changes)
    assert response.status_code == 201, response.text
    return response.json()


def patch_round(client: TestClient, round_id: int, login_id: str = AUTHOR, **changes: Any) -> httpx2.Response:
    return client.patch(f"/api/review/rounds/{round_id}", headers=as_user(login_id), json=changes)


def call_round(client: TestClient, round_id: int, action: str, login_id: str = AUTHOR) -> httpx2.Response:
    """send · close · done · undo_done · discard."""
    url = f"/api/review/rounds/{round_id}"
    if action == "discard":
        return client.delete(url, headers=as_user(login_id))
    if action in ("done", "undo_done"):
        return client.post(f"{url}/done", headers=as_user(login_id), json={"done": action == "done"})
    return client.post(f"{url}/{action}", headers=as_user(login_id))


def get_overview(client: TestClient, revision_id: int, login_id: str = AUTHOR) -> dict[str, Any]:
    response = client.get(f"/api/revisions/{revision_id}/review", headers=as_user(login_id))
    assert response.status_code == 200, response.text
    return response.json()


def get_revision(client: TestClient, revision_id: int, login_id: str = AUTHOR) -> dict[str, Any]:
    response = client.get(f"/api/revisions/{revision_id}", headers=as_user(login_id))
    assert response.status_code == 200, response.text
    return response.json()


def read_refusal(response: httpx2.Response) -> tuple[int, dict[str, Any]]:
    return response.status_code, response.json()["detail"]


def list_event_payloads(client: TestClient, revision_id: int, kind: str) -> list[dict[str, Any]]:
    """그 종류의 사건 payload — 오래된 것부터."""
    response = client.get(f"/api/revisions/{revision_id}/events", headers=as_user(OTHER))
    assert response.status_code == 200, response.text
    return [event["payload"] for event in reversed(response.json()) if event["kind"] == kind]


def make_review(client: TestClient, source: str = REVIEW_SOURCE, *, two_langs: bool = False, reviewers: tuple[str, ...] = (REVIEWER,)) -> DocIds:
    """AUTHOR가 쓴 판에 차수를 연다. two_langs면 표지가 같은 영어 원문을 더해 OTHER에게 넘긴다."""
    ids = post_doc(client, AUTHOR)
    save_and_read(client, ids, source)
    if two_langs:
        url = f"/api/revisions/{ids.revision_id}/sources"
        assert client.post(url, headers=as_user(AUTHOR), json={"lang": "en"}).status_code == 201
        assert client.put(f"{url}/en/author", headers=as_user(AUTHOR), json={"login_id": OTHER}).status_code == 200
    open_round(client, ids.revision_id, reviewers=list(reviewers))
    return ids


def select_text(client: TestClient, ids: DocIds, quote: str, block_id: str = "b-p001", *, lang: str = "ko", nth: int = 0) -> dict[str, Any]:
    """화면이 보내는 닻 — 저장된 원문의 블록 글에서 nth번째 quote를 고른 것, 자리는 UTF-16."""
    block = build_review_source(get_source(client, ids, AUTHOR, lang)["source"]).get_block(block_id)
    assert block is not None
    start = find_nth(block.text, quote, nth)
    end = start + len(quote)
    return {
        "block_id": block_id,
        "quote": quote,
        "prefix": block.text[max(0, start - CONTEXT_CHARS) : start],
        "suffix": block.text[end : end + CONTEXT_CHARS],
        "start": utf16_len(block.text[:start]),
    }


def post_thread(
    client: TestClient,
    ids: DocIds,
    anchor: dict[str, Any] | None,
    login_id: str = REVIEWER,
    *,
    suggestion: str | None = None,
    body: str = "",
    lang: str = "ko",
    kind: str | None = None,
) -> httpx2.Response:
    payload = {
        "lang": lang, "kind": kind or ("comment" if suggestion is None else "suggestion"), "anchor": anchor, "suggestion_text": suggestion, "body": body
    }
    return client.post(f"/api/revisions/{ids.revision_id}/review/threads", headers=as_user(login_id), json=payload)


def suggest(client: TestClient, ids: DocIds, quote: str, suggestion: str, block_id: str = "b-p001", *, lang: str = "ko", nth: int = 0) -> dict[str, Any]:
    """검토자의 고침 제안 하나 — 그 사람이 보는 의견."""
    response = post_thread(client, ids, select_text(client, ids, quote, block_id, lang=lang, nth=nth), suggestion=suggestion, lang=lang)
    assert response.status_code == 201, response.text
    return response.json()


def comment(client: TestClient, ids: DocIds, body: str, login_id: str = REVIEWER, *, quote: str | None = None, lang: str = "ko") -> dict[str, Any]:
    """의견 하나 — quote가 없으면 문서 전체."""
    anchor = select_text(client, ids, quote, lang=lang) if quote is not None else None
    response = post_thread(client, ids, anchor, login_id, body=body, lang=lang)
    assert response.status_code == 201, response.text
    return response.json()


def call_thread(client: TestClient, thread_id: int, action: str, login_id: str = AUTHOR, **body: Any) -> httpx2.Response:
    """messages · accept · unaccept · reject · resolve · reopen."""
    return client.post(f"/api/review/threads/{thread_id}/{action}", headers=as_user(login_id), json=body)


def post_accept(client: TestClient, thread: dict[str, Any], version: int, login_id: str = AUTHOR) -> httpx2.Response:
    """화면에 보이는 의견(thread)을 받는다 — 작성자가 본 제안 글을 함께 보낸다."""
    return call_thread(client, thread["id"], "accept", login_id, version=version, suggestion_text=thread["suggestion_text"] or "")


def write_source(client: TestClient, ids: DocIds, thread_id: int, action: str, login_id: str = AUTHOR, lang: str = "ko") -> dict[str, Any]:
    """받기(accept) · 받기 취소(unaccept) — 방금 읽은 화면에서."""
    version = get_source(client, ids, login_id, lang)["version"]
    if action == "accept":
        response = post_accept(client, get_thread(client, ids, thread_id, login_id), version, login_id)
    else:
        response = call_thread(client, thread_id, action, login_id, version=version)
    assert response.status_code == 200, response.text
    return response.json()


def list_threads(client: TestClient, ids: DocIds, login_id: str = AUTHOR, **params: str) -> dict[str, Any]:
    response = client.get(f"/api/revisions/{ids.revision_id}/review/threads", headers=as_user(login_id), params=params)
    assert response.status_code == 200, response.text
    return response.json()


def get_thread(client: TestClient, ids: DocIds, thread_id: int, login_id: str = AUTHOR) -> dict[str, Any]:
    return next(thread for thread in list_threads(client, ids, login_id)["threads"] if thread["id"] == thread_id)


def cut_utf16(text: str, start: int, end: int) -> str:
    """브라우저의 slice — UTF-16 자리로 자른다."""
    return text.encode("utf-16-le")[start * 2 : end * 2].decode("utf-16-le")
