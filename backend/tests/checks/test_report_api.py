"""The check report (GET /api/revisions/{id}/report) — what is left before a revision can be confirmed: the same blocking issues the confirmation refuses for, per chapter and per kind, with both texts
side by side. One pair is one item, however many languages complain about it."""

import asyncio
from collections import Counter
from collections.abc import Callable, Iterator
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient

from app.ai.models import AiPairCheck
from app.checks import report
from app.db import SessionLocal
from app.dialect import Issue
from app.pairs import partner
from tests.ai.test_drafts import FRONT, make_revision, set_state
from tests.documents import DocIds, as_user, post_doc, run_async, utf16_len
from tests.documents.test_languages import save_text
from tests.documents.test_lifecycle import freeze_and_publish, make_translated_pair, post_freeze
from tests.pairs import make_side
from tests.review.conftest import count_queries

__all__ = ["count_queries"]  # 고정물을 들인다

KO = (
    "# 목적 {#b-h001}\n\n칭량을 정한다. {#b-p001}\n\n"
    "# 절차 {#b-h002}\n\n## 칭량 {#b-h021}\n\n원료를 20분 안에 칭량한다. {#b-p002}\n\n## 기록 {#b-h022}\n\n결과를 적는다. {#b-p003}\n\n책임자가 서명한다. {#b-p004}\n\n"
    "# 참고 {#b-h003}\n\n없음. {#b-p005}\n"
)
EN = (
    "# Purpose {#b-h001}\n\nThis sets how to weigh. {#b-p001}\n\n"
    "# Procedures {#b-h002}\n\n## Weighing {#b-h021}\n\nWeigh the material within 30 minutes. {#b-p002}\n\n"
    "# References {#b-h003}\n\nNone. {#b-p005}\n"
)


def get_report(client: TestClient, ids: DocIds, login_id: str = "qa.viewer") -> dict[str, Any]:
    response = client.get(f"/api/revisions/{ids.revision_id}/report", headers=as_user(login_id))
    assert response.status_code == 200, response.text
    return response.json()


def get_group(found: dict[str, Any], code: str) -> dict[str, Any]:
    return next(group for group in found["groups"] if group["code"] == code)


def list_refused(response: httpx2.Response) -> Counter[tuple[str, str]]:
    assert response.status_code == 409, response.text
    return Counter((issue["lang"], issue["code"]) for issue in response.json()["detail"]["issues"])


def list_blocking(found: dict[str, Any]) -> Counter[tuple[str, str]]:
    """언어마다의 막음 — 두 언어가 함께 받은 것(lang null)은 둘로 푼다."""
    items = [(item, group["code"]) for group in found["groups"] if group["severity"] == "block" for item in group["items"]]
    return Counter((lang, code) for item, code in items for lang in ([item["lang"]] if item["lang"] else ["en", "ko"]))


def test_the_blocking_items_are_those_the_confirmation_refuses_for(client: TestClient) -> None:
    messy = "# 메모 {#b-h009}\n\n<div>글</div>\n\n:icon[no-such-icon] 확인 {#b-p009}\n\n{#b-t001}\n| 가 | 나 |\n|---|---|\n| 1 | ꙮ |\n"
    cases = [make_revision(client, KO, EN), make_revision(client, KO + messy, EN + messy.replace("확인", "AI wrote this").replace("b-p009", "b-p009 .ai-draft"))]
    single = post_doc(client, "qa.member")
    save_text(client, single, FRONT % "ko" + KO + messy)

    for ids in (*cases, single):
        found = get_report(client, ids)
        assert list_blocking(found) == list_refused(post_freeze(client, ids.revision_id, "qa.member"))
        assert found["counts"]["block"] == sum(group["count"] for group in found["groups"] if group["severity"] == "block") > 0


def test_a_revision_that_can_be_confirmed_has_nothing_that_blocks_in_any_state(client: TestClient) -> None:
    ids, _ = make_translated_pair(client)

    draft = get_report(client, ids)
    freeze_and_publish(client, ids)
    published = get_report(client, ids)

    assert draft["counts"]["block"] == published["counts"]["block"] == 0
    assert published["groups"] == draft["groups"] and published["versions"] == draft["versions"]


