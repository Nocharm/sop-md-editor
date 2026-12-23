"""바꾸기 — 꼴 일곱의 기대 원문(골든)과, 글자 · 머리 칸 · 그림 · 초안의 꼴을 끝에서 끝까지."""

import dataclasses
import hashlib
import pathlib
import re
from collections.abc import Iterable

import pytest

from app import text_input
from app.word import convert as convert_module
from app.word import draft as draft_module
from app.word.draft import ImportDraft
from app.word.types import MAX_SOURCE_CHARS, TOO_LARGE, WordLimits, WordRejected
from app.word.worker import run_word_worker_sync
from tests.word import docx_factory as f
from tests.word.converting import convert, convert_body, list_codes, list_issues, list_shown, read_body
from tests.word.shapes import CLAUSE, EMF, MEDIA, PAREN, build_shapes, cell, hidden_row, icon, para, row, table

GOLDEN = pathlib.Path(__file__).parent / "golden"
HASHES = {name: hashlib.sha256(data).hexdigest() for name, data in {**MEDIA, "diagram.emf": EMF}.items()}
PHOTO = f.make_drawing_run("photo1.png")
# 꼴마다 사람이 볼 것 — (코드, 언어, 블록 표지, 글, 수)
COVER_TEXT = "Summary of Changes for only current version Document No. Ve…"
WARNINGS = {"SHAPE_4_flowcharts": [("flowchart_branch", "warn")]}  # 셋째 합성 흐름도는 판단에서 나가는 선이 하나뿐이다 — 원본 그대로 옮긴 것이라 4단계 검사의 경고가 맞다
REPORTS = {
    "SHAPE_1_band_step_ko_then_en": [
        ("step_head_dropped", "en", "b-0009", "Category | Requirement", 1), ("step_head_dropped", "ko", "b-0009", "구분 | 요구사항", 1),
        ("step_head_dropped", "en", "b-0019", "Activity | Description", 1), ("step_head_dropped", "ko", "b-0019", "단위 업무 | 세부 업무 내용", 1),
        ("step_head_dropped", "en", "b-0033", "Activity | Description", 1), ("step_head_dropped", "ko", "b-0033", "단위 업무 | 세부 업무 내용", 1),
        ("copied_to_both", "", "", COVER_TEXT, 1), ("toc_dropped", "", "", "1. 목적 2", 6), ("header_footer_dropped", "", "", "Standard Operating Procedure SOP-QA-7001 Ver. 31.0", 2),
        ("number_added", "", "", "Appendix 1. 장비 사양", 2),
    ],
    "SHAPE_2_auto_number_interleaved": [
        ("pair_check", "ko", "b-0020", "3.2 점검", 1), ("copied_to_both", "", "", COVER_TEXT, 5), ("number_restyled", "", "", "1) → 3.1.1.1.1", 3),  # 칸마다 "로터 Rotor"인 표를 가른 것은 짐작이다
    ],
    "SHAPE_3_ko_en_two_columns": [
        ("copied_to_both", "", "", "용어 Term 뜻 Definition 영점 Zero 표시가 0인 상태 The display shows 0", 1), ("head_line_dropped", "", "", "SOP-QA-7003 저울 사용 / Balance use", 1),
    ],
    "SHAPE_4_flowcharts": [
        ("flow_draft", "ko", "b-0002", "", 1), ("flow_guessed", "ko", "b-0002", "아니오: 이상 있음? → 작업 시작 / 예: 이상 있음? → 담당 부서에 알림", 2),
        ("flow_draft", "ko", "b-0005", "", 1), ("flow_guessed", "ko", "b-0005", "시작 → 장비 상태 확인 / 장비 상태 확인 → 이상 있음? / 이상 있음? → 담당 부서에 알림 / 이상…", 8),
        ("flow_draft", "ko", "b-0008", "", 1), ("flow_guessed", "ko", "b-0008", "공정 시작 → 7.1.1 장비 상태 확인 / 7.1.1 장비 상태 확인 → 이상 있음? / 이상 있음? →…", 4),
        ("marks_on_picture_lost", "ko", "b-0010", "밸브 A", 2), ("textbox_placed", "ko", "b-0013", "떠 있는 글상자의 글", 1),
    ],
    "SHAPE_5_format_traps": [
        ("value_not_clause", "ko", "b-0012", "2.5 mL 보다 적게 남은 시료를 고른다.", 1), ("value_not_clause", "ko", "b-0013", "0.5 M 염화칼륨 용액은 전극 보관에 쓴다.", 1),
        ("nested_table_moved", "ko", "b-0022", "단계 | 내용 | 기준", 1), ("letter_list_plain", "ko", "b-0028", "a.", 2), ("hidden_dropped", "", "", "보이지 않는 글", 8),
        ("tracked_accepted", "", "", "", 2), ("number_restyled", "", "", "1. → 1.1", 2),
    ],
    "SHAPE_6_page_frame": [("head_line_dropped", "", "", "SOP-QA-7006 틀 표 문서", 1)],
    "SHAPE_7_appendix_auto_numbers": [("number_restyled", "", "", "1. → 3.1", 1), ("number_added", "", "", "Appendix 1. 장비 사양 (Equipment Specification)", 1)],
}


