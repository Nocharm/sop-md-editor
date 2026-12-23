"""표지 물려받기(순수, D66) — 글이 그대로인 짝은 표지도 짝도 의견도 그대로다. 되풀이되는 글은 다른 언어의 글로 가르고, 사람이 앞 판에서 이은 짝은 다시 읽어도 끊기지 않는다."""

import random
import time
from collections import Counter
from dataclasses import dataclass
from itertools import count

import pytest

from app.dialect import parse_document
from app.imports.inherit import inherit_ids, keep_head, rename_blocks, rename_marks
from app.pairs import PairSide, build_pair_side, check_pairs

HEAD = '---\ndoc_no: "SOP-1"\ntitle: "가"\nlang: ko\nrev: "3"\n---\n\n'
KO = ("저울을 닦는다.", "기포를 가운데에 맞춘다.", "전원을 켠다.", "30분 동안 예열한다.", "분동을 올린다.", "값을 적는다.")
EN = ("Clean the balance.", "Centre the bubble.", "Switch on the power.", "Warm up for 30 minutes.", "Put the weight on.", "Write down the value.")
MAKE = (f"b-fresh{number}" for number in count())


def make_id() -> str:
    return next(MAKE)


def write(blocks: list[tuple[str, str]], head: str = HEAD) -> str:
    """(글, 표지) → 원문. 표는 글이 "|"로 시작한다."""
    parts = [f"{{#{block_id}}}\n{text}" if text.startswith("|") else f"{text} {{#{block_id}}}" for text, block_id in blocks]
    return head + "\n\n".join(parts) + "\n"


def inherit(new: dict[str, str], old: dict[str, str], **files: dict[str, str]):  # noqa: ANN202
    sides = {name: {lang: build_pair_side(lang, text, steps="clause") for lang, text in texts.items()} for name, texts in (("new", new), ("old", old))}
    found = inherit_ids(sides["new"], sides["old"], new_files=files.get("new_files", {}), old_files=files.get("old_files", {}), make_id=make_id)
    return found, {lang: rename_blocks(side.parsed, lang, found) for lang, side in sides["new"].items()}


def list_ids(text: str) -> list[str | None]:
    return [block.id for block in parse_document(text).blocks]


def find_missing(ko: str, en: str) -> list[tuple[str, str | None]]:
    """짝 검사가 "번역 없음"으로 막는 블록 — (언어, 표지)."""
    sides = [build_pair_side("ko", ko, steps="clause"), build_pair_side("en", en, steps="clause")]
    return [(mine.lang, issue.block_id) for mine, other in (sides, sides[::-1]) for issue in check_pairs(mine, other) if issue.code == "pair_missing"]


def test_the_same_text_keeps_its_marker_wherever_it_moved_and_the_text_itself_never_changes() -> None:
    old = write([("# 목적", "b-aaaa"), ("저울을 닦는다.", "b-bbbb"), ("전원을 켠다.", "b-cccc"), ("| 가 | 나 |\n|---|---|\n| 1 | 2 |", "b-dddd")])
    new = write([("# 목적", "b-n001"), ("전원을 켠다.", "b-n002"), ("| 가 | 나 |\n|---|---|\n| 1 | 2 |", "b-n003"), ("저울을 닦는다.", "b-n004"), ("새 글.", "b-n005")])

    _, renamed = inherit({"ko": new}, {"ko": old})

    # 번호만 밀린 제목 · 자리를 옮긴 문단도 같은 블록이다
    assert list_ids(renamed["ko"]) == ["b-aaaa", "b-cccc", "b-dddd", "b-bbbb", "b-n005"]
    assert parse_document(renamed["ko"]).lines == tuple(line.replace("b-n001", "b-aaaa").replace("b-n002", "b-cccc").replace("b-n003", "b-dddd").replace("b-n004", "b-bbbb") for line in parse_document(new).lines)