def test_numbers_that_differ_are_one_item_with_both_texts(client: TestClient) -> None:
    ids = make_revision(client, KO, EN)

    group = get_group(get_report(client, ids), "pair_numbers")

    assert (group["severity"], group["count"]) == ("warn", 1)
    [item] = group["items"]
    assert (item["lang"], item["args"], item["block_id"], item["chapter"]) == (None, {"mine": "30", "other": "20"}, "b-p002", "b-h002")
    assert item["place"] == {"number": "2.1", "names": {"en": "Weighing", "ko": "칭량"}} and item["suspect"] is None
    assert item["en"] == {"line": item["line"], "text": "Weigh the material within 30 minutes.", "marks": [[26, 28]]}
    assert item["ko"]["text"] == "원료를 20분 안에 칭량한다." and item["ko"]["marks"] == [[4, 6]]


def test_a_missing_paragraph_stands_on_the_side_without_it(client: TestClient) -> None:
    ids = make_revision(client, KO, EN)

    group = get_group(get_report(client, ids), "pair_missing")

    assert (group["severity"], [item["block_id"] for item in group["items"]]) == ("block", ["b-h022", "b-p003", "b-p004"])
    heading, first, _ = group["items"]
    assert (first["lang"], first["en"], first["ko"]["text"]) == ("en", None, "결과를 적는다.")
    assert first["place"] == heading["place"] == {"number": "2.2", "names": {"ko": "기록"}}


def test_every_chapter_is_listed_and_the_head_of_the_document_only_when_something_hangs_on_it(client: TestClient) -> None:
    ids = make_revision(client, KO, EN)

    found = get_report(client, ids)
    head, *chapters = found["chapters"]

    assert (head["id"], head["number"], head["names"]) == (None, "", {})
    assert get_group(found, "section_missing")["count"] == 4 <= head["block"]  # two chapters of the template that nobody wrote, once in each language
    assert [(row["id"], row["number"], row["names"]) for row in chapters] == [
        ("b-h001", "1", {"en": "Purpose", "ko": "목적"}), ("b-h002", "2", {"en": "Procedures", "ko": "절차"}), ("b-h003", "3", {"en": "References", "ko": "참고"}),
    ]
    assert [(row["block"], row["warn"], row["suspect"]) for row in chapters] == [(0, 0, 0), (3, 1, 0), (0, 2, 0)]  # the last one is not in the template, in either language
    for severity in ("block", "warn", "suspect"):
        assert sum(row[severity] for row in found["chapters"]) == found["counts"][severity]
    quiet = report.build_report({lang: make_side(lang, body) for lang, body in (("en", EN), ("ko", KO))}, {}, {}, created_lang="ko", versions={})
    assert [row.id for row in quiet.chapters] == ["b-h001", "b-h002", "b-h003"]


def test_the_numbers_are_those_of_the_language_the_document_was_made_in(client: TestClient) -> None:
    """While English lacks a chapter, everything after it is counted one lower there — two clauses would carry one number."""
    en = EN.replace("# Purpose {#b-h001}\n\nThis sets how to weigh. {#b-p001}\n\n", "")

    chapters = get_report(client, make_revision(client, KO, en))["chapters"][1:]

    assert [(row["number"], row["names"]) for row in chapters[:2]] == [("1", {"ko": "목적"}), ("2", {"en": "Procedures", "ko": "절차"})]


def test_the_groups_go_from_what_blocks_to_what_is_only_suspected_and_the_biggest_first(client: TestClient) -> None:
    ids = make_revision(client, KO, EN)

    groups = [(group["severity"], group["count"]) for group in get_report(client, ids)["groups"]]

    assert groups == sorted(groups, key=lambda group: (["block", "warn", "suspect"].index(group[0]), -group[1]))
    assert len({group["code"] for group in get_report(client, ids)["groups"]}) == len(groups)


def test_the_paragraphs_in_both_languages_are_counted_and_the_versions_are_told(client: TestClient) -> None:
    ids = make_revision(client, KO, EN)
    single = post_doc(client, "qa.member")
    save_text(client, single, FRONT % "ko" + KO)

    both, one = get_report(client, ids), get_report(client, single)

    assert (both["pairs"], both["versions"]) == ({"total": 10, "both": 7}, {"en": 2, "ko": 2})
    assert (one["pairs"], one["versions"]) == (None, {"ko": 2})
    assert all(item["en"] is None and item["lang"] == "ko" for group in one["groups"] for item in group["items"])
    assert one["made_at"].endswith("+09:00")