def fill_names(text: str) -> str:
    """골든의 @파일 이름 → 그 파일 내용에서 나온 이름."""
    text = re.sub(r"icon\[@([^\]]+)\]", lambda found: f"icon[w-{HASHES[found[1]][:12]}]", text)
    return re.sub(r"asset:@([^)]+)\)", lambda found: f"asset:a-{HASHES[found[1]][:8]})", text)


@pytest.mark.parametrize("name", REPORTS)
def test_the_seven_shapes_read_as_a_person_would_write_them(name: str) -> None:
    draft = convert(build_shapes()[f"{name}.docx"], file_name=f"{name}.docx")

    paths = {path.name.split(".")[1].replace("md", "ko"): path for path in GOLDEN.glob(f"{name.lower()}.*")}  # 이름.ko.md · 이름.en.md, 한 언어면 이름.md
    assert {source.lang: source.text for source in draft.sources} == {lang: fill_names(path.read_text(encoding="utf-8")) for lang, path in paths.items()}
    assert [(item.code, item.lang, item.block_id, item.text, item.count) for item in draft.report] == REPORTS[name]
    assert list_issues(draft) == WARNINGS.get(name, [])


# --- 글자 하나하나 ---


def _symbol(code: str, font: str = "Symbol") -> str:
    return f'<w:r><w:sym w:font="{font}" w:char="{code}"/></w:r>'


def _script(text: str, kind: str) -> str:
    return f.run(text, f'<w:vertAlign w:val="{kind}script"/>')


def _fraction(over: str, under: str) -> str:
    part = lambda name, text: f"<m:{name}><m:r><m:t>{text}</m:t></m:r></m:{name}>"  # noqa: E731
    return f"<m:oMath><m:f>{part('num', over)}{part('den', under)}</m:f></m:oMath>"


