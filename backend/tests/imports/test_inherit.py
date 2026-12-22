"""표지 물려받기(순수, D66) — 글이 같은 블록은 앞 표지를 받아 판 비교 · 의견 · 짝이 이어지고, 두 언어에 같은 표를 적용해 새로 읽은 짝이 한 줄도 어긋나지 않는다."""

import random
import time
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
    sides = {name: {lang: build_pair_side(lang, text) for lang, text in texts.items()} for name, texts in (("new", new), ("old", old))}
    found = inherit_ids(sides["new"], sides["old"], new_files=files.get("new_files", {}), old_files=files.get("old_files", {}), make_id=make_id)
    return found, {lang: rename_blocks(side.parsed, lang, found) for lang, side in sides["new"].items()}


def list_ids(text: str) -> list[str | None]:
    return [block.id for block in parse_document(text).blocks]


def find_missing(ko: str, en: str) -> list[tuple[str, str | None]]:
    """짝 검사가 "번역 없음"으로 막는 블록 — (언어, 표지)."""
    sides = [build_pair_side("ko", ko), build_pair_side("en", en)]
    return [(mine.lang, issue.block_id) for mine, other in (sides, sides[::-1]) for issue in check_pairs(mine, other) if issue.code == "pair_missing"]


def test_the_same_text_keeps_its_marker_wherever_it_moved_and_the_text_itself_never_changes() -> None:
    old = write([("# 1 목적", "b-aaaa"), ("저울을 닦는다.", "b-bbbb"), ("전원을 켠다.", "b-cccc"), ("| 가 | 나 |\n|---|---|\n| 1 | 2 |", "b-dddd")])
    new = write([("# 2 목적", "b-n001"), ("전원을 켠다.", "b-n002"), ("| 가 | 나 |\n|---|---|\n| 1 | 2 |", "b-n003"), ("저울을 닦는다.", "b-n004"), ("새 글.", "b-n005")])

    found, renamed = inherit({"ko": new}, {"ko": old})

    # 번호만 밀린 제목 · 자리를 옮긴 문단도 같은 블록이다
    assert list_ids(renamed["ko"]) == ["b-aaaa", "b-cccc", "b-dddd", "b-bbbb", "b-n005"] and found.count == 4
    assert parse_document(renamed["ko"]).lines == tuple(line.replace("b-n001", "b-aaaa").replace("b-n002", "b-cccc").replace("b-n003", "b-dddd").replace("b-n004", "b-bbbb") for line in parse_document(new).lines)


def test_repeated_sentences_are_told_apart_by_where_they_stand() -> None:
    """"확인한다."가 여럿이면 자리로 정한다 — 가운데 하나가 빠졌을 때 남은 것들이 제 표지를 지킨다."""
    old = [("# 1 준비", "b-h001"), ("확인한다.", "b-c001"), ("# 2 칭량", "b-h002"), ("확인한다.", "b-c002"), ("# 3 정리", "b-h003"), ("확인한다.", "b-c003")]
    new = [("# 1 준비", "b-n001"), ("확인한다.", "b-n002"), ("# 2 칭량", "b-n003"), ("# 3 정리", "b-n004"), ("확인한다.", "b-n005")]

    _, renamed = inherit({"ko": write(new)}, {"ko": write(old)})

    assert list_ids(renamed["ko"]) == ["b-h001", "b-c001", "b-h002", "b-h003", "b-c003"]


def test_both_languages_carry_the_same_markers_so_the_pairs_stay_as_read() -> None:
    old_ko = write([(text, f"b-o{index}ab") for index, text in enumerate(KO)])
    old_en = write([(text, f"b-o{index}ab") for index, text in enumerate(EN)])
    # 다시 읽은 것 — 국문은 둘째 문단이, 영문은 넷째 문단이 바뀌었고 다섯째 짝은 새로 생겼다
    ko = [KO[0], "수평계의 기포를 맞춘다.", KO[2], KO[3], "새 문단이다.", KO[4]]
    en = [EN[0], EN[1], EN[2], "Warm up for 60 minutes.", "A new paragraph.", EN[4]]
    new = {"ko": write([(text, f"b-n{index}cd") for index, text in enumerate(ko)]), "en": write([(text, f"b-n{index}cd") for index, text in enumerate(en)])}

    found, renamed = inherit(new, {"ko": old_ko, "en": old_en})

    assert list_ids(renamed["ko"]) == list_ids(renamed["en"]) == ["b-o0ab", "b-o1ab", "b-o2ab", "b-o3ab", "b-n4cd", "b-o4ab"] and found.count == 5
    assert find_missing(renamed["ko"], renamed["en"]) == find_missing(new["ko"], new["en"]) == []


def test_when_the_two_languages_point_at_different_blocks_the_pair_follows_korean() -> None:
    old = {"ko": write([(KO[0], "b-aaaa"), (KO[1], "b-bbbb")]), "en": write([(EN[0], "b-aaaa"), (EN[1], "b-bbbb")])}
    new = {"ko": write([(KO[0], "b-n001"), (KO[1], "b-n002")]), "en": write([(EN[1], "b-n001"), (EN[0], "b-n002")])}  # 영문 두 줄이 바뀌었다

    _, renamed = inherit(new, old)

    assert (list_ids(renamed["ko"]), list_ids(renamed["en"])) == (["b-aaaa", "b-bbbb"], ["b-aaaa", "b-bbbb"])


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


