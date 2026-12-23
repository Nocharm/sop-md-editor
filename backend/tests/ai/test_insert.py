"""Putting drafts into the source (D77) — only the words change: tables keep their shape and merges, flowcharts their box ids and arrows, lists and boxes their nesting. The whole source is read
again and a block that breaks anything else is left out. And the way back: a discarded draft is the copy again (D74)."""

import random
import re

import pytest

from app.ai import insert
from app.ai.insert import Draft, InsertPlan, discard_drafts, plan_insert
from app.ai.replies import SOFT_PROBLEMS, check_reply, clean_reply
from app.ai.targets import DraftTarget, list_targets
from app.dialect import TextEdit, build_doc_tree, check_dialect, parse_document
from app.dialect.flowchart.view import read_flowchart_text
from app.dialect.numbers import StepNumbers
from app.pairs import MissingBlock, PairSide, build_pair_side, check, check_pairs
from tests.ai import pretend
from tests.ai.test_segments import RICH_KO
from tests.ai.test_targets import RULES
from tests.pairs import FRONT_EN, make_side
from tests.synthetic import MARKUP_PIECES, build_flowchart_source, build_random_source, mark_blocks

HALF = RICH_KO.replace("   - 습도는 60% 이하 {#b-0008}\n", "").replace("전원을 끄지 않는다. {#b-0011}\n\n", "")


def find_targets(mine: PairSide, other: PairSide) -> dict[str, DraftTarget]:
    return list_targets(mine, other, created_lang=other.lang, rules=RULES)


def translate(target: DraftTarget, reply: str | None = None) -> Draft:
    texts = {number: pretend(target.segments[number].text) if reply is None else reply for number in target.asked}
    return Draft(target, texts, is_ai=bool(target.asked))


def insert_all(mine: PairSide, other: PairSide) -> InsertPlan:
    return plan_insert(mine, other, [translate(target) for target in find_targets(mine, other).values()])


def list_blocking(side: PairSide, other: PairSide) -> list[tuple[str, str | None]]:
    return [(issue.code, issue.block_id) for issue in check_pairs(side, other) if issue.severity == "block"]


# --- 세 시작 ----------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("start", [RICH_KO, "", HALF], ids=["copy", "empty", "half"])
def test_a_rich_document_is_drafted_whole_from_a_copy_an_empty_source_and_a_half_one(start: str) -> None:
    mine, other = make_side("en", start), make_side("ko", RICH_KO)

    plan = insert_all(mine, other)

    assert plan.refused == () and set(plan.inserted) == set(other.blocks)
    assert list(plan.side.blocks) == list(other.blocks)  # the order of the other language
    assert list_blocking(plan.side, other) == []
    assert {issue.code for issue in check_dialect(plan.side.parsed) if issue.severity == "block"} == {"ai_draft"}
    assert not re.search("[가-힣]", plan.side.parsed.source.removeprefix(FRONT_EN))
    marked = {block_id for block_id, block in plan.side.blocks.items() if block.ref.is_draft}
    assert marked == set(other.blocks) - {"b-0001"}  # the chapter name is the template's, nobody has to confirm it
    assert "# Purpose {#b-0001}\n" in plan.side.parsed.source


def test_drafts_bring_the_box_they_are_in_and_share_it_even_when_one_of_them_is_refused() -> None:
    step = "1. 저울을 켠다. {#b-0001}\n"
    box = "\n   ::: why\n   안정되는 데 시간이 걸린다. {#b-0002}\n\n   전원을 끄지 않는다. {#b-0003}\n   :::\n"
    mine, other = make_side("en", "1. Turn on the scale. {#b-0001}\n\n2. Weigh. {#b-0004}\n"), make_side("ko", step + box + "\n2. 칭량한다. {#b-0004}\n")
    targets = find_targets(mine, other)

    both = plan_insert(mine, other, [translate(targets["b-0002"]), translate(targets["b-0003"])])
    one = plan_insert(mine, other, [translate(targets["b-0002"]), translate(targets["b-0003"], "[word](https://word.example)")])  # a link the other language does not have
    later = plan_insert(one.side, other, [translate(find_targets(one.side, other)["b-0003"])])

    drafted = "\n   ::: why\n   word word word word. {#b-0002 .ai-draft}\n\n   word word word. {#b-0003 .ai-draft}\n   :::\n"
    assert both.refused == () and drafted in both.side.parsed.source and list_blocking(both.side, other) == []
    assert both.side.parsed.source.count(":::") == 2
    assert (one.inserted, one.refused) == (("b-0002",), ("b-0003",)) and one.side.parsed.source.count(":::") == 2
    assert later.side.parsed.source.count(":::") == 2 and list_blocking(later.side, other) == []  # the paragraph that comes later goes into the same box