@pytest.mark.parametrize(
    ("xml", "expected", "codes"),
    [
        (para("10", _script("6", "super"), " CFU/mL, H", _script("2", "sub"), "O"), "10⁶ CFU/mL, H₂O", []),
        (para("10", _script("0.5", "super"), " 배"), "10^0.5 배", ["script_plain"]),
        (para("pH 7.0 ", _symbol("F0B1"), " 0.2, ", _symbol("F0B3"), " 95 %, 5 ", _symbol("F06D"), "m, 25 ℃"), "pH 7.0 ± 0.2, ≥ 95 %, 5 μm, 25 ℃", []),
        (para(_symbol("F0FE", "Wingdings"), " 적합 ", _symbol("F0FD", "Wingdings"), " 부적합 ", _symbol("F0A8", "Wingdings"), " 해당 없음"), "■ 적합 ⊠ 부적합 □ 해당 없음", []),
        (f.p("☑ 적합 ☐ 부적합"), "■ 적합 □ 부적합", []),
        (para("뜻 모를 ", _symbol("F04A", "Wingdings")), "뜻 모를 \N{REPLACEMENT CHARACTER}", ["symbol_unknown"]),
        (para("보이는 글", f.run("숨긴 글", "<w:vanish/>")), "보이는 글", ["hidden_dropped"]),
        (para("보이는 글", PHOTO.replace("<w:r>", "<w:r><w:rPr><w:vanish/></w:rPr>", 1)), "보이는 글", ["hidden_object_dropped"]),
        (para("5", f.run("0", '<w:strike/><w:dstrike w:val="0"/>'), " mL"), "5~~0~~ mL", []),
        (f.tracked_paragraph(f.run("노즐을 ") + f.inserted("매일") + f.deleted("매주") + f.run(" 닦는다.")), "노즐을 매일 닦는다.", ["tracked_accepted"]),
        (para("성명: ", f.run("            ", '<w:u w:val="single"/>'), " (서명)"), "성명: \\_\\_\\_\\_ (서명)", ["format_dropped"]),
        (para("온도 ", _fraction("1", "2"), " 배, ", _fraction("a+b", "c")), "온도 1/2 배, 〔a+b/c〕", ["equation_plain"] * 2),
        (f.numbered("목적", CLAUSE) + f.numbered("준비", CLAUSE, 1) + f.numbered("장갑", PAREN), "# 목적\n\n## 준비\n\n1. 장갑", ["number_restyled"]),
    ],
    ids=["scripts", "script without a unicode form", "symbols", "checkboxes", "checkbox chars", "unknown symbol", "hidden", "hidden picture", "strike beside a double strike turned off", "tracked", "blank to fill in", "fractions", "auto numbers"],
)
def test_one_character_at_a_time(xml: str, expected: str, codes: list[str]) -> None:
    draft = convert_body(xml)

    assert (read_body(draft), list_codes(draft)) == (expected, codes)


def test_a_hidden_row_of_a_table_is_reported_with_its_text() -> None:
    draft = convert_body(table(2, row("항목", "값"), hidden_row("옛 무게", "9.9 kg"), row("무게", "7.2 kg")))

    assert re.findall(r"[^|\s-][^|\n]*?(?=\s*\|)", read_body(draft)) == ["항목", "값", "무게", "7.2 kg"]
    assert [(item.code, item.text, item.count) for item in draft.report] == [("hidden_dropped", "옛 무게", 10)]


def test_links_keep_their_address_and_only_web_links_are_links() -> None:
    link = lambda address, text: f'<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText>HYPERLINK "{address}"</w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r>{f.run(text)}<w:r><w:fldChar w:fldCharType="end"/></w:r>'  # noqa: E731

    draft = convert_body(para(link("https://example.com/a?b=1", "사용 안내"), " 와 ", link("file:///C:/secret.docx", "옛 파일")))

    assert read_body(draft) == "[사용 안내](<https://example.com/a?b=1>) 와 옛 파일"


def test_footnotes_are_put_where_they_were_marked() -> None:
    mark = '<w:r><w:footnoteReference w:id="1"/></w:r>'

    draft = convert_body(para("압력을 본다", mark, "."), footnotes=[f.p("게이지 값이 기준이다.")])

    assert read_body(draft) == "압력을 본다 (게이지 값이 기준이다.)."
    assert list_codes(draft) == []


# --- 머리 칸 ---


def read_fields(draft: ImportDraft) -> dict[str, tuple[str, str]]:
    return {field.name: (field.value, field.origin) for field in draft.meta}


COVER = table(2, row("Document No.", "Ver."), row("SOP-QA-0002", "2.0"), row("담당 부서", "품질보증팀"), row("Title", "표지 제목"))


