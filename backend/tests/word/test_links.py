"""Links brought over from Word (S13) — bookmarks, cross-references and typed clause numbers become links to the block they mean, the label shows the number the
app counts, nothing is guessed, and the lost-text audit still balances."""

import random
import time

import pytest

from app.dialect import build_doc_tree, check_dialect, parse_document
from app.dialect.link_labels import iter_links
from app.dialect.links import follow_own_labels
from app.dialect.numbers import number_clauses
from app.dialect.positions import read_visible_text
from app.word.draft import ImportDraft
from app.word.links import find_references
from tests.word import docx_factory as f
from tests.word.converting import convert_body, get_source, list_codes, read_body
from tests.word.shapes import CLAUSE, PAREN, STYLES, cell, order_nums, para, row, table

EN_CLAUSE = 21  # 영문 세트가 따로 세는 목록
NUMBERS = {"5.1": "b-0051", "5.3": "b-0053", "5.3.2": "b-0532", "5.3.4": "b-0534", "10.2": "b-0102"}


def mark(name: str, inner: str) -> str:
    return f'<w:bookmarkStart w:id="1" w:name="{name}"/>{inner}<w:bookmarkEnd w:id="1"/>'


def anchor(name: str, text: str) -> str:
    return f'<w:hyperlink w:anchor="{name}">{f.run(text)}</w:hyperlink>'


def make_field(code: str, result: str) -> str:
    begin, middle, end = (f'<w:r><w:fldChar w:fldCharType="{kind}"/></w:r>' for kind in ("begin", "separate", "end"))
    return f"{begin}<w:r><w:instrText> {code} </w:instrText></w:r>{middle}{f.run(result)}{end}"


def simple_field(code: str, result: str) -> str:
    return f'<w:fldSimple w:instr=" {code} ">{f.run(result)}</w:fldSimple>'


def read_links(draft: ImportDraft, lang: str = "") -> list[tuple[str, str]]:
    """(원문에 적힌 이름표, 가리킨 블록의 글) — 앱이 그리는 이름표와 같은지, 갈 곳이 모두 있는지도 본다."""
    parsed = parse_document(get_source(draft, lang))
    assert follow_own_labels(parsed, steps="clause") == [] and not [issue for issue in check_dialect(parsed) if issue.code.startswith("link_")]
    tree = build_doc_tree(parsed, steps="clause")
    blocks = {block["id"]: block for block in _iter_blocks(tree["blocks"])}
    return [(read_visible_text({"t": "para", "c": link["c"]}), read_visible_text(blocks[link["ref"]]).replace("\n", " / ")) for link in iter_links(tree["blocks"])]


def _iter_blocks(blocks: list[dict]) -> list[dict]:  # type: ignore[type-arg]
    found: list[dict] = []  # type: ignore[type-arg]
    for block in blocks:
        found.extend([block] if block.get("id") else [])
        for inner in (block.get("blocks", []), *(item["blocks"] for item in block.get("items", []))):
            found.extend(_iter_blocks(inner))
    return found


def list_notes(draft: ImportDraft) -> list[tuple[str, str, int]]:
    return [(item.code, item.text, item.count) for item in draft.report if item.code in ("reference_linked", "link_plain", "link_lost", "text_lost")]


CHAPTERS = f.numbered("목적", CLAUSE) + f.numbered("준비", CLAUSE, 1) + f.numbered("절차", CLAUSE)


# --- 진짜 링크 ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "link",
    [
        anchor("_Ref1", "2.1 세척"), anchor("_REF1", "2.1 세척"), make_field(r'HYPERLINK \l "_Ref1"', "2.1 세척"), make_field(r'HYPERLINK "" \l "_Ref1" \o "풍선"', "2.1 세척"),
        make_field(r"REF _Ref1 \h", "2.1 세척"), make_field(r"REF _Ref1 \* MERGEFORMAT", "2.1 세척"), simple_field(r"REF _Ref1 \h", "2.1 세척"),
    ],
    ids=["hyperlink", "name in another case", "hyperlink field", "with an empty address", "reference", "with a format switch", "simple field"],
)  # fmt: skip
def test_every_way_word_links_inside_a_document_becomes_a_link(link: str) -> None:
    draft = convert_body(CHAPTERS + para("상세는 ", link, "을 따른다.") + para(mark("_Ref1", f.run("세척")), ppr=numbering_of(CLAUSE, 1)))

    assert read_links(draft) == [("2.1 세척", "세척")] and list_notes(draft) == []


