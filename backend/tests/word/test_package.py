"""안전 zip · XML 읽기 · 관계 — 남이 올린 파일에서 막아야 하는 것(항목 수 · 압축 비율 · 경로 · 크기 속임 · 겹친 이름 · 암호 · DTD · 깊이)."""

import dataclasses
import zipfile
from io import BytesIO

import pytest

from app.word.package import OLE_SIGNATURE, parse_xml
from app.word.reader import read_word
from app.word.types import (
    ALT_CHUNK,
    DRM_MARKED,
    ENCRYPTED,
    INVALID_FORMAT,
    INVALID_XML,
    NOT_DOCX,
    NOT_ZIP,
    OLE_CONTAINER,
    PDF,
    TOO_DEEP,
    TOO_LARGE,
    UNSAFE_ZIP,
    ImageRef,
    UnknownGraphic,
    WordLimits,
    WordRejected,
)
from tests.word import docx_factory as f
from tests.word.helpers import (
    build_plain,
    iter_paragraphs,
    make_zip,
    make_zip_with_duplicates,
    patch_zip_headers,
    rewrite_zip,
)

LIMITS = WordLimits()


def reject_code(data: bytes, limits: WordLimits = LIMITS) -> WordRejected:
    with pytest.raises(WordRejected) as caught:
        read_word(data, limits)
    return caught.value


def test_ole_container_pdf_and_not_zip_are_told_apart() -> None:
    assert reject_code(OLE_SIGNATURE + b"\x00" * 100).code == OLE_CONTAINER
    assert reject_code(b"%PDF-1.7 synthetic").code == PDF
    assert reject_code(b"just some text").code == NOT_ZIP
    assert reject_code(b"").code == NOT_ZIP
    assert reject_code(b"DRM-wrapped synthetic header" + b"\x00" * 50).code == DRM_MARKED


def test_file_size_limit_names_what_was_exceeded() -> None:
    data = build_plain("synthetic")

    error = reject_code(data, dataclasses.replace(LIMITS, max_file_bytes=len(data) - 1))

    assert (error.code, error.what, error.limit) == (TOO_LARGE, "file", len(data) - 1)


def test_zip_with_no_word_document_is_not_docx() -> None:
    assert reject_code(make_zip({"hello.txt": b"hi"})).code == NOT_DOCX


def test_entry_count_limit() -> None:
    data = make_zip({f"e{n}.txt": b"x" for n in range(6)})

    error = reject_code(data, dataclasses.replace(LIMITS, max_zip_entries=5))

    assert (error.code, error.what) == (UNSAFE_ZIP, "entries")


def test_unzipped_sum_limit_uses_the_declared_sizes() -> None:
    data = make_zip({"a.bin": b"x" * 600, "b.bin": b"y" * 600})

    error = reject_code(data, dataclasses.replace(LIMITS, max_unzipped_bytes=1000))

    assert (error.code, error.what) == (UNSAFE_ZIP, "unzipped")


def test_compression_ratio_bomb_is_rejected_before_anything_is_read() -> None:
    data = make_zip({"word/document.xml": b"0" * (3 * 1024 * 1024)})  # 3 MiB 0 하나는 수백 배로 줄어든다

    error = reject_code(data)

    assert (error.code, error.what) == (UNSAFE_ZIP, "entry")


@pytest.mark.parametrize("name", ["../evil.xml", "/abs/evil.xml", "C:evil.xml", "word/../../evil.xml", "word\\..\\evil.xml"])
def test_path_escape_names_are_rejected(name: str) -> None:
    data = make_zip({name: b"x", "word/document.xml": b"<x/>"})

    assert reject_code(data).code == UNSAFE_ZIP


def test_duplicate_entry_names_are_rejected_even_when_only_case_differs() -> None:
    for names in (["word/document.xml", "word/document.xml"], ["word/document.xml", "WORD/Document.xml"]):
        assert reject_code(make_zip_with_duplicates(names)).what == "duplicate"


def test_encrypted_entry_flag_is_rejected() -> None:
    data = patch_zip_headers(build_plain("synthetic"), flag_bits=0x1)

    assert reject_code(data).code == ENCRYPTED


def test_entry_size_lie_is_rejected() -> None:
    # 머리에는 작은 풀린 크기를 적고 실제 흐름은 더 크다 — 선언 크기까지만 풀면 CRC가 맞지 않는다
    data = patch_zip_headers(build_plain("synthetic " * 50), file_size=40)

    error = reject_code(data, dataclasses.replace(LIMITS, max_xml_part_bytes=10_000))

    assert (error.code, error.what) == (UNSAFE_ZIP, "size_lie")


def test_declared_part_size_over_the_limit_is_rejected_without_reading() -> None:
    data = build_plain("synthetic " * 100)

    error = reject_code(data, dataclasses.replace(LIMITS, max_document_xml_bytes=200))

    assert (error.code, error.what, error.limit) == (TOO_LARGE, "part", 200)


def test_alt_chunk_is_rejected() -> None:
    body = '<w:altChunk r:id="rIdAltChunk1"/><w:p><w:r><w:t>Synthetic</w:t></w:r></w:p>'

    assert reject_code(f.build_docx(body, alt_chunks=["<html><body>x</body></html>"])).code == ALT_CHUNK