def test_a_table_keeps_its_marker_whatever_widths_it_was_given() -> None:
    """폭은 글이 아니다(S28) — 앱에서 열 사이를 끈 표도 같은 표다. 다시 들여온 표의 폭은 새로 읽은 것(자동)이다."""
    old = write([("| 가 | 나 |\n|----|----------------|\n| 1 | 2 |", "b-aaaa"), ("| 다 | 라 |\n|---|---|\n| 3 | 4 |", "b-bbbb")])
    new = write([("| 다 | 라 |\n|---|---|\n| 3 | 4 |", "b-n001"), ("| 가 | 나 |\n|---|---|\n| 1 | 2 |", "b-n002")])

    _, renamed = inherit({"ko": new}, {"ko": old})

    assert renamed["ko"] == new.replace("b-n001", "b-bbbb").replace("b-n002", "b-aaaa")


def test_a_title_has_a_number_or_none_as_the_new_word_has_it() -> None:
    """번호가 있는지는 Word의 것이다 — 앞 원문에서 앱이 켜고 끈 것을 물려받으면 읽을 때 견준 번호와 달라진다. 초안 표시와는 따로 간다."""
    old = write([("# 작업 지시", "b-aaaa"), ("# 준비", "b-bbbb .no-number"), ("# 부록", "b-cccc .ai-draft")])
    new = write([("# 작업 지시", "b-n001 .no-number"), ("# 준비", "b-n002"), ("# 부록", "b-n003 .no-number"), ("# 서식", "b-n004 .no-number")])

    _, renamed = inherit({"ko": new}, {"ko": old})

    assert renamed["ko"] == write([("# 작업 지시", "b-aaaa .no-number"), ("# 준비", "b-bbbb"), ("# 부록", "b-cccc .no-number .ai-draft"), ("# 서식", "b-n004 .no-number")])


def test_repeated_sentences_are_told_apart_by_where_they_stand() -> None:
    """"확인한다."가 여럿이면 자리로 정한다 — 가운데 하나가 빠졌을 때 남은 것들이 제 표지를 지킨다."""
    old = [("# 준비", "b-h001"), ("확인한다.", "b-c001"), ("# 칭량", "b-h002"), ("확인한다.", "b-c002"), ("# 정리", "b-h003"), ("확인한다.", "b-c003")]
    new = [("# 준비", "b-n001"), ("확인한다.", "b-n002"), ("# 칭량", "b-n003"), ("# 정리", "b-n004"), ("확인한다.", "b-n005")]

    _, renamed = inherit({"ko": write(new)}, {"ko": write(old)})

    assert list_ids(renamed["ko"]) == ["b-h001", "b-c001", "b-h002", "b-h003", "b-c003"]


def test_both_languages_carry_the_same_markers_so_the_pairs_stay_as_read() -> None:
    old_ko = write([(text, f"b-o{index}ab") for index, text in enumerate(KO)])
    old_en = write([(text, f"b-o{index}ab") for index, text in enumerate(EN)])
    # 다시 읽은 것 — 국문은 둘째 문단이, 영문은 넷째 문단이 바뀌었고 다섯째 짝은 새로 생겼다
    ko = [KO[0], "수평계의 기포를 맞춘다.", KO[2], KO[3], "새 문단이다.", KO[4]]
    en = [EN[0], EN[1], EN[2], "Warm up for 60 minutes.", "A new paragraph.", EN[4]]
    new = {"ko": write([(text, f"b-n{index}cd") for index, text in enumerate(ko)]), "en": write([(text, f"b-n{index}cd") for index, text in enumerate(en)])}

    _, renamed = inherit(new, {"ko": old_ko, "en": old_en})

    assert list_ids(renamed["ko"]) == list_ids(renamed["en"]) == ["b-o0ab", "b-o1ab", "b-o2ab", "b-o3ab", "b-n4cd", "b-o4ab"]
    assert find_missing(renamed["ko"], renamed["en"]) == find_missing(new["ko"], new["en"]) == []


