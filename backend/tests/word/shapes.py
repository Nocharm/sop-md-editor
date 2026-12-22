"""실사례의 구조만 본뜬 합성 docx 일곱 — 띠 표 · 단계 표 · 표 안의 표 · 두 언어 배치 · 8마디 번호 · 도형 흐름도 · 서식 함정(글은 모두 지어낸 것).

출처: sop-md-editor .dev/drafts/phase5/proto/gen_shapes.py (2026-12-22 복사 후 수정 — 파일 대신 바이트를 돌려준다). W2 · W3 · W4의 시험도 이 꼴을 쓴다.
"""

from tests.word import docx_factory as f

BULLET, CLAUSE, PAREN, ALPHA, DASH = 1, 2, 3, 4, 5
PNG = f.TINY_PNG


def png(seed: int, size: int = 40) -> bytes:
    """씨앗마다 바이트가 다른 PNG(회색 네모) — 아이콘 · 그림을 가른다."""
    import struct
    import zlib

    raw = b"".join(b"\x00" + bytes([(seed * 37 + x + y) % 256 for x in range(size)]) for y in range(size))

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 0, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


MEDIA = {"icon_safety.png": png(1), "icon_key.png": png(2), "icon_unknown.png": png(3), "photo1.png": png(4, 200), "photo2.png": png(5, 200)}
EMF = b"\x01\x00\x00\x00" + b"\x6c\x00\x00\x00" + b"\x00" * 32 + b" EMF" + b"\x00" * 64


def lists() -> str:
    levels8 = [("decimal", ".".join(f"%{i}" for i in range(1, n + 1)) + ".") for n in range(1, 9)]
    return (
        f.make_list(10, [("bullet", "•"), ("bullet", "-")], [BULLET])
        + f.make_list(11, levels8, [CLAUSE])
        + f.make_list(12, [("decimal", "%1)")], [PAREN, 31, 32, 33])
        + f.make_list(13, [("lowerLetter", "%1.")], [ALPHA])
        + f.make_list(14, [("bullet", "-")], [DASH])
    )


def order_nums(xml: str) -> str:
    """abstractNum이 num보다 앞이어야 Word가 연다 — make_list를 이은 글을 다시 줄 세운다."""
    import re

    abstracts = "".join(re.findall(r"<w:abstractNum .*?</w:abstractNum>", xml))
    nums = "".join(re.findall(r'<w:num w:numId="\d+">.*?</w:num>', xml))
    return abstracts + nums


def bl(text: str, level: int = 0) -> str:
    return f.numbered(text, BULLET, level)


def icon(name: str) -> str:
    return f.make_drawing_run(name, cx=216000, cy=216000)


def para(*runs: str, ppr: str = "") -> str:
    return f"<w:p>{f'<w:pPr>{ppr}</w:pPr>' if ppr else ''}{''.join(r if r.startswith('<') else f.run(r) for r in runs)}</w:p>"


def cell(content: str, *, span: int = 1, vm: str | None = None) -> str:
    props = (f'<w:gridSpan w:val="{span}"/>' if span > 1 else "") + ({"r": '<w:vMerge w:val="restart"/>', "c": "<w:vMerge/>"}.get(vm, "") if vm else "")
    body = content if content.startswith("<") else "".join(f.p(t) for t in content.split("\n"))
    if body.endswith("</w:tbl>"):
        body += "<w:p/>"
    return f"<w:tc>{f'<w:tcPr>{props}</w:tcPr>' if props else ''}{body}</w:tc>"


def row(*cells: str, header: bool = False) -> str:
    return f"<w:tr>{'<w:trPr><w:tblHeader/></w:trPr>' if header else ''}{''.join(c if c.startswith('<w:tc>') else cell(c) for c in cells)}</w:tr>"


def hidden_cell(text: str, *, vm: str | None = None) -> str:
    return cell(para(*([f.run(text, "<w:vanish/>")] if text else []), ppr="<w:rPr><w:vanish/></w:rPr>"), vm=vm)