def test_missing_related_part_is_rejected_not_skipped() -> None:
    data = rewrite_zip(f.build_docx(f.p("synthetic"), headers=[f.p("header")]), {"word/header1.xml": None})  # 관계는 남고 부분이 없다

    assert reject_code(data).code == INVALID_FORMAT


def test_missing_styles_part_reads_with_an_empty_style_table() -> None:
    tree = read_word(rewrite_zip(build_plain("synthetic"), {"word/styles.xml": None}))

    assert [p.style_name for p in iter_paragraphs(tree.body)] == [""]


# --- XML ---

DTD_FORMS = {
    "internal_entity": b'<?xml version="1.0"?><!DOCTYPE d [<!ENTITY e "boom">]><d>&e;</d>',
    "external_entity": b'<?xml version="1.0"?><!DOCTYPE d [<!ENTITY e SYSTEM "file:///etc/passwd">]><d>&e;</d>',
    "billion_laughs": (
        b'<?xml version="1.0"?><!DOCTYPE l [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">'
        b'<!ENTITY c "&b;&b;&b;&b;&b;&b;&b;&b;&b;&b;">]><l>&c;</l>'
    ),
    "utf16": '<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE d [<!ENTITY e "boom">]><d>&e;</d>'.encode("utf-16"),
    "doctype_only": b"<!DOCTYPE d><d/>",
}


@pytest.mark.parametrize("name", list(DTD_FORMS))
def test_parse_xml_rejects_every_dtd_form(name: str) -> None:
    with pytest.raises(WordRejected) as caught:
        parse_xml(DTD_FORMS[name], LIMITS)

    assert (caught.value.code, caught.value.what) == (INVALID_XML, "dtd")


def test_dtd_in_the_document_part_is_rejected_by_the_whole_reader() -> None:
    data = rewrite_zip(build_plain("synthetic"), {"word/document.xml": DTD_FORMS["external_entity"]})

    assert reject_code(data).what == "dtd"


def test_parse_xml_reads_plain_xml_and_rejects_broken_xml() -> None:
    assert parse_xml(b"<a><b/></a>", LIMITS).tag == "a"
    for broken in (b"<a>", b"not xml", b"<a><b></a>", b"<p:a/>"):
        with pytest.raises(WordRejected) as caught:
            parse_xml(broken, LIMITS)
        assert caught.value.code == INVALID_XML


def test_xml_depth_limit_stops_before_the_tree_is_built() -> None:
    deep = b"<a>" * 30 + b"</a>" * 30

    with pytest.raises(WordRejected) as caught:
        parse_xml(deep, dataclasses.replace(LIMITS, max_xml_depth=20))

    assert (caught.value.code, caught.value.what) == (TOO_DEEP, "depth")


def test_xml_element_count_limit() -> None:
    wide = b"<a>" + b"<b/>" * 50 + b"</a>"

    with pytest.raises(WordRejected) as caught:
        parse_xml(wide, dataclasses.replace(LIMITS, max_xml_elements=40))

    assert (caught.value.code, caught.value.what) == (TOO_LARGE, "elements")


def test_default_depth_rejects_a_bomb_of_nested_wrappers() -> None:
    body = "<w:sdt><w:sdtContent>" * 150 + f.p("deep") + "</w:sdtContent></w:sdt>" * 150

    assert reject_code(f.build_docx(body)).code == TOO_DEEP


def test_nested_wrappers_below_the_limit_read_fine() -> None:
    body = "<w:sdt><w:sdtContent>" * 40 + f.p("deep") + "</w:sdtContent></w:sdt>" * 40

    tree = read_word(f.build_docx(body))

    assert [p.runs[0].text for p in iter_paragraphs(tree.body)] == ["deep"]  # type: ignore[union-attr]


# --- 관계 ---


def test_relationships_to_outside_addresses_are_never_opened() -> None:
    drawing = f.make_drawing_run("x.png").replace("rIdMedia_x_png", "rIdOut")
    drawing_in = f.make_drawing_run("y.png").replace("rIdMedia_y_png", "rIdEscape")
    drawing_url = f.make_drawing_run("z.png").replace("rIdMedia_z_png", "rIdScheme")
    data = f.build_docx(f"<w:p>{drawing}{drawing_in}{drawing_url}</w:p>")
    rels = zipfile.ZipFile(BytesIO(data)).read("word/_rels/document.xml.rels").decode()
    extra = (
        '<Relationship Id="rIdOut" Type="http://x/image" Target="http://example.test/a.png" TargetMode="External"/>'
        '<Relationship Id="rIdEscape" Type="http://x/image" Target="../../../etc/passwd"/>'
        '<Relationship Id="rIdScheme" Type="http://x/image" Target="file:///etc/passwd"/>'
    )
    data = rewrite_zip(data, {"word/_rels/document.xml.rels": rels.replace("</Relationships>", extra + "</Relationships>").encode()})

    tree = read_word(data)

    runs = [run for p in iter_paragraphs(tree.body) for run in p.runs]
    assert runs == [
        ImageRef(None, cx=914400, cy=914400, is_linked=True),
        UnknownGraphic("image_missing"),  # 꾸러미 밖으로 나가는 안쪽 경로 — 열지 않고, 그림이 있었다는 표시만
        ImageRef(None, cx=914400, cy=914400, is_linked=True),  # 주소 꼴(file:)은 바깥이다
    ]
    assert tree.images == ()
