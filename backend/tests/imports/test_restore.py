"""저장 기록으로 되돌리면 지금 들여오기도 그 글의 것으로(D66) — 앞 Word의 글이 뒤 Word의 확정으로 얼리지 않고, 보고 · 원래 Word · 표지 표가 화면의 글과 같은 Word의 것이다."""

from collections.abc import Awaitable, Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.documents import service as documents
from app.errors import raise_rule
from app.imports import reimport
from app.imports import service as imports
from app.imports.current import find_text_import
from tests.documents import DocIds, get_source, list_events, list_snapshots, put_source
from tests.documents.test_lifecycle import post_freeze, post_publish
from tests.imports import (
    apply,
    build_korean_docx,
    build_two_language_docx,
    call,
    confirm,
    find_snapshot,
    get_revision,
    make_imported,
    read_reimport,
    read_versions,
    refuse_code,
    restore,
)
from tests.imports.test_confirm import freeze_checked, read_file_state
from tests.imports.test_original import get_marks
from tests.imports.test_reimport import build_next_docx, publish, read_blocks
from tests.word import docx_factory as f

WRONG = build_two_language_docx(f.p("남의 문서의 글이다."), f.p("Text of another document."), doc_no="SOP-QA-9999 Ver. 7.0")


def put_in(client: TestClient, ids: DocIds, data: bytes) -> dict[str, Any]:
    """다시 들여와 넣고, 넣은 읽기를 돌려준다."""
    reading = read_reimport(client, ids, data)
    response = apply(client, reading)
    assert response.status_code == 200, response.text
    return reading


def go_back(client: TestClient, ids: DocIds, snapshot: dict[str, Any], lang: str = "ko") -> None:
    response = restore(client, ids, snapshot, lang)
    assert response.status_code == 200, response.text


def read_state(client: TestClient, ids: DocIds) -> tuple[int, bool]:
    imported = get_revision(client, ids)["imported"]
    return imported["import_id"], imported["is_confirmed"]


def list_blockers(client: TestClient, ids: DocIds) -> list[str]:
    response = post_freeze(client, ids.revision_id, "qa.member")
    return [] if response.status_code == 200 else [issue["code"] for issue in response.json()["detail"]["issues"]]


def test_the_text_before_a_wrong_import_is_not_frozen_on_the_check_of_the_wrong_word(client: TestClient) -> None:
    """A를 들여오고 잘못된 B를 넣어 대조까지 끝낸 뒤 되돌렸다 — 원문은 A의 것인데 대조한 것은 B다."""
    view, ids = make_imported(client)
    before = {lang: get_source(client, ids, "qa.member", lang)["source"] for lang in ("ko", "en")}
    wrong = put_in(client, ids, WRONG)
    assert confirm(client, wrong["id"], read_versions(client, ids)).status_code == 200

    go_back(client, ids, find_snapshot(client, ids, "import"))
    halfway = (read_state(client, ids), list_blockers(client, ids))
    go_back(client, ids, find_snapshot(client, ids, "import", "en"), "en")

    assert (halfway[0], halfway[1][0]) == ((view["id"], False), "import_not_confirmed")  # 한쪽만 되돌린 사이에도 막혀 있다(두 언어가 다른 글이라 짝도 끊겼다)
    assert {lang: get_source(client, ids, "qa.member", lang)["source"] for lang in ("ko", "en")} == before
    assert (read_state(client, ids), list_blockers(client, ids)) == ((view["id"], False), ["import_not_confirmed"])
    # 보고와 원래 Word가 A의 것이다
    shown = call(client, "GET", f"/{view['id']}").json()
    assert [item["code"] for item in shown["report"]] == [item["code"] for item in view["report"]] and {item["block_state"] for item in shown["report"]} <= {"same", None}
    assert (shown["has_file"], len(call(client, "GET", f"/{view['id']}/file").content)) == (True, view["size"])
    # B를 보던 화면의 확정은 되지 않고, A와 대조를 끝내면 얼린다
    assert refuse_code(confirm(client, wrong["id"], read_versions(client, ids))) == (409, {"code": "import_changed"})
    freeze_checked(client, view, ids)
    assert post_publish(client, ids.revision_id, "qa.member", "2026-12-20", "2026-12-24").status_code == 200
    assert (read_file_state(client, view["id"])["size"], read_file_state(client, wrong["id"])["size"]) == (None, None)


def test_a_restored_text_says_in_the_history_which_word_it_came_from(client: TestClient) -> None:
    view, ids = make_imported(client)
    put_in(client, ids, build_next_docx())
    snapshot = find_snapshot(client, ids, "import")

    go_back(client, ids, snapshot)

    event = list_events(client, ids)[0]
    assert (event["kind"], event["payload"]) == ("restore", {"snapshot_id": snapshot["id"], "import_id": view["id"], "versions": {"ko": 3}})