def test_open_suspicions_are_listed_with_their_reason_and_closed_ones_are_not(client: TestClient) -> None:
    ids = make_revision(client, KO, EN)
    en, ko = (make_side(lang, body) for lang, body in (("en", EN), ("ko", KO)))
    store_verdict(client, ids, en.blocks["b-p002"].text_hash, ko.blocks["b-p002"].text_hash, en="30 minutes", ko="20분", note_en="The time differs.", note_ko="시간이 다릅니다.")
    store_verdict(client, ids, en.blocks["b-p001"].text_hash, ko.blocks["b-p001"].text_hash, dismissed_by="qa.member")
    store_verdict(client, ids, en.blocks["b-p005"].text_hash, ko.blocks["b-p005"].text_hash, verdict="ok")

    found = get_report(client, ids)

    group = found["groups"][-1]
    assert (group["code"], group["severity"], group["count"], found["counts"]["suspect"]) == ("ai_suspect", "suspect", 1, 1)
    [item] = group["items"]
    assert (item["lang"], item["block_id"], item["args"]) == (None, "b-p002", {"mine": "30 minutes", "other": "20분"})
    assert item["suspect"] | {"id": 0} == {"id": 0, "note_en": "The time differs.", "note_ko": "시간이 다릅니다."}
    assert item["en"]["marks"] == [[26, 36]] and item["ko"]["marks"] == [[4, 7]]


def test_an_issue_that_only_knows_its_line_is_shown_at_its_paragraph(client: TestClient) -> None:
    body = "# 없는 장 {#b-h001}\n\n{#b-t001}\n| 가 | 나 |\n|---|---|\n| 1 | 2 |\n| 3 | ꙮ |\n\n글. {#b-p001}\n\n<div>글</div>\n"
    ids = post_doc(client, "qa.member")
    save_text(client, ids, FRONT % "ko" + body)

    found = get_report(client, ids)

    assert {code: get_group(found, code)["items"][0]["block_id"] for code in ("section_extra", "glyph_missing", "raw_html", "section_missing")} == {
        "section_extra": "b-h001", "glyph_missing": "b-t001", "raw_html": None, "section_missing": None,
    }
    raw = get_group(found, "raw_html")["items"][0]
    assert (raw["chapter"], raw["place"]["names"], raw["ko"]) == ("b-h001", {"ko": "없는 장"}, None)  # between two paragraphs — the chapter is known, a text to show is not
    head = get_group(found, "section_missing")["items"][0]
    assert (head["chapter"], head["place"], head["ko"]) == (None, {"number": "", "names": {}}, None)


def test_marks_are_places_of_the_browser(client: TestClient) -> None:
    ids = make_revision(client, "😀 원료를 20분 안에. {#b-p001}\n", "😀 Within 30 minutes. {#b-p001}\n")

    [item] = get_group(get_report(client, ids), "pair_numbers")["items"]

    start = utf16_len("😀 Within ")
    assert item["en"]["marks"] == [[start, start + 2]]


