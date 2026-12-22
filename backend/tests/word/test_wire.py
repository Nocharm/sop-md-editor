"""선 위의 꼴 — 초안 ↔ JSON · 그림 덩이, 칸마다 꼴을 보고 어긋나면 WireError(피클 없음)."""

import copy
import json
from dataclasses import replace

import pytest

from app.word import wire
from app.word.draft import DraftField, DraftIcon, DraftImage, DraftSource, ImportDraft, ReportItem

SHA = "ab" * 32


def make_draft() -> ImportDraft:
    return ImportDraft(
        layout="sets_ko_en",
        layout_origin="pinned",
        sources=(DraftSource("en", "# Purpose {#b-1}\n", (("b-1", 7),)), DraftSource("ko", "# 목적\n한글 글 ✓ \U0001f600 {#b-1}\n", (("b-1", 3), ("b-2", 5)))),
        meta=(DraftField("doc_no", "SOP-QA-0001", "header", "en"), DraftField("rev", "", "", "ko")),
        report=(ReportItem("text_lost", "must", "ko", "b-1", "잃은 글", 2), ReportItem("toc_dropped", "note", "", "", "", 1)),
        images=(DraftImage("a-1", SHA, "png", 12.5, ("b-1", "b-2"), b"\x89PNG data"), DraftImage("a-2", "cd" * 32, "emf", 0.0, (), b"")),
        icons=(DraftIcon(SHA, "w-1", 3),),
        counts=(("block.heading", 4), ("table.band", 1)),
    )


def roundtrip(draft: ImportDraft) -> ImportDraft:
    meta, blobs = wire.encode_draft(draft)
    document = wire.parse_meta(meta)
    assert wire.list_blob_sizes(document) == [len(blob) for blob in blobs]
    return wire.build_draft(document, blobs)


def test_a_draft_survives_the_wire_unchanged() -> None:
    draft = make_draft()

    assert roundtrip(draft) == draft


def test_the_meta_carries_no_picture_bytes() -> None:
    meta, blobs = wire.encode_draft(make_draft())

    assert blobs == [b"\x89PNG data", b""]
    assert b"PNG data" not in meta and meta.isascii()


def bad_documents() -> dict[str, dict[str, object]]:
    good = wire.parse_meta(wire.encode_draft(make_draft())[0])
    cases: dict[str, dict[str, object]] = {}

    def mutate(name: str, change) -> None:  # type: ignore[no-untyped-def]
        document = copy.deepcopy(good)
        change(document)
        cases[name] = document

    mutate("missing_key", lambda d: d.pop("icons"))
    mutate("extra_key", lambda d: d.update(extra=1))
    mutate("sources_not_list", lambda d: d.update(sources="x"))
    mutate("source_text_int", lambda d: d["sources"][0].update(text=5))  # type: ignore[index]
    mutate("source_text_nul", lambda d: d["sources"][0].update(text="a\x00b"))  # type: ignore[index]
    mutate("source_text_surrogate", lambda d: d["sources"][0].update(text=chr(0xD800)))  # type: ignore[index]
    mutate("source_too_long", lambda d: d["sources"][0].update(text="x" * (wire.MAX_SOURCE_CHARS + 1)))  # type: ignore[index]
    mutate("source_marks_missing", lambda d: d["sources"][0].pop("marks"))  # type: ignore[index]
    mutate("source_marks_a_map", lambda d: d["sources"][0].update(marks={"b-1": 7}))  # type: ignore[index]
    mutate("source_mark_triple", lambda d: d["sources"][0].update(marks=[["b-1", 7, 8]]))  # type: ignore[index]
    mutate("source_mark_zero", lambda d: d["sources"][0].update(marks=[["b-1", 0]]))  # type: ignore[index]
    mutate("source_mark_text", lambda d: d["sources"][0].update(marks=[["b-1", "7"]]))  # type: ignore[index]
    mutate("source_mark_control_char", lambda d: d["sources"][0].update(marks=[["b-1\nforged", 7]]))  # type: ignore[index]
    mutate("too_many_marks", lambda d: d["sources"][0].update(marks=[["b-1", 7]] * (wire.MAX_MARKS + 1)))  # type: ignore[index]
    mutate("too_many_sources", lambda d: d.update(sources=[d["sources"][0]] * (wire.MAX_SOURCES + 1)))  # type: ignore[index]
    mutate("report_level", lambda d: d["report"][0].update(level="loud"))  # type: ignore[index]
    mutate("report_lang_missing", lambda d: d["report"][0].pop("lang"))  # type: ignore[index]
    mutate("report_lang_empty_for_a_block", lambda d: d["report"][0].update(lang=""))  # type: ignore[index]
    mutate("report_lang_without_a_block", lambda d: d["report"][1].update(lang="ko"))  # type: ignore[index]
    mutate("meta_lang_missing", lambda d: d["meta"][0].pop("lang"))  # type: ignore[index]
    mutate("meta_lang_empty", lambda d: d["meta"][0].update(lang=""))  # type: ignore[index]
    mutate("layout_origin_missing", lambda d: d.pop("layout_origin"))
    mutate("layout_origin_unknown", lambda d: d.update(layout_origin="guessed"))
    mutate("report_count_bool", lambda d: d["report"][0].update(count=True))  # type: ignore[index]
    mutate("report_count_negative", lambda d: d["report"][0].update(count=-1))  # type: ignore[index]
    mutate("report_count_float", lambda d: d["report"][0].update(count=1.5))  # type: ignore[index]
    mutate("report_code_not_a_name", lambda d: d["report"][0].update(code="Text Lost"))  # type: ignore[index]
    mutate("image_size_negative", lambda d: d["images"][0].update(size=-1))  # type: ignore[index]
    mutate("image_size_differs", lambda d: d["images"][0].update(size=3))  # type: ignore[index]
    mutate("image_sha_short", lambda d: d["images"][0].update(sha256="abc"))  # type: ignore[index]
    mutate("image_width_nan_string", lambda d: d["images"][0].update(width_mm="12"))  # type: ignore[index]
    mutate("image_width_huge", lambda d: d["images"][0].update(width_mm=1e9))  # type: ignore[index]
    mutate("image_block_ids_not_strings", lambda d: d["images"][0].update(block_ids=[1]))  # type: ignore[index]
    mutate("counts_pair", lambda d: d.update(counts=[["a", 1, 2]]))
    mutate("counts_value_text", lambda d: d.update(counts=[["a", "1"]]))
    mutate("icons_key_int", lambda d: d["icons"][0].update(key=1))  # type: ignore[index]
    mutate("control_char_in_block_id", lambda d: d["report"][0].update(block_id="b-1\nforged"))  # type: ignore[index]
    mutate("control_char_in_kind", lambda d: d["images"][0].update(kind="png\x1b[2J"))  # type: ignore[index]
    mutate("asset_id_not_a_mark", lambda d: d["images"][0].update(asset_id="../../x"))  # type: ignore[index]
    mutate("huge_int_width", lambda d: d["images"][0].update(width_mm=10**400))  # type: ignore[index]
    mutate("layout_not_a_name", lambda d: d.update(layout="../x"))
    return cases