def hidden_row(*cells: str) -> str:
    """Word에서 행을 골라 "숨김"을 켠 것 — 글 · 문단 기호 · 행 끝 표시가 모두 숨는다. <w:tc>를 주면 그 칸은 그대로 둔다."""
    return row(*(item if item.startswith("<w:tc>") else hidden_cell(item) for item in cells)).replace("<w:tr>", "<w:tr><w:trPr><w:hidden/></w:trPr>", 1)


def table(n: int, *rows: str, widths=None) -> str:
    return f.make_grid_table(n, "".join(rows), widths)


BUILT: dict[str, bytes] = {}


def save(name: str, body: str, **kwargs) -> None:
    BUILT[name] = f.build_docx(body, numbering=order_nums(lists()), **kwargs)


# --- 1. 띠 표 + 단계 표, 한글 절반 → 영어 절반 ---


def half(ko: bool) -> str:
    t = (lambda k, e: k) if ko else (lambda k, e: e)
    inner = table(
        3, row(t("구역", "Area"), t("탱크 번호", "Tank No."), t("작업 용량", "Working volume")),
        row(cell("DS-0001", vm="r"), "120-PV-0001", "300 L"), row(cell("", vm="c"), "120-PV-0002", "150 L"), row("DS-0002", "120-PV-0003", "700 L"),
    )
    values = table(2, row(t("구분", "Item"), t("값", "Value")), row(t("압력", "Pressure"), "0.5 bar"), row(t("시간", "Time"), "30 min"))
    return "".join([
        f.make_band_table("1", t("목적 (Purpose)", "Purpose")),
        bl(t("이 절차는 합성 탱크의 운전을 정한다.", "This procedure defines the operation of the synthetic tank.")),
        f.make_band_table("2", t("적용 범위 (Scope)", "Scope")),
        table(
            4, row(t("구분", "Item"), t("적용 범위", "Scope"), t("구역", "Area"), t("제품", "Product")),
            row(cell(t("내용", "Content"), vm="r"), t("합성 조제 탱크", "Synthetic prep tank"), "USP2", t("공통", "Common")),
            row(cell("", vm="c"), t("합성 배지 탱크", "Synthetic media tank"), "USP2", t("공통", "Common")),
        ),
        f.make_band_table("3", t("책임 (Responsibilities)", "Responsibilities")),
        table(
            2, row(t("부서", "Department"), t("책임", "Responsibility"), header=True),
            row(t("생산 부서\n(작업자)", "Production\n(Operator)"), bl(t("절차서를 따른다.", "Follow the procedure.")) + bl(t("작업 전에 교육을 받는다.", "Be trained before the work."))),
            row(t("품질 부서", "Quality"), bl(t("기록을 검토한다.", "Review the records."))),
        ),
        f.make_band_table("4", t("일반 요구사항 (General Requirements)", "General Requirements")),
        table(
            2, row(t("구분", "Category"), t("요구사항", "Requirement")),
            row(t("작업", "Operation"), f.p("SOP-QA-0095 " + t("탐침 운전", "Operation of probe")) + bl(t("개스킷과 O-링을 설치한다.", "Install the gasket and the O-ring.")) + bl(t("아래 탱크만 쓴다.", "Use only the tanks below.")) + inner),
            row(t("안전", "Safety"), para(icon("icon_safety.png"), t(" 두 명이 함께 작업한다.", " Work in pairs.")) + bl(t("산을 다룰 때 얼굴 보호구를 쓴다.", "Wear a face shield when handling acid."))),
        ),
        f.make_band_table("5", t("절차 (Procedures)", "Procedures")),
        table(
            2, row(cell(f.make_band_table("5.1", t("준비", "Preparation")), span=2)),
            row(t("단위 업무", "Activity"), t("세부 업무 내용", "Description")),
            row(cell(t("5.1.1 장비 상태 확인", "5.1.1 Check the equipment"), vm="r"), f.p("SOP-QA-0074 " + t("장비 점검", "Inspection of equipment")) + f.p("FRM-00074 Logbook")),
            row(cell("", vm="c"), f.p(t("아래 순서로 확인한다.", "Check in the order below.")) + bl(t("로그북에서 청소 상태를 확인한다.", "Check the cleaning status in the logbook.")) + bl(t("압력이 0.5 bar 이하인지 확인한다.", "Confirm that the pressure is 0.5 bar or less."))),
            row(para(icon("icon_key.png"), "Key Point"), t("스팀을 빼기 전에 보호구를 쓴다.", "Wear protective equipment before bleeding steam.")),
            row(t("5.1.2 필터 설치", "5.1.2 Install the filter"), bl(t("필터 상태를 확인한다.", "Check the filter.")) + bl(t("30분 안에 설치한다.", "Install it within 30 minutes."), 1) + f.p(t("표 1. 설치 조건", "Table 1. Installation conditions")) + values),
        ),
        f.p(""),
        table(
            2, row(cell(f.make_band_table("5.2", t("배출", "Drain")), span=2)),
            row(t("단위 업무", "Activity"), t("세부 업무 내용", "Description")),
            row(t("5.2.1 배출 밸브 열기", "5.2.1 Open the drain valve"), bl(t("밸브를 천천히 연다.", "Open the valve slowly.")) + para(f.make_drawing_run("photo1.png", cx=1800000, cy=1200000)) + f.p(t("그림 1. 배출 밸브", "Figure 1. Drain valve"))),
            row(t("5.2.2 기록", "5.2.2 Record"), bl(t("시간과 이름을 적는다.", "Write the time and the name."))),
        ),
        f.make_band_table("6", t("부록 (Appendices)", "Appendices")),
        f.p(t("Appendix 1. 장비 사양", "Appendix 1. Equipment specification")),
        table(2, row(t("사양", "Specification"), t("값", "Value")), row(t("무게", "Weight"), "7.2 kg"), row(t("정확도", "Accuracy"), "± 0.2 nm")),
    ])