def test_only_the_words_of_a_copy_change() -> None:
    mine, other = make_side("en", RICH_KO), make_side("ko", RICH_KO)

    source = insert_all(mine, other).side.parsed.source.removeprefix(FRONT_EN)

    def strip_words(text: str) -> str:
        return re.sub(r"[가-힣]+|word|minutes| ", "", text.replace(" .ai-draft", "").replace("Purpose", ""))

    assert strip_words(source) == strip_words(RICH_KO.replace("\n   둘째 줄은", "").replace("\n> 두 줄째", ""))
    assert "| ^^ | 20 minutes || word word<br>word |" in source and "| word | 3word | mg | N/A |" in source and "word\\|word" in source
    assert "|:---|---:|---|---|" in source
    assert "\n   ::: why\n   word word word word word. {#b-0006 .ai-draft}\n   :::\n" in source
    assert "\n1. word word. word word word word. {#b-0004 .ai-draft}\n2. word word. {#b-0005 .ai-draft}\n" in source
    assert "\n> word word word word. word word {#b-0009 .ai-draft}\n" in source


def test_a_table_keeps_its_grid_and_merges() -> None:
    mine, other = make_side("en", RICH_KO), make_side("ko", RICH_KO)

    drafted = insert_all(mine, other).side

    assert drafted.blocks["b-0012"].table == other.blocks["b-0012"].table
    [grid] = [token.meta["grid"] for token in drafted.parsed.tokens if token.type == "table_open"]
    assert [[(cell.text, cell.colspan, cell.rowspan) for cell in row if not cell.covered] for row in grid.rows][2] == [("20 minutes", 2, 1), ("word word\nword", 1, 1)]


@pytest.mark.parametrize("ending", ["\\", "\\\\"])
def test_a_text_that_ends_with_a_backslash_does_not_glue_two_cells_together(ending: str) -> None:
    ko = "{#b-t001}\n|저장 폴더|비고|\n|---|---|\n|폴더|끝|\n"
    mine, other = make_side("en", ko), make_side("ko", ko)
    [target] = find_targets(mine, other).values()

    plan = plan_insert(mine, other, [Draft(target, {0: "Folder", 1: "Note", 2: "C:\\data" + ending, 3: "End"})])

    assert plan.inserted == ("b-t001",) and plan.side.blocks["b-t001"].table == other.blocks["b-t001"].table
    assert plan.side.blocks["b-t001"].plain.split("\t")[-1] == "End"


def test_a_link_by_name_goes_in_only_where_the_name_is_defined() -> None:
    ko = "[기준서][std]를 본다. {#b-p001}\n\n저울을 켠다. {#b-p002}\n"
    other = make_side("ko", ko + "\n[std]: https://a.b/ko\n")

    without = plan_insert(make_side("en", ""), other, [translate(target) for target in find_targets(make_side("en", ""), other).values()])
    own = make_side("en", ko + "\n[std]: https://a.b/en\n")  # the English edition of the same standard
    within = plan_insert(own, other, [translate(target) for target in find_targets(own, other).values()])

    assert (without.inserted, without.refused) == (("b-p002",), ("b-p001",))  # it would stand there as plain letters
    assert within.inserted == ("b-p001", "b-p002") and within.side.blocks["b-p001"].links == ("https://a.b/en",)


FILLER = "".join(f"| %s {n} | %s | %s |\n" for n in range(1, 6))


