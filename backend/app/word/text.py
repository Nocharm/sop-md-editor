"""글 조각 — Word run을 서식 조각으로 바꾼다: 첨자 · 기호 글꼴을 유니코드로, 언어 판정, 방언 이스케이프(D60).

10⁶이 106이 되거나 ±가 사라지는 것이 GMP 문서에서 가장 위험한 조용한 잃음이다. 그래서 바꾸지 못하는 첨자 · 기호는 버리지 않고 눈에 띄는 꼴(^x · _x ·
U+FFFD)로 두고 까닭(Finding)을 함께 낸다. 바꿔 쓰는 글자는 모두 PDF 글꼴이 찍는 것이다(tests/word/test_text.py가 글꼴 표와 대조한다).
"""

import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace

from app.word.types import Break, DrawingRef, ImageRef, Node, NoteRef, Paragraph, Placeholder, Run, ShapeDrawing, TextBox, UnknownGraphic, WordTree

ICON_MAX_EMU = 360_000  # 1 cm — 두 변이 모두 이보다 작은 그림은 아이콘이다(D62, 실사례 62종이 이 경계로 갈렸다)
UNKNOWN_CHAR = "\N{REPLACEMENT CHARACTER}"  # 뜻을 모르는 기호 자리 — PDF 글꼴에 없는 글자라 사람이 고칠 때까지 얼림도 막힌다(glyph_missing)
BLANK_LINE = "____"  # 밑줄 친 빈칸(손으로 적는 자리) — 밑줄 서식은 버리므로 글자로 남긴다
EMPTY_TITLE = "—"  # 글이 없는 조항 · 항목의 자리 — 번호만으로는 방언이 조항으로 읽지 않는다
READABLE_IMAGES = ("png", "jpeg", "emf", "wmf", "gif", "bmp")  # 그대로 쓰거나 브라우저가 PNG로 바꿀 수 있는 그림(D61) — 나머지(tiff …)는 자리만 남긴다


@dataclass(frozen=True)
class Finding:
    """사람이 볼 까닭 하나 — 그 글이 들어간 블록에 붙어 보고가 된다(code는 audit.REPORT_LEVELS의 열쇠)."""

    code: str
    text: str = ""
    count: int = 1


@dataclass(frozen=True)
class Piece:
    """줄 안 조각 하나 — 글(text)이거나 아이콘(icon, key = 사전 열쇠) · 그림(image, key = 자산 id, 못 쓰는 그림이면 "")."""

    kind: str
    text: str = ""
    key: str = ""
    bold: bool = False
    italic: bool = False
    strike: bool = False
    href: str = ""
    width: int = 0  # image — 문서에 놓인 폭(EMU), 모르면 0


@dataclass
class Part:
    """문단 하나를 편 덩이 — 글 한 줄(line)이거나 줄 밖에 따로 놓을 것(figure — pieces가 그림 하나 · box · drawing · lost)."""

    kind: str
    pieces: list[Piece] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    inserted: list[str] = field(default_factory=list)  # 이 줄에 끼워 넣은 각주 글 — 누락 대조가 원래 줄과 견줄 때 뺀다
    nodes: tuple[Node, ...] = ()  # box — 글상자 안
    drawings: list[ShapeDrawing] = field(default_factory=list)


# --- 기호 글꼴 ---

