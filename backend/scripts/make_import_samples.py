"""스모크와 시연이 올릴 합성 Word 다섯 — SOP(국문 세트 뒤 영문 세트) · WI · 거절 셋(옛 .doc 머리 · 글 없는 docx · 26 MiB 넘는 파일)과, 그 SOP의 출력물 PDF(import_sample_print.py).

SOP는 회사 문서의 모습이다: 쪽마다 문서 번호 · 제목 · 버전이 든 머리말 표, 테두리 있는 단계 표와 회색 머리 행, 테두리를 표 스타일로 준 표, 내어쓰기한 목록, Word가 마지막에 쪽을 나눈
자리(PAGE_STARTS). 원본 Word 칸이 진짜 문서보다 못해 보이지 않게 — 글과 블록은 그대로라 읽은 수는 달라지지 않는다(tests/imports/test_samples.py).

저장소 안에서만 쓴다: docx 짓기는 시험의 `tests/word/docx_factory.py` · `shapes.py`를 그대로 불러 쓰고(두 벌 두지 않는다), 배포 이미지에는 tests · scripts가 없다(.dockerignore).
같은 PC에서는 매번 바이트가 같다 — zip 시각 · 그림 번호 · 만든 운영체제를 고정한다(압축은 zlib 빌드를 따르니 PC를 건너서는 다를 수 있고, 견주는 곳도 없다).

backend/ 에서(합성 자료만, 표준 라이브러리 + 시험 도우미):
    bash:        .venv/bin/python -m scripts.make_import_samples --out ../.dev/smoke/import-samples
    PowerShell:  .venv\\Scripts\\python -m scripts.make_import_samples --out ..\\.dev\\smoke\\import-samples
"""

import argparse
import itertools
import re
import struct
import zipfile
from io import BytesIO
from pathlib import Path

from scripts.import_sample_print import build_print
from tests.word import docx_factory as f
from tests.word.shapes import BULLET, STYLES, bl, cell, icon, para, png, row

SOP_NAME = "SYNTHETIC_SOP-IMP-0101_tank-operation.docx"
PRINT_NAME = "SYNTHETIC_SOP-IMP-0101_tank-operation.pdf"
WI_NAME = "SYNTHETIC_WI-IMP-0201_balance-setup.docx"
OLD_DOC_NAME = "SYNTHETIC_refused_old-doc.docx"
EMPTY_NAME = "SYNTHETIC_refused_no-text.docx"
HUGE_NAME = "SYNTHETIC_refused_26mib.docx"
SOP_NO = "SOP-IMP-0101"
WI_NO = "WI-IMP-0201"
HUGE_BYTES = 26 * 1024 * 1024 + 1024  # 서버 한도(25 MiB)를 넘고 nginx 본문 한도(26m)도 넘는다
FIXED_ZIP_TIME = (2026, 12, 23, 0, 0, 0)  # 파일 안 시각 — zipfile이 지금 시각을 쓰면 바이트가 매번 달라진다
OLE_HEAD = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"  # 옛 Office 파일(.doc)의 머리 바이트

PAPER = '<w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="2154" w:right="1134" w:bottom="1304" w:left="1134" w:header="709" w:footer="567" w:gutter="0"/>'  # A4, 여백 38 · 20 · 23 · 20 mm(twip)
TEXT_WIDTH = 9638  # twip — 여백을 뺀 본문 폭
GRID_STYLE = "SopGrid"  # 테두리와 회색 머리 행이 칸이 아니라 표 스타일에 있다 — 회사 양식이 그렇고, 원본 Word 칸이 스타일까지 읽는지 본다
HEAD_FILL = "D9D9D9"
CENTERED = '<w:jc w:val="center"/>'
PAGE_STARTS = ("4", "5.1.2")  # 언어마다 새 쪽이 시작하는 글의 앞머리(첫 쪽 뒤로) — Word가 저장할 때 적어 두는 자리(w:lastRenderedPageBreak)이고 출력물도 여기서 넘긴다
LOOK_STYLES = (
    '<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Arial" w:hAnsi="Arial" w:eastAsia="맑은 고딕"/><w:sz w:val="20"/></w:rPr></w:rPrDefault>'
    '<w:pPrDefault><w:pPr><w:spacing w:before="40" w:after="40"/></w:pPr></w:pPrDefault></w:docDefaults>'
    f'<w:style w:type="table" w:styleId="{GRID_STYLE}"><w:name w:val="SOP Grid"/><w:tblPr><w:tblBorders>'
    + "".join(f'<w:{side} w:val="single" w:sz="4" w:space="0" w:color="auto"/>' for side in ("top", "left", "bottom", "right", "insideH", "insideV"))
    + '</w:tblBorders><w:tblCellMar><w:left w:w="108" w:type="dxa"/><w:right w:w="108" w:type="dxa"/></w:tblCellMar></w:tblPr>'
    f'<w:tblStylePr w:type="firstRow"><w:rPr><w:b/></w:rPr><w:tcPr><w:shd w:val="clear" w:color="auto" w:fill="{HEAD_FILL}"/></w:tcPr></w:tblStylePr></w:style>'
)

