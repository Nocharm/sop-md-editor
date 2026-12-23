"""Draft marks a save puts back (D73, D74) — an edit that parts an unconfirmed AI text from its marker is stored with the text marked again, also when the editor sends it
without its own marker keys; what a person wrote, moved or confirmed stays plain, and in random edits every word knows who wrote it."""

import itertools
import random
import time
from collections.abc import Iterator

import pytest

from app.dialect import DRAFT_MARK, BlockRef, ParsedDocument, apply_edits, draft_marks, parse_document
from app.documents.service import _mark_blocks
from tests.documents.draft_edits import REGENERATE, build_case, load_cases, number_new_ids

AI = "Weigh the material within ±0.5%. {#b-aaaa .ai-draft}\n"
HUMAN = "Human text. {#b-bbbb}\n"
ROWS = "| Item | Limit |\n|---|---|\n| Weight | 5 kg |\n"
TABLE = "{#b-tttt .ai-draft}\n" + ROWS
FLOW = '```mermaid\nflowchart TD\n    n1["Weigh"] --> n2["Record"]\n```\n'

# what the review of the mark found (stored before, sent by an editor without marker keys, stored after) — each of these used to end with the AI text unmarked
LOSING_EDITS = {
    "Backspace behind the text took the marker": (AI + "\n" + HUMAN, "Weigh the material within ±0.5%. \n\n" + HUMAN, "Weigh the material within ±0.5%. {#b-new1 .ai-draft}\n\n" + HUMAN),
    "words added, then Enter and a new paragraph in front of the marker": (
        AI + "\n" + HUMAN,
        "Weigh the material within ±0.5%. Record it.\n\nMy own paragraph.{#b-aaaa .ai-draft}\n\n" + HUMAN,
        "Weigh the material within ±0.5%. Record it. {#b-new1 .ai-draft}\n\nMy own paragraph.{#b-aaaa .ai-draft}\n\n" + HUMAN,
    ),
    "the same in a list": (
        "1. Weigh the material. {#b-aaaa .ai-draft}\n2. Close the lid. {#b-bbbb}\n",
        "1. Weigh the material. Record it.\n2. Tell the supervisor. {#b-aaaa .ai-draft}\n3. Close the lid. {#b-bbbb}\n",
        "1. Weigh the material. Record it. {#b-new1 .ai-draft}\n2. Tell the supervisor. {#b-aaaa .ai-draft}\n3. Close the lid. {#b-bbbb}\n",
    ),
    "a split in the middle": (
        "Weigh the material. Record the weight. {#b-aaaa .ai-draft}\n",
        "Weigh the material. \n\nRecord the weight. {#b-aaaa .ai-draft}\n",
        "Weigh the material. {#b-new1 .ai-draft}\n\nRecord the weight. {#b-aaaa .ai-draft}\n",
    ),
    "a blank line between the marker line and its table": (TABLE, "{#b-tttt .ai-draft}\n\n" + ROWS, "\n{#b-new1 .ai-draft}\n" + ROWS),
    "a caption between the marker line and its table": (TABLE, "{#b-tttt .ai-draft}\nTable 1. Limits\n" + ROWS, "\nTable 1. Limits {#b-new1}\n{#b-new2 .ai-draft}\n" + ROWS),
    "a caption on the marker line itself": (TABLE, "{#b-tttt .ai-draft}Table 1. Limits\n" + ROWS, "Table 1. Limits {#b-new1 .ai-draft}\n{#b-new2 .ai-draft}\n" + ROWS),
    "the insert toolbar on the marker line": (TABLE, "{#b-tttt .ai-draft}\n\n## \n\n" + ROWS, "\n## {#b-new1}\n\n{#b-new2 .ai-draft}\n" + ROWS),
    "Backspace at the start of the table": (HUMAN + "\n" + TABLE, HUMAN + "\n{#b-tttt .ai-draft}" + ROWS, HUMAN + "\n" + TABLE),
    "Backspace at the start of a flowchart": (
        "{#b-ffff .ai-draft}\n" + FLOW + "\n" + AI,
        "{#b-ffff .ai-draft}" + FLOW + "\n" + AI,
        "{#b-ffff .ai-draft}\n" + FLOW + "\n" + AI,
    ),
    "two paragraphs joined by deleting what was between them": (AI + "\n" + HUMAN, "Weigh the material within ±0.5%. " + HUMAN, "Weigh the material within ±0.5%. Human text. {#b-bbbb .ai-draft}\n"),
    "a saved join undone": (
        "Weigh the material within ±0.5%.Human text. {#b-bbbb .ai-draft}\n",
        "Weigh the material within ±0.5%.\n\nHuman text. {#b-bbbb .ai-draft}\n",
        "Weigh the material within ±0.5%. {#b-new1 .ai-draft}\n\nHuman text. {#b-bbbb .ai-draft}\n",  # the person's half keeps the mark of the join — one confirm too many, not one too few
    ),
    "a list started on the next line, saved before its first word": (
        "Weigh the material. {#b-aaaa .ai-draft}\n",
        "Weigh the material. {#b-aaaa .ai-draft}\n1. \n",  # an empty item cannot interrupt a paragraph: the number reads as its last line until the save puts a marker there
        "Weigh the material. {#b-new2 .ai-draft}\n1. {#b-new1 .ai-draft}\n",
    ),
    "the text alone wrapped in a box": (AI, "::: note\nWeigh the material within ±0.5%.\n:::\n {#b-aaaa .ai-draft}\n", "::: note\nWeigh the material within ±0.5%. {#b-new1 .ai-draft}\n:::\n"),
    "a table pasted in front of the marker": (
        AI,
        "Weigh the material within ±0.5%.\n\n| x | y |\n| --- | --- |\n| 1 | 2 |\n\n {#b-aaaa .ai-draft}\n",
        "Weigh the material within ±0.5%. {#b-new1 .ai-draft}\n\n{#b-new2}\n| x | y |\n| --- | --- |\n| 1 | 2 |\n\n",
    ),
    "the text alone cut into another paragraph": (HUMAN + "\n" + AI, "Human text. Weigh the material within ±0.5%. {#b-bbbb}\n\n {#b-aaaa .ai-draft}\n", "Human text. Weigh the material within ±0.5%. {#b-bbbb .ai-draft}\n\n"),
    "the marker of a one-word heading": ("## Safety {#b-aaaa .ai-draft}\n\n" + HUMAN, "## Safety\n\n" + HUMAN, "## Safety {#b-new1 .ai-draft}\n\n" + HUMAN),
    "the text reworded while it lost its marker": (AI, "Weigh the raw material to within ±0.5%.\n", "Weigh the raw material to within ±0.5%. {#b-new1 .ai-draft}\n"),
    "a sentence copied out of a draft that stays": (
        "Open the lid. Record the weight in the log. {#b-aaaa .ai-draft}\n",
        "Record the weight in the log.\n\nOpen the lid. Record the weight in the log. {#b-aaaa .ai-draft}\n",
        "Record the weight in the log. {#b-new1 .ai-draft}\n\nOpen the lid. Record the weight in the log. {#b-aaaa .ai-draft}\n",
    ),
}