def cover(no: str, ver: str, title: str) -> str:
    return table(
        3, row(cell("Summary of Changes for only current version", span=3), header=True), row("Document No.", "Ver.", "Title"), row(no, ver, title),
        row("Record No.", cell("Title", span=2)), row("CC-000001", cell("Synthetic change", span=2)),
        row("Section No.", cell("Description of Change", span=2)), row("ENG", cell("KOR", span=2)), row("Section 5: added.", cell("5장: 더함.", span=2)),
    )


STYLES = (
    f.make_style("Heading1", "heading 1", outline=0) + f.make_style("Heading2", "heading 2", outline=1) + f.make_style("Heading3", "heading 3", outline=2)
    + f.make_style("TOC1", "toc 1") + f.make_style("Caption", "caption") + f.make_style("Title", "Title")
)


def build_band_step() -> None:
    toc = "".join(f.p(f"{i}. {name}\t{i + 1}", style="TOC1") for i, name in enumerate(("목적", "적용 범위", "책임", "일반 요구사항", "절차", "부록"), start=1))
    header = table(3, row("Standard Operating Procedure", "SOP-QA-7001", "Ver. 31.0"))
    save("SHAPE_1_band_step_ko_then_en.docx", cover("SOP-QA-7001", "31.0", "Operation of Synthetic Tank") + toc + half(True) + half(False), styles=STYLES, media=MEDIA, headers=[header], footers=[f.p("CONFIDENTIAL")])


# --- 2. 자동 번호 조항, 한/영 연달아(번역 줄에는 번호가 없다) ---


def cl(level: int, text_xml: str) -> str:
    return f'<w:p><w:pPr><w:numPr><w:ilvl w:val="{level}"/><w:numId w:val="{CLAUSE}"/></w:numPr><w:outlineLvl w:val="{min(level, 8)}"/></w:pPr>{text_xml}</w:p>'


