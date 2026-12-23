"""Text pieces of a block (D76) — only words go to the model: clause numbers, list and quote heads, merges, markers and box ids stay behind, and every piece knows where it sits in the source."""

import pytest

from app.ai.segments import Segment, can_replace, is_same_shape, match_segments, needs_translation, read_segments, strip_opaque
from app.pairs import build_pair_side
from tests.pairs import make_side

RICH_KO = r"""# 목적 {#b-0001}

원료를 30분 동안 ±0.5% 이내로 칭량한다. **반드시** :icon[goggles] 보안경을 쓰고 [기준서](https://example.com/a)를 본다. {#b-0002}

## 안전 {#b-0003}

1. 저울을 켠다.
   둘째 줄은 이어진 글이다. {#b-0004}
2. 영점을 맞춘다. {#b-0005}

   ::: why
   편차가 커지면 다시 재야 한다. {#b-0006}
   :::

   - 온도는 25℃ ± 2℃ {#b-0007}
   - 습도는 60% 이하 {#b-0008}

> 인용한 글이 여기 있다.
> 두 줄째 {#b-0009}

::: warning
전원을 끄지 않는다. {#b-0011}

{#b-0012}
| 단계 | 시간 || 비고 |
|:---|---:|---|---|
| 혼합 | 10분 | 5분 | 가\|나 |
| ^^ | 20분 || 두 줄<br>글 |
| 세척 | 3회 | mg | N/A |
:::

7. 단계의 글이다. {#b-0013}

![칭량실 배치도](asset:a-abcd1234) {#b-0014}

{#b-0015}
```mermaid
flowchart TD
    %% grid n1:1,1 n2:2,1 n3:3,1
    n1(["시작"])
    n2["온도 25℃ (±2℃) 확인<br>기록"]
    n3{"기준에 적합한가?"}
    n1 --> n2
    n2 --> n3
    n3 -->|"아니오"| n2
```

끝 문단이다. {#b-0016}
"""


def read_texts(body: str, block_id: str) -> list[tuple[str, str]] | None:
    segments = read_segments(make_side("ko", body), block_id)
    return None if segments is None else [(segment.kind, segment.text) for segment in segments]


def test_every_kind_of_block_gives_its_words_and_nothing_else() -> None:
    texts = {block_id: read_texts(RICH_KO, block_id) for block_id in make_side("ko", RICH_KO).blocks}

    assert texts["b-0001"] == [("heading", "목적")] and texts["b-0003"] == [("heading", "안전")]  # the clause number is not sent
    assert texts["b-0002"] == [("text", "원료를 30분 동안 ±0.5% 이내로 칭량한다. **반드시** :icon[goggles] 보안경을 쓰고 [기준서](https://example.com/a)를 본다.")]
    assert texts["b-0004"] == [("text", "저울을 켠다. 둘째 줄은 이어진 글이다.")]  # one line, without the list head or the indent
    assert texts["b-0009"] == [("text", "인용한 글이 여기 있다. 두 줄째")]  # nor the quote marks
    assert texts["b-0012"] == [("cell", text) for text in ("단계", "시간", "비고", "혼합", "10분", "5분", "가|나", "20분", "두 줄<br>글", "세척", "3회", "mg", "N/A")]
    assert texts["b-0013"] == [("text", "단계의 글이다.")]
    assert texts["b-0014"] == [("caption", "칭량실 배치도")]
    assert texts["b-0015"] == [("label", text) for text in ("시작", "온도 25℃ (±2℃) 확인<br>기록", "기준에 적합한가?", "아니오")]
    sent = " ".join(text for found in texts.values() for _, text in found or [])
    for hidden in ("{#b-", "^^", "||", ":::", "n1", "6.1.1", "asset:", "grid", "- ", "> "):
        assert hidden not in sent