ICON = png(7, 24)  # 사전에 없는 작은 그림 — SOP와 WI가 같은 바이트를 쓴다(별칭이 이어 준다)
PHOTO = png(8, 200)
MEDIA = {"icon_unknown.png": ICON, "photo1.png": PHOTO}


def _emf_record(kind: int, *values: int) -> bytes:
    return struct.pack("<II", kind, 8 + 4 * len(values)) + struct.pack(f"<{len(values)}i", *values)


def _emf_text(text: str, x: int, y: int) -> bytes:
    """EMR_EXTTEXTOUTW — 글자 기록(필드 차례는 [MS-EMF]의 그 기록)."""
    chars = text.encode("utf-16-le")
    body = bytearray(68 + len(chars))
    struct.pack_into("<i", body, 0, 0)
    struct.pack_into("<I", body, 16, 1)
    struct.pack_into("<ff", body, 20, 1.0, 1.0)
    struct.pack_into("<ii", body, 28, x, y)
    struct.pack_into("<I", body, 36, len(text))
    struct.pack_into("<II", body, 40, 76, 0)
    struct.pack_into("<I", body, 60, 76 + len(chars))
    body[68:] = chars
    padded = bytes(body) + b"\x00" * (-len(body) % 4)
    return struct.pack("<II", 84, 8 + len(padded)) + padded


def make_drawn_emf() -> bytes:
    """브라우저가 진짜로 PNG로 그릴 수 있는 EMF — 상자 셋과 선 둘, 글자 하나(1600 × 900 화소, 300 dpi). 시험의 EMF는 머리만 있어 변환이 실패한다."""
    width, height, dpi = 1600, 900, 300
    records = [
        _emf_record(43, 100, 100, 600, 300), _emf_record(43, 900, 100, 1500, 300), _emf_record(43, 500, 500, 1100, 800),  # EMR_RECTANGLE
        _emf_record(27, 600, 200), _emf_record(54, 900, 200),  # 선: EMR_MOVETOEX → EMR_LINETO
        _emf_record(27, 350, 300), _emf_record(54, 600, 500),
        _emf_text("Tank A", 200, 180),
    ]
    body = b"".join(records) + _emf_record(14, 0, 16, 20)  # EMR_EOF
    head = bytearray(108)
    struct.pack_into("<II", head, 0, 1, 108)
    struct.pack_into("<iiii", head, 8, 0, 0, width - 1, height - 1)  # rclBounds(화소)
    struct.pack_into("<iiii", head, 24, 0, 0, round(width / dpi * 2540), round(height / dpi * 2540))  # rclFrame(0.01 mm)
    struct.pack_into("<II", head, 40, 0x464D4520, 0x10000)
    struct.pack_into("<II", head, 48, 108 + len(body), len(records) + 2)
    struct.pack_into("<H", head, 56, 8)
    struct.pack_into("<ii", head, 72, round(8.27 * dpi), round(11.69 * dpi))
    struct.pack_into("<ii", head, 80, 210, 297)
    return bytes(head) + body