def numbering_of(num_id: int, level: int = 0) -> str:
    return f'<w:numPr><w:ilvl w:val="{level}"/><w:numId w:val="{num_id}"/></w:numPr>'


@pytest.mark.parametrize("switch", [r"\r", r"\n", r"\w", r"\r \h", r"\h \n \* MERGEFORMAT"])
def test_a_reference_to_the_number_shows_the_number_the_app_counts(switch: str) -> None:
    """목록의 "2)"를 가리킨 번호 참조 — 앱에서 그 단계는 2.1.2라 "2)"로 두면 없는 번호를 가리킨다. 글이 바뀌었어도 잃은 글은 아니다."""
    body = CHAPTERS + f.numbered("세척", CLAUSE, 1) + f.numbered("켠다.", PAREN) + para(mark("_Ref2", f.run("헹군다.")), ppr=numbering_of(PAREN)) + para("앞의 ", make_field(f"REF _Ref2 {switch}", "2)"), "를 되풀이한다.")

    draft = convert_body(body)

    assert read_links(draft) == [("2.1.2", "헹군다.")] and "앞의 [2.1.2](#b-0006)를 되풀이한다." in get_source(draft) and "text_lost" not in list_codes(draft)


def test_a_reference_with_a_position_word_keeps_its_words() -> None:
    draft = convert_body(CHAPTERS + para(mark("_Ref1", f.run("세척")), ppr=numbering_of(CLAUSE, 1)) + para(make_field(r"REF _Ref1 \r \p \h", "2.1 위")))

    assert read_links(draft) == [("2.1 위", "세척")]


@pytest.mark.parametrize(
    ("target", "shown"),
    [
        (para(mark("_Ref1", f.run("보통 문단"))), "보통 문단"),
        (para(mark("_Ref1", f.run("항목")), ppr=numbering_of(PAREN)), "항목"),
        (table(2, row("가", "나"), row("다", cell(para(mark("_Ref1", f.run("라")))))), "가\t나 / 다\t라"),
        (para(f.make_drawing_run("photo1.png")) + para(mark("_Ref1", f.run("그림 1. 밸브"))), "그림 1. 밸브"),
        (para(mark("_Ref1", f.run("그림 1. 밸브"))) + para(f.make_drawing_run("photo1.png")), "그림 1. 밸브"),
        ('<w:bookmarkStart w:id="1" w:name="_Ref1"/>' + para("문단 밖에서 시작한 책갈피") + '<w:bookmarkEnd w:id="1"/>', "문단 밖에서 시작한 책갈피"),
        (table(2, row("작업", "내용"), row(cell(para(mark("_Ref1", f.run("2.1")))), "세척"), row("2.2", "건조")), "세척"),
    ],
    ids=["paragraph", "list item", "table cell", "caption below", "caption above", "bookmark outside a paragraph", "number cell of a step table"],
)
def test_a_bookmark_leads_to_the_block_its_paragraph_went_into(target: str, shown: str) -> None:
    draft = convert_body(CHAPTERS + para("앞의 ", anchor("_Ref1", "그곳"), "을 본다.") + target)

    assert read_links(draft) == [("그곳", shown)]


def test_links_to_nothing_and_page_numbers_stay_as_text_and_are_counted_once() -> None:
    toc = para(anchor("_Toc1", "1 목적"), f.run("\t"), make_field(r"PAGEREF _Toc1 \h", "3"), ppr='<w:pStyle w:val="TOC1"/>')
    body = toc + CHAPTERS + para(anchor("_Nope", "없는 곳"), " · ", make_field(r"PAGEREF _Ref1 \h", "7"), "쪽 · ", make_field(r'HYPERLINK "other.docx" \l "_Ref1"', "딴 파일")) + para(mark("_Ref1", f.run("끝")))

    draft = convert_body(body, styles=STYLES + '<w:style w:type="paragraph" w:styleId="TOC1"><w:name w:val="toc 1"/></w:style>')

    assert "없는 곳 · 7쪽 · 딴 파일" in read_body(draft) and read_links(draft) == []
    assert list_notes(draft) == [("link_plain", "없는 곳", 2)]  # 목차의 링크는 목차와 함께 버린 것이라 세지 않는다


