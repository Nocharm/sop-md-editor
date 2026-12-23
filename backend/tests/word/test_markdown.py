"""쓰기 — 이스케이프 · 서식 · 목록 번호 · 표 병합이 되읽어도 같은지, 다르면 서식을 덜고 그래도 다르면 말하는지(D60)."""

import itertools
import random
from collections.abc import Sequence

import pytest

from app.dialect import build_doc_tree, check_dialect, parse_document
from app.dialect.positions import iter_visible_runs
from app.templates.numbering import check_numbering
from app.word.blocks import Block, CellText, TableText
from app.word.markdown import Written, write_inline, write_source
from app.word.text import Piece, make_pieces, tidy_pieces
from tests.word.converting import list_shown

META = {"doc_no": "SOP-QA-0001", "title": "합성 문서", "type": "SOP", "rev": "1.0", "dept": ""}
PLACES = ("para", "heading", "item", "number", "cell", "head", "caption", "bold", "strike")
# 방언이 표시로 읽을 수 있는 글 — 어디에 놓여도 글자 그대로 보여야 한다
MARKUP = (
    "![x](asset:a-12345678)", "{#b-0001}", "글 {#b-0001}", "$a_1$ + $b_1$", "$$", "\x60code\x60", "\x60\x60\x60mermaid", ":::why", ":::", "<br>", "&nbsp;", "&#35;", "https://example.com/a_b_c?x=1&y=2",
    "a@b.com", '(c) -- ... "겹"', "1986. 여름", "1. ", "-", "*", "***", "______", "= = =", "|", "|-|-|", "^^", "a || b", "\\", "a\\", "C:\\temp\\x", "\\|", "# ", "###### 여섯", "[ ] 할 일", "[^1]", "[a]: b",
    "~~~", "H~2~O", "==강조==", "> 인용", "<!-- 주석 -->", "</p>", "<https://a.b>", "**굵게**", "_기울임_", "2 * 3 * 4", "5*3*2", "끝에 *", "가_나_다", "__init__", "50~~60", "a|b|c", "[링크](http://a.b)", "---", "+++",
)


def write(*blocks: Block, lang: str = "ko") -> Written:
    ids = itertools.count(1)
    return write_source(META, [(f"b-{next(ids):04d}", block) for block in blocks], lang, steps="clause")


def body_of(written: Written) -> str:
    return written.source.split("---\n", 2)[2].strip("\n")


def grid_of(*rows: Sequence[str], header_rows: int = 1) -> TableText:
    return TableText(tuple(tuple(CellText((tuple(make_pieces(text)),) if text else ()) for text in line) for line in rows), header_rows, header_rows == 0)


def build_block(place: str, text: str) -> Block:
    pieces = make_pieces(text)
    if place == "heading":
        return Block("heading", pieces=pieces, parts=(1,), level=1)
    if place in ("item", "number"):
        return Block("para", pieces=pieces, marker="-" if place == "item" else "1", value=3, depth=1)
    if place in ("cell", "head"):
        return Block("table", table=grid_of(*[("가", "나"), (text, "다")][:: 1 if place == "cell" else -1]))
    if place == "caption":
        return Block("figure", image=Piece("image", key="a-12345678"), captions=[pieces])
    if place in ("bold", "strike"):
        return Block("para", pieces=[Piece("text", "앞 "), *(Piece("text", piece.text, **{place: True}) for piece in pieces), Piece("text", "뒤")])
    return Block("para", pieces=pieces)


@pytest.mark.parametrize("place", PLACES)
def test_text_that_looks_like_markup_is_shown_as_it_is(place: str) -> None:
    for text in MARKUP:
        if (place, text) == ("strike", "~~~"):
            continue  # 물결표로 끝나는 취소선은 못 쓴다 — 아래 "cannot_stay_struck"
        written = write(Block("para", pieces=make_pieces("앞 문단")), build_block(place, text), Block("para", pieces=make_pieces("뒤 문단")))

        shown = list_shown(written.source)
        assert [finding for _, finding in written.findings if (place, finding.code) != ("strike", "strike_lost")] == [], text  # 부호로 끝나고 글자가 붙은 취소선은 다 옮길 수 없다
        assert [issue for issue in check_dialect(parse_document(written.source)) if issue.severity == "block"] == [], text
        assert any(text.strip() in line for line in shown), (text, shown)
        assert (shown[0], shown[-1]) == ("앞 문단", "뒤 문단"), text


def test_text_is_escaped_only_where_its_meaning_would_change() -> None:
    pieces = make_pieces("압력 5 * 3 = 15, a_b, 50~60 %, C:\\temp, [주의] 1.5 배")

    assert write_inline(pieces, "ko") == "압력 5 * 3 = 15, a_b, 50~60 %, C:\\temp, [주의] 1.5 배"