@pytest.mark.parametrize(
    ("lang", "theirs", "ours", "expected", "filler"),
    [
        (
            "en",
            "| 원료 | 해당 없음 |  |\n| 용량 | 5 리터 | 매일 확인한다 |\n| 시간 | 3 시간 | HPLC |\n| 표시창 | 예 | 확인한다 |\n| 온도 | 15 | 25 |\n| 세척 | 없음 | 10 mg |\n",
            "| Material | N/A | See note 1 |\n| Volume | 5 L | Check 매일 before use |\n| Time | 3 h | HPLC system |\n| Display | Y | 확인했다 |\n| Temp. | 15 °C (59 °F) | 30 |\n| 세척 | 없음 |  |\n",
            "| Material | N/A | See note 1 |\n| Volume | 5 L | Check 매일 before use |\n| Time | 3 h | HPLC system |\n| Display | Y | [new] |\n| Temp. | 15 °C (59 °F) | 30 |\n| [new] | [new] | 10 mg |\n",
            FILLER % (("단계", "적합", "사용한 뒤에 정제수로 세척하고 건조한 다음 기록서에 기록한다") * 5),
        ),
        (
            "ko",
            "| MTX | Not applicable | 1 |\n| V-101 | 5 liters | PP or PE |\n| tR | 3 hours | HPLC system |\n| LCD | Yes | Check it |\n| pH | 15 | 25 |\n| Cleaning | None of it | 10 mg |\n",
            "| MTX-1 | N/A | - |\n| V-102 | 5 L | PP/PE |\n| tR, k' | 3 h | HPLC |\n| LCD 2 | Y | Check them |\n| pH 7 | 15 °C (59 °F) | 30 |\n| Cleaning | None of it |  |\n",
            "| MTX-1 | N/A | - |\n| V-102 | 5 L | PP/PE |\n| tR, k' | 3 h | HPLC |\n| LCD 2 | Y | [new] |\n| pH 7 | 15 °C (59 °F) | 30 |\n| [new] | [new] | 10 mg |\n",
            FILLER % (("Step", "Passed all", "Wash it with purified water, dry it and write that down in the record") * 5),
        ),
    ],
    ids=["into-english", "into-korean"],
)
def test_no_cell_a_person_wrote_is_replaced_or_emptied(lang: str, theirs: str, ours: str, expected: str, filler: str) -> None:
    """The Korean table has no Hangul yet — with one syllable in it the whole table counts as someone's (find_untranslated)."""
    head = "{#b-t001}\n| A | B | C |\n|---|---|---|\n"
    mine, other = make_side(lang, head + ours + filler), make_side("ko" if lang == "en" else "en", head + theirs + filler)
    [target] = find_targets(mine, other).values()

    plan = plan_insert(mine, other, [translate(target, "[new]")])

    assert plan.inserted == ("b-t001",) and f"|---|---|---|\n{expected}|" in plan.side.parsed.source


@pytest.mark.parametrize("seed", range(3))
def test_random_tables_only_change_where_the_rule_allows_it(seed: int) -> None:
    rng = random.Random(seed)
    pool = ["", "10", "15 °C", "N/A", "-", "Check it", "Check 매일", "매일 확인", "해당 없음", "5 리터", "5 L", "HPLC", "HPLC로 확인", "예", "Y", "**매일** 확인", ":icon[goggles] 매일"]
    changed = 0
    for _ in range(120):
        rows = [[(rng.choice(pool), rng.choice(pool)) for _ in range(3)] for _ in range(4)]
        rows = [[(theirs, theirs if rng.random() < 0.3 else ours) for ours, theirs in row] for row in rows]
        texts = ["{#b-t001}\n" + "\n".join(["| 가 | 나 | 다 |\n|---|---|---|", *("| " + " | ".join(cell[side] for cell in row) + " |" for row in rows)]) + "\n" for side in (0, 1)]
        other, mine = make_side("ko", texts[0]), make_side("en", texts[1])
        plan = plan_insert(mine, other, [translate(target, "new") for target in find_targets(mine, other).values()])
        after = [[cell.strip() for cell in line.strip("|").split("|")] for line in plan.side.parsed.source.split("{#b-t001")[1].split("\n")[3:7]]
        for row, new_row in zip(rows, after, strict=True):
            for (theirs, ours), new in zip(row, new_row, strict=True):
                may_change = not ours or ours == theirs or (re.search("[가-힣]", ours) and not re.search("[A-Za-z]", ours.replace(":icon[goggles]", "")))
                assert may_change or new == ours, (theirs, ours, new)
                changed += new != ours
    assert changed > 200


