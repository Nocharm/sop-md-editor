"""번역 확인의 대상과 결과의 자리 — 묻지 않는 짝 다섯, 해시 열쇠, 의심이 서는 행, 친 글의 미리보기."""

from datetime import datetime

from app.pairs.rows import build_pair_rows
from app.pairs.verdicts import MAX_PAIR_CHARS, PairVerdict, count_checks, find_exclusion, list_check_pairs, list_suspect_issues, pick_suspect
from tests.pairs import make_side

KO = "# 1 목적 {#b-h001}\n\n원료를 30분 안에 칭량한다. {#b-p001}\n\n같은 글 {#b-p002}\n"
EN = "# 1 Purpose {#b-h001}\n\nWeigh within 30 hours. {#b-p001}\n\n같은 글 {#b-p002}\n"
MEANING = PairVerdict(7, "meaning", "30 hours", "30분", "The time limit differs.", "기한이 다릅니다.")


def exclusion(ko_body: str, en_body: str, block_id: str) -> str | None:
    ko, en = make_side("ko", ko_body), make_side("en", en_body)
    return find_exclusion(en.blocks.get(block_id), ko.blocks.get(block_id))


def test_the_five_pairs_that_are_not_asked_each_have_their_reason() -> None:
    assert exclusion("가 {#b-p001}\n", "A {#b-p001}\n", "b-p009") == "no_partner"
    assert exclusion("가 {#b-p001}\n", "A {#b-p001}\n\nB {#b-p002}\n", "b-p002") == "no_partner"
    assert exclusion("같다 {#b-p001}\n", "같다 {#b-p001}\n", "b-p001") == "same_text"
    assert exclusion("# 가 {#b-p001}\n", "A {#b-p001}\n", "b-p001") == "kind"
    assert exclusion("{#b-t001}\n| a | b |\n|---|---|\n| 1 | 2 |\n", "{#b-t001}\n| a | b | c |\n|---|---|---|\n| 1 | 2 | 3 |\n", "b-t001") == "table_shape"
    assert exclusion("가 {#b-p001 .ai-draft}\n", "A {#b-p001}\n", "b-p001") == "draft"
    assert exclusion("가 {#b-p001}\n", "A {#b-p001 .ai-draft}\n", "b-p001") == "draft"
    assert exclusion("가 {#b-p001}\n", "A {#b-p001}\n", "b-p001") is None


def test_the_key_is_the_text_hash_the_draft_confirmation_uses() -> None:
    en, ko = make_side("en", EN), make_side("ko", KO)

    pairs = list_check_pairs(en, ko)

    assert list(pairs) == ["b-h001", "b-p001"]  # 같은 글인 셋째는 뺀다
    assert pairs["b-p001"].key == (en.blocks["b-p001"].text_hash, ko.blocks["b-p001"].text_hash)
    assert (pairs["b-p001"].kind, pairs["b-p001"].en) == ("text", "Weigh within 30 hours.")


def test_a_table_goes_with_bars_and_slashes() -> None:
    ko = "{#b-t001}\n| 원료 | 칭량 |\n|---|---|\n| 5 mg | 30분 |\n"
    en = "{#b-t001}\n| Material | Weigh |\n|---|---|\n| 5 mg | 30 min |\n"

    pair = list_check_pairs(make_side("en", en), make_side("ko", ko))["b-t001"]

    assert pair.kind == "table" and pair.en == "Material | Weigh / 5 mg | 30 min" and pair.ko == "원료 | 칭량 / 5 mg | 30분"


def test_counts_read_the_hashes_once() -> None:
    en, ko = make_side("en", EN), make_side("ko", KO)
    pairs = list_check_pairs(en, ko)
    closed = PairVerdict(8, "meaning", "", "", "", "", dismissed_by="qa.lead", dismissed_at=datetime(2026, 12, 23))

    none_yet = count_checks(en, ko, pairs, {})
    one_ok = count_checks(en, ko, pairs, {pairs["b-h001"].key: PairVerdict(1, "ok", "", "", "", "")})
    both = count_checks(en, ko, pairs, {pairs["b-h001"].key: closed, pairs["b-p001"].key: MEANING})

    assert (none_yet.seen, none_yet.suspects, len(none_yet.unseen)) == (0, 0, 2)
    assert (one_ok.seen, one_ok.suspects, [pair.block_id for pair in one_ok.unseen]) == (1, 0, ["b-p001"])
    assert (both.seen, both.suspects, both.unseen) == (2, 1, [])  # 닫은 의심은 본 짝이지만 의심 수에는 안 든다