def test_when_the_two_languages_point_at_different_blocks_the_pair_follows_korean() -> None:
    old = {"ko": write([(KO[0], "b-aaaa"), (KO[1], "b-bbbb")]), "en": write([(EN[0], "b-aaaa"), (EN[1], "b-bbbb")])}
    new = {"ko": write([(KO[0], "b-n001")]), "en": write([(EN[1], "b-n001")])}  # 국문은 첫 줄만, 영문은 둘째 줄만 남았다

    _, renamed = inherit(new, old)

    assert (list_ids(renamed["ko"]), list_ids(renamed["en"])) == (["b-aaaa"], ["b-aaaa"])


def test_a_repeated_sentence_is_told_apart_by_its_translation() -> None:
    """"확인한다."가 여럿이라도 영문이 무엇을 확인하는지 가른다 — 앞의 것이 빠져도 뒤의 짝이 앞의 표지(와 거기 달린 의견)를 받지 않는다."""
    old = {"ko": write([("확인한다.", "b-o001"), ("확인한다.", "b-o002")]), "en": write([("Check the level.", "b-o001"), ("Check the valve.", "b-o002")])}

    _, removed = inherit({"ko": write([("확인한다.", "b-n001")]), "en": write([("Check the valve.", "b-n001")])}, old)
    _, inserted = inherit(
        {"ko": write([("확인한다.", f"b-n00{at}") for at in range(3)]), "en": write([(text, f"b-n00{at}") for at, text in enumerate(("Check the pump.", "Check the level.", "Check the valve."))])}, old
    )

    assert (list_ids(removed["ko"]), list_ids(removed["en"])) == (["b-o002"], ["b-o002"])
    assert (list_ids(inserted["ko"]), list_ids(inserted["en"])) == (["b-n000", "b-o001", "b-o002"], ["b-n000", "b-o001", "b-o002"])


@pytest.mark.parametrize(
    ("reading", "expected"),
    [
        # 읽는 이가 짝을 못 찾은 둘 — 앞 판에서 사람이 이어 두었다
        ((["b-n001", "b-n002"], ["b-n003", "b-n002"]), (["b-aaaa", "b-bbbb"], ["b-aaaa", "b-bbbb"])),
        # 읽는 이가 엇갈려 이은 둘 — 앞 판에서 사람이 바로잡았다
        ((["b-n001", "b-n002"], ["b-n002", "b-n001"]), (["b-aaaa", "b-bbbb"], ["b-aaaa", "b-bbbb"])),
    ],
    ids=["left apart", "crossed"],
)
def test_two_texts_that_were_one_pair_stay_one_pair_however_the_word_is_read_now(reading: tuple[list[str], list[str]], expected: tuple[list[str], list[str]]) -> None:
    old = {"ko": write([(KO[0], "b-aaaa"), (KO[1], "b-bbbb")]), "en": write([(EN[0], "b-aaaa"), (EN[1], "b-bbbb")])}
    new = {"ko": write([*zip(KO, reading[0], strict=False)]), "en": write([*zip(EN, reading[1], strict=False)])}

    _, renamed = inherit(new, old)

    assert (list_ids(renamed["ko"]), list_ids(renamed["en"])) == expected and find_missing(renamed["ko"], renamed["en"]) == []


def test_an_old_pair_is_not_kept_when_that_would_leave_more_texts_without_a_partner() -> None:
    """영문 "Check it."이 다른 문단의 번역이 됐다 — 앞의 짝을 지키면 새로 읽은 짝 둘이 깨져, 멀쩡한 문서가 "번역 없음" 둘로 막힌다."""
    old = {"ko": write([(KO[0], "b-aaaa")]), "en": write([("Check it.", "b-aaaa")])}
    new = {"ko": write([(KO[0], "b-n001"), ("새 문단이다.", "b-n002")]), "en": write([("Clean the balance with a cloth.", "b-n001"), ("Check it.", "b-n002")])}

    _, renamed = inherit(new, old)

    assert (list_ids(renamed["ko"]), list_ids(renamed["en"])) == (["b-aaaa", "b-n002"], ["b-aaaa", "b-n002"])