def test_a_flowchart_keeps_its_box_ids_arrows_and_places() -> None:
    mine, other = make_side("en", RICH_KO), make_side("ko", RICH_KO)

    drafted, original = (side.blocks["b-0015"].chart for side in (insert_all(mine, other).side, other))

    assert drafted is not None and original is not None
    assert [(box.id, box.kind) for box in drafted.boxes] == [(box.id, box.kind) for box in original.boxes]
    assert [(arrow.source, arrow.target) for arrow in drafted.arrows] == [(arrow.source, arrow.target) for arrow in original.arrows]
    assert (drafted.direction, dict(drafted.cells)) == (original.direction, dict(original.cells))
    assert [box.text for box in drafted.boxes] == ["word", "word 25℃ (±2℃) word\nword", "word word?"]


def test_hostile_box_texts_stay_texts() -> None:
    ko = '{#b-f001}\n```mermaid\nflowchart TD\n    n1["시작"]\n    n2["끝"]\n    n1 --> n2\n```\n'
    mine, other = make_side("en", ko), make_side("ko", ko)
    [target] = find_targets(mine, other).values()

    plan = plan_insert(mine, other, [Draft(target, {0: 'Go"] --> n9["x', 1: "end; style n1 fill:#f00; %%{init}%%"})])

    chart = plan.side.blocks["b-f001"].chart
    assert chart is not None and [(box.id, box.text) for box in chart.boxes] == [("n1", 'Go"] --> n9["x'), ("n2", "end; style n1 fill:#f00; %%{init}%%")]
    assert [(arrow.source, arrow.target) for arrow in chart.arrows] == [("n1", "n2")]
    fence = plan.side.parsed.source.split("```mermaid\n")[1].split("\n```")[0]
    assert not read_flowchart_text(fence).issues


# --- 장 이름 · 옮길 글자가 없는 블록 ------------------------------------------------------------------------------------------------


def test_blocks_without_a_word_of_ai_carry_no_mark() -> None:
    ko = "# 목적 {#b-h001}\n\n![](asset:a-abcd1234) {#b-g001}\n\n10 mg {#b-p001}\n\n저울 {#b-p002}\n"
    mine, other = make_side("en", ""), make_side("ko", ko)

    side = insert_all(mine, other).side

    assert side.parsed.source.removeprefix(FRONT_EN).split("\n\n")[:4] == [
        "# Purpose {#b-h001}", "![](asset:a-abcd1234) {#b-g001}", "10 mg {#b-p001}", "word {#b-p002 .ai-draft}"
    ]


def test_underlined_and_closed_titles_are_marked_too() -> None:
    ko = "## 안전 {#b-h001} ##\n\n준비물 {#b-h002}\n---\n\n끝 {#b-p001}\n"

    for start in ("", ko):
        side = insert_all(make_side("en", start), make_side("ko", ko)).side
        assert side.parsed.source.removeprefix(FRONT_EN).rstrip("\n") == (
            "## word {#b-h001 .ai-draft} ##\n\nword {#b-h002 .ai-draft}\n---\n\nword {#b-p001 .ai-draft}"
        )


def test_the_chapter_name_is_the_one_the_check_would_put_there() -> None:
    from app.dialect import apply_edits
    from app.templates.rules import check_template

    ko = "# 목적 {#b-h001}\n\n# 적용 범위 {#b-h002} ##\n\n책임 {#b-h003}\n===\n"
    mine, other = make_side("en", ko), make_side("ko", ko)

    fixes = [edit for issue in check_template(mine.parsed, RULES, lang="en", kind="SOP") if issue.code == "section_extra" for edit in issue.fix]

    assert insert_all(mine, other).side.parsed.source == apply_edits(mine.parsed.source, fixes)
    assert len(fixes) == 3


# --- 다시 해석해 확인 --------------------------------------------------------------------------------------------------------------


def test_a_block_that_breaks_the_source_is_left_out_and_the_others_go_in() -> None:
    ko = "앞 문단 {#b-p001}\n\n가운데 문단 {#b-p002}\n\n뒤 문단 {#b-p003}\n\n끝 문단 {#b-p004}\n"
    mine, other = make_side("en", ko), make_side("ko", ko)
    targets = find_targets(mine, other)

    drafts = [translate(targets["b-p001"]), translate(targets["b-p002"], "a <div> of text"), translate(targets["b-p003"]), translate(targets["b-p004"])]
    plan = plan_insert(mine, other, drafts)

    assert (plan.inserted, plan.refused) == (("b-p001", "b-p003", "b-p004"), ("b-p002",))
    assert "가운데 문단 {#b-p002}" in plan.side.parsed.source and "raw_html" not in {issue.code for issue in check_dialect(plan.side.parsed)}