@pytest.mark.parametrize(
    ("pieces", "expected"),
    [
        ([Piece("text", "(주의)", bold=True), Piece("text", "는")], "(**주의**)는"),  # 강조가 문장부호로 끝나고 글자가 붙으면 CommonMark가 읽지 않는다
        ([Piece("text", "굵게 ", bold=True), Piece("text", "뒤")], "**굵게** 뒤"),
        ([Piece("text", "값", bold=True), Piece("text", " · "), Piece("text", "뜻", italic=True)], "**값** · *뜻*"),
        ([Piece("text", "안내", href="https://example.com/a b?x=(1)")], "[안내](<https://example.com/a%20b?x=(1)>)"),
        ([Piece("icon", key="safety"), Piece("text", " 주의")], ":icon[safety] 주의"),
    ],
)
def test_formats(pieces: list[Piece], expected: str) -> None:
    assert write_inline(pieces, "ko") == expected


def test_titles_lose_the_look_their_style_gave_them() -> None:
    slanted = [Piece("text", "점검", bold=True, italic=True)]
    mixed = [Piece("text", "균 "), Piece("text", "E. coli", bold=True, italic=True)]

    assert write_inline(slanted, "ko", is_title=True) == "점검"
    assert write_inline(mixed, "ko", is_title=True) == "균 *E. coli*"  # 한 낱말만 기울인 것은 뜻이 있다


def test_struck_text_stays_struck_when_other_formats_cannot_be_written() -> None:
    written = write(Block("para", pieces=[Piece("text", "매주", bold=True, strike=True), Piece("text", "매일 점검")]))

    assert body_of(written) == "~~매주~~매일 점검 {#b-0001}"
    assert written.findings == ()


def test_a_tilde_before_struck_text_does_not_open_a_code_block() -> None:
    """~ 뒤의 ~~지운 글~~은 줄 머리에서 울타리 ~~~로 읽혀 문서 끝까지 코드가 된다."""
    written = write(Block("para", pieces=[Piece("text", "~"), Piece("text", "지운 글", strike=True)]))

    assert body_of(written) == "\\~~~지운 글~~ {#b-0001}" and written.findings == ()


def test_struck_text_that_cannot_stay_struck_is_reported() -> None:
    written = write(Block("para", pieces=[Piece("text", "지운 값 ~", strike=True)]))

    assert list_shown(written.source) == ["지운 값 ~"]
    assert [(finding.code, finding.text) for _, finding in written.findings] == [("strike_lost", "지운 값 ~")]


def test_text_the_dialect_cannot_hold_is_reported_not_hidden() -> None:
    written = write(Block("para", pieces=make_pieces("글 :icon[why] 자리")))

    assert [(block_id, finding.code, finding.text) for block_id, finding in written.findings] == [("b-0001", "text_lost", "글 :icon[why] 자리")]


@pytest.mark.parametrize("numbers", [[1, 2, 3], [4, 5], [1, 2, 1, 2], [1, 3, 2, 9], [2, 1, 1]])
def test_list_numbers_survive_reading_back(numbers: list[int]) -> None:
    written = write(*(Block("para", pieces=make_pieces(f"항목 {number}"), marker="1", value=number, depth=1) for number in numbers))

    lists = [block for block in build_doc_tree(parse_document(written.source), steps="clause")["blocks"] if block["t"] == "list"]
    assert [block["start"] + index for block in lists for index in range(len(block["items"]))] == numbers
    assert written.findings == ()


def test_a_nested_list_may_start_at_any_number() -> None:
    items = [("1", 1, 1), ("1", 3, 2), ("-", 0, 3), ("1", 2, 1)]
    written = write(*(Block("para", pieces=make_pieces("항목"), marker=marker, value=value, depth=depth) for marker, value, depth in items))

    assert body_of(written) == "1. 항목 {#b-0001}\n\n   3. 항목 {#b-0002}\n      - 항목 {#b-0003}\n2. 항목 {#b-0004}"
    assert written.findings == ()


def test_rows_of_headers_fold_into_one_and_an_empty_header_is_written_for_none() -> None:
    head = TableText(
        (
            (CellText((tuple(make_pieces("항목")),), 1, 2), CellText((tuple(make_pieces("온도")),), 2, 1), CellText(is_covered=True)),
            (CellText(is_covered=True), CellText((tuple(make_pieces("하한")),)), CellText((tuple(make_pieces("상한")),))),
            tuple(CellText((tuple(make_pieces(text)),)) for text in ("냉장", "2", "8")),
        ),
        2, False,
    )
    lines = body_of(write(Block("table", table=head), Block("table", table=grid_of(("가", "나"), header_rows=0)))).split("\n")

    assert lines[1] == "| 항목 | 온도 / 하한 | 온도 / 상한 |"
    assert lines[6:] == ["|     |     |", "| --- | --- |", "| 가  | 나  |"]


def test_merges_that_cannot_be_drawn_are_opened_up_and_reported() -> None:
    cell = CellText((tuple(make_pieces("가")),), 1, 3)  # 표 끝을 넘는 세로 병합
    table = TableText(((cell, CellText((tuple(make_pieces("나")),))), (CellText(is_covered=True), CellText((tuple(make_pieces("다")),)))), 1, False)

    written = write(Block("table", table=table))

    assert list_shown(written.source) == ["가", "나", "", "다"]
    assert [finding.code for _, finding in written.findings] == ["table_reshaped"]


