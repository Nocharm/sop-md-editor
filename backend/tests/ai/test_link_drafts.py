"""Links inside a document and the company model (S13) — a link goes out as one piece with the number of its target, comes back untouched, and lands in the draft that way."""

import pytest
from fastapi.testclient import TestClient

from app.ai.insert import Draft, discard_drafts, plan_insert
from app.ai.replies import Problem, check_reply, describe_problem
from app.ai.segments import Segment, needs_translation, read_segments
from app.ai.targets import list_targets
from app.pairs import PairSide
from tests.ai import FakeModel
from tests.ai.test_drafts import get_pair_rows, make_revision, model, post_draft, read_body
from tests.ai.test_targets import RULES
from tests.pairs import make_side

__all__ = ["model"]  # 고정물을 들인다

HEAD = "# 목적 {#b-a001}\n\n## 세척 {#b-b001}\n\n"
KO = HEAD + "[세척 단계](#b-b001)에 따라 3회 헹군다. {#b-p001}\n\n{#b-t001}\n| [1.1](#b-b001) | 헹굼 |\n|---|---|\n| [세척 단계](#b-b001) | 1 |\n"


def read_line(body: str, block_id: str = "b-p001") -> Segment:
    [segment] = read_segments(make_side("ko", body), block_id) or ()
    return segment


def draft_all(mine: PairSide, other: PairSide, texts: dict[str, str]) -> str:
    targets = list_targets(mine, other, created_lang=other.lang, rules=RULES)
    drafts = [Draft(target, {n: texts[target.segments[n].text] for n in target.asked}, is_ai=bool(target.asked)) for target in targets.values()]
    plan = plan_insert(mine, other, drafts)
    assert plan.refused == ()
    return plan.side.parsed.source.partition("---\n\n")[2]


def test_a_link_is_sent_with_the_number_of_its_target_whatever_its_label_says() -> None:
    sent = read_line(KO)

    assert sent.text == "[1.1](#b-b001)에 따라 3회 헹군다." == sent.copy and sent.raw.startswith("[세척 단계]")
    assert read_line(HEAD + "`[9](#b-b001)` \\[9](#b-b001) [표 1](#b-t001) [가](https://a.b) 글 {#b-p001}\n\n{#b-t001}\n| 가 |\n|---|\n| 1 |\n").text == (
        "`[9](#b-b001)` \\[9](#b-b001) [표 1](#b-t001) [가](https://a.b) 글"  # code, escaped brackets and a target without a number are ordinary text
    )
    assert not needs_translation("[1.1](#b-b001)", "en") and needs_translation("[표 1](#b-t001)", "en")


@pytest.mark.parametrize(
    ("reply", "problem"),
    [
        ("Rinse 3 times as in [1.1](#b-b001).", None),
        ("Rinse 3 times as in [the rinse](#b-b001).", "links"),
        ("Rinse 3 times as in [1.2](#b-b001).", "links"),
        ("Rinse 3 times as in [1.1](#b-a001).", "links"),
        ("Rinse 3 times as in 1.1.", "links"),
        ("Rinse 3 times as in [1.1](#b-b001) and [1](#b-a001).", "links"),
        ("Rinse 5 times as in [1.1](#b-b001).", "numbers"),
    ],
)
def test_the_answer_must_carry_the_link_back_untouched(reply: str, problem: Problem | None) -> None:
    sent = read_line(KO)

    assert check_reply(sent, reply, "en") == problem
    if problem == "links":
        assert "the number in a link" in describe_problem(problem, sent, reply, "en")


def test_a_link_to_a_table_is_translated_like_any_link() -> None:
    sent = read_line(HEAD + "[표 1](#b-t001)의 조건 {#b-p001}\n\n{#b-t001}\n| 가 |\n|---|\n| 1 |\n")

    assert check_reply(sent, "Conditions of [Table 1](#b-t001)", "en") is None and check_reply(sent, "Conditions of [Table 1](#b-b001)", "en") == "links"