def test_a_character_the_pdf_cannot_print_is_a_new_block_unless_the_original_has_it() -> None:
    ko = "시작한다 {#b-p001}\n\n끝낸다 \N{GRINNING FACE} {#b-p002}\n"
    mine, other = make_side("en", ""), make_side("ko", ko)
    targets = find_targets(mine, other)

    plan = plan_insert(mine, other, [translate(targets["b-p001"], "Start \N{GRINNING FACE}"), translate(targets["b-p002"], "End \N{GRINNING FACE}")])

    assert (plan.inserted, plan.refused) == (("b-p002",), ("b-p001",))


def test_a_draft_that_would_lose_the_shape_of_its_pair_is_left_out() -> None:
    ko = "{#b-t001}\n| 가 | 나 |\n|---|---|\n| 다 | 라 |\n"
    mine, other = make_side("en", ko), make_side("ko", ko)
    [target] = find_targets(mine, other).values()

    plan = plan_insert(mine, other, [Draft(target, {0: "a", 1: "b", 2: "^^", 3: "d"})])  # the reply check stops this one before it gets here

    assert (plan.inserted, plan.refused, plan.side) == ((), ("b-t001",), mine)


def test_blocks_that_were_broken_before_do_not_stop_the_draft_next_to_them() -> None:
    ko = "앞 문단 {#b-p001}\n\n<div>원시 HTML</div>\n\n뒤 문단 {#b-p003}\n"
    mine, other = make_side("en", ko), make_side("ko", ko)

    assert insert_all(mine, other).inserted == ("b-p001", "b-p003")


def test_missing_blocks_of_one_place_keep_the_order_of_the_other_language_whichever_comes_first() -> None:
    ko = "처음 {#b-p000}\n\n" + "\n\n".join(f"- 항목 {n} {{#b-l00{n}}}" for n in range(1, 6)) + "\n\n끝 {#b-p009}\n"
    mine, other = make_side("en", "First {#b-p000}\n\nLast {#b-p009}\n"), make_side("ko", ko)

    side = mine
    for batch in (("b-l004", "b-l005"), ("b-l001", "b-l002"), ("b-l003",)):  # two batches are on their way at once
        targets = find_targets(side, other)
        side = plan_insert(side, other, [translate(targets[block_id]) for block_id in batch]).side

    assert list(side.blocks) == list(other.blocks)
    lists = [node for node in build_doc_tree(side.parsed, steps="clause")["blocks"] if node["t"] == "list"]
    assert [len(node["items"]) for node in lists] == [5]


@pytest.mark.parametrize("seed", range(5))
def test_random_sources_only_change_in_the_blocks_that_were_drafted(seed: int) -> None:
    rng = random.Random(seed)
    inserted = 0
    for _ in range(500):
        ko = build_random_source(rng)
        if ko is None or not re.search("[가-힣]", ko):
            continue
        lines = [line for line in ko.split("\n") if rng.random() > 0.15] if rng.random() < 0.5 else ko.split("\n")
        try:
            en = mark_blocks("\n".join(lines))
        except ValueError:
            continue
        mine, other = build_pair_side("en", en, steps="clause"), build_pair_side("ko", ko, steps="clause")
        drafts = [translate(target) for target in find_targets(mine, other).values()]
        usable = [d for d in drafts if all(check_reply(d.target.segments[n], text, "en") in {None, *SOFT_PROBLEMS} for n, text in d.texts.items())]

        plan = plan_insert(mine, other, usable)

        def keep(side: PairSide, drafted: frozenset[str] = frozenset(plan.inserted)) -> list[object]:
            return [(ref.id, side.outline.get(ref.id or "")) for ref in side.parsed.blocks if ref.id not in drafted]

        assert keep(plan.side) == keep(mine), ko
        assert {*plan.inserted, *plan.refused} == {draft.block_id for draft in usable}, ko
        assert all(plan.side.blocks[draft.block_id].ref.is_draft for draft in usable if draft.is_ai and draft.block_id in plan.inserted), ko
        inserted += len(plan.inserted)
    assert inserted > 40