# Adobe Symbol 인코딩 — 시작 코드마다 이어지는 글자. PDF 글꼴에 없는 ∗ ∼ ⋅는 같은 뜻의 * ~ ·로
_SYMBOL_ROWS = (
    (0x22, "∀"), (0x24, "∃"), (0x27, "∋"), (0x2A, "*"), (0x2D, "−"), (0x40, "≅"), (0x41, "ΑΒΧΔΕΦΓΗΙϑΚΛΜΝΟΠΘΡΣΤΥςΩΞΨΖ"), (0x5C, "∴"), (0x5E, "⊥"),
    (0x61, "αβχδεφγηιϕκλμνοπθρστυϖωξψζ"), (0x7E, "~"), (0xA0, "€ϒ′≤/∞ƒ♣♦♥♠↔←↑→↓°±″≥×∝∂•÷≠≡≈…"), (0xBF, "↵ℵ"),
    (0xC4, "⊗⊕∅∩∪⊃⊇⊄⊂⊆∈∉∠∇®©™∏√·¬∧∨⇔⇐⇑⇒⇓◊〈®©™∑"), (0xF1, "〉∫"),
)
_SYMBOL_SAME = "!#%&()+,./0123456789:;<=>?[]_{|}"  # Symbol에서도 같은 글자
# 뜻이 확실한 것만 싣는다 — 화살표 방향이나 원 안 숫자를 잘못 옮기느니 모른다고 한다. ☑는 ■, ☒는 ⊠ — 둘 다 ■로 쓰면 "☑ 적합 ☒ 부적합"의 뜻이 사라진다
_WINGDINGS_ROWS = (
    (0x28, "☎"), (0x45, "☜☞"), (0x6C, "●○■□□□□◆◆◆❖◆⊠"), (0x80, "⓪①②③④⑤⑥⑦⑧⑨⑩⓿❶❷❸❹❺❻❼❽❾❿"), (0x9E, "·•"), (0xA1, "○"), (0xA5, "◎"), (0xA7, "▪□"),
    (0xAB, "★"), (0xD8, "▶"), (0xDF, "←→↑↓"), (0xE7, "←→↑↓"), (0xEF, "⇦⇨"), (0xFB, "✗✓⊠■"),
)
_WINGDINGS2_ROWS = ((0x4F, "✗✓⊠■⊠⊠"), (0xA3, "□"))
_WINGDINGS3_ROWS = ((0x21, "←→↑↓"), (0x70, "▲▼△▽◀▶◁▷"), (0x7D, "▶"))
_WEBDINGS_ROWS = ((0x33, "◀▶▲▼"), (0x61, "✓"), (0x63, "□"), (0x67, "■"), (0x6E, "●"), (0x72, "✗"))


def _build_table(rows: Sequence[tuple[int, str]], same: str = "") -> dict[int, str]:
    table = {start + offset: char for start, chars in rows for offset, char in enumerate(chars)}
    return {**table, **{ord(char): char for char in same}}


SYMBOL_TABLES: Mapping[str, Mapping[int, str]] = {
    "symbol": _build_table(_SYMBOL_ROWS, _SYMBOL_SAME),
    "wingdings": _build_table(_WINGDINGS_ROWS),
    "wingdings2": _build_table(_WINGDINGS2_ROWS),
    "wingdings3": _build_table(_WINGDINGS3_ROWS),
    "webdings": _build_table(_WEBDINGS_ROWS),
}
_LOST_FONT_TABLE: Mapping[int, str] = {0xB7: "•", 0xA7: "▪"}  # 글꼴 이름을 잃은 사설 영역 글자 — 글머리표로 쓰는 둘만 짐작한다
# PDF 글꼴에 없는 글자를 같은 뜻의 있는 글자로
SWAPPED_CHARS: Mapping[str, str] = {
    "☐": "□", "☑": "■", "☒": "⊠", "◻": "□", "◼": "■", "◽": "□", "◾": "■", "⬛": "■", "❑": "□", "❒": "□", "✔": "✓", "✅": "✓", "✘": "✗", "❌": "✗",
    "✕": "×", "☓": "×", "∗": "*", "∼": "~", "⋅": "·", "∙": "·", "➔": "→", "➜": "→", "➝": "→", "➞": "→", "➢": "▶", "➤": "▶", "▸": "▶", "◂": "◀",
}
_SWAPS = str.maketrans(dict(SWAPPED_CHARS))

# --- 첨자 ---