def make_drawn_svg() -> bytes:
    """같은 그림을 SVG로 — Typst는 EMF를 모른다. 좌표는 make_drawn_emf와 같다."""
    boxes = "".join(f'<rect x="{left}" y="{top}" width="{right - left}" height="{bottom - top}"/>' for left, top, right, bottom in ((100, 100, 600, 300), (900, 100, 1500, 300), (500, 500, 1100, 800)))
    lines = '<path d="M600 200H900M350 300L600 500"/>'
    text = '<text x="200" y="220" font-family="Pretendard" font-size="48" fill="black" stroke="none">Tank A</text>'
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1600 900" fill="none" stroke="black" stroke-width="4">{boxes}{lines}{text}</svg>'.encode()


def _freeze_zip(data: bytes) -> bytes:
    """같은 항목 · 같은 차례로 다시 써 시각만 고정한다."""
    out = BytesIO()
    with zipfile.ZipFile(BytesIO(data)) as source, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for info in source.infolist():
            entry = zipfile.ZipInfo(info.filename, FIXED_ZIP_TIME)
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.create_system = 3  # Unix — 기본값은 돌린 PC의 것이라 Windows에서 바이트가 달라진다
            entry.external_attr = 0o600 << 16
            target.writestr(entry, source.read(info))
    return out.getvalue()


def _reset_picture_ids() -> None:
    """그림 번호(docPr id)는 부른 차례에 달렸다 — 본문을 짓기 전에 되돌려 어느 프로세스에서 부르든 같게."""
    f._drawing_ids = itertools.count(1)


def _build(body: str, media: dict[str, bytes], **options: object) -> bytes:
    return _freeze_zip(f.build_docx(body, styles=LOOK_STYLES + STYLES, numbering=_make_bullets(), media=media, section=PAPER, **options))  # type: ignore[arg-type]


def _make_bullets() -> str:
    """글머리표 두 단 — 점은 내어쓰고 글은 둘째 줄과 나란하다."""
    levels = "".join(
        f'<w:lvl w:ilvl="{level}"><w:start w:val="1"/><w:numFmt w:val="bullet"/><w:lvlText w:val="{mark}"/><w:pPr><w:ind w:left="{284 * (level + 1)}" w:hanging="227"/></w:pPr></w:lvl>'
        for level, mark in enumerate("•-")
    )
    return f.make_abstract(10, levels, [BULLET])


def _grid(widths: tuple[int, ...], *rows: str, has_head: bool = True) -> str:
    """테두리가 표 스타일에 있는 표 — 폭은 격자 그대로(twip). has_head면 첫 행이 스타일의 머리 행이다."""
    look = f'<w:tblLook w:val="{"0420" if has_head else "0400"}" w:firstRow="{int(has_head)}" w:lastRow="0" w:firstColumn="0" w:lastColumn="0" w:noHBand="0" w:noVBand="1"/>'
    props = f'<w:tblPr><w:tblStyle w:val="{GRID_STYLE}"/><w:tblW w:w="{sum(widths)}" w:type="dxa"/><w:tblLayout w:type="fixed"/>{look}</w:tblPr>'
    return f.make_grid_table(len(widths), "".join(rows), widths).replace("<w:tbl>", f"<w:tbl>{props}", 1)


def _head(*texts: str) -> str:
    """단계 표의 머리 행 — 맨 위가 절 이름의 띠라 스타일의 머리 행이 아니고, 칸마다 회색을 준다."""
    shade = f'<w:tcPr><w:shd w:val="clear" w:color="auto" w:fill="{HEAD_FILL}"/><w:vAlign w:val="center"/></w:tcPr>'
    cells = "".join(f"<w:tc>{shade}{para(f.run(text, '<w:b/>'), ppr=CENTERED)}</w:tc>" for text in texts)
    return f'<w:tr><w:trPr><w:trHeight w:val="400"/></w:trPr>{cells}</w:tr>'


def _break_pages(half: str) -> str:
    """PAGE_STARTS마다 그 글 앞에 Word가 쪽을 나눈 표시를 둔다."""
    for start in PAGE_STARTS:
        found = re.search(rf"<w:t [^>]*>{re.escape(start)}(?![.0-9])", half)
        assert found is not None, start  # noqa: S101 -- 글을 고치면 이 목록도
        half = f"{half[: found.start()]}<w:lastRenderedPageBreak/>{half[found.start() :]}"
    return half