def test_the_new_english_that_took_the_place_of_the_old_one_is_the_one_without_a_partner() -> None:
    """국문의 짝으로 새 영문을 읽고 앞의 번역은 홀로 두었다 — 어느 쪽이든 하나는 짝이 없으니, 번역이던 것을 지키고 새 글을 "번역 없음"으로 보인다."""
    old = {"ko": write([(KO[0], "b-aaaa")]), "en": write([(EN[0], "b-aaaa")])}
    new = {"ko": write([(KO[0], "b-n001")]), "en": write([("Put on the gloves first.", "b-n001"), (EN[0], "b-n002")])}

    _, renamed = inherit(new, old)

    assert (list_ids(renamed["ko"]), list_ids(renamed["en"])) == (["b-aaaa"], ["b-n001", "b-aaaa"])


def test_repeated_sentences_move_with_the_section_they_belong_to() -> None:
    old = [("# 저울", "b-h001"), ("해당 없음.", "b-o001"), ("# 오븐", "b-h002"), ("해당 없음.", "b-o002"), ("# 펌프", "b-h003"), ("해당 없음.", "b-o003")]
    new = [("# 오븐", "b-n001"), ("해당 없음.", "b-n002"), ("# 펌프", "b-n003"), ("해당 없음.", "b-n004"), ("# 저울", "b-n005"), ("해당 없음.", "b-n006")]

    _, renamed = inherit({"ko": write(new)}, {"ko": write(old)})

    assert list_ids(renamed["ko"]) == ["b-h002", "b-o002", "b-h003", "b-o003", "b-h001", "b-o001"]


def test_a_pair_that_repeats_in_both_languages_never_takes_the_marker_of_another_one() -> None:
    """옮겨 간 장의 "해당 없음. | Not applicable."은 붙어 있는 이웃으로도 못 가른다 — 똑같은 짝의 표지를 받고, 하나 더 는 것은 새 것이다. 국문만 같은 앞 블록(지운 것)의 표지를 받으면 그 의견이 여기 붙는다."""
    old = {"ko": [("해당 없음.", "b-o001"), (KO[0], "b-aaaa"), ("해당 없음.", "b-o002"), (KO[1], "b-bbbb")], "en": [("Not applicable to ovens.", "b-o001"), (EN[0], "b-aaaa"), ("Not applicable.", "b-o002"), (EN[1], "b-bbbb")]}
    new = {"ko": [("해당 없음.", "b-n001"), ("새 글이다.", "b-n002"), (KO[1], "b-n003"), (KO[0], "b-n004"), ("해당 없음.", "b-n005")], "en": [("Not applicable.", "b-n001"), ("A new text.", "b-n002"), (EN[1], "b-n003"), (EN[0], "b-n004"), ("Not applicable.", "b-n005")]}

    _, renamed = inherit({lang: write(rows) for lang, rows in new.items()}, {lang: write(rows) for lang, rows in old.items()})

    assert list_ids(renamed["ko"]) == list_ids(renamed["en"]) == ["b-n001", "b-n002", "b-bbbb", "b-aaaa", "b-o002"]


def test_one_more_copy_of_a_repeated_sentence_does_not_push_the_others_out() -> None:
    old = [("확인한다.", "b-c001"), ("기록한다.", "b-r001"), ("확인한다.", "b-c002"), ("# 끝", "b-h001"), ("기록한다.", "b-r002")]
    new = [("기록한다.", "b-n000"), ("확인한다.", "b-n001"), ("기록한다.", "b-n002"), ("확인한다.", "b-n003"), ("# 끝", "b-n004"), ("기록한다.", "b-n005")]

    _, renamed = inherit({"ko": write(new)}, {"ko": write(old)})

    assert list_ids(renamed["ko"]) == ["b-n000", "b-c001", "b-r001", "b-c002", "b-h001", "b-r002"]


def test_a_language_only_the_new_word_has_follows_its_pair_and_one_only_the_draft_has_is_left_alone() -> None:
    old = {"ko": write([(KO[0], "b-aaaa"), (KO[1], "b-bbbb")])}
    new = {"ko": write([(KO[1], "b-n001"), (KO[0], "b-n002")]), "en": write([(EN[1], "b-n001"), (EN[0], "b-n002")])}

    _, renamed = inherit(new, old)

    assert (list_ids(renamed["ko"]), list_ids(renamed["en"])) == (["b-bbbb", "b-aaaa"], ["b-bbbb", "b-aaaa"])
    assert find_missing(renamed["ko"], renamed["en"]) == []