def test_the_document_head_stays_word_for_word_and_the_body_comes_from_word() -> None:
    old = parse_document(HEAD.replace('rev: "3"', 'rev: "4"\nowner: "품질"') + "옛 글. {#b-aaaa}\n")
    word = parse_document('---\ntitle: "다른 제목"\nrev: "2"\n---\n\n# 1 목적 {#b-aaaa}\n')

    kept = keep_head(word.source, word, old)
    without_head = keep_head(word.source, word, parse_document("머리가 없는 글.\n"))

    assert kept == '---\ndoc_no: "SOP-1"\ntitle: "가"\nlang: ko\nrev: "4"\nowner: "품질"\n---\n\n# 1 목적 {#b-aaaa}\n'
    assert without_head == word.source


def test_the_paragraph_numbers_of_the_original_follow_the_markers() -> None:
    found, _ = inherit({"ko": write([(KO[0], "b-n001"), ("새 글.", "b-n002")])}, {"ko": write([(KO[0], "b-aaaa")])})

    assert rename_marks({"ko": {"b-n001": 7, "b-n002": 9}}, found) == {"ko": {"b-aaaa": 7, "b-n002": 9}} and rename_marks(None, found) is None


@pytest.mark.parametrize("seed", range(30))
def test_random_reimports_never_break_a_pair_and_only_the_same_text_inherits(seed: int) -> None:
    """무작위로 고친 두 언어 문서 — 물려받은 뒤에도 짝은 읽은 그대로이고, 표지는 겹치지 않으며, 앞 표지를 받은 블록은 적어도 한 언어에서 글이 같다."""
    rng = random.Random(seed)
    words = ["저울", "분동", "확인", "세척", "값", "온도"]
    size = 40
    base = [(" ".join(rng.choices(words, k=rng.randint(1, 4))) + ".", " ".join(rng.choices(["Check", "Wash", "Weigh", "Record"], k=rng.randint(1, 4))) + ".") for _ in range(size)]
    old = {"ko": write([(ko, f"b-o{index:03d}") for index, (ko, _) in enumerate(base)]), "en": write([(en, f"b-o{index:03d}") for index, (_, en) in enumerate(base)])}
    changed = [(ko if rng.random() < 0.8 else f"{ko} 고침.", en if rng.random() < 0.8 else f"{en} Edited.") for ko, en in rng.sample(base, k=rng.randint(size // 2, size))]
    if rng.random() < 0.5:
        rng.shuffle(changed)
    # 새 표지는 옛 표지와 우연히 겹치기도 한다
    ids = rng.sample([f"b-o{index:03d}" for index in range(size)] + [f"b-n{index:03d}" for index in range(size)], k=len(changed))
    new = {"ko": write([(ko, ids[index]) for index, (ko, _) in enumerate(changed)]), "en": write([(en, ids[index]) for index, (_, en) in enumerate(changed)])}

    found, renamed = inherit(new, old)

    result = {lang: list_ids(text) for lang, text in renamed.items()}
    assert result["ko"] == result["en"] and len(set(result["ko"])) == len(result["ko"])  # 짝은 읽은 그대로 · 겹치지 않음
    assert find_missing(renamed["ko"], renamed["en"]) == find_missing(new["ko"], new["en"])
    old_sides = {lang: build_pair_side(lang, text) for lang, text in old.items()}
    new_sides = {lang: build_pair_side(lang, text) for lang, text in renamed.items()}
    inherited = [block_id for block_id in result["ko"] if block_id in old_sides["ko"].blocks]
    assert len(inherited) == found.count
    for block_id in inherited:
        assert any(new_sides[lang].blocks[block_id].plain == old_sides[lang].blocks[block_id].plain for lang in ("ko", "en"))
    kept = {(ko, en) for ko, en in changed} & set(base)
    assert found.count >= len(kept) // 2  # 두 언어 모두 그대로인 짝의 대부분은 물려받는다(되풀이되는 글끼리 자리가 바뀐 것만 빠진다)


def test_a_document_of_the_same_sentence_ten_thousand_times_ends_quickly() -> None:
    old = write([("확인한다.", f"b-o{index:05d}") for index in range(10_000)])
    new = write([("확인한다.", f"b-n{index:05d}") for index in range(10_000) if index % 7])
    sides: dict[str, dict[str, PairSide]] = {"new": {"ko": build_pair_side("ko", new)}, "old": {"ko": build_pair_side("ko", old)}}

    started = time.perf_counter()
    found = inherit_ids(sides["new"], sides["old"], new_files={}, old_files={}, make_id=make_id)

    assert found.count == len(sides["new"]["ko"].blocks) and time.perf_counter() - started < 2  # 줄마다 앞에서부터 — 제곱이면 분 단위다