def tr(level: int, text: str) -> str:
    return f'<w:p><w:pPr><w:outlineLvl w:val="{min(level, 8)}"/></w:pPr>{text if text.startswith("<") else f.run(text)}</w:p>'


def sup(text: str) -> str:
    return f.run(text, '<w:vertAlign w:val="superscript"/>')


def sub(text: str) -> str:
    return f.run(text, '<w:vertAlign w:val="subscript"/>')


def build_interleaved() -> None:
    b = lambda t: f.run(t, "<w:b/>")  # noqa: E731
    body = [
        cover("SOP-QA-7002", "15.0", "Synthetic Cleaning"),
        cl(0, f.run("Purpose")), tr(0, "목적"),
        cl(1, f.run("The purpose of this procedure is to describe synthetic cleaning.")), tr(1, "이 절차의 목적은 합성 세척을 설명하는 것이다."),
        cl(0, f.run("Responsibility")), tr(0, "책임"),
        cl(1, f.run("The subject matter expert shall:")), tr(1, "시스템 담당자의 책임은,"),
        cl(2, f.run("Be trained and follow this procedure before the work.")), tr(2, "작업 전에 이 절차를 교육받고 따른다."),
        cl(2, f.run("Perform cleaning of the surface.")), tr(2, "표면을 세척한다."),
        cl(0, f.run("Procedure")), tr(0, "절차"),
        cl(1, f.run("Preparation")), tr(1, "준비"),
        cl(2, f.run("Prepare 70 % ethanol and count 10") + sup("6") + f.run(" CFU/mL, H") + sub("2") + f.run("O, 25") + sup("o") + f.run("C.")),
        tr(2, f.run("70 % 에탄올을 준비하고 10") + sup("6") + f.run(" CFU/mL, H") + sub("2") + f.run("O, 25") + sup("o") + f.run("C를 확인한다.")),
        cl(3, f.run("Prepare the PPE listed below but not limited to;")), tr(3, "아래 보호구를 준비한다."),
        f.numbered("Safety glasses", PAREN), f.p("보안경"), f.numbered("Nitrile glove", PAREN), f.p("니트릴 장갑"), f.numbered("Safety shoes", PAREN), f.p("안전화"),
        cl(3, f.run("Press the ") + b("START") + f.run(" button.")), tr(3, f.run("") + b("시작") + f.run(" 단추를 누른다.")),
        cl(4, f.run("Hold it for 3 seconds.")), tr(4, "3초 동안 누른다."),
        cl(5, f.run("Release it.")), tr(5, "손을 뗀다."),
        cl(6, f.run("Check the lamp.")), tr(6, "표시등을 확인한다."),
        cl(7, f.run("Record the lamp color.")), tr(7, "표시등 색을 기록한다."),
        cl(1, f.run("Inspection")), tr(1, "점검"),
        table(3, row("부위 Part", "세척제 Agent", "시간 Time", header=True), row("로터 Rotor", "중성 세제 Neutral detergent", "10 min"), row("챔버 Chamber", "정제수 Purified water", "5 min")),
        para(f.make_drawing_run("photo2.png", cx=3600000, cy=2400000)),
        f.p("Figure 1. Synthetic part"), f.p("그림 1. 합성 부품"),
        cl(0, f.run("References")), tr(0, "참고 문헌"),
        bl("SOP-QA-0004 Preventive Maintenance"), bl("CD-00041 Practices"),
    ]
    save("SHAPE_2_auto_number_interleaved.docx", "".join(body), styles=STYLES, media=MEDIA)


# --- 3. KO | EN 두 열 표가 본문 ---