@pytest.mark.parametrize(
    ("body", "headers", "file_name", "expected"),
    [
        (
            COVER, [f.p("Standard Operating Procedure") + f.p("SOP-QA-0001") + f.p("Ver. 1.0")], "SOP-QA-0003 파일 제목 v3.0.docx",
            {"doc_no": ("SOP-QA-0001", "header"), "rev": ("1.0", "header"), "title": ("표지 제목", "cover"), "dept": ("품질보증팀", "cover"), "type": ("SOP", "header")},
        ),
        (COVER, [], "SOP-QA-0003 파일 제목 v3.0.docx", {"doc_no": ("SOP-QA-0002", "cover"), "rev": ("2.0", "cover"), "title": ("표지 제목", "cover")}),
        (f.p("본문"), [], "WI-QA-0003_파일_제목_v3.0.docx", {"doc_no": ("WI-QA-0003", "file_name"), "rev": ("3.0", "file_name"), "title": ("파일 제목", "file_name"), "type": ("WI", "file_name")}),
        (f.p("SOP-QA-0004 저울 사용", "Title"), [], "x.docx", {"doc_no": ("SOP-QA-0004", "line"), "title": ("저울 사용", "title")}),
        (f.p("SOP-QA-0004 - 저울 사용", "Title"), [], "", {"title": ("저울 사용", "title")}),
        (f.p("SOP-QA-0004 -20 °C 보관", "Title"), [], "", {"title": ("-20 °C 보관", "title")}),  # 숫자 앞의 줄표는 가름표가 아니라 영하다
        (f.p("저울 사용 / Balance use", "Title") + f.p("Balance use", "Title"), [], "", {"title": ("저울 사용 / Balance use", "title")}),
        (f.p("본문"), [f.p("작업 지침서")], "", {"doc_no": ("", ""), "title": ("", ""), "rev": ("", ""), "dept": ("", ""), "type": ("WI", "header")}),
    ],
)
def test_head_fields_come_from_the_header_then_the_cover_then_the_file_name(body: str, headers: list[str], file_name: str, expected: dict[str, tuple[str, str]]) -> None:
    fields = read_fields(convert_body(body, headers=headers, file_name=file_name))

    assert {name: fields[name] for name in expected} == expected


def test_the_title_of_a_change_is_not_the_title_of_the_document() -> None:
    body = table(2, row("Document No.", "Ver."), row("SOP-QA-0002", "2.0"), row("Record No.", "Title"), row("CC-0001", "변경 제목"))

    assert read_fields(convert_body(body, file_name="SOP-QA-0002 저울.docx"))["title"] == ("저울", "file_name")


def test_language_follows_the_text_or_the_person() -> None:
    body = f.p("Weigh the sample.") + f.p("Write the value.") + f.p("한글 한 줄")

    drafts = [convert_body(body, **options) for options in ({}, {"layout": "ko_only"})]
    assert [(draft.layout, draft.layout_origin, draft.sources[0].lang) for draft in drafts] == [("en_only", "read", "en"), ("ko_only", "pinned", "ko")]


# --- 그림 ---


def test_pictures_icons_and_unusable_pictures() -> None:
    body = para(PHOTO) + para("앞 ", PHOTO, " 뒤") + para(icon("icon_safety.png"), " 주의") + para(icon("icon_key.png"), " 핵심") + para(f.make_drawing_run("old.tiff"))
    known = {HASHES["icon_key.png"]: "key-point"}

    draft = convert_body(body, media={**MEDIA, "old.tiff": b"II*" + bytes(1) + b"fake"}, icons=known)

    photo, safety = HASHES["photo1.png"], HASHES["icon_safety.png"]
    assert read_body(draft).split("\n\n") == [
        f"![](asset:a-{photo[:8]})", f"앞 ![](asset:a-{photo[:8]}) 뒤", f":icon[w-{safety[:12]}] 주의", ":icon[key-point] 핵심", "〔그림을 넣으세요〕",
    ]
    assert [(image.asset_id, image.sha256, image.kind, image.width_mm, image.block_ids, image.data) for image in draft.images] == [
        (f"a-{photo[:8]}", photo, "png", 25.4, ("b-0001", "b-0002"), MEDIA["photo1.png"]), (f"a-{safety[:8]}", safety, "png", 0.0, ("b-0003",), MEDIA["icon_safety.png"]),
    ]
    assert [(item.sha256, item.key, item.count) for item in draft.icons] == [(safety, f"w-{safety[:12]}", 1)]
    assert [(item.code, item.block_id) for item in draft.report] == [("image_unusable", "b-0005")]