def test_going_back_within_the_same_word_is_like_an_edit(client: TestClient) -> None:
    """들여온 그대로로 되돌린 것 — 사람이 고친 글과 같아 끝낸 대조를 풀지 않는다."""
    view, ids = make_imported(client)
    source = get_source(client, ids, "qa.member")["source"]
    assert put_source(client, ids, "qa.member", source.replace("시험실의", "시험실에 있는"), base=1).status_code == 200
    assert confirm(client, view["id"], read_versions(client, ids)).status_code == 200

    go_back(client, ids, find_snapshot(client, ids, "created"))

    assert read_state(client, ids) == (view["id"], True) and list_events(client, ids)[0]["payload"] == {"snapshot_id": find_snapshot(client, ids, "created")["id"]}
    assert list_blockers(client, ids) == []


def test_a_language_the_new_word_did_not_have_still_belongs_to_the_word_before(client: TestClient) -> None:
    """국문만 든 B를 넣은 뒤 그대로 둔 영문을 앞 기록으로 되돌렸다 — 영문은 줄곧 A의 글이라, 지금 들여오기가 A로 바뀌면 국문을 B와 견줄 수 없다."""
    view, ids = make_imported(client)
    en = get_source(client, ids, "qa.member", "en")["source"]
    assert put_source(client, ids, "qa.member", en.replace("It applies", "This applies"), base=1, lang="en").status_code == 200
    korean = put_in(client, ids, build_korean_docx("이 절차는 합성 저울의 사용 방법을 정한다.", f.p("2. 적용 범위", style="Heading1"), "시험실의 모든 저울에 적용한다."))

    go_back(client, ids, find_snapshot(client, ids, "created", "en"), "en")

    assert read_state(client, ids) == (korean["id"], False) and get_source(client, ids, "qa.member", "en")["source"] == en


def test_text_from_before_any_word_only_undoes_the_check(client: TestClient) -> None:
    """새 판 초안에 넣은 Word를 되돌려 앞 판의 글로 갔다 — 그 글이 온 Word는 이 판에 없다."""
    view, ids = make_imported(client)
    publish(client, view, ids)
    reading = read_reimport(client, ids, build_next_docx())
    nxt = DocIds(ids.document_id, apply(client, reading).json()["revision_id"])
    assert confirm(client, reading["id"], read_versions(client, nxt)).status_code == 200

    go_back(client, nxt, find_snapshot(client, nxt, "created"))
    undone = read_state(client, nxt)
    assert confirm(client, reading["id"], read_versions(client, nxt)).status_code == 200
    go_back(client, nxt, find_snapshot(client, nxt, "restore"))  # 다시 Word의 글로

    assert undone == (reading["id"], False) and list_events(client, nxt)[0]["payload"]["import_id"] == reading["id"]
    assert read_state(client, nxt) == (reading["id"], False)


def test_going_back_and_forth_between_three_words_always_shows_the_right_one(client: TestClient) -> None:
    """A → B → A로 되돌림 → C → A의 첫 글로 → B의 글로. 다시 적용한 것은 넣은 때가 바뀌므로 시각으로 찾으면 처음 A이던 때를 잃는다."""
    view, ids = make_imported(client)
    source = get_source(client, ids, "qa.member")["source"]
    assert put_source(client, ids, "qa.member", source.replace("시험실의", "시험실에 있는"), base=1).status_code == 200
    second = put_in(client, ids, build_next_docx())
    go_back(client, ids, find_snapshot(client, ids, "import"))
    states = [read_state(client, ids)]
    third = put_in(client, ids, WRONG)
    states.append(read_state(client, ids))

    snapshots = {snapshot["version"]: snapshot for snapshot in reversed(list_snapshots(client, ids))}
    for version in (1, 3, 2, 5):  # A의 첫 글 · B의 글 · A에서 고친 글 · C의 글(version 4는 A로 되돌린 것, 5는 C)
        go_back(client, ids, snapshots[version])
        states.append(read_state(client, ids))

    first, b, c = view["id"], second["id"], third["id"]
    assert states == [(first, False), (c, False), (first, False), (b, False), (first, False), (c, False)]


def test_after_going_back_in_one_language_the_other_points_at_the_paragraphs_it_shares(client: TestClient) -> None:
    """국문만 A로 되돌렸다 — 표지 표는 A의 것이다. 물려받은 문단은 두 언어 모두 제 자리를 알고, B에서 새로 생긴 영문만 자리가 없어 화면이 바로 앞 문단의 자리를 점선으로 보인다(W7)."""
    view, ids = make_imported(client)
    marks = {lang: get_marks(client, view["id"], lang) for lang in ("ko", "en")}
    put_in(client, ids, build_next_docx())

    go_back(client, ids, find_snapshot(client, ids, "import"))

    assert read_state(client, ids)[0] == view["id"] and {lang: get_marks(client, view["id"], lang) for lang in ("ko", "en")} == marks
    assert set(read_blocks(client, ids).values()) <= set(marks["ko"])
    english = read_blocks(client, ids, "en")
    unknown = [text for text, block_id in english.items() if block_id not in marks["en"]]
    assert unknown == ["Switch on the power and warm up for 60 minutes.", "Put the weight on the centre of the pan."]
    order = list(english)
    assert english[order[order.index(unknown[0]) - 1]] in marks["en"]