def build_columns() -> None:
    pairs = [
        ("1. 목적", "1. Purpose"), ("합성 저울의 사용을 정한다.", "Defines the use of the synthetic balance."), ("2. 범위", "2. Scope"), ("시험실에 적용한다.", "Applies to the laboratory."),
        ("3. 절차", "3. Procedure"), ("3.1 준비", "3.1 Preparation"),
    ]
    rows = [row("국문", "English", header=True)] + [row(k, e) for k, e in pairs]
    rows.append(row(cell(bl("전원을 켠다.") + bl("30분 동안 예열한다.")), cell(bl("Switch on the power.") + bl("Warm up for 30 minutes."))))
    rows.append(row("3.2 측정\n시료를 올린다.\n값을 적는다.", "3.2 Measurement\nPlace the sample.\nWrite the value."))
    body = f.p("SOP-QA-7003 저울 사용 / Balance use", style="Title") + table(2, *rows) + table(3, row("용어", "Term", "뜻 Definition", header=True), row("영점", "Zero", "표시가 0인 상태 The display shows 0"))
    save("SHAPE_3_ko_en_two_columns.docx", body, styles=STYLES, media=MEDIA)


# --- 4. 도형 흐름도 ---


def shape(ident: int, geom: str, box, text: str = "", *, line: bool = True) -> str:
    x, y, cx, cy = box
    body = f"<wps:txbx><w:txbxContent>{f.p(text)}</w:txbxContent></wps:txbx>" if text else ""
    ln = '<a:ln w="9525"/>' if line else "<a:ln><a:noFill/></a:ln>"
    return (
        f'<wps:wsp><wps:cNvPr id="{ident}" name="Shape {ident}"/><wps:cNvSpPr/><wps:spPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
        f'<a:prstGeom prst="{geom}"><a:avLst/></a:prstGeom>{ln}</wps:spPr>{body}<wps:bodyPr/></wps:wsp>'
    )


def link(ident: int, box, start: int | None = None, end: int | None = None, *, flip: str = "", geom: str = "straightConnector1", head: str = '<a:tailEnd type="triangle"/>') -> str:
    x, y, cx, cy = box
    ends = (f'<a:stCxn id="{start}" idx="2"/>' if start else "") + (f'<a:endCxn id="{end}" idx="0"/>' if end else "")
    return (
        f'<wps:wsp><wps:cNvPr id="{ident}" name="Connector {ident}"/><wps:cNvCnPr>{ends}</wps:cNvCnPr><wps:spPr><a:xfrm{flip}><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
        f'<a:prstGeom prst="{geom}"><a:avLst/></a:prstGeom><a:ln w="12700">{head}</a:ln></wps:spPr><wps:bodyPr/></wps:wsp>'
    )


def flow_shapes(ko: bool, *, glued: bool) -> str:
    t = (lambda k, e: k) if ko else (lambda k, e: e)
    g = (lambda s, e: (s, e)) if glued else (lambda s, e: (None, None))
    return "".join([
        shape(1, "flowChartTerminator", (1143000, 0, 1828800, 457200), t("시작", "Start")),
        shape(2, "flowChartProcess", (1143000, 685800, 1828800, 457200), t("장비 상태 확인", "Check the equipment")),
        shape(3, "flowChartDecision", (1143000, 1371600, 1828800, 685800), t("이상 있음?", "Any problem?")),
        shape(4, "rect", (1143000, 2400000, 1828800, 457200), t("담당 부서에 알림", "Notify the owner")),
        shape(5, "rect", (3500000, 1485900, 1000000, 457200), t("작업 시작", "Start the work")),
        shape(6, "roundRect", (1143000, 3200000, 1828800, 457200), t("끝", "End")),
        link(11, (2057400, 457200, 0, 228600), *g(1, 2)), link(12, (2057400, 1143000, 0, 228600), *g(2, 3)),
        link(13, (2057400, 2057400, 0, 342600), *g(3, 4)), link(14, (2971800, 1714500, 528200, 0), *g(3, 5)),
        link(15, (2057400, 2857200, 0, 342800), *g(4, 6)), link(16, (2971800, 1943100, 1028200, 1485500), *g(5, 6), flip=' flipH="1"', geom="bentConnector2"),
        shape(21, "rect", (2100000, 2100000, 400000, 250000), t("예", "Yes"), line=False), shape(22, "rect", (3000000, 1450000, 400000, 250000), t("아니오", "No"), line=False),
    ])