def _field(code: str, result: str) -> str:
    begin, middle, end = (f'<w:r><w:fldChar w:fldCharType="{kind}"/></w:r>' for kind in ("begin", "separate", "end"))
    return f"{begin}<w:r><w:instrText> {code} </w:instrText></w:r>{middle}{f.run(result)}{end}"


def _bookmark(number: int, text: str) -> str:
    """책갈피를 건 글 — 이름은 Word가 상호 참조를 넣을 때 붙이는 꼴."""
    return f'<w:bookmarkStart w:id="{number}" w:name="_Ref{number:09d}"/>{f.run(text)}<w:bookmarkEnd w:id="{number}"/>'


def _bullet(*runs: str) -> str:
    """링크가 든 글머리표 한 줄."""
    return para(*runs, ppr=f'<w:numPr><w:ilvl w:val="0"/><w:numId w:val="{BULLET}"/></w:numPr>')


def _make_header(kind: str, number: str, title: str, version: str) -> str:
    """쪽마다 서는 머리말 표 — 종류와 쪽, 그 아래 문서 번호 · 제목 · 버전."""
    page = cell(para("Page ", _field("PAGE", "1"), " of ", _field("NUMPAGES", "6"), ppr=CENTERED))
    rows = row(cell(para(f.run(kind, "<w:b/>")), span=2), page), row(number, title, cell(para(version, ppr=CENTERED)))
    return _grid((2300, 5038, 2300), *rows, has_head=False) + f.p("")


def _cover_line(text: str) -> str:
    return para(f.run(text, '<w:b/><w:sz w:val="28"/>'), ppr=CENTERED)


