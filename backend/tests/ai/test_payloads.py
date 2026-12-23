"""What goes to the model with the pieces (D76) — the field names are those of the prompt, the context is short and from the same document, and only confirmed pairs are shown as examples."""

import json
import re
from typing import get_args

import pytest

from app.ai.llm import load_prompt
from app.ai.payloads import MAX_CONTEXT_CHARS, MAX_EXAMPLES, Piece, build_context, build_translate_payload, draw_keys, read_sections
from app.ai.replies import read_items
from app.ai.segments import SegmentKind
from app.ai.targets import list_targets
from tests.ai.test_segments import RICH_KO
from tests.ai.test_targets import RULES
from tests.pairs import make_side

PROMPT = load_prompt("translate")


def build_payload(ko: str, en: str, *, is_retry: bool = False) -> dict:
    mine, other = make_side("en", en), make_side("ko", ko)
    sections = read_sections(other)
    targets = list_targets(mine, other, created_lang="ko", rules=RULES)
    pieces = [Piece(target.block_id, n, target.segments[n], sections[target.block_id]) for target in targets.values() for n in target.asked]
    keyed = dict(zip(draw_keys(len(pieces)), pieces, strict=True))
    return build_translate_payload(build_context(mine, other, doc_type="SOP", rules=RULES), keyed, is_retry=is_retry)


def test_the_prompt_names_exactly_the_fields_that_are_sent() -> None:
    listed = PROMPT.split("The data object has these fields:")[1].split("## How to answer")[0]
    payload = build_payload(RICH_KO, "# Purpose {#b-0001}\n", is_retry=True)

    names = {name for line in listed.splitlines() if line.startswith("- ") for name in re.findall(r"`(\w+)`", line.split(":")[0])}
    assert names == set(payload)
    items_line, problems_line = (next(line for line in listed.splitlines() if line.startswith(f"- `{name}`")) for name in ("items", "problems"))
    words = set(re.findall(r"`(\w+)`", items_line)) - {"items"}
    assert words == {*payload["items"][0], *get_args(SegmentKind)}  # the fields of an item, and every kind it can be
    assert set(re.findall(r"`(\w+)`", problems_line)) - {"problems"} == set(payload["problems"][0])
    assert {item["kind"] for item in payload["items"]} == set(get_args(SegmentKind))


def test_the_reply_example_of_the_prompt_is_read() -> None:
    example = json.loads(PROMPT.strip().splitlines()[-1])

    assert read_items(example, {"k47", "r08"}) == {"k47": "Purpose", "r08": "Wear :icon[goggles] safety goggles for at least 30 minutes."}


def test_a_title_without_a_number_is_named_by_its_words_alone() -> None:
    side = make_side("ko", "# 작업 지시 {#b-h001 .no-number}\n\n읽는다. {#b-p001}\n\n# 준비 {#b-h002}\n\n켠다. {#b-p002}\n")

    assert read_sections(side) == {"b-h001": "", "b-p001": "작업 지시", "b-h002": "", "b-p002": "1 준비"}


@pytest.mark.parametrize("name", ["translate", "check"])
def test_the_keys_of_the_examples_look_like_those_that_are_drawn(name: str) -> None:
    example = json.loads(load_prompt(name).strip().splitlines()[-1])

    assert all(re.fullmatch(r"[a-z]\d\d", item["key"]) for item in example["items"]) and "`n`" not in load_prompt(name)


def test_every_piece_gets_a_key_of_its_own_that_says_nothing_about_its_place() -> None:
    drawn = [draw_keys(40) for _ in range(20)]

    assert all(len(set(keys)) == 40 and all(re.fullmatch(r"[a-hj-km-np-z]\d\d", key) for key in keys) for keys in drawn)
    assert all(keys != sorted(keys) for keys in drawn) and len({tuple(keys) for keys in drawn}) == 20


def test_the_pieces_carry_their_kind_and_the_clause_they_sit_under() -> None:
    items = build_payload(RICH_KO, "")["items"]

    by_text = {item["text"]: (item["kind"], item["section"]) for item in items}
    assert by_text["안전"] == ("heading", "1 목적")  # a title sits under the title above it
    assert by_text["영점을 맞춘다."] == ("text", "1.1 안전") and by_text["혼합"] == ("cell", "1.1 안전")
    assert by_text["칭량실 배치도"] == ("caption", "1.1 안전") and by_text["아니오"] == ("label", "1.1 안전")
    assert "목적" not in by_text  # a chapter name of the template is not asked


def test_the_context_is_the_text_next_to_the_batch_and_short() -> None:
    ko = f"{'앞' * 500} {{#b-p001}}\n\n가운데 {{#b-p002}}\n\n{'뒤' * 500} {{#b-p003}}\n"
    en = "Before {#b-p001}\n\nAfter {#b-p003}\n"

    payload = build_payload(ko, en)

    assert (payload["from"], payload["to"], payload["doc_type"]) == ("ko", "en", "SOP")
    assert (payload["before"], payload["after"]) == ("앞" * MAX_CONTEXT_CHARS, "뒤" * MAX_CONTEXT_CHARS)
    assert [payload["items"][0]["text"], len(payload["items"])] == ["가운데", 1]
    alone = build_payload("하나뿐 {#b-p001}\n", "")
    assert (alone["before"], alone["after"], alone["examples"]) == ("", "", [])


def test_the_chapter_names_of_the_template_go_along_in_both_languages() -> None:
    terms = build_payload("글 {#b-p001}\n", "")["terms"]

    assert {"ko": "절차", "en": "Procedures"} in terms and len(terms) == len(RULES.sections)


def test_examples_are_confirmed_pairs_that_look_like_the_pieces() -> None:
    pairs = [
        ("저울의 영점을 확인한다.", "Check the zero of the scale."),
        ("저울의 수평을 확인한다.", "Check the level of the scale."),
        ("저울 위를 닦는다.", "Wipe the top of the scale."),
        ("저울의 전원을 켠다.", "Turn on the scale."),
        ("저울의 문을 닫는다.", "Close the door of the scale."),
        ("문서를 보관한다.", "Keep the document."),
        ("123", "123"),
    ]
    ko = "\n\n".join(f"{ko} {{#b-p{n:03d}}}" for n, (ko, _) in enumerate(pairs))
    en = "\n\n".join(f"{en} {{#b-p{n:03d}}}" for n, (_, en) in enumerate(pairs))
    ko += "\n\n저울의 영점을 다시 확인한다. {#b-d001}\n\n저울의 영점을 적는다. {#b-u001}\n\n저울의 영점을 맞추고 확인한다. {#b-x001}\n"
    en += "\n\nCheck the zero again. {#b-d001 .ai-draft}\n\n저울의 영점을 적는다. {#b-u001}\n"

    examples = build_payload(ko, en)["examples"]

    assert len(examples) == MAX_EXAMPLES and examples[0] == {"ko": "저울의 영점을 확인한다.", "en": "Check the zero of the scale."}
    shown = {example["en"] for example in examples}
    assert "Check the zero again." not in shown  # nobody has confirmed it yet
    assert "Keep the document." not in shown and "123" not in shown and "저울의 영점을 적는다." not in shown


def test_problems_come_only_with_the_second_question() -> None:
    assert "problems" not in build_payload("글 {#b-p001}\n", "")
    again = build_payload("글 {#b-p001}\n", "", is_retry=True)
    assert again["problems"] == [{"key": again["items"][0]["key"], "problem": "The earlier answer left this item out."}]