def build_flows() -> None:
    callout = (
        '<w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="3600000" cy="2400000"/><wp:docPr id="800" name="Group 800"/>'
        '<a:graphic><a:graphicData uri="http://schemas.microsoft.com/office/word/2010/wordprocessingGroup"><wpg:wgp><wpg:cNvGrpSpPr/><wpg:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="3600000" cy="2400000"/>'
        '<a:chOff x="0" y="0"/><a:chExt cx="3600000" cy="2400000"/></a:xfrm></wpg:grpSpPr>'
        f'<pic:pic><pic:nvPicPr><pic:cNvPr id="1" name="photo"/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill><a:blip r:embed="{f.get_media_rel_id("photo1.png")}"/></pic:blipFill>'
        '<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="3600000" cy="2400000"/></a:xfrm></pic:spPr></pic:pic>'
        + shape(41, "rect", (200000, 200000, 900000, 300000), "밸브 A") + shape(42, "ellipse", (2000000, 900000, 500000, 500000))
        + "</wpg:wgp></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>"
    )
    body = "".join([
        f.p("1. 업무 흐름", style="Heading1"), para(f.make_canvas_run(flow_shapes(True, glued=True), wrapped=True)), f.p("그림 1. 이어 붙인 연결선"),
        f.p("2. 업무 흐름(선만)", style="Heading1"), para(f.make_canvas_run(flow_shapes(True, glued=False))), f.p("그림 2. 붙지 않은 선"),
        f.p("3. 합성 흐름", style="Heading1"), para(f.make_canvas_run()),
        f.p("4. 사진 위 표시", style="Heading1"), para(callout),
        f.p("5. 글상자", style="Heading1"), para(f.make_textbox_run(f.p("떠 있는 글상자의 글"))),
    ])
    save("SHAPE_4_flowcharts.docx", body, styles=STYLES, media=MEDIA)


# --- 5. 서식 함정 ---


def build_traps() -> None:
    sym = lambda ch, font="Symbol": f'<w:r><w:sym w:font="{font}" w:char="{ch}"/></w:r>'  # noqa: E731
    two_head = table(
        4, row(cell("항목", vm="r"), cell("온도(°C)", span=2), cell("비고", vm="r"), header=True), row(cell("", vm="c"), "하한", "상한", cell("", vm="c"), header=True),
        row("냉장", "2", "8", "A|B"), row("냉동", cell("-20 이하", span=2), "^^"),
    )
    nested = table(3, row("단계", "내용", "기준"), row("가", "값을 읽는다.", cell(f.p("아래 표") + table(2, row("탱크", "용량"), row("A", "300 L"), row("B", "150 L")))), row("나", "값을 적는다.", "없음"))
    wide = table(14, row(*[f"H{i}" for i in range(14)]), *[row(*[f"r{r}c{i}" for i in range(14)]) for r in range(3)])
    ragged = table(5, row(cell("가", span=2), cell("나", span=3)), row("1", cell("2", span=3), "3"), row(cell("전체", span=5)), widths=[1500, 60, 1500, 60, 1500])
    body = "".join([
        f.p("1 함정", style="Heading1"),
        f.p("* 별표로 시작하고 1 * 2 * 3, a_b_c, _밑줄_ 와 [대괄호](x) 그리고 <b>꼴</b> &amp; C:\\temp\\x 도 있다."),
        f.p("# 샵으로 시작"), f.p("- 줄표로 시작"), f.p("+ 더하기로 시작"), f.p("1. 손으로 친 목록"), f.p("2. 손으로 친 목록"), f.p("::: 콜론"), f.p("---"), f.p("=="), f.p("| 막대 | 로 시작"),
        f.p("2.5 mL 보다 적게 남은 시료를 고른다."), f.p("0.5 M 염화칼륨 용액은 전극 보관에 쓴다."),
        para("온도 ", sym("F0B1"), " 2 ", sym("F0B0"), "C, ", sym("F0B3"), " 95 %, 5 ", sym("F06D"), "m, 상자 ", sym("F0FE", "Wingdings"), " 화살표 ", sym("F0E0", "Wingdings")),
        para(f.run("굵게", "<w:b/>"), "는 붙고 ", f.run("(주의)", "<w:b/>"), "는 괄호, ", f.run("기울임", "<w:i/>"), " ", f.run("지움", "<w:strike/>"), " ", f.run("보이지 않는 글", "<w:vanish/>")),
        f.tracked_paragraph(f.run("세척 노즐을 ") + f.inserted("매일") + f.deleted("매주") + f.run(" 점검한다.")),
        para(f.make_drawing_run("diagram.emf", cx=1800000, cy=1200000)), f.p("그림 1. EMF 그림"),
        para(icon("icon_unknown.png"), " 모르는 아이콘"),
        f.p("2 표", style="Heading1"), two_head, f.p("표 2 아래"), nested, wide, ragged,
        f.p("첫 줄"), f.p("3 끝", style="Heading1"), f.numbered("가 항목", ALPHA), f.numbered("나 항목", ALPHA),
    ])
    save("SHAPE_5_format_traps.docx", body, styles=STYLES, media={**MEDIA, "diagram.emf": EMF})