# (stored before, sent) — stored as sent but for new plain markers
PLAIN_EDITS = {
    "confirmed": (AI + "\n" + HUMAN, AI.replace(DRAFT_MARK, "") + "\n" + HUMAN),
    "confirmed and reworded at once": (AI, "Weigh the powder within ±0.5% twice. {#b-aaaa}\n"),
    "one of two drafts with the same text confirmed": (AI + "\n" + AI.replace("aaaa", "cccc"), AI.replace(DRAFT_MARK, "") + "\n" + AI.replace("aaaa", "cccc")),
    "a table confirmed": (TABLE, TABLE.replace(DRAFT_MARK, "")),
    "a table confirmed and given other widths at once": (TABLE, TABLE.replace(DRAFT_MARK, "").replace("|---|---|", "|----|----------------|")),
    "a draft table given other widths": (TABLE, TABLE.replace("|---|---|", "|----|----------------|")),
    "deleted with its marker": (AI + "\n" + HUMAN, HUMAN),
    "deleted and something else written": (AI + "\n" + HUMAN, "Clean the balance after use.\n\n" + HUMAN),
    "deleted and a paragraph written that starts alike": (
        "Weigh the raw material within ±0.5% of the target and record the weight in the batch log. {#b-aaaa .ai-draft}\n",
        "Weigh the raw material on the big scale.\n",
    ),
    "a heading deleted and another written in its place": ("## Safety {#b-aaaa .ai-draft}\n\n" + HUMAN, "## Scope\n\n" + HUMAN),
    "a person's paragraph written next to a draft": (AI, AI + "\nThe supervisor signs the material log.\n"),
    "four words of a draft used in a person's paragraph": (AI, AI + "\nWeigh the material within ten minutes of opening it.\n"),
    "a person's usual words in one more paragraph, a draft uses them too": (
        "Record the weight of the material in the log. {#b-bbbb}\n\nRecord the weight of the material in the batch book. {#b-aaaa .ai-draft}\n",
        "Record the weight of the material in the log. {#b-bbbb}\n\nRecord the weight of the material in the batch book. {#b-aaaa .ai-draft}\n\nRecord the weight of the material once more after drying.\n",
    ),
    "a person's paragraph moved without its marker": (HUMAN + "\nMix it well. {#b-cccc}\n\n" + AI, "Mix it well. {#b-cccc}\n\n" + AI + "\nHuman text.\n"),
    "the same while a draft much like it was deleted": (
        "Weigh the material and record the weight. {#b-bbbb}\n\nWeigh the material and record the weight twice. {#b-aaaa .ai-draft}\n\nMix it well. {#b-cccc}\n",
        "Mix it well. {#b-cccc}\n\nWeigh the material and record the weight.\n",
    ),
    "a person's paragraph stuck to a draft table": (TABLE + "\n" + HUMAN, TABLE + HUMAN),
    "headings numbered again": (
        "## Safety {#b-aaaa .ai-draft}\n\n## Cleaning {#b-bbbb}\n\n## Records {#b-cccc}\n",
        "## Safety {#b-aaaa .ai-draft}\n\n## Records {#b-cccc}\n\n## Cleaning\n",
    ),
    "a flowchart drawn next to a draft one": ("{#b-ffff .ai-draft}\n" + FLOW, "{#b-ffff .ai-draft}\n" + FLOW + "\n" + FLOW.replace("Weigh", "Open").replace("Record", "Close")),
}


