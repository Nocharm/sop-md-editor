"""씨앗으로 섞은 작은 docx — 글마다 하나뿐인 표(k0001=12.5)를 넣어, 누락 대조와 다른 길로 "그 글이 한 번씩 그대로 있는지"를 본다."""

import random
from dataclasses import dataclass, field

from tests.word import docx_factory as f
from tests.word.shapes import MEDIA, cell, icon, lists, order_nums, para, row, table

STYLES = (
    "".join(f.make_style(f"Heading{level}", f"heading {level}", outline=level - 1) for level in range(1, 4))
    + f.make_style("TOC1", "toc 1") + f.make_style("Caption", "caption") + f.make_style("Title", "Title")
)
# 방언이 표시로 읽는 글자들 — 글 가운데 · 머리 · 끝에 아무렇게나 섞는다
SOUP = (
    "*", "**", "***", "_", "__", "~~", "~", "\x60", "\x60\x60\x60", "[", "]", "](x)", "[a](b)", "![", "<b>", "</b>", "<!--", "&amp;", "&", "\\", "\\*", "#", "# ", "|", "||", "^^", ":::", "::: note",
    "{#b-ab12}", "{", "}", "$x$", "!", "- ", "+ ", "> ", "1. ", "2) ", "---", "===", "http://example.com/a_b*c", "<http://a.b>", "(", ")", "“", "”", "‘", "·", "…", "—", "±", "≥", "℃", "①", "가. ",
)
WORDS = ("밸브", "점검", "압력", "기록", "시료", "valve", "check", "the pressure", "of", "Record", "세척한다.", "확인", "10 분", "A", "B-1", "5 °C", "을", "는")
FORMATS = ("<w:b/>", "<w:i/>", "<w:strike/>", "<w:b/><w:i/>", "<w:u w:val=\"single\"/>", "<w:color w:val=\"FF0000\"/>", "<w:b/><w:strike/>")


@dataclass
class RandomDoc:
    data: bytes
    tokens: list[str] = field(default_factory=list)  # 원문에 꼭 한 번 있어야 하는 글