def run_before_lock(monkeypatch: pytest.MonkeyPatch, module: Any, work: Callable[[], Awaitable[None]]) -> None:  # noqa: ANN401
    """module이 판을 잠그기 바로 앞에 다른 사람의 일을 끼운다 — 한 번만."""
    original, waiting = module.lock_revision, [work]

    async def lock_revision(session: Any, revision_id: int) -> Any:  # noqa: ANN401
        if waiting:
            await waiting.pop()()
        return await original(session, revision_id)

    monkeypatch.setattr(module, "lock_revision", lock_revision)


def test_a_restore_that_slips_in_before_the_check_or_the_next_word_wins(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    view, ids = make_imported(client)
    second = put_in(client, ids, build_next_docx())
    third = read_reimport(client, ids, WRONG)
    snapshot, versions = find_snapshot(client, ids, "import"), read_versions(client, ids)

    async def go_back_meanwhile() -> None:
        async with SessionLocal() as session:
            await documents.restore_snapshot(session, revision_id=ids.revision_id, lang="ko", actor="qa.member", snapshot_id=snapshot["id"], base_version=versions["ko"])

    run_before_lock(monkeypatch, imports, go_back_meanwhile)
    checked = confirm(client, second["id"], versions)
    assert refuse_code(checked) == (409, {"code": "import_changed"}) and read_state(client, ids) == (view["id"], False)

    go_forward = find_snapshot(client, ids, "restore")
    now = read_versions(client, ids)

    async def go_forward_meanwhile() -> None:
        async with SessionLocal() as session:
            await documents.restore_snapshot(session, revision_id=ids.revision_id, lang="ko", actor="qa.member", snapshot_id=go_forward["id"], base_version=now["ko"])

    run_before_lock(monkeypatch, reimport, go_forward_meanwhile)
    put = apply(client, call(client, "GET", f"/{third['id']}").json())
    assert refuse_code(put)[1]["code"] == "version_conflict" and read_state(client, ids) == (second["id"], False)


def test_a_check_that_slips_in_before_the_restore_does_not_survive_it(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    view, ids = make_imported(client)
    second = put_in(client, ids, build_next_docx())
    snapshot, versions = find_snapshot(client, ids, "import"), read_versions(client, ids)

    async def check_meanwhile() -> None:
        async with SessionLocal() as session:
            await imports.confirm_import(session, import_id=second["id"], actor="qa.member", versions=versions)

    run_before_lock(monkeypatch, documents, check_meanwhile)
    go_back(client, ids, snapshot)

    assert [event["kind"] for event in list_events(client, ids)][:2] == ["restore", "import_confirm"]
    assert (read_state(client, ids), list_blockers(client, ids)[0]) == ((view["id"], False), "import_not_confirmed")


def test_a_restore_that_fails_leaves_the_import_as_it_was(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    view, ids = make_imported(client)
    second = put_in(client, ids, build_next_docx())
    assert confirm(client, second["id"], read_versions(client, ids)).status_code == 200

    async def refuse(*args: object, **kwargs: object) -> None:
        raise_rule(409, "version_conflict", current_version=9)

    monkeypatch.setattr(documents, "write_source", refuse)
    refused = restore(client, ids, find_snapshot(client, ids, "import"))

    assert refused.status_code == 409 and read_state(client, ids) == (second["id"], True)


def test_the_word_of_a_text_is_told_by_the_version_it_was_put_in_at() -> None:
    events = [
        {"import_id": 1, "layout": "sets_ko_en", "langs": ["ko", "en"]},  # 새 문서 — 두 언어 모두 version 1부터
        {"snapshot_id": 5},  # 같은 Word 안에서 되돌림
        {"import_id": 2, "langs": ["ko"], "versions": {"ko": 4}},  # 국문만
        {"snapshot_id": 6, "import_id": 1, "versions": {"ko": 7}},  # 다시 첫 Word의 글로
        {"snapshot_id": 7, "import_id": None, "versions": {"ko": 9}},  # 들여오기 전의 글로
    ]

    assert [find_text_import(events, "ko", version) for version in (1, 3, 4, 6, 7, 8, 9)] == [1, 1, 2, 2, 1, 1, None]
    assert [find_text_import(events, "en", version) for version in (1, 50)] == [1, 1]
    assert find_text_import([], "ko", 3) is None and find_text_import(events[2:3], "en", 3) is None