def test_a_draft_gets_the_number_even_where_there_was_nothing_to_translate() -> None:
    drafted = draft_all(make_side("en", KO), make_side("ko", KO), {"[1.1](#b-b001)에 따라 3회 헹군다.": "Rinse 3 times as in [1.1](#b-b001).", "헹굼": "Rinse", "세척": "Wash"})

    assert "Rinse 3 times as in [1.1](#b-b001). {#b-p001 .ai-draft}\n" in drafted
    assert drafted.endswith("{#b-t001 .ai-draft}\n| [1.1](#b-b001) | Rinse |\n|---|---|\n| [1.1](#b-b001) | 1 |\n")


def test_a_draft_may_point_at_a_paragraph_that_is_not_there_yet() -> None:
    """en에는 아직 가리킨 조항이 없다 — 링크가 끊겨 보인다고 초안을 거절하면 앞에서부터 넣을 수 없다."""
    ko = make_side("ko", "# 목적 {#b-a001}\n\n[세척 단계](#b-b001)를 본다. {#b-p001}\n\n## 세척 {#b-b001}\n")
    en = make_side("en", "# Purpose {#b-a001}\n")
    targets = list_targets(en, ko, created_lang="ko", rules=RULES)

    first = plan_insert(en, ko, [Draft(targets["b-p001"], {0: "See [1.1](#b-b001)."})])
    second = plan_insert(first.side, ko, [Draft(targets["b-b001"], {0: "Rinse"})])

    assert first.inserted == ("b-p001",) and second.inserted == ("b-b001",)
    assert "See [1.1](#b-b001). {#b-p001 .ai-draft}" in second.side.parsed.source


def test_a_label_a_person_wrote_in_a_table_is_kept() -> None:
    mine = make_side("en", KO.replace("[세척 단계](#b-b001) | 1", "[the rinse](#b-b001) | 1"))

    drafted = draft_all(mine, make_side("ko", KO), {"[1.1](#b-b001)에 따라 3회 헹군다.": "Rinse 3 times as in [1.1](#b-b001).", "헹굼": "Rinse", "세척": "Wash"})

    assert "| [the rinse](#b-b001) | 1 |" in drafted


def test_a_discarded_draft_is_the_copy_again_label_and_all() -> None:
    ko = make_side("ko", "# 앞 {#b-n001}\n\n" + KO)
    en = make_side("en", KO.replace("[세척 단계](#b-b001)에 따라 3회 헹군다. {#b-p001}", "Rinse 3 times as in [1.1](#b-b001). {#b-p001 .ai-draft}"))

    side, kept = discard_drafts(en, ko, ["b-p001"])

    assert kept == [] and "[세척 단계](#b-b001)에 따라 3회 헹군다. {#b-p001}\n" in side.parsed.source


def test_drafting_through_the_api_leaves_the_right_number_in_the_source(client: TestClient, model: FakeModel) -> None:
    model.translate = lambda item: {"[2.1](#b-b001)에 따라 헹군다.": "Rinse as in [2.1](#b-b001)."}.get(item["text"], "Rinse")
    ko = "# 앞 장 {#b-n001}\n\n# 뒤 장 {#b-a001}\n\n## 세척 {#b-b001}\n\n[세척 단계](#b-b001)에 따라 헹군다. {#b-p001}\n"
    ids = make_revision(client, ko=ko, en="# Chapter {#b-a001}\n\n## Rinse {#b-b001}\n")

    assert post_draft(client, ids, ["b-p001"]).status_code == 200

    assert "Rinse as in [1.1](#b-b001). {#b-p001 .ai-draft}" in read_body(client, ids)  # 영어 쪽에는 앞 장이 없어 지금은 1.1이다
    assert 'data-ref="b-b001">1.1</a>' in get_pair_rows(client, ids)["b-p001"]["en"]["html"]