def _half(is_ko: bool) -> str:
    """SOP의 한 언어 세트 — 장 1~7, 조항 5.1.1까지, 띠 표 · 단계 표 · 표 안의 표 · EMF · 모르는 아이콘 · 문서 안 링크 넷(상호 참조와 하이퍼링크 하나씩, 손으로 적은 번호 둘). 두 언어가
    같은 차례여야 짝 막음이 0이다."""
    t = (lambda ko, en: ko) if is_ko else (lambda ko, en: en)
    check, conditions = (1, 2) if is_ko else (3, 4)  # 책갈피 — 5.1.1의 제목 · 표 1의 이름
    to_check = _field(f"REF _Ref{check:09d} \\r \\h", "5.1.1")
    to_conditions = f'<w:hyperlink w:anchor="_Ref{conditions:09d}">{f.run(t("표 1", "Table 1"))}</w:hyperlink>'
    inner = _grid(
        (1700, 2700, 2700), row(t("구역", "Area"), t("탱크 번호", "Tank No."), t("작업 용량", "Working volume")),
        row(cell("DS-0001", vm="r"), "120-PV-0001", "300 L"), row(cell("", vm="c"), "120-PV-0002", "150 L"), row("DS-0002", "120-PV-0003", "700 L"),
    )
    values = _grid((2300, 2300), row(t("구분", "Item"), t("값", "Value")), row(t("압력", "Pressure"), "0.5 bar"), row(t("시간", "Time"), "30 min"))
    return "".join([
        f.make_band_table("1", t("목적 (Purpose)", "Purpose")),
        bl(t("이 절차는 합성 탱크의 운전을 정한다.", "This procedure defines the operation of the synthetic tank.")),
        f.make_band_table("2", t("적용 범위 (Scope)", "Scope")),
        _grid(
            (1700, 3738, 2100, 2100), row(t("구분", "Item"), t("적용 범위", "Scope"), t("구역", "Area"), t("제품", "Product")),
            row(cell(t("내용", "Content"), vm="r"), t("합성 조제 탱크", "Synthetic prep tank"), "USP2", t("공통", "Common")),
            row(cell("", vm="c"), t("합성 배지 탱크", "Synthetic media tank"), "USP2", t("공통", "Common")),
        ),
        f.make_band_table("3", t("책임 (Responsibilities)", "Responsibilities")),
        _grid(
            (2600, 7038), row(t("부서", "Department"), t("책임", "Responsibility"), header=True),
            row(t("생산 부서\n(작업자)", "Production\n(Operator)"), bl(t("절차서를 따른다.", "Follow the procedure.")) + bl(t("작업 전에 교육을 받는다.", "Be trained before the work."))),
            row(t("품질 부서", "Quality"), bl(t("5.2.2에 따라 적은 기록을 검토한다.", "Review the records written according to 5.2.2."))),
        ),
        f.make_band_table("4", t("일반 요구사항 (General Requirements)", "General Requirements")),
        _grid(
            (1900, 7738), row(t("구분", "Category"), t("요구사항", "Requirement")),
            row(t("작업", "Operation"), f.p("SOP-QA-0095 " + t("탐침 운전", "Operation of probe")) + bl(t("개스킷과 O-링을 설치한다.", "Install the gasket and the O-ring.")) + bl(t("아래 탱크만 쓴다.", "Use only the tanks below.")) + inner),
            row(t("안전", "Safety"), para(icon("icon_unknown.png"), t(" 두 명이 함께 작업한다.", " Work in pairs.")) + bl(t("산을 다룰 때 얼굴 보호구를 쓴다.", "Wear a face shield when handling acid."))),
        ),
        f.make_band_table("5", t("절차 (Procedures)", "Procedures")),
        _grid(
            (2900, 6738), row(cell(f.make_band_table("5.1", t("준비", "Preparation")), span=2)),
            _head(t("단위 업무", "Activity"), t("세부 업무 내용", "Description")),
            row(cell(para(_bookmark(check, t("5.1.1 장비 상태 확인", "5.1.1 Check the equipment"))), vm="r"), f.p("SOP-QA-0074 " + t("장비 점검", "Inspection of equipment")) + f.p("FRM-00074 Logbook")),
            row(cell("", vm="c"), f.p(t("아래 순서로 확인한다.", "Check in the order below.")) + bl(t("로그북에서 청소 상태를 확인한다.", "Check the cleaning status in the logbook.")) + bl(t("압력이 0.5 bar 이하인지 확인한다.", "Confirm that the pressure is 0.5 bar or less."))),
            row(t("5.1.2 필터 설치", "5.1.2 Install the filter"), _bullet(t("필터 상태를 확인한다(", "Check the filter ("), to_conditions, ").") + bl(t("30분 안에 설치한다.", "Install it within 30 minutes."), 1) + para(_bookmark(conditions, t("표 1. 설치 조건", "Table 1. Installation conditions"))) + values),
            has_head=False,
        ),
        f.p(""),
        _grid(
            (2900, 6738), row(cell(f.make_band_table("5.2", t("배출", "Drain")), span=2)),
            _head(t("단위 업무", "Activity"), t("세부 업무 내용", "Description")),
            row(t("5.2.1 배출 밸브 열기", "5.2.1 Open the drain valve"), bl(t("밸브를 천천히 연다(5.1.2 참조).", "Open the valve slowly (see 5.1.2).")) + para(f.make_drawing_run("photo1.png", cx=1800000, cy=1200000)) + f.p(t("그림 1. 배출 밸브", "Figure 1. Drain valve"))),
            row(t("5.2.2 기록", "5.2.2 Record"), _bullet(*((to_check, "의 로그북에 시간과 이름을 적는다.") if is_ko else ("Write the time and the name in the logbook of ", to_check, ".")))),
            has_head=False,
        ),
        f.make_band_table("6", t("부록 (Appendices)", "Appendices")),
        f.p(t("Appendix 1. 탱크 배치", "Appendix 1. Tank layout")),
        para(f.make_drawing_run("layout.emf", cx=3600000, cy=2025000)),
        f.p(t("그림 2. 탱크 배치도", "Figure 2. Tank layout drawing")),
        f.make_band_table("7", t("참고 문서 (References)", "References")),
        bl(t("합성 탱크 도면", "Synthetic tank drawing")),
    ])


