"""스모크 23~26이 올리는 합성 Word 다섯과 출력물 PDF — 배치 · 짝 막음 0 · 꼭 볼 것의 수와 종류 · 거절 코드 셋 · EMF가 브라우저 변환을 기다리는 그림으로 잡히는지, 종이가 Word와
같은 글을 같은 차례로 담았는지, 매번 같은 바이트인지.

스모크가 기대하는 수를 여기서 먼저 못 박는다(frontend/scripts/pw-smoke.mjs의 MUST_BEFORE_PNG · MUST_AFTER_PNG).
"""

import itertools
import json
import re
import struct
from collections import Counter
from pathlib import Path

from fastapi.testclient import TestClient

from app.dialect import parse_document
from app.dialect.numbers import number_clauses
from app.word.reader import read_word
from app.word.text import iter_paragraphs, read_raw
from app.word.types import Paragraph
from scripts import make_import_samples as samples
from tests.imports import call, choose_icons, create_document, get_preview, read_import, refuse_code, upload
from tests.imports import print_sample
from tests.imports.test_choices import read_source
from tests.imports.test_import_flow import list_preview_checks
from tests.media import post_icon
from tests.pdf import read_pdf_pages
from tests.word import docx_factory as f
from tests.word.shapes import png

MUST_BEFORE_PNG = {"step_head_dropped": 6}  # 단계 표의 머리 행(Activity | Description …) 여섯을 버렸다고 알린다
MUST_AFTER_PNG = {"step_head_dropped": 6, "image_redrawn": 1}  # 브라우저가 EMF를 PNG로 바꿔 올리면 다시 그린 그림 하나가 더해진다


def count_musts(view: dict) -> Counter[str]:  # type: ignore[type-arg]
    return Counter(item["code"] for item in view["report"] if item["level"] == "must")


def upload_sample(client: TestClient, name: str, data: bytes | None = None, login_id: str = "qa.member") -> dict:  # type: ignore[type-arg]
    return read_import(client, data if data is not None else samples.build_samples()[name], login_id, name=name)


def test_the_sop_is_two_sets_with_no_pair_blocking_and_one_picture_to_convert(client: TestClient) -> None:
    view = upload_sample(client, samples.SOP_NAME)

    assert (view["layout"], view["is_layout_pinned"], view["langs"]) == ("sets_ko_en", False, ["en", "ko"])
    assert {lang: (found["doc_no"]["value"], found["rev"]["value"], found["type"]["value"]) for lang, found in view["head"].items()} == {"en": (samples.SOP_NO, "4.0", "SOP"), "ko": (samples.SOP_NO, "4.0", "SOP")}
    assert (view["head"]["ko"]["title"]["value"], view["head"]["en"]["title"]["value"]) == ("합성 탱크 운전", "Operation of Synthetic Tank")
    assert [(entry["block"], entry["warn"]) for entry in (view["checks"]["ko"], view["checks"]["en"])] == [(0, 3), (0, 3)]  # 짝 막음 0
    assert count_musts(view) == MUST_BEFORE_PNG and {item["code"] for item in view["report"]} == {"step_head_dropped", "head_line_dropped", "header_footer_dropped", "reference_linked"}
    assert [(icon["count"], icon["choice"], icon["from_alias"]) for icon in view["icons"]] == [(2, None, False)]
    [emf] = view["images"]
    assert (emf["kind"], emf["needs_png"], view["images_pending"]) == ("emf", True, 1)
    assert (view["counts"]["pair.matched"], view["counts"]["table.band"], view["counts"]["table.steps"], view["counts"]["image.emf"]) == (39, 18, 4, 1)


def test_the_four_links_of_the_sop_lead_to_the_same_clauses_in_both_languages(client: TestClient) -> None:
    """상호 참조(5.1.1) · 하이퍼링크(표 1) · 손으로 적은 번호 둘 — Word에서 하던 대로 앱에서도 눌린다."""
    view = upload_sample(client, samples.SOP_NAME)

    links = {lang: re.findall(r'<a class="md-ref" href="#(b-\w+)" data-ref="\1">([^<]+)</a>', get_preview(client, view["id"], lang)["html"]) for lang in ("ko", "en")}

    assert [label for _, label in links["ko"]] == ["5.2.2", "표 1", "5.1.2", "5.1.1"] and [label for _, label in links["en"]] == ["5.2.2", "Table 1", "5.1.2", "5.1.1"]
    assert [target for target, _ in links["ko"]] == [target for target, _ in links["en"]]
    assert [(item["level"], item["count"]) for item in view["report"] if item["code"] == "reference_linked"] == [("note", 4)]