def test_a_long_report_shows_some_of_every_group_and_the_true_counts(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(report, "MAX_REPORT_ITEMS", 20)
    ko = "# 목적 {#b-h001}\n\n" + "".join(f"문단 {n}이다. {{#b-p{n:03d}}}\n\n" for n in range(1, 41)) + "20분 둔다. {#b-q001}\n"
    ids = make_revision(client, ko, "# Purpose {#b-h001}\n\nLeave it for 30 minutes. {#b-q001}\n")

    found = get_report(client, ids)

    missing, numbers = get_group(found, "pair_missing"), get_group(found, "pair_numbers")
    assert missing["count"] == 40 and 5 <= len(missing["items"]) < 40 and [item["block_id"] for item in missing["items"][:2]] == ["b-p001", "b-p002"]
    assert numbers["count"] == len(numbers["items"]) == 1
    assert sum(len(group["items"]) for group in found["groups"]) == 20
    assert found["counts"]["block"] == sum(group["count"] for group in found["groups"] if group["severity"] == "block")


@pytest.mark.parametrize(("sizes", "shares"), [([], []), ([3, 2], [3, 2]), ([900], [500]), ([900, 4, 1], [495, 4, 1]), ([400, 300], [250, 250]), ([400, 300, 100], [234, 166, 100])])
def test_a_big_group_does_not_push_the_others_out(sizes: list[int], shares: list[int]) -> None:
    assert report._share_items(sizes) == shares


def test_a_header_field_that_differs_is_one_item_for_each_field(client: TestClient) -> None:
    ids = make_revision(client, KO, EN)
    save_text(client, ids, (FRONT % "en").replace('rev: "1"', 'rev: "2"').replace("SOP-AI-001", "SOP-AI-002") + EN, lang="en")

    group = get_group(get_report(client, ids), "pair_front_matter")

    assert [(item["lang"], item["args"], item["block_id"], item["en"]) for item in group["items"]] == [
        (None, {"field": "doc_no", "mine": "SOP-AI-002", "other": "SOP-AI-001"}, None, None), (None, {"field": "rev", "mine": "2", "other": "1"}, None, None),
    ]


def test_what_belongs_to_the_whole_revision_hangs_on_no_paragraph() -> None:
    sides = {"ko": make_side("ko", KO)}
    issues = {"ko": [Issue("import_not_confirmed", "block", 0), Issue("freeze_rev", "block", 0)]}

    found = report.build_report(sides, issues, {}, created_lang="ko", versions={"ko": 1})

    items = [item for group in found.groups for item in group.items]
    assert [(item.block_id, item.chapter, item.ko, item.place.names) for item in items] == [(None, None, None, {})] * 2
    assert found.chapters[0].id is None and found.chapters[0].block == 2


def test_the_questions_to_the_database_do_not_grow_with_the_document(client: TestClient, count_queries: Callable[..., tuple[httpx2.Response, int]], monkeypatch: pytest.MonkeyPatch) -> None:
    small, long = make_revision(client, KO, EN), make_revision(client, build_body("문단"), build_body("Paragraph"))
    parsed: list[str] = []
    real = partner.build_pair_side
    monkeypatch.setattr(partner, "build_pair_side", lambda lang, *args, **kwargs: (parsed.append(lang), real(lang, *args, **kwargs))[1])
    partner.clear_partner_cache()

    counts = [count_queries(lambda ids=ids: client.get(f"/api/revisions/{ids.revision_id}/report", headers=as_user("qa.viewer")))[1] for ids in (small, long, long)]

    assert counts[0] == counts[1] >= counts[2] and parsed == ["en", "ko"] * 2  # the third time nothing is parsed again


def test_the_work_is_done_off_the_event_loop(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    ids = make_revision(client, KO, EN)
    real, seen = report.build_report, []

    def build(*args: Any, **kwargs: Any) -> Any:
        try:
            asyncio.get_running_loop()
            seen.append("loop")
        except RuntimeError:
            seen.append("thread")
        return real(*args, **kwargs)

    monkeypatch.setattr(report, "build_report", build)
    get_report(client, ids)

    assert seen == ["thread"]


def test_an_unknown_revision_is_not_found(client: TestClient) -> None:
    response = client.get("/api/revisions/999999/report", headers=as_user("qa.viewer"))

    assert (response.status_code, response.json()["detail"]["code"]) == (404, "revision_not_found")


def test_a_frozen_revision_still_tells_its_warnings(client: TestClient) -> None:
    ids = make_revision(client, KO, EN)
    before = get_report(client, ids)
    run_async(client, lambda: set_state(ids, "frozen"))

    assert get_report(client, ids)["groups"] == before["groups"]


# --- 도우미 --------------------------------------------------------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def empty_cache() -> Iterator[None]:
    partner.clear_partner_cache()
    yield


def build_body(word: str) -> str:
    return "".join(f"# {word} {chapter} {{#b-c{chapter:03d}}}\n\n" + "".join(f"{word} {n}. {{#b-{chapter:02d}{n:02d}}}\n\n" for n in range(1, 31)) for chapter in range(1, 11))


def store_verdict(client: TestClient, ids: DocIds, en_hash: str, ko_hash: str, *, verdict: str = "meaning", en: str = "", ko: str = "", note_en: str = "", note_ko: str = "", dismissed_by: str | None = None) -> None:
    async def work() -> None:
        async with SessionLocal() as session:
            row = AiPairCheck(
                document_id=ids.document_id, en_hash=en_hash, ko_hash=ko_hash, verdict=verdict, en_word=en, ko_word=ko, note_en=note_en, note_ko=note_ko, dismissed_by=dismissed_by
            )
            session.add(row)
            await session.commit()

    run_async(client, work)