def test_each_piece_sits_where_its_words_are_in_the_source() -> None:
    side = make_side("ko", RICH_KO)

    for block_id in side.blocks:
        for segment in read_segments(side, block_id) or ():
            placed = side.parsed.source[segment.start : segment.end]
            if "\n" not in placed:
                assert placed == segment.raw, block_id
    assert [segment.name for segment in read_segments(side, "b-0015") or ()] == ["n1", "n2", "n3", "n3>n2"]
    assert [segment.lead for segment in read_segments(side, "b-0015") or ()] == ["n1", "n2", "n3", "n3"]
    [step], [heading] = read_segments(side, "b-0013") or (), read_segments(side, "b-0003") or ()
    assert (step.number, step.is_line_start) == ("", True) and (heading.number, heading.is_line_start) == ("1.1", False)  # the counted number goes along to know it again


def test_a_number_still_typed_into_a_heading_is_not_sent() -> None:
    side = make_side("ko", "# 목적 {#b-h001}\n\n## 3.2 안전 {#b-h002}\n\n## 3 way valve {#b-h003}\n")

    [typed], [title] = read_segments(side, "b-h002") or (), read_segments(side, "b-h003") or ()

    assert (typed.text, typed.number, side.parsed.source[typed.start : typed.end]) == ("안전", "1.1", "안전")
    assert title.text == "3 way valve"


@pytest.mark.parametrize(
    "body",
    [
        "첫 줄\\\n굳은 줄바꿈 {#b-p001}\n",
        "첫 줄  \n굳은 줄바꿈 {#b-p001}\n",
        "1.1\n번호만 있는 첫 줄 {#b-p001}\n---\n",
        "{#b-p001}\n```text\n코드\n```\n",
        "{#b-p001}\n```mermaid\nflowchart TD\n    n1[\"가\"] -.-> n2[\"나\"]\n```\n",
        "{#b-p001}\n```mermaid\n그림이 아니다\n```\n",
    ],
    ids=["hard-break", "hard-break-spaces", "number-alone", "code", "unread-line", "not-a-flowchart"],
)
def test_a_block_that_cannot_be_taken_apart_gives_none(body: str) -> None:
    assert read_segments(make_side("ko", body), "b-p001") is None


def test_an_unknown_block_gives_none() -> None:
    assert read_segments(make_side("ko", "글 {#b-p001}\n"), "b-nope") is None


def test_empty_cells_and_text_less_boxes_keep_the_two_languages_in_step() -> None:
    side = make_side("ko", "{#b-t001}\n| 가 |   |\n|---|---|\n| :icon[goggles] | 나 |\n")

    segments = read_segments(side, "b-t001") or ()

    assert [(segment.name, segment.text) for segment in segments] == [("0", "가"), ("1", ""), ("2", ":icon[goggles]"), ("3", "나")]
    chart = "{#b-f001}\n```mermaid\nflowchart TD\n    n1[\"가\"]\n    n1 --> Weigh\n```\n"
    assert [segment.name for segment in read_segments(make_side("ko", chart), "b-f001") or ()] == ["n1"]  # a box without a text of its own has only its id


SHARED = '{#b-f001}\n```mermaid\nflowchart TD\n    n1["칭량"]\n    n2["확인"]\n    n3["n3"]\n    %s\n```\n'


@pytest.mark.parametrize(
    ("line", "name", "lead"),
    [
        ('n1 & n2 -->|"예"| n3', "n1>n3&n2>n3", "n1 & n2"),
        ('n1 -->|"예"| n2 & n3', "n1>n2&n1>n3", "n1"),
        ('n2 & n1 -->|"예"| n3 & n1', "n1>n1&n1>n3&n2>n1&n2>n3", "n2 & n1"),
    ],
)
def test_arrows_that_share_one_text_give_one_piece(line: str, name: str, lead: str) -> None:
    segments = read_segments(make_side("ko", SHARED % line), "b-f001") or ()

    assert [(segment.name, segment.lead, segment.text) for segment in segments[3:]] == [(name, lead, "예")]
    assert len({(segment.start, segment.end) for segment in segments}) == len(segments)  # one place, one piece — or the place would be written twice
    assert segments[2].text == ""  # a box still showing its own id has no text yet