# --- 6. 본문 전체를 감싼 틀 표 ---


def build_frame() -> None:
    inside = "".join([
        f.p("1. 목적", style="Heading1"), f.p("이 절차는 합성 틀 표를 시험한다."), f.p("2. 절차", style="Heading1"), f.p("2.1 준비", style="Heading2"),
        table(2, row("항목", "값"), row("압력", "1 bar")), f.p("2.2 실행", style="Heading2"), bl("밸브를 연다."),
    ])
    body = table(1, row("SOP-QA-7006 틀 표 문서"), row(cell(inside)), row("CONFIDENTIAL"))
    save("SHAPE_6_page_frame.docx", body, styles=STYLES, media=MEDIA)


def build_appendix() -> None:
    """부록 안에서 번호가 1부터 다시(자동 번호) — 사례집 RC-B2 · B7 꼴. 표지의 판 15.0 · 사양 값 7.2 kg도."""
    body = "".join([
        cover("SOP-QA-7008", "15.0", "Appendix numbers"),
        f.make_band_table("1", "목적 (Purpose)"), bl("합성 광도계의 사용을 정한다."), f.make_band_table("2", "부록 (Appendices)"),
        table(3, row("Appendix 1.", "", "장비 사양 (Equipment Specification)")),
        cl(0, f.run("합성 광도계")).replace('<w:outlineLvl w:val="0"/>', ""), cl(1, f.run("모델: 합성-730")).replace('<w:outlineLvl w:val="1"/>', ""), f.p("표1. 장비 정보"),
        table(2, row("사양", "값"), row("파장 정확성", "± 0.2 nm"), row("안정성", "0.0004 Abs/hour"), row("무게", "7.2 kg")),
        cl(1, f.run("온도 조절")).replace('<w:outlineLvl w:val="1"/>', ""), table(2, row("범위", "10 °C 이하"), row("증가량", "0.1 °C")),
    ])
    save("SHAPE_7_appendix_auto_numbers.docx", body, styles=STYLES, media=MEDIA)



def build_shapes() -> dict[str, bytes]:
    """꼴 일곱 — 파일 이름 → docx 바이트(이름은 SHAPE_<번호>_…)."""
    BUILT.clear()
    build_appendix()
    build_band_step()
    build_interleaved()
    build_columns()
    build_flows()
    build_traps()
    build_frame()
    return dict(BUILT)