def test_a_new_marker_that_happens_to_be_an_old_one_is_drawn_again() -> None:
    """두면 남의 블록이 바뀐 것으로 보이고, 그 블록에 단 의견이 여기 붙는다 — 그대로 두는 다른 언어의 짝도 엉뚱한 것이 된다."""
    old = {"ko": write([(KO[0], "b-aaaa"), (KO[1], "b-bbbb")]), "en": write([(EN[0], "b-aaaa"), (EN[1], "b-bbbb"), (EN[2], "b-cccc")])}

    _, renamed = inherit({"ko": write([("처음 보는 글이다.", "b-cccc"), (KO[1], "b-aaaa")])}, old)

    first, second = list_ids(renamed["ko"])
    assert second == "b-bbbb" and first not in {"b-aaaa", "b-bbbb", "b-cccc"} and str(first).startswith("b-fresh")


def test_an_unconfirmed_ai_draft_of_the_same_text_stays_a_draft_in_that_language_only() -> None:
    old = {"ko": write([(KO[0], "b-aaaa")]), "en": write([(EN[0], "b-aaaa .ai-draft")])}
    new = {"ko": write([(KO[0], "b-n001")]), "en": write([(EN[0], "b-n001")])}

    _, same = inherit(new, old)
    _, other = inherit({"ko": new["ko"], "en": write([("Wipe the balance.", "b-n001")])}, old)  # 영문을 사람이 다시 썼다

    assert "{#b-aaaa .ai-draft}" in same["en"] and "{#b-aaaa}" in same["ko"]
    assert ".ai-draft" not in other["en"] and list_ids(other["en"]) == ["b-aaaa"]


def test_pictures_without_a_caption_are_the_same_only_when_the_file_is() -> None:
    old = write([("![](asset:a-old00001)", "b-aaaa"), ("![](asset:a-old00002)", "b-bbbb")])
    new = write([("![](asset:a-new00002)", "b-n001"), ("![](asset:a-new00003)", "b-n002"), (":icon[goggles]", "b-n003")])
    files = {"old_files": {"a-old00001": "one", "a-old00002": "two"}, "new_files": {"a-new00002": "two", "a-new00003": "three"}}

    _, renamed = inherit({"ko": new}, {"ko": old}, **files)

    assert list_ids(renamed["ko"]) == ["b-bbbb", "b-n002", "b-n003"]


def test_an_empty_table_is_the_same_one_only_when_its_shape_is() -> None:
    """적어 넣을 자리로 비워 둔 표 — 글이 없어도 같은 Word를 다시 들여오면 표지가 그대로다."""
    narrow, wide = "| | |\n|---|---|\n| | |", "| | | |\n|---|---|---|\n| | | |"
    old = write([(narrow, "b-aaaa"), (wide, "b-bbbb")])

    _, same = inherit({"ko": write([(narrow, "b-n001"), (wide, "b-n002")])}, {"ko": old})
    _, other = inherit({"ko": write([(wide, "b-n001"), ("| |\n|---|\n| |", "b-n002")])}, {"ko": old})

    assert list_ids(same["ko"]) == ["b-aaaa", "b-bbbb"] and list_ids(other["ko"]) == ["b-bbbb", "b-n002"]


def test_the_document_head_stays_word_for_word_and_the_body_comes_from_word() -> None:
    old = parse_document(HEAD.replace('rev: "3"', 'rev: "4"\nowner: "품질"') + "옛 글. {#b-aaaa}\n")
    word = parse_document('---\ntitle: "다른 제목"\nrev: "2"\n---\n\n# 목적 {#b-aaaa}\n')

    kept = keep_head(word.source, word, old)
    without_head = keep_head(word.source, word, parse_document("머리가 없는 글.\n"))

    assert kept == '---\ndoc_no: "SOP-1"\ntitle: "가"\nlang: ko\nrev: "4"\nowner: "품질"\n---\n\n# 목적 {#b-aaaa}\n'
    assert without_head == word.source