def build_sop() -> bytes:
    """국문 세트 뒤 영문 세트 — 머리말에 번호 · Rev., 본문 맨 앞에 번호 + 제목 줄. 영문은 새 쪽의 구역이고 머리말은 앞 구역의 것을 잇는다."""
    _reset_picture_ids()
    cover = _cover_line(f"{SOP_NO} 합성 탱크 운전") + _cover_line(f"{SOP_NO} Operation of Synthetic Tank")
    header = _make_header("Standard Operating Procedure", SOP_NO, "합성 탱크 운전 / Operation of Synthetic Tank", "Ver. 4.0")
    korean, english = (_break_pages(_half(is_ko)) for is_ko in (True, False))
    turn = f'<w:p><w:pPr><w:sectPr><w:headerReference w:type="default" r:id="rIdHeader1"/><w:footerReference w:type="default" r:id="rIdFooter1"/>{PAPER}</w:sectPr></w:pPr></w:p>'
    return _build(cover + korean + turn + english, {**MEDIA, "layout.emf": make_drawn_emf()}, headers=[header], footers=[f.p("SYNTHETIC - CONFIDENTIAL")])


def build_sop_print(sop: bytes | None = None) -> bytes:
    """그 SOP를 Word에서 PDF로 저장한 것 같은 파일 — 스모크와 시연이 Word 없이 출력물 보기를 돌려 보게. 글은 Word 표본에서 읽어 어긋나지 않는다."""
    return build_print(sop if sop is not None else build_sop(), title=f"{SOP_NO} Operation of Synthetic Tank", drawings={"layout.emf": make_drawn_svg()})


def build_wi() -> bytes:
    """국문 WI 하나 — 번호 없는 부분 제목 Instruction · Chapter 1 표 · 줄 글자 A · A-1 · B(A-1은 둘째 단 목록이 된다), 같은 모르는 아이콘."""
    _reset_picture_ids()
    chapter = _grid(
        (1400, 8238), row(cell("Chapter 1. 준비", span=2)), row(cell("Key Point", span=2)), row(cell("장갑을 낀다.", span=2)),
        row("A", cell(para(icon("icon_unknown.png"), " 수평을 맞춘다.") + f.p("기포를 본다."))), row("A-1", "움직이지 않으면 관리자에게 알린다."), row("B", "문을 닫는다."),
    )
    header = _make_header("Work Instruction", WI_NO, "합성 저울 설치", "Ver. 2.0")
    part = _grid((9638,), row("Instruction")) + f.p("")
    return _build(_cover_line(f"{WI_NO} 합성 저울 설치") + part + chapter, {"icon_unknown.png": ICON}, headers=[header])


def build_old_doc() -> bytes:
    """옛 .doc의 머리 바이트에 이름만 .docx — 폴더에 적힌 이름이 WordDocument."""
    return OLE_HEAD + "WordDocument".encode("utf-16-le") + b"\x00" * 500


def build_empty() -> bytes:
    """글이 하나도 없는 docx."""
    return _build(f.p(""), {})


def build_huge() -> bytes:
    """서버 한도를 넘는 파일 — zip 머리 뒤는 0바이트(읽기 전에 크기로 거절한다)."""
    return b"PK\x03\x04" + b"\x00" * (HUGE_BYTES - 4)


def build_samples() -> dict[str, bytes]:
    """파일 이름 → 바이트 다섯."""
    return {SOP_NAME: build_sop(), WI_NAME: build_wi(), OLD_DOC_NAME: build_old_doc(), EMPTY_NAME: build_empty(), HUGE_NAME: build_huge()}


def write_samples(out: Path) -> list[Path]:
    """Word 다섯과 SOP의 출력물 PDF."""
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    samples = build_samples()
    for name, data in {**samples, PRINT_NAME: build_sop_print(samples[SOP_NAME])}.items():
        path = out / name
        path.write_bytes(data)
        paths.append(path)
    return paths


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, required=True, help="파일을 쓸 폴더(없으면 만든다)")
    for path in write_samples(parser.parse_args().out):
        print(f"{path.name}  {path.stat().st_size:,} B")


if __name__ == "__main__":
    main()