def test_pictures_inside_tables_are_listed_too() -> None:
    draft = convert_body(table(2, row("항목", "그림"), row("밸브", cell(para(PHOTO)))))

    assert [image.block_ids for image in draft.images] == [("b-0001",)]


# --- 초안의 꼴 ---


def _iter_values(value: object) -> Iterable[object]:
    yield value
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        for item in dataclasses.fields(value):
            yield from _iter_values(getattr(value, item.name))
    elif isinstance(value, tuple):
        for item in value:
            yield from _iter_values(item)


def test_the_draft_is_only_data() -> None:
    """자식과 부모 사이를 글과 바이트로 건넌다(W1b) — 사전 · 집합 · 다른 클래스가 끼면 되살릴 때 꼴을 볼 수 없다."""
    known = {item for item in vars(draft_module).values() if isinstance(item, type) and item.__module__ == draft_module.__name__}

    for data in build_shapes().values():
        assert {type(value) for value in _iter_values(convert(data))} <= known | {str, int, float, bytes, tuple}
    assert [item.__name__ for item in known if not item.__dataclass_params__.frozen] == []  # type: ignore[attr-defined]


def test_the_same_file_gives_the_same_draft() -> None:
    for data in build_shapes().values():
        assert convert(data) == convert(data)


def test_block_marks_are_drawn_once_each_even_when_the_source_of_marks_repeats() -> None:
    marks = iter(["b-1111", "b-1111", "b-2222"])

    draft = convert_module.convert_word(f.build_docx(f.p("하나") + f.p("둘")), make_id=lambda: next(marks))

    assert re.findall(r"\{#(b-\w+)\}", draft.sources[0].text) == ["b-1111", "b-2222"]


def test_counts_carry_no_text() -> None:
    """"수만 복사"로 회사 밖에 나갈 수 있는 유일한 값이다(D64)."""
    draft = convert(build_shapes()["SHAPE_5_format_traps.docx"], file_name="SOP-QA-9999 비밀 제목.docx")

    assert all(re.fullmatch(r"[a-z]+\.[a-z_]+", name) and type(number) is int for name, number in draft.counts)
    counts = dict(draft.counts)
    assert (counts["block.table"], counts["table.data"], counts["report.value_not_clause"], counts["chars.lost"]) == (5, 5, 2, 0)


def test_a_source_past_the_editor_limit_is_refused() -> None:
    with pytest.raises(WordRejected) as caught:
        convert_body(f.p("긴 글 " * 100), limits=WordLimits(max_source_chars=200))

    assert caught.value.args == (TOO_LARGE, "source", 200)
    assert MAX_SOURCE_CHARS == text_input.MAX_SOURCE_CHARS  # 편집기가 받는 길이와 같아야 만들 수 있다


def test_a_document_with_nothing_in_it_is_an_empty_source() -> None:
    draft = convert_body("<w:p/>")

    assert (read_body(draft), draft.report, draft.images) == ("", (), ())


def test_a_table_with_only_a_header_row_stays_a_table() -> None:
    for options in ({}, {"layout": "columns"}):  # 두 열 문서라고 못 박아도 번역할 행이 없는 표는 풀지 않는다
        draft = convert_body(table(2, row("국문", "English")), **options)

        assert [text for source in draft.sources for text in list_shown(source.text)] == ["국문", "English"] * len(draft.sources)
        assert "text_lost" not in list_codes(draft)


def test_the_draft_comes_back_from_the_child_process() -> None:
    data = build_shapes()["SHAPE_2_auto_number_interleaved.docx"]

    outcome = run_word_worker_sync(data)

    assert (outcome.outcome, outcome.error_class) == ("ok", None)
    assert isinstance(outcome.value, ImportDraft)
    assert re.sub(r"b-\w+", "b", outcome.value.sources[0].text) == re.sub(r"b-\w+", "b", convert(data).sources[0].text)