@pytest.fixture(autouse=True)
def numbered_ids() -> Iterator[None]:
    """New markers are b-new1, b-new2 … in the order they are drawn."""
    with number_new_ids():
        yield


def save(typed: str, previous: str) -> str:
    """What the save stores for the typed text — its edits, laid on the text that was sent, must give that same text."""
    _, edits, stored = _mark_blocks(typed, previous)
    assert apply_edits(typed, edits) == stored
    return stored


def read_drafts(source: str) -> list[str | None]:
    return [block.id for block in parse_document(source).blocks if block.is_draft]


def test_draft_edit_cases_match_the_code() -> None:
    cases = load_cases()

    for case in cases:
        assert build_case(case["name"], case["start"], [step["typed"] for step in case["saves"]]) == case, f"{case['name']}: the save answers differently — {REGENERATE}"
    assert len({case["name"] for case in cases}) == len(cases)


@pytest.mark.parametrize("previous, typed, stored", LOSING_EDITS.values(), ids=LOSING_EDITS.keys())
def test_a_draft_parted_from_its_marker_is_stored_marked(previous: str, typed: str, stored: str) -> None:
    assert save(typed, previous) == stored
    assert _mark_blocks(stored, stored)[1] == []  # one save is enough


@pytest.mark.parametrize("previous, typed", PLAIN_EDITS.values(), ids=PLAIN_EDITS.keys())
def test_what_a_person_wrote_or_confirmed_stays_plain(previous: str, typed: str) -> None:
    stored = save(typed, previous)

    assert read_drafts(stored) == read_drafts(typed)
    assert stored.count(DRAFT_MARK) == typed.count(DRAFT_MARK) and _mark_blocks(stored, stored)[1] == []


def test_a_confirm_covers_the_words_of_its_own_block_only() -> None:
    before = "Weigh the material. Record the weight. {#b-aaaa .ai-draft}\n"

    stored = save("Weigh the material.\n\nRecord the weight. {#b-aaaa}\n", before)  # split, and the half that still had the marker confirmed before the save

    assert stored == "Weigh the material. {#b-new1 .ai-draft}\n\nRecord the weight. {#b-aaaa}\n"