def test_a_link_inside_a_shape_is_told_as_text() -> None:
    draft = convert_body(CHAPTERS + para("둘레", f.make_canvas_run(f.make_flow_shape_xml("rect", (0, 0, 900000, 300000), "x").replace(f.p("x"), para(anchor("_Ref1", "도형 속 링크"))))) + para(mark("_Ref1", f.run("끝"))))

    assert ("link_plain", "도형 속 링크", 1) in list_notes(draft)


def test_the_label_follows_a_clause_that_got_another_number() -> None:
    """Word가 3.4라 하던 조항을 앱은 1.2로 센다 — 링크는 블록에 걸고 보이는 번호만 바꾼다."""
    clauses = para("3 절차") + para("3.1 준비") + para("3.2 세척") + para(mark("_Ref1", f.run("3.4 건조")))
    draft = convert_body(clauses + para("다음은 ", anchor("_Ref1", "3.4 건조"), "와 3.4항, ", anchor("_Ref1", "건조 단계"), "를 본다."))

    assert read_links(draft) == [("1.3 건조", "건조"), ("1.3", "건조"), ("건조 단계", "건조")]
    assert list_notes(draft) == [("reference_linked", "3.4항", 1)] and "clause_renumbered" in list_codes(draft)


def test_a_title_without_a_number_can_be_a_target() -> None:
    """부록처럼 번호 없이 들여온 제목 — 이름표는 Word의 글 그대로다."""
    titles = f.p("1 목적", "Heading1") + para(mark("_RefA", f.run("부록. 점검표")), ppr='<w:pStyle w:val="Heading1"/>') + para(mark("_Ref2", f.run("3 절차")), ppr='<w:pStyle w:val="Heading1"/>')
    draft = convert_body(titles + para(anchor("_RefA", "부록. 점검표"), " · ", anchor("_RefA", "1 부록"), " · ", anchor("_Ref2", "3 절차")))

    assert "# 부록. 점검표 {.no-number}" in read_body(draft)
    assert read_links(draft) == [("부록. 점검표", "부록. 점검표"), ("1 부록", "부록. 점검표"), ("2 절차", "절차")]


def test_links_stay_inside_their_language() -> None:
    ko = [f.numbered("목적", CLAUSE), para("이 절차는 저울 사용을 정한다."), f.numbered("절차", CLAUSE), para(mark("_K", f.run("저울을 준비한다."))), para("다시 ", anchor("_K", "준비"), "하고 ", anchor("_E", "영문"), "을 본다.")]
    en = [f.numbered("Purpose", EN_CLAUSE), para("This procedure defines the use of the balance."), f.numbered("Procedure", EN_CLAUSE), para(mark("_E", f.run("Prepare the balance."))), para("Do ", anchor("_E", "the preparation"), " again and see ", anchor("_K", "the Korean text"), ".")]
    draft = convert_body("".join([*ko, *en]), numbering=two_lists(), layout="sets_ko_en")

    assert read_links(draft, "ko") == [("준비", "저울을 준비한다."), ("영문", "저울을 준비한다.")]  # 번역 짝은 같은 표지를 쓴다 — 딴 언어의 책갈피도 제 언어의 짝으로 간다
    assert read_links(draft, "en") == [("the preparation", "Prepare the balance."), ("the Korean text", "Prepare the balance.")]


def two_lists() -> str:
    """언어마다 따로 세는 조항 목록 둘."""
    levels = [("decimal", "%1."), ("decimal", "%1.%2")]
    return order_nums(f.make_list(CLAUSE, levels, [CLAUSE]) + f.make_list(EN_CLAUSE, levels, [EN_CLAUSE]))