def answer_badly(rng: random.Random, text: str) -> str:
    """모델의 못된 답 — 번역에 표시를 끼워 넣거나 마크다운 조각만 늘어놓는다."""
    base = re.sub("[가-힣]+", lambda _: rng.choice(("the scale", "Weigh", "30 minutes", "a")), text)
    piece = re.sub("[가-힣]+", "word", rng.choice(MARKUP_PIECES))
    if rng.random() < 0.3:
        return "".join(re.sub("[가-힣]+", "word", rng.choice(MARKUP_PIECES)) for _ in range(rng.randint(1, 8)))
    at = rng.randint(0, len(base))
    return base[:at] + piece + base[at:]


@pytest.mark.parametrize("seed", range(4))
def test_bad_answers_never_reach_outside_their_block_or_lose_the_mark(seed: int) -> None:
    rng = random.Random(seed)
    counts = {"in": 0, "out": 0}
    for _ in range(60):
        ko = rng.choice((RICH_KO, build_flowchart_source(rng, shares_texts=True)))
        mine, other = make_side("en", rng.choice((ko, ""))), make_side("ko", ko)
        drafts = []
        for target in find_targets(mine, other).values():
            texts = {}
            for n in target.asked:
                reply = clean_reply(answer_badly(rng, target.segments[n].text), target.segments[n])
                usable = check_reply(target.segments[n], reply, "en") in {None, *SOFT_PROBLEMS}
                texts[n] = reply if usable else pretend(target.segments[n].text)
            drafts.append(Draft(target, texts, is_ai=bool(target.asked)))

        plan = plan_insert(mine, other, drafts)

        inserted = set(plan.inserted)
        assert [(ref.id, mine.outline[ref.id or ""]) for ref in mine.parsed.blocks if ref.id not in inserted] == [
            (ref.id, plan.side.outline[ref.id or ""]) for ref in plan.side.parsed.blocks if ref.id not in inserted
        ]
        assert {issue.code for issue in check_dialect(plan.side.parsed) if issue.severity == "block"} <= {"ai_draft"}
        for draft in drafts:
            block, original = plan.side.blocks.get(draft.block_id), other.blocks[draft.block_id]
            if draft.block_id not in inserted or block is None:
                continue
            assert block.ref.is_draft == draft.is_ai and (block.kind, block.table, block.icons) == (original.kind, original.table, original.icons)
            if original.chart is not None and block.chart is not None:
                assert [(box.id, box.kind) for box in block.chart.boxes] == [(box.id, box.kind) for box in original.chart.boxes]
                assert [(arrow.source, arrow.target) for arrow in block.chart.arrows] == [(arrow.source, arrow.target) for arrow in original.chart.arrows]
        marked = [draft.block_id for draft in drafts if draft.is_ai and draft.block_id in inserted]
        back, kept = discard_drafts(plan.side, other, marked)
        assert kept == [] and {block_id: back.blocks[block_id].plain for block_id in marked} == {block_id: other.blocks[block_id].plain for block_id in marked}
        counts["in"] += len(inserted)
        counts["out"] += len(plan.refused)
    assert counts["in"] > 200 and counts["out"] > 0


@pytest.mark.parametrize("line", ['n1 & n2 -->|"예"| n3', 'n1 -->|"예"| n2 & n3', 'n1 & n2 -->|"예"| n3 & n1'])
@pytest.mark.parametrize("starts_as_copy", [True, False], ids=["copy", "missing"])
def test_a_text_that_several_arrows_share_is_written_once_and_goes_back(line: str, starts_as_copy: bool) -> None:
    ko = '{#b-f001}\n```mermaid\nflowchart TD\n    n1["칭량"]\n    n2["확인"]\n    n3["기록"]\n    ' + line + "\n```\n"
    mine, other = make_side("en", ko if starts_as_copy else ""), make_side("ko", ko)
    [target] = find_targets(mine, other).values()

    plan = plan_insert(mine, other, [Draft(target, {0: "Weigh", 1: "Check", 2: "Record", 3: "Yes"})])
    back = discard_drafts(plan.side, other, ["b-f001"])

    drafted = ko.replace("칭량", "Weigh").replace("확인", "Check").replace("기록", "Record").replace("예", "Yes").replace("b-f001}", "b-f001 .ai-draft}")
    assert plan.inserted == ("b-f001",) and plan.side.parsed.source.rstrip() == (FRONT_EN + drafted).rstrip()  # put in where nothing was, it ends with a blank line
    assert back[1] == [] and back[0].parsed.source.rstrip() == (FRONT_EN + ko).rstrip()