def test_a_draft_stuck_under_a_persons_table_is_told_from_the_rows_of_the_table() -> None:
    table, text = "{#b-tttt}\n" + ROWS, "Open the lid. Record the weight. {#b-aaaa .ai-draft}\n"
    stuck = table + text  # without the blank line between them it reads as one more row

    assert save(stuck, table + "\n" + text) == stuck
    assert save(table + "\n" + text, stuck) == table + "\n" + text  # apart again: the table was never a draft
    assert save(stuck.replace(DRAFT_MARK, ""), stuck) == stuck.replace(DRAFT_MARK, "")  # confirmed where it is
    half = table + "Open the lid.\n\nRecord the weight. {#b-aaaa .ai-draft}\n"
    assert save(half, stuck) == half.replace("{#b-tttt}", "{#b-tttt .ai-draft}")  # taking half of it away with the marker confirms nothing


def test_a_draft_put_at_the_end_of_a_persons_paragraph_that_lost_its_own_marker_is_found() -> None:
    long = "The operator cleans the scale with a dry cloth before every use and signs the cleaning log at the end of the shift."

    rest = "Record the weight in the batch log and tell the supervisor about any difference."

    stored = save(f"{long} Weigh the raw material twice.\n\n{rest} {{#b-bbbb}}\n", f"{long} {{#b-bbbb}}\n\nWeigh the raw material twice. {rest} {{#b-aaaa .ai-draft}}\n")

    assert stored == f"{long} Weigh the raw material twice. {{#b-new1 .ai-draft}}\n\n{rest} {{#b-bbbb .ai-draft}}\n"


def test_a_draft_in_pieces_is_marked_in_every_piece_and_its_empty_marker_goes() -> None:
    before = "Open the lid slowly. Weigh the material twice. Record the weight in the log. {#b-aaaa .ai-draft}\n\n" + HUMAN

    stored = save("Open the lid slowly.\n\nHuman text. Record the weight in the log. {#b-bbbb}\n\n- Weigh the material twice.\n\n{#b-aaaa .ai-draft}\n", before)

    assert read_drafts(stored) == ["b-new1", "b-bbbb", "b-new2"]
    assert "b-aaaa" not in stored


def test_what_is_left_of_a_mostly_deleted_draft_is_still_a_draft() -> None:
    before = "Open the lid slowly. Weigh the material twice. Record the weight in the log and tell the supervisor. {#b-aaaa .ai-draft}\n"

    assert save("Open the lid slowly.\n", before) == "Open the lid slowly. {#b-new1 .ai-draft}\n"
    assert save("The lid is closed.\n", before) == "The lid is closed. {#b-new2}\n"  # shares two words and no more