# --- 손으로 적은 번호 ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("5.3.2항에 따라 세척한다.", ["5.3.2항에 따라"]), ("세척은 5.3.2 항을 본다.", ["5.3.2 항을"]), ("제5.3.2항", ["제5.3.2항"]), ("상세는 5.3절 참조", ["5.3절"]), ("(5.3.2 참조)", ["5.3.2 참조"]),
        ("5.3.2를 참고하여 한다.", ["5.3.2를 참고"]), ("5.3.2에 따른 세척", ["5.3.2에 따른"]), ("5.3.2의 절차대로 한다.", ["5.3.2의 절차"]), ("5.3에 따라", ["5.3에 따라"]),
        ("See 5.3.2.", ["See 5.3.2"]), ("as in Section 5.3.2 and the log", ["Section 5.3.2"]), ("refer to 5.3.2, then stop", ["refer to 5.3.2"]), ("according to 5.3", ["according to 5.3"]),
        ("clean it per 5.3.2 before use", ["per 5.3.2"]), ("clean it per 5.3.", ["per 5.3"]), ("see also clause 10.2", ["clause 10.2"]), ("Repeat step 5.3.2", ["step 5.3.2"]),
        ("5.3.2 및 5.3.4 참조", ["5.3.2 및 5.3.4 참조"] * 2), ("5.3.2~5.3.4항", ["5.3.2~5.3.4항"] * 2), ("sections 5.1, 5.3 and 10.2", ["sections 5.1, 5.3 and 10.2"] * 3),
        ("본 절차서의 5.3.2항", ["5.3.2항"]), ("SOP-QA-0101의 5.3.2항", ["5.3.2항"]), ("SOP-QA-0095를 읽는다. 세척은 5.3.2 참조", ["5.3.2 참조"]),
    ],
)  # fmt: skip
def test_a_typed_clause_number_used_as_a_reference_is_found(text: str, found: list[str]) -> None:
    references = find_references(text, NUMBERS, doc_no="SOP-QA-0101")

    assert [item.phrase for item in references] == found
    assert all(NUMBERS[text[item.start : item.end]] == item.target for item in references)


@pytest.mark.parametrize(
    "text",
    [
        "5.3.9항에 따라", "5.3.2, 5.3.9 참조", "5항 참조", "5.3.2", "5.3.2 세척을 한다.", "5.3.2 세척 절차에 따라",  # 없는 조항 · 한 마디 · 참조로 쓴 말이 없다
        "5.3 mL 참조", "5.3%에 따라", "농도 5.3에 따라", "pH 5.3에 따라", "압력은 10.2 bar", "per 5.3 tablets", "add 5.3 g per 10.2 mL", "see 5.3 °C", "1,5.3에 따라", "15.3.2항", "5.3.2.1항", "5.3.2a 참조", "약 5.3에 따라", "±5.3에 따라",
        "그림 5.3 참조", "표 5.1 참조", "see Table 5.3", "Rev. 5.3 참조", "첨부 5.3 참조", "Appendix 5.3 참조",
        "SOP-QA-0095 5.3.2 참조", "SOP-QA-0095의 5.3.2항", "SOP-QA-0095 세척 절차, section 5.3.2", "section 5.3.2 of SOP-QA-0095", "SOP-QA-0101과 SOP-QA-0095의 5.3.2항",
        "ISO 9001 5.3.2항", "USP <797> 5.3.2 참조", "21 CFR 5.3.2 참조", "제조사 설명서 5.3.2 참조", "see the user manual, section 5.3.2", "세척 절차서 5.3.2항", "관련 규정 5.3.2항에 따라",
        "5.3.2 항목을 채운다.", "5.3.2 절반을 넣는다.", "5.3 항상 켠다.", "5.3 참고치", "5.3 참고 문서", "5.3 참조 규격", "oversee 5.3.2", "misstep 5.3.2", "#5.3.2항", "v5.3 참조",
    ],
)  # fmt: skip
def test_a_number_that_may_be_something_else_stays_text(text: str) -> None:
    assert find_references(text, NUMBERS, doc_no="SOP-QA-0101") == []


def test_another_document_in_the_same_table_row_or_the_line_above_keeps_the_number_as_text() -> None:
    clauses = f.make_band_table("1", "절차") + para("1.1 준비") + para("1.2 세척")
    rows = table(2, row("근거", "조항"), row("SOP-QA-0095", "1.2항 참조"), row("이 문서", "1.2항 참조"))

    draft = convert_body(clauses + para("SOP-QA-0095 탐침 운전") + para("1.2항에 따라 한다.") + para("그 밖에는 1.2항에 따른다.") + rows)

    assert read_links(draft) == [("1.2", "세척"), ("1.2", "세척")]
    assert "1.2항에 따라 한다." in read_body(draft) and "| SOP-QA-0095 | 1.2항 참조" in read_body(draft)


def test_a_heading_never_links_to_itself_and_code_like_places_are_left() -> None:
    clauses = para("1 목적") + para("1.1 준비 (1.1항 참조)") + para("1.2 세척 (1.1항 참조)")
    shapes = para(f.make_canvas_run(f.make_flow_shape_xml("rect", (0, 0, 900000, 300000), "1.1항 참조")))

    draft = convert_body(clauses + shapes)

    assert [(label, "세척" in get_source(draft).split(f"[{label}]")[0].splitlines()[-1]) for label, _ in read_links(draft)] == [("1.1", True)]
    assert list_notes(draft)[0] == ("reference_linked", "1.1항", 1)