SUPERSCRIPTS: Mapping[str, str] = dict(zip("0123456789+-−=()abcdefghijklmnoprstuvwxyz", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁻⁼⁽⁾ᵃᵇᶜᵈᵉᶠᵍʰⁱʲᵏˡᵐⁿᵒᵖʳˢᵗᵘᵛʷˣʸᶻ", strict=True))
SUBSCRIPTS: Mapping[str, str] = dict(zip("0123456789+-−=()aehijklmnoprstuvx", "₀₁₂₃₄₅₆₇₈₉₊₋₋₌₍₎ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓ", strict=True))
_RAISED_ALREADY = frozenset("°˚′″'\"*†‡§®©™, ")  # 위로 올린 모양이거나 올려도 뜻이 같은 글자 — 첨자로 바꾸지 않아도 잃는 것이 없다
_ORDINAL_RE = re.compile(r"st|nd|rd|th", re.IGNORECASE)
_TIGHT_RE = re.compile(r"[\w.,%:]+")  # ^ · _ 뒤에 괄호 없이 붙여도 어디까지가 첨자인지 보이는 글

# --- 글자 다듬기 ---

_SPACE_RE = re.compile(r"\s+")
_INVISIBLE_CODES = (  # 제어 글자 · 소프트 하이픈 · 폭 없는 공백과 방향 표시 · BOM · 이모지 모양 고르개
    *range(0x00, 0x09), *range(0x0E, 0x1C), *range(0x7F, 0x85), *range(0x86, 0xA0), 0xAD, 0x180E, *range(0x200B, 0x2010), *range(0x202A, 0x202F),
    *range(0x2060, 0x2070), 0xFE0E, 0xFE0F, 0xFEFF,
)
_INVISIBLE = dict.fromkeys(_INVISIBLE_CODES)
_HANGUL_RE = re.compile(r"[가-힣ㄱ-ㆎ]")
_LATIN_RE = re.compile(r"[A-Za-z]")
DOC_NO_LINE_RE = re.compile(r"\s*[A-Z]{2,}(?:-[A-Z0-9]{1,8})*-\d{1,6}\b")
MAX_REFERENCE_WORDS = 8  # 문서 번호 뒤 낱말이 이만큼까지면 참조 줄("SOP-QA-0004 Preventive Maintenance") — 두 언어가 같이 쓴다
_DASHES = {**dict.fromkeys((0x2010, 0x2011, 0x2012, 0x2013, 0x2014, 0x2015, 0x2212, 0xFE63, 0xFF0D), "-"), **dict.fromkeys((0x223C, 0x301C, 0xFF5E), "~")}


def clean_text(text: str) -> str:
    """빈칸은 하나로, 보이지 않는 글자는 빼고, 풀어 쓴 한글(맥에서 온 글)은 모아 쓴다 — 뜻이 같은 글로만 바꾼다."""
    return unicodedata.normalize("NFC", _SPACE_RE.sub(" ", text).translate(_INVISIBLE)).translate(_SWAPS)


def squash_text(text: str) -> str:
    """누락 대조가 견주는 꼴 — 빈칸만 빼고 부호 · 기호까지 모두 견준다("-20"의 줄표나 "■"가 빠지면 다른 글이다). 전각 · 첨자 · 줄표 모양은 같은 것으로 본다."""
    return "".join(unicodedata.normalize("NFKC", clean_text(text)).translate(_DASHES).split())


def shorten_text(text: str, limit: int) -> str:
    text = _SPACE_RE.sub(" ", text).strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def detect_lang(text: str) -> str:
    """ko · en · ""(중립) — 한글이 하나라도 있으면 ko. 문서 번호로 시작하는 참조 줄과 숫자 · 기호뿐인 글은 중립이다."""
    if _HANGUL_RE.search(text):
        return "ko"
    if not _LATIN_RE.search(text):
        return ""
    found = DOC_NO_LINE_RE.match(text)
    return "" if found and len(text[found.end() :].split()) <= MAX_REFERENCE_WORDS else "en"


def _is_blank_line(run: Run) -> bool:
    """밑줄 친 빈칸 — 손으로 적는 자리."""
    return run.underline and not run.text.strip() and (len(run.text) > 1 or "\t" in run.text)


def _is_private(char: str) -> bool:
    return 0xE000 <= ord(char) <= 0xF8FF


def map_symbols(text: str, font: str) -> tuple[str, list[str]]:
    """기호 글꼴 글자를 유니코드로 — (글, 못 바꾼 글자의 "글꼴 U+코드"). 사설 영역 글자는 글꼴 이름을 잃었어도 본다."""
    table = SYMBOL_TABLES.get(font)
    out: list[str] = []
    unknown: list[str] = []
    for char in text:
        code = ord(char)
        if char.isspace() or not (_is_private(char) or (table is not None and code <= 0xFF)):
            out.append(char)  # 기호 글꼴이 걸린 run이라도 한글 · 유니코드 기호는 다른 글꼴로 그려진다
            continue
        found = (table if table is not None else _LOST_FONT_TABLE).get(code - 0xF000 if 0xF000 <= code <= 0xF0FF else code)
        if found is None:
            unknown.append(f"{font or 'font ?'} U+{code:04X}")
        out.append(found or UNKNOWN_CHAR)
    return "".join(out), unknown


def map_script(text: str, kind: str, before: str, after: str) -> tuple[str, bool]:
    """첨자(sup · sub) 글을 유니코드 첨자로 — (글, 다 바꿨나). before · after는 앞뒤 글.

    한 글자라도 첨자 꼴이 없으면 통째로 ^… · _…로 적는다 — 10의 0.5제곱이 "100.5"로 읽히지 않게. 위 첨자 o는 온도 · 각도의 °다.
    """
    body = text.strip()
    if not body:
        return text, True
    lead, tail = text[: len(text) - len(text.lstrip())], text[len(text.rstrip()) :]
    if kind == "sup":
        if body in ("o", "O", "º"):
            is_degree = after.lstrip()[:1] in ("C", "F") or before.rstrip()[-1:].isdigit()
            return f"{lead}{'°' if is_degree else 'º'}{tail}", True
        if body == "TM":
            return f"{lead}™{tail}", True
        if _ORDINAL_RE.fullmatch(body) and before[-1:].isdigit():
            return text, True  # 1st · 2nd — 올리지 않아도 뜻이 같다
    table = SUPERSCRIPTS if kind == "sup" else SUBSCRIPTS
    if all(char in table or char in _RAISED_ALREADY for char in body):
        return f"{lead}{''.join(table.get(char, char) for char in body)}{tail}", True
    mark = "^" if kind == "sup" else "_"
    return f"{lead}{mark}{body if _TIGHT_RE.fullmatch(body) else f'({body})'}{tail}", False


# --- 조각 다루기 ---


def read_plain(pieces: Sequence[Piece]) -> str:
    """조각들의 글 — 아이콘 · 그림은 빈 글(화면 글과 같은 규칙)."""
    return "".join(piece.text for piece in pieces)


def tidy_pieces(pieces: Sequence[Piece]) -> list[Piece]:
    """같은 서식의 이웃을 합치고, 조각 사이에서 겹친 빈칸과 줄 앞뒤 빈칸을 뺀다."""
    out: list[Piece] = []
    for piece in pieces:
        if piece.kind != "text":
            out.append(piece)
            continue
        last = out[-1] if out else None
        text = piece.text.lstrip(" ") if last is None or (last.kind == "text" and last.text.endswith(" ")) else piece.text
        if not text:
            continue
        if last is not None and last.kind == "text" and replace(last, text="") == replace(piece, text=""):
            out[-1] = replace(last, text=last.text + text)
        else:
            out.append(replace(piece, text=text))
    while out and out[-1].kind == "text":
        text = out[-1].text.rstrip(" ")
        if text:
            out[-1] = replace(out[-1], text=text)
            break
        out.pop()
    return out


def drop_prefix(pieces: Sequence[Piece], length: int) -> list[Piece]:
    """글 앞 length 글자(손으로 친 번호 · 글머리표)를 뗀다 — 그 앞의 아이콘은 남긴다."""
    out: list[Piece] = []
    for piece in pieces:
        if piece.kind == "text" and length:
            cut = min(length, len(piece.text))
            length -= cut
            piece = replace(piece, text=piece.text[cut:])
        out.append(piece)
    return tidy_pieces(out)


def make_pieces(text: str) -> list[Piece]:
    return tidy_pieces([Piece("text", text)])


def set_bold(pieces: Sequence[Piece]) -> list[Piece]:
    return tidy_pieces([replace(piece, bold=True) if piece.kind == "text" else piece for piece in pieces])


def is_all_bold(pieces: Sequence[Piece]) -> bool:
    texts = [piece for piece in pieces if piece.text.strip()]
    return bool(texts) and all(piece.bold for piece in texts)


# --- 문단 → 덩이 ---


class InlineReader:
    """문단의 run을 줄과 줄 밖 덩이로 편다. 그림 · 아이콘 이름은 파일 내용(sha256)에서 뽑아 다시 읽어도 같다."""

    def __init__(self, tree: WordTree, icons: Mapping[str, str]) -> None:
        self._notes = {(note.kind, note.note_id): note for note in tree.notes}
        self._images = {image.part: image for image in tree.images}
        self._icons = icons
        hashes = list(dict.fromkeys(image.sha256 for image in tree.images))
        self.asset_ids = _name_hashes(hashes, "a-", 8)  # sha256 → 자산 id(방언의 asset: 꼴은 a- + 8자)
        self.icon_keys = _name_hashes(hashes, "w-", 12)  # sha256 → 사전에 없는 아이콘의 임시 열쇠
        self.rewrites: dict[str, str] = {}  # 첨자 · 기호를 바꿔 글자가 달라진 문단 — 원래 글(squash_text 꼴) → 바꾼 글, 누락 대조의 재료

    def read_parts(self, paragraph: Paragraph) -> list[Part]:
        lines: list[Part] = [Part("line")]
        asides: list[Part] = []  # 글 가운데 떠 있는 것 — 문장을 끊지 않게 문단 뒤에 놓는다
        raw: list[str] = []
        is_rewritten = False
        runs = paragraph.runs
        for index, item in enumerate(runs):
            if isinstance(item, Run):
                if item.hidden:
                    continue
                raw.append(item.text)
                is_rewritten = is_rewritten or bool(item.vert or item.font) or _is_blank_line(item) or any(map(_is_private, item.text))
                for number, text in enumerate(item.text.split("\n")):
                    if number:
                        lines.append(Part("line"))
                    self._add_run(lines[-1], replace(item, text=text), _find_next_text(runs, index))
            elif isinstance(item, Break):
                raw.append(" ")
                lines.append(Part("line"))
            elif isinstance(item, NoteRef):
                self._add_note(lines[-1], item)
            elif isinstance(item, Placeholder):
                raw.append(item.text.replace("/", "", 1) if item.kind == "f" else item.text)  # 분수의 원래 글에는 가름 줄이 없다 — 12가 1/2이다
                is_rewritten = True
                self._add_placeholder(lines[-1], item)
            elif isinstance(item, ImageRef):
                self._add_image(lines[-1], item)
            elif isinstance(item, DrawingRef):
                if asides and asides[-1].kind == "drawing":
                    asides[-1].drawings.append(item.drawing)  # 낱개로 띄운 도형들은 한 그림이다
                else:
                    asides.append(Part("drawing", drawings=[item.drawing]))
            elif isinstance(item, TextBox):
                asides.append(Part("box", nodes=item.nodes))
            elif isinstance(item, UnknownGraphic):
                asides.append(Part("lost", findings=[Finding("graphic_lost", item.kind)]))
        parts = [part for line in lines for part in _split_images(line)] + asides
        if is_rewritten:
            self._record_rewrite("".join(raw), parts)
        return parts

    def read_image(self, ref: ImageRef) -> Part:
        """도형 묶음 속 사진 하나 — 크기가 아이콘만 해도 그림이다."""
        part = Part("figure")
        self._add_image(part, replace(ref, cx=max(ref.cx or 0, ICON_MAX_EMU)))
        return part

    def _add_run(self, line: Part, run: Run, following: str) -> None:
        if _is_blank_line(run):
            line.pieces.append(Piece("text", BLANK_LINE))
            return
        text, unknown = map_symbols(run.text, run.font)
        line.findings.extend(Finding("symbol_unknown", name) for name in unknown)
        text = clean_text(text)
        if run.vert:
            text, is_mapped = map_script(text, run.vert, read_plain(line.pieces), following)
            if not is_mapped:
                line.findings.append(Finding("script_plain", text.strip()))
        if text:
            href = run.href if run.href and run.href.lower().startswith(("http://", "https://", "mailto:")) else ""
            line.pieces.append(Piece("text", text, bold=run.bold, italic=run.italic, strike=run.strike, href=href))

    def _add_note(self, line: Part, ref: NoteRef) -> None:
        note = self._notes.get((ref.kind, ref.note_id))
        if note is None:
            return
        pieces: list[Piece] = []
        for node in note.nodes:
            if isinstance(node, Paragraph):
                for part in self.read_parts(replace(node, runs=tuple(run for run in node.runs if not isinstance(run, NoteRef)))):
                    line.findings.extend(part.findings)
                    if part.kind == "line" and part.pieces:
                        pieces.extend([*part.pieces, Piece("text", " ")])
        pieces = tidy_pieces(pieces)
        if pieces:
            line.inserted.append(read_plain(pieces))
            line.pieces.extend([Piece("text", " ("), *pieces, Piece("text", ")")])

    def _add_placeholder(self, line: Part, item: Placeholder) -> None:
        text = clean_text(item.text).strip()
        is_simple = item.kind == "f" and re.fullmatch(r"[\w.%]+/[\w.%]+", text) is not None  # 1/2처럼 그대로 적어도 뜻이 같은 분수
        line.pieces.append(Piece("text", text if is_simple else f"〔{text or item.kind}〕"))
        line.findings.append(Finding("equation_plain" if item.source == "math" else "field_empty", text or item.kind))

    def _add_image(self, line: Part, ref: ImageRef) -> None:
        image = self._images.get(ref.part or "")
        if image is None or image.kind not in READABLE_IMAGES or not image.data:
            line.pieces.append(Piece("image"))
            line.findings.append(Finding("image_unusable", image.kind if image is not None else "linked"))
            return
        if ref.is_cropped:
            line.findings.append(Finding("image_cropped"))
        if ref.cx is not None and ref.cy is not None and ref.cx < ICON_MAX_EMU and ref.cy < ICON_MAX_EMU:
            line.pieces.append(Piece("icon", key=self._icons.get(image.sha256) or self.icon_keys[image.sha256]))
        else:
            line.pieces.append(Piece("image", key=self.asset_ids[image.sha256], width=ref.cx or 0))

    def _record_rewrite(self, raw: str, parts: Sequence[Part]) -> None:
        plain = " ".join(read_plain(part.pieces) for part in parts if part.kind == "line")
        for note in (note for part in parts for note in part.inserted):
            plain = plain.replace(f" ({note})", "", 1)
        before = squash_text(raw)
        if before != squash_text(plain):
            self.rewrites[before] = plain


def _name_hashes(hashes: Sequence[str], prefix: str, length: int) -> dict[str, str]:
    """sha256마다 짧은 이름 — 앞 글자가 겹치면(일부러 맞춘 파일) 뒤쪽 글자를 쓴다."""
    names: dict[str, str] = {}
    taken: set[str] = set()
    for value in hashes:
        names[value] = next(name for start in range(len(value)) if (name := prefix + (value[start:] + value[:start])[:length]) not in taken)
        taken.add(names[value])
    return names


def _find_next_text(runs: Sequence[object], index: int) -> str:
    return next((run.text for run in runs[index + 1 : index + 4] if isinstance(run, Run) and not run.hidden and run.text), "")


def _split_images(line: Part) -> list[Part]:
    """줄 끝에 놓인 그림은 따로 놓고(캡션 있는 그림이 된다), 양쪽에 글이 있는 그림만 글 가운데 둔다."""
    pieces = tidy_pieces(line.pieces)
    if not any(piece.kind == "image" for piece in pieces):
        return [Part("line", pieces, line.findings, line.inserted)] if pieces else []
    words = [index for index, piece in enumerate(pieces) if piece.kind == "icon" or piece.text.strip()]
    first, last = (words[0], words[-1]) if words else (len(pieces), len(pieces))
    out = [Part("figure", [piece]) for piece in pieces[:first] if piece.kind == "image"]
    if words:
        out.append(Part("line", tidy_pieces(pieces[first : last + 1]), line.findings, line.inserted))
    elif out:
        out[0].findings = line.findings
    out.extend(Part("figure", [piece]) for piece in pieces[last + 1 :] if piece.kind == "image")
    return out


# --- 방언 이스케이프 ---

# 뜻이 바뀌는 글자에만 역슬래시를 단다(D60) — 사람이 원문을 읽는다. 빠뜨린 것은 markdown.py가 다시 해석해 찾는다
_SPECIAL_RE = re.compile(
    r"\\(?=[!-/:-@\[-\x60{-~]|$)"  # 뒤가 문장부호인 역슬래시 — 그 부호를 이스케이프해 버린다
    r"|(?<!\s)\*|\*(?!\s)|\x60"
    r"|(?<![^\W_])_|_(?![^\W_])"  # 낱말 안의 _는 강조가 아니다
    r"|~(?=~)|<(?=[A-Za-z/!?])|&(?=#?[A-Za-z0-9]+;)|\](?=[(\[:])|!(?=\[)"
    r"|(?<=\{)#(?=b-)"  # 블록 표지 꼴의 글 — { 와 #을 떼어 놓아야 표지로 읽히지 않는다
)
_LINE_START_RE = re.compile(r"(?:#{1,6}|[-+*])(?=\s|$)|>|:::|[=-]+$")
_NUMBER_START_RE = re.compile(r"(\d{1,9})(?=[.)](?:\s|$))")
_PUNCTUATION_RE = re.compile(r"[!-/:-@\[-\x60{-~]")


def find_escapes(text: str) -> list[int]:
    """역슬래시를 달 자리 — 줄 전체에서 찾는다. 서식 조각마다 보면 조각 사이에 걸친 "](" 같은 꼴을 놓친다."""
    return [found.start() for found in _SPECIAL_RE.finditer(text)]


def escape_all(text: str) -> str:
    """ASCII 문장부호를 모두 — 골라 단 이스케이프가 듣지 않은 블록의 마지막 길."""
    return _PUNCTUATION_RE.sub(lambda found: "\\" + found.group(), text)


def escape_line_start(text: str) -> str:
    """줄 머리에서 제목 · 목록 · 인용 · 상자로 읽힐 글."""
    if _LINE_START_RE.match(text):
        return "\\" + text
    return _NUMBER_START_RE.sub(r"\1\\", text, count=1) if _NUMBER_START_RE.match(text) else text