class _Maker:
    def __init__(self, seed: int) -> None:
        self.rng = random.Random(seed)
        self.tokens: list[str] = []
        self.notes: list[str] = []
        self.chapter = 0
        self.section = 0

    def token(self) -> str:
        """하나뿐인 표 — 번호와 소수가 함께라 글자 하나만 빠져도 어긋난다."""
        text = f"k{len(self.tokens):04d}={self.rng.randint(0, 99)}.{self.rng.randint(1, 9)}"
        self.tokens.append(text)
        return text

    def runs(self, *, soup: bool = True) -> str:
        """글 한 줄 — 서식이 표 가운데를 가르기도 한다."""
        rng = self.rng
        parts = [rng.choice(WORDS) for _ in range(rng.randint(0, 3))] + [self.token()] + [rng.choice(WORDS) for _ in range(rng.randint(0, 2))]
        if soup:
            parts += [rng.choice(SOUP) for _ in range(rng.choice((0, 0, 1, 2, 4)))]
        head, tail = parts[:1], parts[1:]
        rng.shuffle(tail)
        text = rng.choice((" ", " ", "")).join(head + tail)
        out = []
        while text:
            size = rng.choice((len(text), len(text), rng.randint(1, 6)))
            out.append(f.run(text[:size], rng.choice(FORMATS) if rng.random() < 0.3 else ""))
            text = text[size:]
        return "".join(out)

    def extras(self) -> str:
        """줄 가운데 끼는 것 — 줄바꿈 · 탭 · 첨자 · 기호 · 숨긴 글 · 아이콘 · 각주 · 바뀐 글 · 분수 · 손으로 적을 빈칸."""
        rng = self.rng
        kind = rng.randrange(11)
        if kind == 0:
            return "<w:r><w:br/></w:r>" + self.runs()
        if kind == 1:
            return "<w:r><w:tab/></w:r>" + self.runs()
        if kind == 2:
            return f.run(" 10") + f.run(rng.choice(("6", "-3", "2+", "0.5", "x y")), f'<w:vertAlign w:val="{rng.choice(("superscript", "subscript"))}"/>')
        if kind == 3:
            return f'<w:r><w:sym w:font="{rng.choice(("Symbol", "Wingdings"))}" w:char="F0{rng.choice(("B1", "B3", "6D", "FE", "FC", "4A", "A7"))}"/></w:r>'
        if kind == 4:
            return f.run("숨긴 글", "<w:vanish/>")
        if kind == 5:
            return icon(rng.choice(("icon_safety.png", "icon_key.png")))
        if kind == 6:
            self.notes.append(f.p("각주 " + self.token()))
            return f'<w:r><w:footnoteReference w:id="{len(self.notes)}"/></w:r>'
        if kind == 7:
            return f.inserted(" " + self.token()) + f.deleted("지운 글")
        if kind == 8:
            return f"<m:oMath><m:f><m:num><m:r><m:t>{rng.randint(1, 9)}</m:t></m:r></m:num><m:den><m:r><m:t>{rng.choice(('2', 'a+b'))}</m:t></m:r></m:den></m:f></m:oMath>"
        if kind == 9:
            return f.run(" " * rng.randint(1, 12), '<w:u w:val="single"/>')
        return f.make_textbox_run(f.p("상자 " + self.token()))

    def line(self, ppr: str = "", *, lead: str = "") -> str:
        body = (f.run(lead) if lead else "") + self.runs() + (self.extras() + (self.runs() if self.rng.random() < 0.5 else "") if self.rng.random() < 0.35 else "")
        return para(body, ppr=ppr)

    def heading(self) -> str:
        rng = self.rng
        if rng.random() < 0.4 or not self.chapter:
            self.chapter, self.section = self.chapter + rng.choice((1, 1, 1, 2)), 0
            number, level = f"{self.chapter}{rng.choice(('', '.'))}", 1
        else:
            self.section += rng.choice((1, 1, 2))
            number, level = f"{self.chapter}.{self.section}", 2
        kind = rng.randrange(4)
        if kind == 0:
            return f.make_band_table(number.rstrip("."), self.token())
        if kind == 1:
            return self.line(lead=f"{number} ")
        if kind == 2:
            return self.line(ppr=f'<w:pStyle w:val="Heading{level}"/>')
        return self.line(ppr=f'<w:pStyle w:val="Heading{level}"/>', lead=f"{number} ")

    def list_lines(self) -> str:
        rng = self.rng
        num_id = rng.choice((1, 1, 2, 3, 31, 4, 5))
        lead = rng.choice(("", "", "", "{}. ", "{}) ", "({}) ", "- ", "• ", "가. "))
        out = []
        for index in range(rng.randint(1, 4)):
            level = rng.choice((0, 0, 1, 2)) if num_id in (1, 2) else 0
            ppr = "" if lead else f'<w:numPr><w:ilvl w:val="{min(level, 1) if num_id == 1 else level}"/><w:numId w:val="{num_id}"/></w:numPr>'
            out.append(self.line(ppr=ppr, lead=lead.format(index + 1)))
            if rng.random() < 0.25:
                out.append(self.line())
        return "".join(out)

    def cell_body(self, depth: int) -> str:
        rng = self.rng
        kind = rng.randrange(8)
        if kind == 0:
            return "<w:p/>"
        if kind == 1:
            return self.line() + self.line()
        if kind == 2:
            return "".join(self.line(ppr='<w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr>') for _ in range(2))
        if kind == 3 and depth < 2:
            return self.line() + self.grid(depth + 1) + "<w:p/>"
        if kind == 4:
            return para(f.make_drawing_run("photo1.png")) + f.p("그림 1. " + self.token())
        return self.line()

    def grid(self, depth: int = 0) -> str:
        """병합이 섞인 표 — 격자가 어긋나지 않게 행마다 폭을 나눈다."""
        rng = self.rng
        width, height = rng.randint(1, 4), rng.randint(1, 4)
        rows, falling = [], [0] * width  # falling — 위에서 내려오는 병합이 덮을 남은 행 수
        for index in range(height):
            cells, col = [], 0
            while col < width:
                if falling[col]:
                    falling[col] -= 1
                    cells.append(cell("<w:p/>", vm="c"))
                    col += 1
                    continue
                room = next((offset for offset in range(1, width - col) if falling[col + offset]), width - col)
                span = rng.randint(1, room) if rng.random() < 0.3 else 1
                down = rng.randint(1, height - index - 1) if span == 1 and height - index > 1 and rng.random() < 0.25 else 0
                falling[col] = down
                cells.append(cell(self.cell_body(depth), span=span, vm="r" if down else None))
                col += span
            rows.append(row(*cells, header=index == 0 and rng.random() < 0.4))
        return table(width, *rows)

    def steps(self) -> str:
        """단계 표 — 첫 칸이 번호이거나 번호 + 제목이고, 셋째 열이 있기도 하다."""
        rng = self.rng
        self.chapter = self.chapter or 1
        self.section += 1
        third = rng.random() < 0.4
        rows = [row(*("단계", "내용", "기준")[: 3 if third else 2])] if rng.random() < 0.7 else []
        for index in range(1, rng.randint(2, 4)):
            number = f"{self.chapter}.{self.section}.{index}"
            first = number if rng.random() < 0.5 else f"{number} {self.token()}"
            rows.append(row(first, cell(self.cell_body(1)), *([cell(self.cell_body(1))] if third else [])))
        band = f.make_band_table(f"{self.chapter}.{self.section}", self.token())
        return band + table(3 if third else 2, *rows)

    def letters(self) -> str:
        """WI 장 표 — 장 줄 · Key Point · 줄 글자(A · A-1 · B)."""
        rng = self.rng
        self.chapter, self.section = self.chapter + 1, 0
        rows = [row(cell(f.p(f"Chapter {self.chapter}. " + (self.token() if rng.random() < 0.8 else "")), span=2)), row(cell("Key Point", span=2)), row(cell(self.line(), span=2))]
        for letter in ("A", "A-1", "A-2", "B", "C")[: rng.randint(1, 5)]:
            rows.append(row(letter, cell(self.cell_body(1))))
            if rng.random() < 0.2:
                rows.append(row(cell(self.line(), span=2)))
        return table(2, *rows)

    def columns(self) -> str:
        """국문 | 영문 두 열이 본문인 표."""
        rng = self.rng
        rows = [row("국문", "English", header=rng.random() < 0.5)] if rng.random() < 0.6 else []
        for _ in range(rng.randint(3, 5)):
            ko = para(f.run("합성 문장을 쓴다 " + self.token()) + (self.extras() if rng.random() < 0.2 else ""))
            en = para(f.run("Write the synthetic sentence " + self.token()) + (self.extras() if rng.random() < 0.2 else ""))
            rows.append(row(cell(ko), cell(en)))
        return table(2, *rows)

    def contents(self) -> str:
        """목차 줄 — 앱이 다시 만들므로 버린다(표를 넣지 않는다)."""
        return f.p("목차") + "".join(f.p(f"{index}. 합성 장\t{index + 2}", "TOC1") for index in range(1, 4))

    def figure(self) -> str:
        out = para(f.make_drawing_run(self.rng.choice(("photo1.png", "photo2.png"))))
        if self.rng.random() < 0.6:
            out += f.p("그림 1. " + self.token(), self.rng.choice((None, "Caption")))
        if self.rng.random() < 0.3:
            out += f.p("Figure 1. " + self.token())
        return out

    def build(self) -> RandomDoc:
        rng = self.rng
        frame = lambda: table(1, row(cell(self.line() + self.list_lines())))  # noqa: E731
        makers = [self.heading, self.heading, self.line, self.line, self.list_lines, self.grid, self.steps, self.figure, self.columns, self.contents, lambda: "<w:p/>", frame]
        is_wi = rng.random() < 0.3
        if is_wi:
            makers += [self.letters] * 4
        body = "".join(rng.choice(makers)() for _ in range(rng.randint(3, 10)))
        header = [f.p("Work Instruction" if is_wi else "Standard Operating Procedure")]
        data = f.build_docx(body, styles=STYLES, media=MEDIA, numbering=order_nums(lists()), footnotes=self.notes, headers=header)
        return RandomDoc(data, self.tokens)


def build_random_doc(seed: int) -> RandomDoc:
    return _Maker(seed).build()