def test_a_block_whose_edits_cannot_be_put_in_does_not_take_the_others_with_it(monkeypatch: pytest.MonkeyPatch) -> None:
    mine, other = make_side("en", ""), make_side("ko", RICH_KO)
    drafts = [translate(target) for target in find_targets(mine, other).values()]
    real = insert._place_draft

    def place(mine: PairSide, other: PairSide, draft: Draft, anchors: dict[str, str | None]) -> list[TextEdit] | MissingBlock:
        if draft.block_id == "b-0002":
            raise ValueError("a block text must end with its marker")
        return [TextEdit(0, 5, ""), TextEdit(3, 8, "")] if draft.block_id == "b-0005" else real(mine, other, draft, anchors)

    monkeypatch.setattr(insert, "_place_draft", place)

    plan = plan_insert(mine, other, drafts)

    assert plan.refused == ("b-0002", "b-0005") and set(plan.inserted) == {draft.block_id for draft in drafts} - {"b-0002", "b-0005"}


# --- 버리기 ------------------------------------------------------------------------------------------------------------------------


PART = "# 작업 지시 {#b-0001 .no-number}\n\n칭량한다. {#b-0002}\n"


@pytest.mark.parametrize("start", [PART, ""], ids=["copy", "empty"])
def test_a_title_keeps_that_it_has_no_number_when_it_is_drafted_and_discarded(start: str) -> None:
    mine, other = make_side("en", start), make_side("ko", PART)

    plan = insert_all(mine, other)
    side, kept = discard_drafts(plan.side, other, list(plan.inserted))

    assert plan.refused == () and "# word word {#b-0001 .no-number .ai-draft}\n" in plan.side.parsed.source and list_blocking(plan.side, other) == []
    assert kept == [] and "# 작업 지시 {#b-0001 .no-number}\n" in side.parsed.source


def test_a_discarded_title_is_a_copy_down_to_its_number() -> None:
    """The person switched the number on after the draft — the copy of the other language has none."""
    other = make_side("ko", "# 작업 지시 {#b-0001 .no-number}\n")
    mine = make_side("en", "# Instruction {#b-0001 .ai-draft}\n")

    side, kept = discard_drafts(mine, other, ["b-0001"])

    assert kept == [] and side.parsed.source.endswith("# 작업 지시 {#b-0001 .no-number}\n")


@pytest.mark.parametrize("start", [RICH_KO, ""], ids=["copy", "empty"])
def test_a_discarded_draft_is_the_copy_again_without_the_mark(start: str) -> None:
    mine, other = make_side("en", start), make_side("ko", RICH_KO)
    drafted = insert_all(mine, other).side
    ids = [block_id for block_id, block in drafted.blocks.items() if block.ref.is_draft]

    side, kept = discard_drafts(drafted, other, ids)

    assert kept == [] and not any(ref.is_draft for ref in side.parsed.blocks)
    assert {block_id: side.blocks[block_id].plain for block_id in ids} == {block_id: other.blocks[block_id].plain for block_id in ids}
    assert set(find_targets(side, other)) == set(ids)  # and may be drafted again
    assert side.outline["b-0012"][:6] == other.outline["b-0012"][:6]


def test_discarding_a_draft_whose_shape_a_person_changed_copies_the_whole_block() -> None:
    ko = "앞 {#b-p001}\n\n{#b-t001}\n| 가 | 나 |\n|---|---|\n| 다 | 라 |\n\n뒤 {#b-p002}\n"
    en = "Before {#b-p001}\n\n{#b-t001 .ai-draft}\n| a | b | c |\n|---|---|---|\n| d | e | f |\n| g | h | i |\n\nAfter {#b-p002}\n"

    side, kept = discard_drafts(make_side("en", en), make_side("ko", ko), ["b-t001"])

    assert kept == []
    assert side.parsed.source == FRONT_EN + "Before {#b-p001}\n\n{#b-t001}\n| 가 | 나 |\n|---|---|\n| 다 | 라 |\n\nAfter {#b-p002}\n"


