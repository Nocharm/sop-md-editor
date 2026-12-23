"""다시 들여오기(D66) — 확정 전이면 같은 판의 원문을 바꾸고 앞 글은 저장 기록에, 발행된 뒤면 새 판 초안으로. 글이 같은 블록은 표지를 물려받고 머리 칸은 지금 판의 값이다."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update

from app.db import SessionLocal
from app.dialect import parse_document
from app.imports import reimport
from app.imports.models import WordImport
from app.media.models import Asset
from app.pairs import build_pair_side, check_pairs
from tests.documents import DocIds, as_user, get_source, list_events, list_snapshots, put_source, run_async
from tests.documents.test_lifecycle import post_freeze, post_next_revision, post_publish, read_code
from tests.imports import (
    apply,
    build_docx,
    build_korean_docx,
    build_two_language_docx,
    call,
    confirm,
    create_document,
    find_snapshot,
    get_revision,
    icon_line,
    make_imported,
    make_picture,
    picture_line,
    post_document,
    post_reimport,
    read_import,
    read_reimport,
    read_versions,
    refuse_code,
    restore,
)
from tests.imports.test_confirm import freeze_checked, hand_over, read_file_state
from tests.review import call_round, open_round
from tests.word import docx_factory as f

NEW_KO, NEW_EN = "분동을 저울판 가운데에 올린다.", "Put the weight on the centre of the pan."


def build_next_docx(**changes: Any) -> bytes:
    """고친 Word — 예열 시간이 바뀌고(두 언어) 절차에 문단이 하나 늘었다."""
    texts = {"30분 동안 예열한다": "60분 동안 예열한다", "warm up for 30 minutes": "warm up for 60 minutes"}
    return build_two_language_docx(f.p(NEW_KO), f.p(NEW_EN), changes={**texts, **changes})


def read_blocks(client: TestClient, ids: DocIds, lang: str = "ko") -> dict[str, str]:
    """화면 글 → 표지."""
    side = build_pair_side(lang, get_source(client, ids, "qa.member", lang)["source"], steps="clause")
    return {block.plain: block_id for block_id, block in side.blocks.items()}


def list_pair_blocks(client: TestClient, ids: DocIds) -> list[tuple[str, str | None]]:
    """저장된 두 원문의 짝 검사가 막는 것 — (코드, 표지)."""
    sides = [build_pair_side(lang, get_source(client, ids, "qa.member", lang)["source"], steps="clause") for lang in ("ko", "en")]
    return [(issue.code, issue.block_id) for mine, other in (sides, sides[::-1]) for issue in check_pairs(mine, other) if issue.severity == "block"]


def publish(client: TestClient, view: dict[str, Any], ids: DocIds) -> None:
    freeze_checked(client, view, ids)
    assert post_publish(client, ids.revision_id, "qa.member", "2026-12-20", "2026-12-24").status_code == 200


def set_rev(client: TestClient, ids: DocIds, rev: str, login_id: str) -> None:
    for lang in ("ko", "en"):
        source = get_source(client, ids, login_id, lang)
        text = source["source"].replace(f'rev: "{read_front(source)["rev"]}"', f'rev: "{rev}"')
        assert put_source(client, ids, login_id, text, base=source["version"], lang=lang).status_code == 200


def read_front(source: dict[str, Any]) -> dict[str, str]:
    return dict(parse_document(source["source"]).front_matter)


def test_before_the_check_is_finished_the_same_draft_takes_the_new_word(client: TestClient) -> None:
    view, ids = make_imported(client, title="합성 저울 사용")
    source = get_source(client, ids, "qa.member")
    assert put_source(client, ids, "qa.member", source["source"].replace("시험실의 모든", "시험실에 있는 모든"), base=1).status_code == 200
    before = {lang: get_source(client, ids, "qa.member", lang) for lang in ("ko", "en")}
    old_blocks = read_blocks(client, ids)

    reading = read_reimport(client, ids, build_next_docx())
    applied = apply(client, reading)

    target = reading["target"]
    assert (reading["state"], reading["document_id"], reading["revision_id"], target["mode"], target["refusal"]) == ("read", None, None, "replace", None)
    assert (target["document_id"], target["revision_id"], target["added_langs"], target["kept_langs"]) == (ids.document_id, ids.revision_id, [], [])
    assert {item["lang"]: item["version"] for item in target["sources"]} == {"en": 1, "ko": 2}
    assert applied.status_code == 200 and applied.json() == {"document_id": ids.document_id, "revision_id": ids.revision_id}
    after = {lang: get_source(client, ids, "qa.member", lang) for lang in ("ko", "en")}
    assert {lang: (item["version"], item["author_login"]) for lang, item in after.items()} == {"ko": (3, "qa.member"), "en": (2, "qa.member")}
    assert "60분 동안" in after["ko"]["source"] and NEW_EN in after["en"]["source"] and "시험실에 있는" not in after["ko"]["source"]
    assert read_front(after["ko"]) == read_front(before["ko"])  # 번호 · Rev. · 제목은 지금 판의 값
    # 앞 글은 저장 기록에 — 자동 저장 기록 밑에 묻히지 않는다
    snapshots = list_snapshots(client, ids)
    [kept] = [snapshot for snapshot in snapshots if snapshot["reason"] == "import"]
    detail = client.get(f"/api/snapshots/{kept['id']}", headers=as_user("qa.member")).json()
    assert detail["source"] == before["ko"]["source"] and snapshots[0]["reason"] == "autosave"
    # 글이 같은 블록은 표지가 그대로, 바뀐 문단과 새 문단만 새 표지다
    blocks = read_blocks(client, ids)
    same = {text for text in old_blocks if text in blocks}
    assert {blocks[text] for text in same} == {old_blocks[text] for text in same} and "이 절차는 합성 저울의 사용 방법을 정한다." in same
    assert not {blocks[NEW_KO], blocks["전원을 켜고 60분 동안 예열한다."]} & set(old_blocks.values())
    assert list_pair_blocks(client, ids) == []
    event = list_events(client, ids)[0]
    assert (event["kind"], event["payload"]) == (
        "import", {"import_id": reading["id"], "layout": "sets_ko_en", "langs": ["en", "ko"], "kept_langs": [], "mode": "replace", "versions": {"en": 2, "ko": 3}},
    )  # fmt: skip


def test_a_title_has_a_number_or_none_as_word_has_it_after_another_import_too(client: TestClient) -> None:
    """부록에는 번호가 없다 — 표시는 표지와 함께 이어지고, 그 사이 앱에서 켠 번호는 고친 글처럼 Word의 것으로 돌아간다."""

    def read_titles() -> list[str]:
        sources = [get_source(client, ids, "qa.member", lang)["source"] for lang in ("ko", "en")]
        return [line for source in sources for line in source.split("\n") if line.startswith(("# 부록", "# Appendix"))]

    appendix = [f.p("부록 1. 점검표", "Heading1") + f.p("아래를 본다."), f.p("Appendix 1. Checklist", "Heading1") + f.p("See below.")]
    _, ids = make_imported(client, build_two_language_docx(*appendix))
    imported = read_titles()
    for lang in ("ko", "en"):
        source = get_source(client, ids, "qa.member", lang)
        assert put_source(client, ids, "qa.member", source["source"].replace(" .no-number", ""), base=source["version"], lang=lang).status_code == 200
    switched = read_titles()

    assert apply(client, read_reimport(client, ids, build_two_language_docx(*appendix, changes={"30분 동안": "60분 동안", "for 30 minutes": "for 60 minutes"}))).status_code == 200

    assert [line.split(" ", 4)[-1].endswith(" .no-number}") for line in imported] == [True, True] and not any("no-number" in line for line in switched)
    assert read_titles() == imported  # 같은 표지에 같은 표시
    assert list_pair_blocks(client, ids) == []


def test_the_new_word_must_be_compared_again_and_the_old_one_stays_until_publishing(client: TestClient) -> None:
    """갈음된 Word도 저장 기록으로 되돌리면 다시 견줄 것이라 남기고, 발행할 때 그 문서의 것을 모두 지운다."""
    view, ids = make_imported(client)
    reading = read_reimport(client, ids, build_next_docx())
    assert apply(client, reading).status_code == 200

    old_confirm = confirm(client, view["id"], read_versions(client, ids))
    blocked = post_freeze(client, ids.revision_id, "qa.member")
    done = confirm(client, reading["id"], read_versions(client, ids))

    imported = get_revision(client, ids)["imported"]
    assert refuse_code(old_confirm) == (409, {"code": "import_changed"})  # 앞 Word를 보던 화면이 새 글을 대조한 것이 되지 않게
    assert [issue["code"] for issue in blocked.json()["detail"]["issues"]] == ["import_not_confirmed"]
    assert done.status_code == 200 and (imported["import_id"], imported["is_confirmed"], imported["has_file"]) == (reading["id"], True, True)
    assert (read_file_state(client, view["id"])["size"], read_file_state(client, reading["id"])["size"]) == (view["size"], reading["size"])
    assert post_freeze(client, ids.revision_id, "qa.member").status_code == 200
    assert post_publish(client, ids.revision_id, "qa.member", "2026-12-20", "2026-12-24").status_code == 200
    assert (read_file_state(client, view["id"])["size"], read_file_state(client, reading["id"])["size"]) == (None, None)


def test_removing_the_original_removes_every_file_put_into_the_revision(client: TestClient) -> None:
    """지금 것만 지우면 갈음된 대외비 파일이 남고, 되돌렸을 때 원래 Word 칸이 다시 나타난다."""
    view, ids = make_imported(client)
    reading = read_reimport(client, ids, build_next_docx())
    assert apply(client, reading).status_code == 200

    assert call(client, "DELETE", f"/{reading['id']}/file").status_code == 204

    assert (read_file_state(client, view["id"])["size"], read_file_state(client, reading["id"])["size"]) == (None, None)
    imported = get_revision(client, ids)["imported"]
    assert (imported["has_file"], imported["actions"]) == (False, ["confirm"])
    assert call(client, "GET", f"/{reading['id']}").json()["report"] is not None and confirm(client, reading["id"], read_versions(client, ids)).status_code == 200


def test_a_file_that_was_replaced_can_still_be_removed_when_the_current_one_is_gone(client: TestClient) -> None:
    """A의 파일을 지운 뒤 B를 넣고 A의 글로 되돌렸다 — 원래 Word 칸은 비었지만 B의 파일은 남아 있어, 지우는 길도 남는다."""
    view, ids = make_imported(client)
    assert call(client, "DELETE", f"/{view['id']}/file").status_code == 204
    reading = read_reimport(client, ids, build_next_docx())
    assert apply(client, reading).status_code == 200
    assert restore(client, ids, find_snapshot(client, ids, "import")).status_code == 200

    before = get_revision(client, ids)["imported"]
    assert call(client, "DELETE", f"/{view['id']}/file").status_code == 204

    assert (before["import_id"], before["has_file"], before["actions"]) == (view["id"], False, ["confirm", "delete_file"])
    assert read_file_state(client, reading["id"])["size"] is None and get_revision(client, ids)["imported"]["actions"] == ["confirm"]


def test_the_reading_that_was_put_in_last_is_the_one_to_compare(client: TestClient) -> None:
    """읽기 둘을 올린 차례와 거꾸로 넣어도 — 확정 · 보고 · 원래 Word · 목록이 원문을 만든 쪽의 것이다. id는 올린 차례라 그것으로 고르면 대조하지 않은 글이 확정된다."""
    view, ids = make_imported(client)
    first = read_reimport(client, ids, build_two_language_docx(f.p("먼저 올린 글이다."), f.p("The text uploaded first.")))
    second = read_reimport(client, ids, build_two_language_docx(f.p("나중에 올린 글이다."), f.p("The text uploaded later.")))
    assert first["id"] < second["id"]

    assert apply(client, second).status_code == 200
    stale = apply(client, first)  # 그 사이 원문이 바뀌었다 — 화면이 지금 것을 다시 본다
    assert apply(client, call(client, "GET", f"/{first['id']}").json()).status_code == 200

    assert refuse_code(stale)[1]["code"] == "version_conflict"
    assert "먼저 올린 글이다." in get_source(client, ids, "qa.member")["source"]
    imported = get_revision(client, ids)["imported"]
    assert (imported["import_id"], imported["must_count"], imported["has_file"]) == (first["id"], sum(item["level"] == "must" for item in first["report"]), True)
    kept = call(client, "GET", f"/{first['id']}/file")
    assert kept.status_code == 200 and len(kept.content) == first["size"]
    assert refuse_code(confirm(client, second["id"], read_versions(client, ids))) == (409, {"code": "import_changed"})
    listed = {row["id"]: row["revision"]["is_imported_draft"] for row in client.get("/api/documents", headers=as_user("qa.member")).json()}
    assert listed[ids.document_id] is True
    assert confirm(client, first["id"], read_versions(client, ids)).status_code == 200
    listed = {row["id"]: row["revision"]["is_imported_draft"] for row in client.get("/api/documents", headers=as_user("qa.member")).json()}
    assert listed[ids.document_id] is False  # 나중에 올린 쪽이 아직 created라도
    assert post_freeze(client, ids.revision_id, "qa.member").status_code == 200


def test_after_publishing_anyone_opens_the_next_draft_from_a_new_word(client: TestClient) -> None:
    view, ids = make_imported(client, title="합성 저울 사용")
    publish(client, view, ids)
    old_blocks = read_blocks(client, ids)

    reading = read_reimport(client, ids, build_next_docx(), "prod.member")
    applied = apply(client, reading, "prod.member")

    assert (reading["target"]["mode"], reading["target"]["refusal"]) == ("next", None)
    assert applied.status_code == 200, applied.text
    nxt = DocIds(ids.document_id, applied.json()["revision_id"])
    revision = get_revision(client, nxt, "prod.member")
    assert (nxt.revision_id != ids.revision_id, revision["seq"], revision["state"], revision["rev"]) == (True, 2, "draft", "4.0")  # 번호는 Word의 것이 아니라 다음 개정의 것
    assert {meta["lang"]: (meta["version"], meta["author_login"]) for meta in revision["sources"]} == {"en": (2, "prod.member"), "ko": (2, "prod.member")}
    assert (revision["imported"]["actions"], revision["reimport"]) == (["confirm", "delete_file", "change_print"], "replace")
    assert (get_revision(client, ids)["imported"]["actions"], get_revision(client, ids)["reimport"]) == ([], None)
    assert [event["kind"] for event in list_events(client, nxt)] == ["import", "created"]
    assert "import" not in {snapshot["reason"] for snapshot in list_snapshots(client, nxt)}  # 앞 글은 앞 판이 갖고 있다
    compared = client.get(f"/api/compare?lang=ko&old=rev-{ids.revision_id}&new=rev-{nxt.revision_id}", headers=as_user("qa.member")).json()["blocks"]
    status = {block["block_id"]: block["status"] for block in compared}
    assert {status[old_blocks[text]] for text in old_blocks if text in read_blocks(client, nxt)} == {"same"}
    assert sorted(set(status.values())) == ["added", "changed", "removed", "same"]
    assert [block["block_id"] for block in compared if block["status"] == "changed"] == ["front-matter"]  # 문서 머리의 Rev.만
    # 새 판도 대조해야 얼리고, 원래 Word는 그 판을 발행할 때 지운다
    set_rev(client, nxt, "4", "prod.member")
    assert [issue["code"] for issue in post_freeze(client, nxt.revision_id, "prod.member").json()["detail"]["issues"]] == ["import_not_confirmed"]
    assert confirm(client, reading["id"], read_versions(client, nxt), "prod.member").status_code == 200
    assert post_freeze(client, nxt.revision_id, "prod.member").status_code == 200
    assert read_file_state(client, reading["id"])["size"] == reading["size"]
    assert post_publish(client, nxt.revision_id, "prod.member", "2026-12-26", "2026-12-28").status_code == 200
    assert read_file_state(client, reading["id"])["size"] is None


def test_a_word_with_another_number_or_title_says_so_and_changes_neither(client: TestClient) -> None:
    """남의 문서 파일을 올렸을 수 있다 — 번호가 다르면 꼭 볼 것, 제목은 알림. 지금 판의 값은 그대로다."""
    view, ids = make_imported(client, title="합성 저울 사용")

    reading = read_reimport(client, ids, build_two_language_docx(doc_no="SOP-QA-9999 Ver. 7.0"))
    applied = apply(client, reading)

    head = {(change["lang"], change["name"]): (change["current"], change["word"]) for change in reading["target"]["head"]}
    current = get_revision(client, ids)["document"]["doc_no"]
    assert head[("ko", "doc_no")] == (current, "SOP-QA-9999") and head[("ko", "rev")] == ("3.0", "7.0")
    codes = [(item["code"], item["level"], item["lang"], item["text"]) for item in reading["report"] if item["code"].startswith("head_kept")]
    assert ("head_kept_doc_no", "must", "ko", "SOP-QA-9999") in codes and ("head_kept_doc_no", "must", "en", "SOP-QA-9999") in codes
    assert all(code != "head_kept_rev" for code, *_ in codes)  # Word의 옛 Rev.는 늘 다르다
    assert applied.status_code == 200, applied.text
    assert (get_revision(client, ids)["document"]["doc_no"], get_revision(client, ids)["document"]["title"]) == (current, "합성 저울 사용")
    shown = call(client, "GET", f"/{reading['id']}").json()["report"]
    assert [item["code"] for item in shown if item["code"].startswith("head_kept")] == [code for code, *_ in codes]


def test_only_when_it_is_allowed(client: TestClient) -> None:
    """열린 검토 · 확정 · 얼림 · 앞 판 · 들여오지 않은 판 · 남 — 저마다 파일을 읽기 전에 거절하고, 판의 칸(reimport)이 같은 말을 한다."""
    view, ids = make_imported(client)
    plain = client.post("/api/documents", headers=as_user("qa.member"), json={"kind": "SOP", "lang": "ko", "title": "빈 문서"}).json()
    data = build_next_docx()

    def read_state(target: DocIds, login_id: str = "qa.member") -> tuple[int, str, str | None]:
        response = post_reimport(client, target, data, login_id)
        return response.status_code, response.json().get("detail", {}).get("code", ""), get_revision(client, target, login_id)["reimport"]

    not_now = (409, "import_not_allowed_now", None)
    assert read_state(DocIds(plain["document_id"], plain["revision_id"])) == not_now
    assert read_state(ids, "qa.lead") == (403, "not_allowed", None)
    round_id = open_round(client, ids.revision_id)["id"]
    assert read_state(ids) == not_now  # 의견의 닻이 통째로 떨어진다
    assert call_round(client, round_id, "close").status_code == 200
    assert read_state(ids)[::2] == (201, "replace")
    assert confirm(client, view["id"], read_versions(client, ids)).status_code == 200
    assert read_state(ids) == not_now
    assert post_freeze(client, ids.revision_id, "qa.member").status_code == 200
    assert read_state(ids) == not_now
    assert post_publish(client, ids.revision_id, "qa.member", "2026-12-20", "2026-12-24").status_code == 200
    assert read_state(ids, "qa.lead")[::2] == (201, "next")  # 다음 판 열기와 같이 누구나
    assert client.post(f"/api/documents/{ids.document_id}/revisions", headers=as_user("qa.member")).status_code == 201
    assert read_state(ids) == not_now  # 이제 마지막 판이 아니다
    assert refuse_code(client.post("/api/imports/for-revision/999999", headers=as_user("qa.member"), files={"file": ("a.docx", data)})) == (404, {"code": "revision_not_found"})


def test_what_changed_while_looking_is_not_overwritten(client: TestClient) -> None:
    """적용은 미리보기를 연 뒤의 일을 다시 본다 — 그 사이 저장 · 확정 · 검토 · 배치 바꿈이 있었으면 아무것도 바꾸지 않는다."""
    view, ids = make_imported(client)
    readings = [read_reimport(client, ids, build_next_docx()) for _ in range(4)]
    source = get_source(client, ids, "qa.member")["source"]

    assert put_source(client, ids, "qa.member", source.replace("시험실의", "시험실에 있는"), base=1).status_code == 200
    saved = apply(client, readings[0])
    round_id = open_round(client, ids.revision_id)["id"]
    in_review = apply(client, call(client, "GET", f"/{readings[1]['id']}").json())
    assert call_round(client, round_id, "close").status_code == 200
    other_layout = apply(client, readings[2], layout="ko_only")
    assert confirm(client, view["id"], read_versions(client, ids)).status_code == 200
    now_confirmed = call(client, "GET", f"/{readings[3]['id']}").json()
    confirmed = apply(client, now_confirmed)

    assert refuse_code(saved) == (409, {"code": "version_conflict", "current_version": 2, "lang": "ko"})
    assert refuse_code(in_review) == refuse_code(confirmed) == (409, {"code": "import_not_allowed_now"})
    assert refuse_code(other_layout) == (409, {"code": "import_changed"})
    assert now_confirmed["target"]["refusal"] == "import_not_allowed_now" and now_confirmed["target"]["mode"] == "replace"
    assert "60분" not in get_source(client, ids, "qa.member")["source"] and call(client, "GET", f"/{readings[0]['id']}").json()["state"] == "read"


def test_a_draft_published_while_looking_does_not_turn_into_a_new_revision_by_itself(client: TestClient) -> None:
    """"이 초안의 글을 바꾼다"고 본 사람이 눌렀을 때 새 판이 생기지 않는다 — 화면이 새 갈래를 보인 뒤에 다시 누른다."""
    view, ids = make_imported(client)
    reading = read_reimport(client, ids, build_next_docx())
    publish(client, view, ids)

    pressed = apply(client, reading)
    seen = call(client, "GET", f"/{reading['id']}").json()
    again = apply(client, seen)

    assert (reading["target"]["mode"], refuse_code(pressed)) == ("replace", (409, {"code": "import_changed"}))
    assert seen["target"]["mode"] == "next" and again.status_code == 200, again.text
    assert again.json()["revision_id"] != ids.revision_id and get_revision(client, ids)["state"] == "published"


def test_the_two_kinds_of_reading_do_not_mix(client: TestClient) -> None:
    view, ids = make_imported(client)
    for_document, for_revision = read_import(client, build_next_docx()), read_reimport(client, ids, build_next_docx())

    assert refuse_code(apply(client, {**for_document, "target": for_revision["target"]})) == (409, {"code": "import_not_allowed_now"})
    assert refuse_code(post_document(client, for_revision)) == (409, {"code": "import_not_allowed_now"})
    assert for_document["target"] is None
    assert apply(client, for_revision).status_code == 200
    again = read_reimport(client, ids, build_next_docx())
    assert ids.document_id not in {item["document_id"] for item in again["same_file"]}  # 제 문서의 파일을 다시 올린 것은 "전에 들여온 파일"이 아니다
    assert refuse_code(apply(client, for_revision)) == (409, {"code": "import_used"})
    other = read_reimport(client, ids, build_next_docx())
    assert refuse_code(call(client, "GET", f"/{other['id']}", "prod.member")) == refuse_code(apply(client, other, "prod.member")) == (404, {"code": "import_not_found"})


def test_a_language_word_does_not_have_stays_as_it_is_and_is_pointed_out(client: TestClient) -> None:
    view, ids = make_imported(client)
    en = get_source(client, ids, "qa.member", "en")
    data = build_korean_docx("이 절차는 합성 저울의 사용 방법을 정한다.", f.p("2. 적용 범위", style="Heading1"), "시험실의 모든 저울에 적용한다.", f.p("3. 책임", style="Heading1"), "작업자는 이 절차를 따른다.", f.p("4. 절차", style="Heading1"), "전원을 켜고 30분 동안 예열한다.", "새로 더한 문단이다.")

    reading = read_reimport(client, ids, data)
    applied = apply(client, reading)

    assert (reading["target"]["kept_langs"], reading["langs"], set(reading["checks"])) == (["en"], ["ko"], {"ko", "en"})
    [kept] = [item for item in reading["report"] if item["code"] == "lang_kept"]
    assert (kept["level"], kept["lang"], kept["line"]) == ("must", "en", None)
    assert applied.status_code == 200, applied.text
    assert get_source(client, ids, "qa.member", "en") == en  # 글도 version도 그대로
    # 바뀌지 않은 국문은 영문과 그대로 짝이다 — 새로 더한 문단만 짝이 없다
    blocks = read_blocks(client, ids)
    assert list_pair_blocks(client, ids) == [("pair_missing", blocks["새로 더한 문단이다."])] and reading["target"]["broken_pairs"] == 0


def test_the_paragraphs_that_lose_their_translation_are_counted_before_it_is_put_in(client: TestClient) -> None:
    """한 언어만 든 Word가 고친 문단은 그대로 둔 언어의 번역과 짝이 끊긴다 — 몇 개인지 적용 전에 안다."""
    view, ids = make_imported(client)
    data = build_korean_docx("이 절차는 합성 저울의 사용 방법을 정한다.", f.p("2. 적용 범위", style="Heading1"), "시험실의 모든 저울에 적용한다.", f.p("3. 책임", style="Heading1"), "담당자는 이 절차를 따른다.", f.p("4. 절차", style="Heading1"), "전원을 켜고 60분 동안 예열한다.")

    reading = read_reimport(client, ids, data)

    assert (reading["target"]["kept_langs"], reading["target"]["broken_pairs"]) == (["en"], 2)
    assert apply(client, reading).status_code == 200
    assert len([code for code, _ in list_pair_blocks(client, ids) if code == "pair_missing"]) == 4  # 두 언어에 하나씩


def test_a_word_without_any_language_of_the_revision_is_not_put_in(client: TestClient) -> None:
    """국문 판에 영문만 든 Word — 국문은 그대로인 채 영문만 늘고, 더한 언어는 뺄 수 없다. 배치를 잘못 읽은 것이면 배치를 바꿔 풀린다."""
    korean = build_korean_docx("시험실의 모든 저울에 적용한다.")
    view, ids = make_imported(client, korean)
    english = build_docx(f.p("1. Purpose", style="Heading1") + f.p("This procedure defines how to use the synthetic balance.") + f.p("2. Scope", style="Heading1") + f.p("It applies to all balances in the laboratory."))

    reading = read_reimport(client, ids, english)
    refused = apply(client, reading)
    as_korean = call(client, "PUT", f"/{reading['id']}/layout", json={"layout": "ko_only"}).json()

    assert (reading["langs"], reading["target"]["refusal"], reading["target"]["added_langs"]) == (["en"], "import_no_shared_lang", ["en"])
    assert refuse_code(refused) == (409, {"code": "import_no_shared_lang"})
    assert [meta["lang"] for meta in get_revision(client, ids)["sources"]] == ["ko"] and call(client, "GET", f"/{reading['id']}").json()["state"] == "read"
    assert (as_korean["langs"], as_korean["target"]["refusal"], as_korean["target"]["added_langs"]) == (["ko"], None, [])


def test_a_document_edited_in_the_app_since_can_still_take_a_word_file_and_says_what_was_edited(client: TestClient) -> None:
    """D66 — 한 번이라도 Word에서 온 문서면 된다. 앱에서 고쳐 발행한 판(들여온 판이 아니다) 위에 얹는 일이라, 그 판들의 Rev.를 적용 전에 알린다."""
    view, ids = make_imported(client)
    publish(client, view, ids)
    edited = DocIds(ids.document_id, post_next_revision(client, ids.document_id, "qa.member").json()["id"])
    drafting = (get_revision(client, edited)["imported"], get_revision(client, edited)["reimport"])
    set_rev(client, edited, "4", "qa.member")
    source = get_source(client, edited, "qa.member")
    assert put_source(client, edited, "qa.member", source["source"].replace("시험실의 모든", "시험실에 있는 모든"), base=source["version"]).status_code == 200
    assert post_freeze(client, edited.revision_id, "qa.member").status_code == 200
    assert post_publish(client, edited.revision_id, "qa.member", "2026-12-26", "2026-12-28").status_code == 200

    published = get_revision(client, edited, "prod.member")
    reading = read_reimport(client, edited, build_next_docx(), "prod.member")
    applied = apply(client, reading, "prod.member")

    assert drafting == (None, None)  # 앱에서 연 초안에는 넣지 않는다
    assert (published["imported"], published["reimport"]) == (None, "next")
    assert (reading["target"]["mode"], reading["target"]["refusal"], reading["target"]["edited_revs"]) == ("next", None, ["4"])
    assert applied.status_code == 200, applied.text
    third = DocIds(ids.document_id, applied.json()["revision_id"])
    revision = get_revision(client, third)
    assert (revision["seq"], revision["rev"], revision["imported"]["import_id"]) == (3, "5", reading["id"])
    assert "시험실에 있는" not in get_source(client, third, "qa.member")["source"]  # 앱에서 고친 것은 판 비교로 본다
    compared = client.get(f"/api/compare?lang=ko&old=rev-{edited.revision_id}&new=rev-{third.revision_id}", headers=as_user("qa.member")).json()["blocks"]
    [back] = [block for block in compared if "시험실에 있는" in (block["old_source"] or "")]
    assert back["status"] == "changed" and "시험실의 모든" in back["new_source"]  # 영문이 그대로라 같은 문단이다 — 무엇이 되돌아갔는지 나란히 보인다


def test_a_language_only_the_new_word_has_is_added_with_the_numbers_of_this_revision(client: TestClient) -> None:
    korean = build_korean_docx("이 절차는 합성 저울의 사용 방법을 정한다.", f.p("2. 적용 범위", style="Heading1"), "시험실의 모든 저울에 적용한다.", f.p("3. 책임", style="Heading1"), "작업자는 이 절차를 따른다.", f.p("4. 절차", style="Heading1"), "전원을 켜고 30분 동안 예열한다.")
    view, ids = make_imported(client, korean, rev="5")
    old = read_blocks(client, ids)

    reading = read_reimport(client, ids, build_two_language_docx())
    applied = apply(client, reading, new_lang="add")

    assert reading["target"]["added_langs"] == ["en"] and applied.status_code == 200, applied.text
    en = get_source(client, ids, "qa.member", "en")
    assert (en["version"], en["author_login"], read_front(en)["doc_no"], read_front(en)["rev"]) == (1, "qa.member", read_front(get_source(client, ids, "qa.member"))["doc_no"], "5")
    assert list_pair_blocks(client, ids) == [] and set(read_blocks(client, ids).values()) >= set(old.values())
    assert [snapshot["reason"] for snapshot in list_snapshots(client, ids, "en")] == ["created"]


def test_the_same_picture_is_not_stored_twice_and_reads_as_unchanged(client: TestClient) -> None:
    media = {"balance.png": make_picture(120, 80)}
    pictures = (picture_line("balance.png") + f.p("그림 1. 합성 저울"), picture_line("balance.png") + f.p("Figure 1. Synthetic balance"))
    view, ids = make_imported(client, build_two_language_docx(*pictures, media))
    figure = next(line for line in get_source(client, ids, "qa.member")["source"].split("\n") if "asset:" in line)

    async def count_assets() -> int:
        async with SessionLocal() as session:
            return await session.scalar(select(func.count()).select_from(Asset).where(Asset.document_id == ids.document_id)) or 0

    before = run_async(client, count_assets)
    reading = read_reimport(client, ids, build_two_language_docx(f.p("새 글.") + pictures[0], f.p("New text.") + pictures[1], {**media, "other.png": make_picture(120, 80)}))
    assert apply(client, reading).status_code == 200

    assert figure in get_source(client, ids, "qa.member")["source"].split("\n") and run_async(client, count_assets) == before == 1


def test_an_unconfirmed_ai_draft_that_word_repeats_still_waits_for_a_person(client: TestClient) -> None:
    view, ids = make_imported(client)
    en = get_source(client, ids, "qa.member", "en")
    sentence = "It applies to all balances in the laboratory."
    marked = en["source"].replace(f"{sentence} {{#", f"{sentence} {{#", 1)
    block_id = next(block.id for block in parse_document(en["source"]).blocks if sentence in en["source"].split("\n")[block.line_start])
    marked = en["source"].replace(f"{{#{block_id}}}", f"{{#{block_id} .ai-draft}}")
    assert put_source(client, ids, "qa.member", marked, base=1, lang="en").status_code == 200

    assert apply(client, read_reimport(client, ids, build_next_docx())).status_code == 200

    assert f"{sentence} {{#{block_id} .ai-draft}}" in get_source(client, ids, "qa.member", "en")["source"]
    assert ".ai-draft" not in get_source(client, ids, "qa.member", "ko")["source"]


def test_a_person_who_translated_what_the_ai_had_drafted_gets_no_draft_mark(client: TestClient) -> None:
    """Word의 영문은 사람이 옮긴 것이다 — 앞 판의 AI 초안과 비슷하다고 초안 표시를 달면 얼리지 못하고, 사람의 글을 AI의 것이라고 말하게 된다."""
    view, ids = make_imported(client)
    en = get_source(client, ids, "qa.member", "en")
    sentence = "Switch on the power and warm up for 30 minutes."
    block_id = next(block.id for block in parse_document(en["source"]).blocks if sentence in en["source"].split("\n")[block.line_start])
    assert put_source(client, ids, "qa.member", en["source"].replace(f"{{#{block_id}}}", f"{{#{block_id} .ai-draft}}"), base=1, lang="en").status_code == 200

    reading = read_reimport(client, ids, build_next_docx(**{"Switch on the power and": "Turn the power on, then"}))
    shown = call(client, "GET", f"/{reading['id']}/preview?lang=en").json()["html"]
    assert apply(client, reading).status_code == 200

    assert ".ai-draft" not in get_source(client, ids, "qa.member", "en")["source"] and "data-ai-draft" not in shown  # 본 것이 들어간다


def test_what_came_from_word_can_be_gone_back_to_after_the_first_edit(client: TestClient) -> None:
    """적용 바로 뒤의 저장이 그 기록을 덮지 않는다 — "들여온 그대로"가 남는다. 사람의 저장끼리는 지금처럼 10분 창에 모인다."""
    view, ids = make_imported(client)
    assert apply(client, read_reimport(client, ids, build_next_docx())).status_code == 200
    imported = get_source(client, ids, "qa.member")["source"]

    for text in ("시험실에 있는 모든", "시험실에 둔 모든"):
        source = get_source(client, ids, "qa.member")
        assert put_source(client, ids, "qa.member", source["source"].replace("시험실의 모든", text).replace("시험실에 있는 모든", text), base=source["version"]).status_code == 200

    snapshots = list_snapshots(client, ids)
    assert [(snapshot["reason"], snapshot["version"]) for snapshot in snapshots] == [("autosave", 4), ("autosave", 2), ("import", 1), ("created", 1)]
    assert client.get(f"/api/snapshots/{snapshots[1]['id']}", headers=as_user("qa.member")).json()["source"] == imported


def test_the_translators_text_is_replaced_too_but_stays_theirs(client: TestClient) -> None:
    """두 언어를 함께 다시 들여오므로 원문마다의 작성자가 아니라 이 판의 판정을 본다 — 작성자는 바뀌지 않는다."""
    view, ids = make_imported(client)
    hand_over(client, ids, "en", "prod.member")

    assert apply(client, read_reimport(client, ids, build_next_docx(), "prod.member"), "prod.member").status_code == 200

    sources = {lang: get_source(client, ids, "qa.member", lang) for lang in ("ko", "en")}
    assert {lang: (item["author_login"], NEW_KO in item["source"] or NEW_EN in item["source"]) for lang, item in sources.items()} == {"ko": ("qa.member", True), "en": ("prod.member", True)}


def test_a_failure_halfway_changes_nothing(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    view, ids = make_imported(client)
    reading = read_reimport(client, ids, build_next_docx())
    before = {lang: get_source(client, ids, "qa.member", lang) for lang in ("ko", "en")}

    async def fail(*args: object, **kwargs: object) -> None:
        raise RuntimeError("synthetic failure")

    monkeypatch.setattr(reimport, "add_icons", fail)
    with pytest.raises(RuntimeError, match="synthetic failure"):
        apply(client, reading)

    assert {lang: get_source(client, ids, "qa.member", lang) for lang in ("ko", "en")} == before
    assert [snapshot["reason"] for snapshot in list_snapshots(client, ids)] == ["created"]
    assert call(client, "GET", f"/{reading['id']}").json()["state"] == "read" and len(list_events(client, ids)) == 1
    assert read_file_state(client, view["id"])["size"] == view["size"]
    monkeypatch.undo()
    assert apply(client, reading).status_code == 200


def test_the_paragraph_numbers_of_the_original_follow_the_blocks(client: TestClient) -> None:
    """보기용 사본의 자리표(W7) — 표지를 물려받으면 함께 바뀌어야 커서가 원래 Word의 그 문단을 가리킨다."""
    view, ids = make_imported(client)
    old = read_blocks(client, ids)
    reading = read_reimport(client, ids, build_next_docx())

    async def load_ids() -> dict[str, str]:
        async with SessionLocal() as session:
            sources = await session.scalar(select(WordImport.sources).where(WordImport.id == reading["id"]))
        side = build_pair_side("ko", (sources or {})["ko"], steps="clause")
        return {block.plain: block_id for block_id, block in side.blocks.items()}

    fresh = run_async(client, load_ids)

    async def set_marks() -> None:
        async with SessionLocal() as session:
            await session.execute(update(WordImport).where(WordImport.id == reading["id"]).values(marks={"ko": {fresh["시험실의 모든 저울에 적용한다."]: 5}}))
            await session.commit()

    async def load_marks() -> dict[str, dict[str, int]] | None:
        async with SessionLocal() as session:
            return await session.scalar(select(WordImport.marks).where(WordImport.id == reading["id"]))

    run_async(client, set_marks)
    assert apply(client, reading).status_code == 200

    assert fresh["시험실의 모든 저울에 적용한다."] != old["시험실의 모든 저울에 적용한다."]
    assert run_async(client, load_marks) == {"ko": {old["시험실의 모든 저울에 적용한다."]: 5}}


def test_a_reading_for_a_revision_can_be_thrown_away_and_icons_chosen_like_any_other(client: TestClient) -> None:
    media = {"mark.png": make_picture()}
    view, ids = make_imported(client)
    reading = read_reimport(client, ids, build_two_language_docx(icon_line("mark.png", "두 명이 함께 작업한다."), icon_line("mark.png", "Work in pairs."), media))

    thrown = call(client, "DELETE", f"/{reading['id']}")
    preview = call(client, "GET", f"/{read_reimport(client, ids, build_next_docx())['id']}/preview?lang=ko")

    assert thrown.status_code == 204 and preview.status_code == 200 and "60분 동안" in preview.json()["html"]
    assert get_revision(client, ids)["imported"]["import_id"] == view["id"]
    unused = create_document(client, read_import(client, build_korean_docx("다른 문서다.")))
    assert unused.document_id != ids.document_id and read_code(post_freeze(client, ids.revision_id, "qa.member")) == (409, "checks_blocking")


def test_numbers_are_compared_by_the_rules_the_text_will_follow(client: TestClient, sysadmin: None) -> None:
    """번호 목록이 조항 번호를 잇지 않는 규칙이면 "1."은 그대로다 — 새 문서는 지금 활성 규칙으로, 확정 전 판에 다시 들여올 읽기는 그 판의 규칙으로 견준다. 배치를 바꿔 다시 읽어도 같다."""

    def list_notes(view: dict[str, Any]) -> list[str]:
        assert view["revision_id"] is None
        return [item["text"] for item in view["report"] if item["code"] == "number_restyled"]

    _, ids = make_imported(client)  # 조항 번호를 잇는 규칙으로 만든 판
    data = build_two_language_docx(f.p("1. 분동을 올린다."), f.p("1. Put the weight on."))
    template = client.get("/api/templates/SOP", headers=as_user("qa.member")).json()

    def post_rules(rules: dict[str, Any]) -> None:
        response = client.post("/api/admin/templates/SOP/versions", headers=as_user("dev.admin"), json={"rules": rules, "skeleton": template["skeleton"]})
        assert response.status_code == 201, response.text

    before = read_import(client, data)
    post_rules({**template["rules"], "numbering": {"severity": "block", "steps": "plain"}})
    try:
        plain, again = read_import(client, data), read_reimport(client, ids, data)
        repinned = [call(client, "PUT", f"/{view['id']}/layout", json={"layout": "sets_ko_en"}).json() for view in (plain, again)]
    finally:
        post_rules(template["rules"])

    assert (list_notes(before), list_notes(plain), list_notes(again)) == (["1. → 4.1"], [], ["1. → 4.1"])
    assert [list_notes(view) for view in repinned] == [[], ["1. → 4.1"]]