@pytest.mark.parametrize("name", list(bad_documents()))
def test_a_document_of_the_wrong_shape_is_refused_at_the_field(name: str) -> None:
    document = bad_documents()[name]
    blobs = [b"\x89PNG data", b""]

    with pytest.raises(wire.WireError):
        wire.build_draft(document, blobs)


def test_blob_size_lists_are_checked_before_any_picture_is_read() -> None:
    def sizes(images: object) -> list[int]:
        return wire.list_blob_sizes({"images": images})

    assert sizes([{"size": 0}, {"size": 5}]) == [0, 5]
    for bad in ([{"size": -1}], [{"size": True}], [{"size": 1.0}], [{"size": "5"}], [{}], ["x"], "x", [{"size": 0}] * (wire.MAX_BLOBS + 1), [{"size": 2**40}]):
        with pytest.raises(wire.WireError):
            sizes(bad)


def test_a_million_sizes_are_refused_by_count_not_walked() -> None:
    with pytest.raises(wire.WireError):
        wire.list_blob_sizes({"images": [{"size": 0}] * 1_000_000})


def test_meta_that_is_not_json_or_not_an_object_or_too_deep_is_a_wire_error() -> None:
    for bad in (b"\xff\xfe", b"not json", b"[1]", b"5", b"[" * 200_000, b'{"a": ' * 100_000):
        with pytest.raises(wire.WireError):
            wire.parse_meta(bad)


def test_a_refusal_note_is_checked_like_everything_else() -> None:
    note = wire.build_refusal(json.loads('{"code":"too_large","what":"file","limit":25,"error_class":null}'))

    assert (note.code, note.what, note.limit, note.error_class) == ("too_large", "file", 25, None)
    for bad in ('{"code":5,"what":"","limit":null,"error_class":null}', '{"code":"a","what":"","limit":-1,"error_class":null}', '{"code":"a"}'):
        with pytest.raises(wire.WireError):
            wire.build_refusal(json.loads(bad))


def test_a_long_title_and_other_long_header_fields_pass() -> None:
    draft = make_draft()
    long_meta = (DraftField("title", "긴 제목 " * 5000, "line", "ko"),)
    too_long = (DraftField("title", "x" * (wire.MAX_META_VALUE_CHARS + 1), "", "ko"),)

    assert roundtrip(replace(draft, meta=long_meta)).meta == long_meta
    with pytest.raises(wire.WireError):
        wire.build_draft(wire.parse_meta(wire.encode_draft(replace(draft, meta=too_long))[0]), [image.data for image in draft.images])


def test_the_shape_can_be_checked_without_the_pictures() -> None:
    meta, blobs = wire.encode_draft(make_draft())

    shape_only = wire.build_draft(wire.parse_meta(meta), None)

    assert [i.data for i in shape_only.images] == [b"", b""]
    assert [i.sha256 for i in shape_only.images] == [i.sha256 for i in make_draft().images]
    assert blobs  # 그림 바이트는 따로 간다


def test_a_refusal_note_with_a_control_character_is_refused() -> None:
    with pytest.raises(wire.WireError):
        wire.build_refusal({"code": "a\nb", "what": "", "limit": None, "error_class": None})