def test_the_paragraph_numbers_of_the_original_follow_the_markers() -> None:
    found, _ = inherit({"ko": write([(KO[0], "b-n001"), ("새 글.", "b-n002")])}, {"ko": write([(KO[0], "b-aaaa")])})

    assert rename_marks({"ko": {"b-n001": 7, "b-n002": 9}}, found) == {"ko": {"b-aaaa": 7, "b-n002": 9}} and rename_marks(None, found) is None


COMMON = (("확인한다.", "Check it."), ("해당 없음.", "Not applicable."), ("기록한다.", "Record it."))


@dataclass(frozen=True)
class Survivor:
    """앞 판의 짝 하나가 다시 읽은 문서에서 어디 있나 — 두 글 모두 그대로다."""

    old_id: str
    ko_id: str
    en_id: str
    texts: tuple[str, str]


def write_random_reimport(rng: random.Random, *, is_moved: bool) -> tuple[dict[str, str], dict[str, str], list[Survivor], list[tuple[str, str]]]:
    """되풀이되는 글이 섞인 두 언어 문서와, 그것을 고쳐 다시 읽은 것 — (앞, 새것, 그대로인 짝, 새것의 짝마다의 글). 국문만 · 영문만 · 둘 다 되풀이되는 짝이 있고, 빼고 · 더하고 · 한쪽만
    고치고 · 장을 옮긴다. 읽는 이는 앞에서 사람이 이어 둔 짝을 다시 못 찾거나 엇갈려 잇는다."""
    numbers = count()

    def draw() -> tuple[str, str]:
        number, (ko, en), kind = next(numbers), rng.choice(COMMON), rng.random()
        return (ko if kind < 0.35 else f"{number}번 저울을 본다.", en if 0.25 < kind < 0.45 else f"Look at balance {number}.")

    base = [draw() for _ in range(40)]
    old = {lang: write([(pair[at], f"b-o{index:03d}") for index, pair in enumerate(base)]) for at, lang in enumerate(("ko", "en"))}
    rows: list[tuple[tuple[str, str], int | None]] = [(pair, index) for index, pair in enumerate(base) if rng.random() > 0.1]
    rows = [((f"{ko} 고침.", en) if (fate := rng.random()) < 0.05 else (ko, f"{en} Edited.") if fate < 0.1 else (ko, en), index if fate >= 0.1 else None) for (ko, en), index in rows]
    for _ in range(4):
        rows.insert(rng.randrange(len(rows)), (draw(), None))
    if is_moved:
        start, end = sorted(rng.sample(range(len(rows)), k=2))
        rows = [*rows[end:], *rows[start:end], *rows[:start]]
    # 새 표지는 옛 표지와 우연히 겹치기도 한다
    ids = rng.sample([f"b-o{index:03d}" for index in range(40)] + [f"b-n{index:03d}" for index in range(60)], k=len(rows) + 6)
    ko_ids, en_ids, spare = ids[: len(rows)], ids[: len(rows)], ids[len(rows) :]
    singles = [at for at, (pair, index) in enumerate(rows) if index is not None and all(text not in shared for text, shared in zip(pair, zip(*COMMON, strict=True), strict=True))]
    for at in rng.sample(singles, k=min(3, len(singles))):  # 읽는 이가 짝을 못 찾았다
        en_ids[at] = spare.pop()
        singles.remove(at)
    for first, second in zip(singles[::7], singles[1::7], strict=False):  # 엇갈려 이었다
        en_ids[first], en_ids[second] = en_ids[second], en_ids[first]
    new = {"ko": write([(pair[0], ko_ids[at]) for at, (pair, _) in enumerate(rows)]), "en": write([(pair[1], en_ids[at]) for at, (pair, _) in enumerate(rows)])}
    return old, new, [Survivor(f"b-o{index:03d}", ko_ids[at], en_ids[at], pair) for at, (pair, index) in enumerate(rows) if index is not None], [pair for pair, _ in rows]