def test_long_cells_do_not_stretch_the_other_rows() -> None:
    lines = body_of(write(Block("table", table=grid_of(("항목", "값"), ("무게", "긴 글 " * 100))))).split("\n")

    assert max(map(len, lines[1:3])) < 60


def test_the_front_matter_keeps_quotes_colons_and_dashes() -> None:
    meta = {**META, "title": '저울: "사용" --- \\ # 1', "doc_no": "", "dept": "품질: 1팀"}

    written = write_source(meta, [], "en", steps="clause")

    front = parse_document(written.source).front_matter
    assert {name: front[name] for name in meta} == meta
    assert front["lang"] == "en"
    assert written.findings == ()


# --- 조항 번호 ---


def test_a_clause_number_is_handed_back_not_written() -> None:
    written = write(Block("heading", pieces=make_pieces("세척"), parts=(5, 3), level=2), Block("para", pieces=make_pieces("닦는다.")))

    assert body_of(written) == "## 세척 {#b-0001}\n\n닦는다. {#b-0002}"
    assert (written.numbers, written.findings) == ({"b-0001": "5.3"}, ())


def test_a_title_that_starts_like_its_own_number_is_not_taken_for_a_typed_one() -> None:
    """"2.1 | 2.5 배 농축"에서 뗀 번호는 2.1뿐이다 — 2.5를 사람이 적은 번호로 보면 고침 하나로 값이 사라진다."""
    titles = {(2,): "농축", (2, 1): "2.5 배 농축", (2, 2): "3 way 밸브"}
    written = write(*(Block("heading", pieces=make_pieces(text), parts=parts, level=len(parts)) for parts, text in titles.items()))

    assert body_of(written) == "# 농축 {#b-0001}\n\n## 2\\.5 배 농축 {#b-0002}\n\n## 3 way 밸브 {#b-0003}"
    assert list_shown(written.source) == ["1 농축", "1.1 2.5 배 농축", "1.2 3 way 밸브"]
    assert check_numbering(parse_document(written.source), severity="block") == []


# --- 취소선 · 링크 ---

BITS = ("압력", "2 bar", "(주의)", "–8", "%", " ", "±2", "*", "~", "[", "을", "3 °C", "“값”", ".", "a_b", "")


def _draw_pieces(rng: random.Random) -> list[Piece]:
    pieces = []
    for _ in range(rng.randint(1, 6)):
        style = {name: rng.random() < 0.3 for name in ("strike", "bold", "italic")}
        pieces.append(Piece("text", "".join(rng.choices(BITS, k=rng.randint(1, 3))), href=rng.choice(("", "", "", "https://a.b/c_d?e=1&f")), **style))
    return tidy_pieces([*pieces, Piece("text", "끝")])


@pytest.mark.parametrize("group", range(4))
def test_struck_text_stays_struck_or_is_reported_and_live_text_stays_live(group: int) -> None:
    """부호 · 굵게 · 링크와 뒤섞인 취소선 — 되읽은 화면에서 글자마다 본다."""
    for seed in range(group * 400, (group + 1) * 400):
        rng = random.Random(seed)
        pieces = _draw_pieces(rng)
        block = rng.choice([Block("para", pieces=pieces), Block("heading", pieces=pieces, parts=(1,), level=1), Block("table", table=TableText(((CellText((tuple(pieces),)),),), 1, True))])

        written = write(block)

        shown = [
            (char, any(name == "strike" for name, _ in marks), next((value or char for name, value in marks if name == "link"), ""))
            for node in build_doc_tree(parse_document(written.source), steps="clause")["blocks"] for text, marks in iter_visible_runs(node) for char in text if not char.isspace()
        ]
        wanted = [(char, piece.strike, piece.href) for piece in pieces for char in piece.text if not char.isspace()]
        lost = {code: "".join(finding.text for _, finding in written.findings if finding.code == code) for code in ("strike_lost", "link_lost")}
        assert [char for char, _, _ in shown] == [char for char, _, _ in wanted], seed
        assert [char for (char, is_struck, _), (_, was_struck, _) in zip(shown, wanted, strict=True) if is_struck and not was_struck] == [], seed
        assert [char for (char, is_struck, _), (_, was_struck, _) in zip(shown, wanted, strict=True) if was_struck and not is_struck and char not in lost["strike_lost"]] == [], seed
        assert all(bool(address) == bool(href) or href in lost["link_lost"] for (_, _, address), (_, _, href) in zip(shown, wanted, strict=True)), seed


def test_places_without_a_picture_say_so_in_their_language() -> None:
    blocks = [Block("place"), Block("place", texts=["시작", "끝"])]

    assert [list_shown(write(*blocks, lang=lang).source) for lang in ("ko", "en")] == [
        ["〔그림을 넣으세요〕", "〔도형: 시작 / 끝〕"], ["〔Insert the picture here〕", "〔Drawing: 시작 / 끝〕"],
    ]