def test_the_emf_is_a_real_drawing_that_walks_to_its_end() -> None:
    """기록 크기가 이어져 맨 끝 EMR_EOF에서 파일 길이와 맞아야 브라우저의 변환기가 그린다 — 지금 시험들의 빈 EMF는 여기서 걸린다."""
    data = samples.make_drawn_emf()
    size, count = struct.unpack_from("<II", data, 48)
    offset, kinds = 108, []
    while offset < len(data):
        kind, length = struct.unpack_from("<II", data, offset)
        kinds.append(kind)
        offset += length
    assert (data[40:44], size, offset, count, len(kinds)) == (b" EMF", len(data), len(data), len(kinds) + 1, count - 1) and Counter(kinds) == {43: 3, 27: 2, 54: 2, 84: 1, 14: 1}


def test_a_converted_picture_is_the_one_more_thing_to_check(client: TestClient) -> None:
    view = upload_sample(client, samples.SOP_NAME)
    [emf] = view["images"]

    done = call(client, "PUT", f"/{view['id']}/images/{emf['asset_id']}", content=png(9, 40)).json()

    assert (done["images_pending"], count_musts(done)) == (0, MUST_AFTER_PNG)
    [shown] = [image for image in done["images"] if image["asset_id"] == emf["asset_id"]]
    assert shown["needs_png"] is False


def test_choosing_the_languages_by_hand_and_back_restores_both(client: TestClient) -> None:
    view = upload_sample(client, samples.SOP_NAME)

    one = call(client, "PUT", f"/{view['id']}/layout", json={"layout": "ko_only"}).json()
    back = call(client, "PUT", f"/{view['id']}/layout", json={"layout": "sets_ko_en"}).json()

    assert (one["langs"], one["is_layout_pinned"]) == (["ko"], True)
    assert (back["langs"], back["checks"]["en"]["block"], back["checks"]["ko"]["block"], count_musts(back)) == (["en", "ko"], 0, 0, MUST_BEFORE_PNG)
    assert [(icon["count"], icon["choice"]) for icon in back["icons"]] == [(2, None)]


def test_the_wi_has_the_same_icon_and_reads_one_language(client: TestClient) -> None:
    view = upload_sample(client, samples.WI_NAME)

    assert (view["layout"], view["langs"], view["head"]["ko"]["type"]["value"], view["head"]["ko"]["doc_no"]["value"]) == ("ko_only", ["ko"], "WI", samples.WI_NO)
    assert [(icon["count"], icon["choice"]) for icon in view["icons"]] == [(1, None)] and view["images"] == [] and view["checks"]["ko"]["block"] == 0
    sop = upload_sample(client, samples.SOP_NAME)
    assert view["icons"][0]["sha256"] == sop["icons"][0]["sha256"]  # 별칭이 이어 주는 바탕


def test_a_linked_icon_comes_back_picked_and_the_wi_reads_chapter_and_letters(client: TestClient) -> None:
    """스모크 23 → 24와 같은 길 — SOP를 아이콘 하나에 이어 만들면, WI를 올릴 때 그 아이콘이 미리 골라져 온다."""
    assert post_icon(client, "imp-samples-goggles", data=png(10, 16)).status_code == 201
    sop = upload_sample(client, samples.SOP_NAME)
    [emf] = sop["images"]
    call(client, "PUT", f"/{sop['id']}/images/{emf['asset_id']}", content=png(9, 40))
    choose_icons(client, sop["id"], {sop["icons"][0]["sha256"]: {"action": "link", "key": "imp-samples-goggles"}})
    ids = create_document(client, sop)

    kinds = {lang: [code for code, severity in list_preview_checks(client, ids, lang) if severity == "block"] for lang in ("ko", "en")}
    ko = read_source(client, ids)
    again = upload_sample(client, samples.SOP_NAME)
    wi = upload_sample(client, samples.WI_NAME)

    assert kinds == {"ko": [], "en": []}
    assert ko.count(":icon[imp-samples-goggles]") == 1 and "# 목적" in ko
    assert "5.1.1" in {line.label for line in number_clauses(parse_document(ko)) if line.kind == "heading"}  # 단계 표의 행이 조항이 됐다 — 번호는 원문이 아니라 앱이 센다
    assert [(entry["document_id"]) for entry in again["same_file"]] == [ids.document_id]  # 같은 파일을 두 번 올리면 알린다(바이트가 같아서)
    assert [(icon["choice"], icon["from_alias"]) for icon in wi["icons"]] == [({"action": "link", "key": "imp-samples-goggles"}, True)]
    wi_ids = create_document(client, wi)
    text = read_source(client, wi_ids)
    assert re.match(r"# Instruction \{#b-\w{4} \.no-number\}\n\n# 준비\n", text) and ":icon[imp-samples-goggles]" in text and "\n   1. 움직이지 않으면 관리자에게 알린다." in text and "\n2. 문을 닫는다." in text
    assert [(line.kind, line.label) for line in number_clauses(parse_document(text))][:2] == [("heading", "1"), ("step", "1.1")]  # Chapter 1은 1이다 — 번호가 없던 부분 제목은 세지 않는다