def test_struck_linked_or_split_numbers_are_left_as_they_are() -> None:
    clauses = para("1 목적") + para("1.1 준비") + para("1.2 세척")
    body = para("지운 ", f.run("1.1항 참조", "<w:strike/>"), ", 가른 ", f.run("1.", "<w:b/>"), "2항 참조, 이미 ", anchor("_Nope", "1.1"), "항, 남은 1.2항.")

    draft = convert_body(clauses + body)

    assert read_links(draft) == [("1.1", "준비"), ("1.2", "세척")]  # 갈 곳을 잃은 링크의 번호는 글이 되었다가 손으로 적은 번호로 이어진다


def test_a_number_that_two_clauses_carry_is_not_guessed() -> None:
    """한 언어로 읽은 두 세트 — 2.1이 둘이라 어느 것을 가리켰는지 모른다. 2.3은 하나뿐이라 안다."""
    first = [f.make_band_table("1", "목적"), f.make_band_table("2", "절차"), para("2.1 준비"), para("2.2 세척"), para("2.3 건조"), para("상세는 2.1항 참조, 끝은 2.3항 참조.")]
    second = [f.make_band_table("1", "Purpose"), f.make_band_table("2", "Procedure"), para("2.1 Prepare"), para("2.2 Wash")]

    draft = convert_body("".join([*first, *second]), layout="ko_only")

    assert read_links(draft) == [("2.3", "건조")] and "상세는 2.1항 참조" in read_body(draft)


def test_a_sentence_that_opens_with_a_reference_is_not_taken_for_that_clause() -> None:
    clauses = f.make_band_table("1", "절차") + para("1.1 준비") + para("1.2 세척")

    draft = convert_body(clauses + para("1.2항에 따라 세척한다.") + para("1.1을 참고하여 준비한다."))

    assert read_links(draft) == [("1.2", "세척"), ("1.1", "준비")]
    assert read_body(draft).splitlines()[-3:] == ["[1.2](#b-0003)항에 따라 세척한다.", "", "[1.1](#b-0002)을 참고하여 준비한다."]


def test_random_documents_point_at_the_clause_word_meant() -> None:
    """번호를 건너뛴 Word에서 — 손으로 적은 번호와 상호 참조가 모두 그 번호를 달았던 조항으로 가고, 이름표는 앱이 센 번호이며, 잃은 글이 없다."""
    rng = random.Random(21)
    for _ in range(40):
        lines: list[str] = []
        names: dict[str, str] = {}
        chapter = 0
        for _ in range(rng.randint(3, 5)):
            chapter += 1
            lines.append(f.make_band_table(str(chapter), ("목적", "범위", "책임", "절차", "기록")[chapter - 1]))
            section = 0
            for _ in range(rng.randint(2, 4)):
                section += rng.choice((1, 1, 1, 2))
                number = f"{chapter}.{section}"
                names[number] = f"조항 {chapter}의 {section}"
                lines.append(para(mark(f"_R{chapter}_{section}", f.run(f"{number} {names[number]}"))))
                lines.append("")
        wanted: list[str] = []
        for at in range(len(lines)):
            if lines[at]:
                continue
            number = rng.choice(list(names))
            typed = rng.random() < 0.5
            wanted.append(names[number])
            words = f"본문은 {number}항을 따른다." if typed else ""
            lines[at] = para(words) if typed else para("본문은 ", make_field(rf"REF _R{number.replace('.', '_')} \r \h", number), " 다음이다.")
        draft = convert_body("".join(lines))

        assert [target for _, target in read_links(draft)] == wanted
        labels = {line.block_id: line.label for line in number_clauses(parse_document(get_source(draft)), steps="clause")}
        assert all(labels[link["ref"]] == read_visible_text({"t": "para", "c": link["c"]}) for link in iter_links(build_doc_tree(parse_document(get_source(draft)), steps="clause")["blocks"]))
        assert "text_lost" not in list_codes(draft)


def test_a_paragraph_full_of_references_is_read_in_time_that_follows_its_length() -> None:
    def measure(count: int) -> float:
        text = "5.3.2 참조, " * count
        started = time.perf_counter()
        assert len(find_references(text, NUMBERS)) == count
        return time.perf_counter() - started

    small = min(measure(1_000) for _ in range(3))
    assert min(measure(8_000) for _ in range(3)) < 24 * small  # 여덟 배 길면 여덟 배쯤