@pytest.mark.parametrize("is_moved", [False, True], ids=["in order", "a section moved"])
@pytest.mark.parametrize("seed", range(40))
def test_random_reimports_leave_every_unchanged_pair_as_it_was(seed: int, is_moved: bool) -> None:
    """두 글이 모두 그대로인 짝은 표지도, 짝도, (표지에 달린) 의견도 그대로다. 두 언어가 모두 되풀이되는 똑같은 짝끼리는 어느 것인지 가를 수 없으니 똑같은 짝의 표지를 받는다."""
    old, new, survivors, pairs = write_random_reimport(random.Random(seed), is_moved=is_moved)

    found, renamed = inherit(new, old)

    before = {lang: build_pair_side(lang, text, steps="clause") for lang, text in old.items()}
    after = {lang: build_pair_side(lang, text, steps="clause") for lang, text in renamed.items()}
    old_pairs = Counter((before["ko"].blocks[block_id].plain, before["en"].blocks[block_id].plain) for block_id in before["ko"].blocks)
    for texts in {survivor.texts for survivor in survivors}:
        named = [(found.get_name("ko", survivor.ko_id), found.get_name("en", survivor.en_id), survivor.old_id) for survivor in survivors if survivor.texts == texts]
        if old_pairs[texts] == 1 and pairs.count(texts) == 1:
            assert named == [(survivor.old_id, survivor.old_id, survivor.old_id) for survivor in survivors if survivor.texts == texts]
        else:
            for ko_id, en_id, _ in named:
                assert ko_id == en_id  # 짝은 그대로
                assert ko_id not in before["ko"].blocks or (before["ko"].blocks[ko_id].plain, before["en"].blocks[ko_id].plain) == texts  # 남의 표지가 아니다
    # 앞에서 온 표지에는 적어도 한 언어에서 같은 글이 있다 — 의견이 처음 보는 문단으로 옮겨 가지 않는다
    for block_id in before["ko"].blocks:
        kept = [after[lang].blocks[block_id].plain == before[lang].blocks[block_id].plain for lang in ("ko", "en") if block_id in after[lang].blocks]
        assert not kept or any(kept)
    ids = {lang: list_ids(text) for lang, text in renamed.items()}
    assert all(len(set(listed)) == len(listed) for listed in ids.values())
    assert len(find_missing(renamed["ko"], renamed["en"])) <= len(find_missing(new["ko"], new["en"]))


@pytest.mark.parametrize("seed", range(20))
def test_without_a_moved_section_no_copy_of_a_repeated_pair_loses_its_marker(seed: int) -> None:
    old, new, survivors, _ = write_random_reimport(random.Random(1000 + seed), is_moved=False)

    found, renamed = inherit(new, old)

    after = build_pair_side("ko", renamed["ko"], steps="clause").blocks
    before = {lang: build_pair_side(lang, text, steps="clause").blocks for lang, text in old.items()}
    english = build_pair_side("en", renamed["en"], steps="clause").blocks
    for texts, needed in Counter(survivor.texts for survivor in survivors).items():
        holders = [block_id for block_id, block in after.items() if block_id in before["ko"] and block_id in english and (block.plain, english[block_id].plain) == texts]
        assert sum((before["ko"][block_id].plain, before["en"][block_id].plain) == texts for block_id in holders) >= needed


def test_a_document_of_the_same_sentence_ten_thousand_times_ends_quickly() -> None:
    old = write([("확인한다.", f"b-o{index:05d}") for index in range(10_000)])
    new = write([("확인한다.", f"b-n{index:05d}") for index in range(10_000) if index % 7])
    sides: dict[str, dict[str, PairSide]] = {"new": {"ko": build_pair_side("ko", new, steps="clause")}, "old": {"ko": build_pair_side("ko", old, steps="clause")}}

    started = time.perf_counter()
    found = inherit_ids(sides["new"], sides["old"], new_files={}, old_files={}, make_id=make_id)

    assert len(found.names["ko"]) == len(sides["new"]["ko"].blocks) and time.perf_counter() - started < 2  # 줄마다 앞에서부터 — 제곱이면 분 단위다