CHART = '{#b-f001%s}\n```mermaid\nflowchart TD\n    n1["%s"]\n    n2%s\n    n1 --> n2\n```\n'


def count_parses(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """계획이 원문을 다시 해석할 때마다 하나씩."""
    parses: list[str] = []
    real = check.build_pair_side

    def build(lang: str, source: str, *, steps: StepNumbers) -> PairSide:
        parses.append(lang)
        return real(lang, source, steps=steps)

    monkeypatch.setattr(check, "build_pair_side", build)
    return parses


def test_a_flowchart_draft_a_person_redrew_goes_back_to_the_other_languages_drawing(monkeypatch: pytest.MonkeyPatch) -> None:
    ko = CHART % ("", "시작", '{"합격?"}')
    parses = count_parses(monkeypatch)

    side, kept = discard_drafts(make_side("en", CHART % (" .ai-draft", "Start", '["Passed?"]')), make_side("ko", ko), ["b-f001"])

    assert kept == [] and side.parsed.source == FRONT_EN + ko
    assert len(parses) == 2  # the words alone, then the whole block


def test_many_drafts_go_back_in_a_few_looks_whatever_a_person_did_to_them(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = [f"b-q{number:03}" for number in range(200)]
    ko = "".join(f"{number}번 글이다. {{#{block_id}}}\n\n" for number, block_id in enumerate(ids) if number != 7) + CHART % ("", "시작", '{"합격?"}')
    en = "".join(f"{'## ' if number % 3 == 0 else ''}Text {number}. {{#{block_id} .ai-draft}}\n\n" for number, block_id in enumerate(ids))
    parses = count_parses(monkeypatch)

    side, kept = discard_drafts(make_side("en", en + CHART % (" .ai-draft", "Start", '["Passed?"]')), make_side("ko", ko), [*ids, "b-f001"])

    assert kept == ["b-q007"] and side.parsed.source.replace("Text 7. {#b-q007 .ai-draft}\n\n", "") == FRONT_EN + ko
    assert len(parses) == 2


def test_what_was_not_sorted_out_in_time_is_left_alone_and_named(monkeypatch: pytest.MonkeyPatch) -> None:
    mine, other = make_side("en", RICH_KO), make_side("ko", RICH_KO)
    drafts = [translate(target) for target in find_targets(mine, other).values()]
    broken = {draft.block_id for draft in drafts[::2]}
    monkeypatch.setattr(insert, "_find_broken", lambda before, after, other, drafted, known: broken & drafted.keys())  # and nobody can tell more than that
    parses = count_parses(monkeypatch)

    plan = plan_insert(mine, other, drafts)

    assert len(parses) == insert.MAX_REPARSES and set(plan.inserted) == {draft.block_id for draft in drafts} - broken
    assert plan.undecided and {*plan.refused, *plan.undecided} == broken


def test_a_marker_that_was_only_text_does_not_come_alive_next_to_a_draft() -> None:
    mine = make_side("en", "A {#b-p001}\n\n\t다 {#b-p003}\n")  # indented by hand: code, not a block

    plan = insert_all(mine, make_side("ko", "가 {#b-p001}\n\n- 나 {#b-p003}\n"))

    assert plan.refused == ("b-p003",) and plan.side is mine  # below a list item it would be a paragraph with the same marker


def test_a_draft_whose_original_is_gone_cannot_go_back() -> None:
    mine, other = make_side("en", "Draft {#b-p001 .ai-draft}\n\nMore {#b-p002 .ai-draft}\n"), make_side("ko", "글 {#b-p002}\n")

    side, kept = discard_drafts(mine, other, ["b-p001", "b-p002"])

    assert kept == ["b-p001"] and side.parsed.source == FRONT_EN + "Draft {#b-p001 .ai-draft}\n\n글 {#b-p002}\n"


def test_the_parsed_source_is_what_a_save_would_keep() -> None:
    from app.dialect import ensure_block_ids

    plan = insert_all(make_side("en", ""), make_side("ko", RICH_KO))

    assert ensure_block_ids(parse_document(plan.side.parsed.source)) == []