def make_word(writer: str, number: int) -> str:
    """A word nobody else writes — letters only, since numbers are not read as words."""
    letters = "".join(chr(97 + number // 26**place % 26) for place in (3, 2, 1, 0))
    return writer + writer + letters


ONE_WORD = ["Safety"] * 2_000
WORDS = [make_word("w", number) for number in range(2_000)]
TEMPLATE = [f"Record the weight of {word} in the batch log and tell the supervisor." for word in WORDS]  # every block has the same pairs of words but two
SENTENCE = ["Record the weight of the material in the batch log and tell the supervisor."] * 2_000


def build_mixed_texts(chars: int) -> list[str]:
    """One-word paragraphs and paragraphs of the template in turn, at least `chars` characters with their markers."""
    texts = [text for pair in zip(WORDS, TEMPLATE, strict=True) for text in pair]
    while (size := sum(len(text) + 24 for text in texts)) < chars:
        texts += [f"{WORDS[number % 2_000]} {make_word('v', number)} {TEMPLATE[number % 2_000]}" for number in range(min(2_000, (chars - size) // 100 + 1))]
    return texts


def build_half_drafts(texts: list[str]) -> str:
    """Every second paragraph is a draft."""
    return "\n\n".join(f"{text} {{#b-{number:05d}{'' if number % 2 else DRAFT_MARK}}}" for number, text in enumerate(texts)) + "\n"


def time_save(typed: str, previous: str) -> tuple[float, str]:
    """The faster of two saves, in seconds, and what it stores."""
    times = []
    for _ in range(2):
        started = time.perf_counter()
        _, _, stored = _mark_blocks(typed, previous)
        times.append(time.perf_counter() - started)
    return min(times), stored


@pytest.mark.parametrize("texts", [ONE_WORD, WORDS, TEMPLATE, SENTENCE, build_mixed_texts(500_000)], ids=["one word", "one word each", "a template", "one sentence", "500,000 characters of both"])
def test_the_worst_paste_takes_about_as_long_as_a_usual_save(texts: list[str]) -> None:
    """The save runs in the only worker — work that grows with drafts times blocks would let one long source stop everybody (it took up to eleven seconds here)."""
    before = build_half_drafts(texts)
    usual, _ = time_save(before + "\nA person typed one more paragraph.\n", before)

    gone, stored = time_save("\n\n".join(texts) + "\n", before)  # pasted over itself from a place that shows no markers
    other, _ = time_save("\n\n".join(text.replace("Record", "Write").replace("tell", "ask") for text in texts) + "\n", before)

    assert max(gone, other) < 2 * usual + 0.2, (usual, gone, other)
    drafts = {text for number, text in enumerate(texts) if number % 2 == 0}
    blocks = parse_document(stored)
    assert all(block.is_draft for block in blocks.blocks if blocks.lines[block.line_start].partition(" {#")[0] in drafts)


def test_words_that_are_everywhere_do_not_hide_a_draft_and_do_not_make_one() -> None:
    """A phrase in many new blocks cannot tell which draft it came from. A new text made of such phrases is a draft, a person's own words between them are not."""
    phrases = ["Not applicable here."] * 12 + ["Record the weight of the material in the log."] * 12
    before = "\n\n".join(f"{text} {{#b-{number:04d} .ai-draft}}" for number, text in enumerate(phrases)) + "\n"
    writer = Writer(random.Random(1))
    own = [f"{writer.write('h', 1)} the {writer.write('h', 1)} of the {writer.write('h', 2)} and in the {writer.write('h', 2)}." for _ in range(40)]

    assert all(block.is_draft for block in parse_document(save("\n\n".join(phrases) + "\n", before)).blocks)
    assert read_drafts(save("\n\n".join(own) + "\n", before)) == []


def test_drafts_replaced_by_a_long_text_of_a_person_leave_no_mark() -> None:
    writer = Writer(random.Random(2))

    def write_sentences(by: str) -> list[str]:
        return [f"{writer.write(by, 1)} the {writer.write(by, 1)} of the {writer.write(by, 2)} and in the {writer.write(by, 2)}." for _ in range(1_500)]

    before = "\n\n".join(f"{text} {{#b-{number:04d} .ai-draft}}" for number, text in enumerate(write_sentences("q"))) + "\n"

    assert read_drafts(save("\n\n".join(write_sentences("h")) + "\n", before)) == []  # all pairs of the two texts are too many to compare, and need not be


def test_a_save_that_would_compare_too_much_takes_every_new_block_for_a_draft(monkeypatch: pytest.MonkeyPatch) -> None:
    before = "Open the lid slowly. {#b-aaaa .ai-draft}\n\nWeigh the material twice. {#b-cccc .ai-draft}\n\n" + HUMAN + "\nMix it well. {#b-dddd}\n"
    typed = "Open the lid slowly.\n\nWeigh the material twice.\n\nMix it well.\n\nThe supervisor signs the log.\n\n" + HUMAN
    assert len(read_drafts(save(typed, before))) == 2
    monkeypatch.setattr(draft_marks, "MAX_COMPARISONS", 1)

    stored = save(typed, before)

    parsed = parse_document(stored)
    assert [parsed.lines[block.line_start].partition(" {#")[0] for block in parsed.blocks if not block.is_draft] == ["Mix it well.", "Human text."]  # what the person had before stays plain
    confirmed = stored.replace(DRAFT_MARK, "")
    assert save(confirmed, stored) == confirmed  # and one confirm frees the rest


class Writer:
    """Hands out words written once — "qq…" by the AI and "hh…" by a person — so the words of a block tell who wrote it."""

    def __init__(self, rng: random.Random) -> None:
        self.rng, self.numbers = rng, itertools.count()

    def write(self, writer: str, count: int) -> str:
        return " ".join(make_word(writer, next(self.numbers)) for _ in range(count))

    def write_block(self, number: int) -> str:
        writer = self.rng.choice("qh")
        marker = f"{{#b-{number:04d}{DRAFT_MARK if writer == 'q' else ''}}}"
        shape = self.rng.choice(("text", "text", "list", "heading", "table"))
        if shape == "table":
            return f"{marker}\n| {self.write(writer, 2)} | {self.write(writer, 1)} |\n|---|---|\n| {self.write(writer, 2)} | {self.write(writer, 2)} |"
        head = {"text": "", "list": "1. ", "heading": "## "}[shape]
        return f"{head}{self.write(writer, self.rng.randint(4, 12))}. {marker}"


def edit_as_an_older_editor(writer: Writer, source: str) -> str:
    """One edit that parts texts from their markers, or a person's own writing."""
    rng = writer.rng
    parsed = parse_document(source)
    block = rng.choice(parsed.blocks)
    start, end = find_text(parsed, block)
    middle = rng.choice([at for at in range(start, end) if source[at] == " "] or [end])
    match rng.choice(("split", "split", "unmark", "cut", "copy", "join", "write", "type", "box")):
        case "split":
            return source[:middle] + "\n\n" + source[middle:].lstrip(" ")
        case "unmark" if block.marker is not None:
            return source[: block.marker[0]] + source[block.marker[1] :]
        case "cut":
            other = find_text(parsed, rng.choice(parsed.blocks))[1]
            piece = " " + source[start:end]
            return source[:start] + source[end:other] + piece + source[other:] if other >= end else source[:other] + piece + source[other:start] + source[end:]
        case "copy" if len(read_writers(source[start:end])) >= 5:  # fewer words than that are not told from a person using the same ones
            return source.rstrip("\n") + "\n\n" + source[start:end] + "\n"
        case "join" if block.line_end + 1 < len(parsed.lines):
            return source[:end] + " " + source[parsed.line_starts[block.line_end + 1] :]
        case "write":
            return source.rstrip("\n") + "\n\n" + writer.write("h", rng.randint(4, 12)) + ".\n"
        case "box":
            return source[:start] + "\n\n::: note\n" + source[start:end] + "\n:::\n" + source[end:]
    return source[:middle] + " " + writer.write("h", 2) + source[middle:]


def read_writers(text: str) -> list[str]:
    """Every written word in the text."""
    return [word for word in text.replace(".", " ").split() if word.startswith(("qq", "hh"))]


def find_text(parsed: ParsedDocument, block: BlockRef) -> tuple[int, int]:
    """Where the block's own words stand — without the list or heading sign in front and the marker behind."""
    start = parsed.line_starts[block.line_start]
    end = parsed.line_starts[block.line_end - 1] + len(parsed.lines[block.line_end - 1])
    if block.kind in ("table", "fence"):
        return start, end
    inside = [at for at in range(start, block.marker[0] if block.marker else end) if parsed.source[at : at + 2] in ("qq", "hh")]
    return (inside[0] if inside else end), (block.marker[0] if block.marker else end)


@pytest.mark.parametrize("seed", range(5))
def test_random_edits_leave_no_ai_words_unmarked_and_mark_no_person_alone(seed: int) -> None:
    writer = Writer(random.Random(seed))
    for _ in range(12):
        source = save("\n\n".join(writer.write_block(number) for number in range(writer.rng.randint(2, 7))) + "\n", "")
        joined: set[str] = set()  # a person's words that once stood in a draft block — joined with an AI text, or typed in front of its marker
        for _ in range(12):
            typed = edit_as_an_older_editor(writer, source)
            stored = save(typed, source)
            marked, drafts = parse_document(stored), read_drafts(typed)
            for block in marked.blocks:
                words = read_writers("\n".join(marked.lines[block.line_start : block.line_end]))
                by_ai, by_hand = [word for word in words if word.startswith("qq")], [word for word in words if word.startswith("hh")]
                if block.is_draft:
                    assert by_ai or block.id in drafts or joined.intersection(by_hand) or not by_hand, (source, typed, stored)
                    joined.update(by_hand)
                else:
                    assert len(by_ai) < 3, (source, typed, stored)
            source = stored