def test_a_row_carries_the_suspect_only_while_both_texts_are_what_was_asked() -> None:
    en, ko = make_side("en", EN), make_side("ko", KO)
    key = list_check_pairs(en, ko)["b-p001"].key
    icons = {"en": {}, "ko": {}}

    rows = {row.block_id: row for row in build_pair_rows(en, ko, icons=icons, verdicts={key: MEANING})}
    changed = make_side("ko", KO.replace("30분", "3분"))
    later = {row.block_id: row for row in build_pair_rows(en, changed, icons=icons, verdicts={key: MEANING})}
    ok = {row.block_id: row for row in build_pair_rows(en, ko, icons=icons, verdicts={key: PairVerdict(9, "ok", "", "", "", "")})}

    assert rows["b-p001"].suspect == MEANING and rows["b-h001"].suspect is None and rows["b-p002"].suspect is None
    assert later["b-p001"].suspect is None  # 글이 바뀌면 다른 열쇠다
    assert ok["b-p001"].suspect is None  # 의심이 없는 짝에는 아무것도 없다
    assert {row.block_id: row.suspect for row in build_pair_rows(en, ko, icons=icons)}["b-p001"] is None


def test_the_preview_issue_names_the_other_words_by_language_and_is_a_third_weight() -> None:
    en, ko = make_side("en", EN), make_side("ko", KO)
    key = list_check_pairs(en, ko)["b-p001"].key

    from_en = list_suspect_issues(en, ko, {key: MEANING})
    from_ko = list_suspect_issues(ko, en, {key: MEANING})
    blank = list_suspect_issues(en, ko, {key: PairVerdict(1, "missing", "", "", "", "")})

    assert [(issue.code, issue.severity, issue.block_id, dict(issue.args)) for issue in from_en] == [("ai_suspect", "suspect", "b-p001", {"mine": "30 hours", "other": "30분"})]
    assert [dict(issue.args) for issue in from_ko] == [{"mine": "30분", "other": "30 hours"}]
    assert [dict(issue.args) for issue in blank] == [{"mine": "—", "other": "—"}]
    assert list_suspect_issues(en, ko, {key: PairVerdict(1, "meaning", "", "", "", "", dismissed_by="qa.lead")}) == []
    assert pick_suspect(en.blocks["b-p001"], ko.blocks["b-p001"], {key: MEANING}, lang="en") == MEANING


def test_a_pair_with_one_side_empty_is_asked_and_one_too_long_is_not() -> None:
    assert exclusion("원료를 칭량한다. {#b-p001}\n", "&nbsp; {#b-p001}\n", "b-p001") is None  # 한쪽 글이 빈 짝은 missing의 재료다
    assert exclusion("가" * MAX_PAIR_CHARS + " {#b-p001}\n", "A {#b-p001}\n", "b-p001") == "too_long"
    assert exclusion("가 {#b-p001}\n", "A {#b-p001}\n", "b-p001") is None


def test_every_pair_that_is_not_asked_is_counted_by_its_reason() -> None:
    ko = "# 1 목적 {#b-h001}\n\n같다 {#b-p001}\n\n초안 {#b-p002 .ai-draft}\n\n# 가 {#b-p003}\n\n한국어에만 {#b-p005}\n\n" + "가" * MAX_PAIR_CHARS + " {#b-p006}\n"
    en = "# 1 Purpose {#b-h001}\n\n같다 {#b-p001}\n\nDraft {#b-p002}\n\nA paragraph {#b-p003}\n\nOnly English {#b-p004}\n\nlong {#b-p006}\n"
    en_side, ko_side = make_side("en", en), make_side("ko", ko)

    counts = count_checks(en_side, ko_side, list_check_pairs(en_side, ko_side), {})

    assert counts.skipped == {"same_text": 1, "draft": 1, "other_kind": 1, "missing": 2, "too_long": 1}
    assert counts.seen + len(counts.unseen) + sum(counts.skipped.values()) == 7  # 두 원문의 블록 짝 모두


def test_an_ok_of_an_older_prompt_is_unseen_but_its_suspect_stays() -> None:
    en, ko = make_side("en", EN), make_side("ko", KO)
    pairs = list_check_pairs(en, ko)
    old_ok = PairVerdict(1, "ok", "", "", "", "", prompt_version=2)
    old_suspect = PairVerdict(2, "meaning", "30 hours", "30분", "", "", prompt_version=2)

    counts = count_checks(en, ko, pairs, {pairs["b-h001"].key: old_ok, pairs["b-p001"].key: old_suspect}, min_prompt_version=3)

    assert [pair.block_id for pair in counts.unseen] == ["b-h001"] and (counts.seen, counts.suspects) == (1, 1)
    assert count_checks(en, ko, pairs, {pairs["b-h001"].key: old_ok}, min_prompt_version=2).unseen[0].block_id == "b-p001"  # 같은 판이면 본 것