def test_each_refused_file_has_its_own_code(client: TestClient) -> None:
    refused = {name: refuse_code(upload(client, data, name=name)) for name, data in samples.build_samples().items() if "refused" in name}

    assert refused == {
        samples.OLD_DOC_NAME: (422, {"code": "import_not_docx", "reason": "doc"}),
        samples.EMPTY_NAME: (422, {"code": "import_empty"}),
        samples.HUGE_NAME: (422, {"code": "import_too_large", "reason": "file", "max": 25}),
    }
    assert len(samples.build_huge()) > 26 * 1024 * 1024  # nginx 본문 한도(26m)도 넘는다


def squash(text: str) -> str:
    return "".join(text.split())


def read_shown(paragraph: Paragraph) -> str:
    """종이에 찍히는 글 — 자동 번호와 글, 빈칸 없이."""
    return squash((paragraph.number.label if paragraph.number is not None else "") + read_raw(paragraph))


def test_the_paper_has_the_words_of_the_word_file_page_by_page() -> None:
    """출력물 보기를 Word 없이 돌려 보는 파일 — 두 세트가 세 쪽씩, 쪽마다 머리말 표, 본문은 Word의 문단 차례 그대로다. 새 쪽은 Word가 나눴다고 적은 자리(PAGE_STARTS)에서 시작한다."""
    sop = samples.build_sop()
    tree = read_word(sop)
    pages = [squash(page) for page in read_pdf_pages(samples.build_sop_print(sop))]

    heads = [f"StandardOperatingProcedurePage{number}of{len(pages)}{samples.SOP_NO}합성탱크운전/OperationofSyntheticTankVer.4.0" for number in range(1, len(pages) + 1)]
    assert len(pages) == 6 and all(page.count(head) == 1 for page, head in zip(pages, heads, strict=True))
    body = "".join(page.replace(head, "").replace("SYNTHETIC-CONFIDENTIAL", "") for page, head in zip(pages, heads, strict=True))
    at = 0
    for paragraph in iter_paragraphs(tree.body):
        at = body.index(read_shown(paragraph), at) + len(read_shown(paragraph))  # 앞 문단보다 앞에 있으면 ValueError
    assert body[at:] == ""
    starts = [page.replace(head, "").removeprefix("SYNTHETIC-CONFIDENTIAL") for page, head in zip(pages, heads, strict=True)]
    assert [next(mark for mark in ("5.1.2", "4", "1", samples.SOP_NO) if start.startswith(mark)) for start in starts] == [samples.SOP_NO, "4", "5.1.2", "1", "4", "5.1.2"]


def test_the_screen_is_tested_with_this_very_paper() -> None:
    kept = json.loads(print_sample.SAMPLE_PATH.read_text(encoding="utf-8"))
    assert print_sample.unpack_sample(kept) == print_sample.unpack_sample(print_sample.build_sample()), print_sample.REGENERATE


def test_the_files_are_the_same_bytes_every_time(tmp_path: Path) -> None:
    first = samples.build_samples()
    f._drawing_ids = itertools.count(500)  # 앞서 다른 문서를 지은 프로세스여도
    second = samples.build_samples()
    paper = samples.build_sop_print()
    written = samples.write_samples(tmp_path)

    assert first == second and [path.name for path in written] == [*first, samples.PRINT_NAME] and all(path.name.startswith("SYNTHETIC_") for path in written)
    assert {path.name: path.read_bytes() for path in written} == {**first, samples.PRINT_NAME: paper}