def test_pieces_are_matched_by_name_whatever_the_order() -> None:
    chart = "{#b-f001}\n```mermaid\nflowchart TD\n%s```\n"
    ko = read_segments(make_side("ko", chart % "    n1[\"가\"]\n    n2[\"나\"]\n    n1 --> n2\n"), "b-f001") or ()
    en = read_segments(build_pair_side("en", chart % "    n2[\"B\"]\n    n1[\"A\"]\n    n1 --> n2\n", steps="clause"), "b-f001") or ()
    more = read_segments(build_pair_side("en", chart % "    n2[\"B\"]\n    n1[\"A\"]\n    n3[\"C\"]\n    n1 --> n2\n    n2 --> n3\n", steps="clause"), "b-f001") or ()

    assert is_same_shape(en, ko) and [segment.text for segment in match_segments(en, ko)] == ["A", "B"]
    assert not is_same_shape(more, ko)


@pytest.mark.parametrize(
    ("text", "to_en", "to_ko"),
    [
        ("원료를 칭량한다", True, False),
        ("30분", True, False),
        ("10", False, False),
        ("mg", False, False),
        ("5 mL/min", False, False),
        ("N/A", False, False),
        ("±0.5%", False, False),
        ("SOP-QA-001", False, False),
        ("HPLC", False, False),
        ("Purpose", False, True),
        ("WARNING", False, True),
        ("Weigh the material", False, True),
        ("저울 Balance", True, False),
        (":icon[goggles]", False, False),
        ("`한글 코드`", False, False),
        ("[1](https://example.com/weigh-the-material)", False, False),
        ("<br>", False, False),
        ("", False, False),
    ],
)
def test_only_pieces_with_something_to_translate_are_sent(text: str, to_en: bool, to_ko: bool) -> None:
    assert (needs_translation(text, "en"), needs_translation(text, "ko")) == (to_en, to_ko)


@pytest.mark.parametrize(
    ("lang", "ours", "theirs", "expected"),
    [
        ("en", "", "매일 확인한다", True),  # empty
        ("en", "매일 확인한다", "매일 확인한다", True),  # the copy
        ("en", "HPLC로 확인", "HPLC로 확인", True),
        ("en", "10 mg", "10 mg", True),
        ("en", "매일 확인한다", "매주 확인한다", True),  # an old copy: not a letter of English in it
        ("en", ":icon[goggles] 15분<br>[기준서](https://a.b/c)", "20분", True),  # keys and addresses are not words
        ("en", "Check daily", "매일 확인한다", False),
        ("en", "Check 매일 before use", "매일 사용 전에 확인한다", False),
        ("en", "HPLC로 확인", "HPLC로 매일 확인", False),  # could be a copy, could be someone's — left to the person
        ("en", "N/A", "해당 없음", False),
        ("en", "5 L", "5 리터", False),
        ("en", "Y", "예", False),
        ("en", "15", "10", False),  # someone may have corrected it
        ("en", "15", "10분", False),
        ("en", "-", "해당 없음", False),
        ("en", "See note 1", "", False),
        ("ko", "", "Check daily", True),
        ("ko", "Check daily", "Check daily", True),
        ("ko", "Check daily", "Check weekly", True),
        ("ko", "매일 확인", "Check daily", False),
        ("ko", "매일 Check", "Check daily", False),
        ("ko", "N/A", "Not applicable", False),  # both languages write it so
        ("ko", "5 L", "5 liters", False),
        ("ko", "HPLC", "HPLC system", False),
        ("ko", "15", "10", False),
    ],
)
def test_a_text_is_replaced_only_when_it_is_empty_the_same_or_all_in_the_other_language(lang: str, ours: str, theirs: str, expected: bool) -> None:
    mine, other = (Segment("cell", text, text, 0, len(text)) for text in (ours, theirs))

    assert can_replace(mine, other, lang) is expected


def test_long_hostile_text_is_read_in_linear_time() -> None:
    import time

    started = time.perf_counter()
    for piece in ("](", ":icon[", "<a", "`", "https://", "[" * 3):
        strip_opaque(piece * 60_000)

    assert time.perf_counter() - started < 1.0
