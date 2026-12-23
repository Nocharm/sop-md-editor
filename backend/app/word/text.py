"""글 조각 — Word run을 서식 조각으로 바꾼다: 첨자 · 기호 글꼴을 유니코드로, 언어 판정, 방언 이스케이프(D60).

10⁶이 106이 되거나 ±가 사라지는 것이 GMP 문서에서 가장 위험한 조용한 잃음이다. 그래서 바꾸지 못하는 첨자 · 기호는 버리지 않고 눈에 띄는 꼴(^x · _x ·
U+FFFD)로 두고 까닭(Finding)을 함께 낸다. 바꿔 쓰는 글자는 모두 PDF 글꼴이 찍는 것이다(tests/word/test_text.py가 글꼴 표와 대조한다).
"""

import re
import unicodedata
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace

from app.word.types import (
    Break,
    DrawingRef,
    ImageRef,
    Inline,
    Node,
    NoteRef,
    Paragraph,
    Placeholder,
    Run,
    ShapeDrawing,
    Table,
    TextBox,
    UnknownGraphic,
    WordTree,
)

ICON_MAX_EMU = 360_000  # 1 cm — 두 변이 모두 이보다 작은 그림은 아이콘이다(D62, 실사례 62종이 이 경계로 갈렸다)
UNKNOWN_CHAR = "\N{REPLACEMENT CHARACTER}"  # 뜻을 모르는 기호 자리 — PDF 글꼴에 없는 글자라 사람이 고칠 때까지 얼림도 막힌다(glyph_missing)
BLANK_LINE = "____"  # 밑줄 친 빈칸(손으로 적는 자리) — 밑줄 서식은 버리므로 글자로 남긴다
OBJECT_MARK = "\N{OBJECT REPLACEMENT CHARACTER}"  # 누락 대조에 주는 각주 글에서 그림 · 아이콘이 놓인 자리
EMPTY_TITLE = "—"  # 글이 없는 조항 · 항목의 자리 — 번호만으로는 방언이 조항으로 읽지 않는다
READABLE_IMAGES = ("png", "jpeg", "emf", "wmf", "gif", "bmp")  # 그대로 쓰거나 브라우저가 PNG로 바꿀 수 있는 그림(D61) — 나머지(tiff …)는 자리만 남긴다
LINK_PREFIXES = ("http://", "https://", "mailto:")  # 방언이 여는 주소 — 보기용 사본도 이것만 남긴다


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
    href: str = ""  # 바깥 주소나 "#…" — 처음에는 Word의 책갈피 이름("#"뿐이면 갈 곳이 없다), 표지를 뽑은 뒤에는 그 블록의 표지(links.py)
    shows_number: bool = False  # 글이 가리킨 곳의 번호 자체인 링크(types.Run)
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

SYMBOL_FONTS: Mapping[str, str] = {  # 글꼴 이름(소문자) → SYMBOL_TABLES의 열쇠
    "symbol": "symbol", "wingdings": "wingdings", "wingdings 2": "wingdings2", "wingdings 3": "wingdings3", "webdings": "webdings",
}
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
_CHECK_MARKS = frozenset("□☐☑☒⊠✓✔✅✗✘❌")  # 글머리표로 쓴 고르는 칸 · 표시 — ■ ○ ● ▪ ▶는 모양뿐인 글머리표로 더 흔해 넣지 않는다

# --- 첨자 ---

SUPERSCRIPTS: Mapping[str, str] = dict(zip("0123456789+-−=()abcdefghijklmnoprstuvwxyz", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁻⁼⁽⁾ᵃᵇᶜᵈᵉᶠᵍʰⁱʲᵏˡᵐⁿᵒᵖʳˢᵗᵘᵛʷˣʸᶻ", strict=True))
SUBSCRIPTS: Mapping[str, str] = dict(zip("0123456789+-−=()aehijklmnoprstuvx", "₀₁₂₃₄₅₆₇₈₉₊₋₋₌₍₎ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓ", strict=True))
_RAISED_ALREADY = frozenset("°˚′″'\"*†‡§®©™, ")  # 위로 올린 모양이거나 올려도 뜻이 같은 글자 — 첨자로 바꾸지 않아도 잃는 것이 없다
_ORDINAL_RE = re.compile(r"st|nd|rd|th", re.IGNORECASE)
_TIGHT_RE = re.compile(r"[\w.,%:]+")  # ^ · _ 뒤에 괄호 없이 붙여도 어디까지가 첨자인지 보이는 글
# 견줄 때 첨자를 드러내는 표시 — NFKC는 10⁶을 106으로 만들어, 그대로 견주면 첨자를 잃어도 같은 글이 된다
_SCRIPT_MARKS = str.maketrans({char: f"{mark}{plain}" for mark, table in (("^", SUPERSCRIPTS), ("_", SUBSCRIPTS)) for plain, char in table.items()})

# --- 글자 다듬기 ---

_SPACE_RE = re.compile(r"\s+")
_INVISIBLE_CODES = (  # 제어 글자 · 소프트 하이픈 · 폭 없는 공백과 방향 표시 · BOM · 이모지 모양 고르개
    *range(0x00, 0x09), *range(0x0E, 0x1C), *range(0x7F, 0x85), *range(0x86, 0xA0), 0xAD, 0x180E, *range(0x200B, 0x2010), *range(0x202A, 0x202F),
    *range(0x2060, 0x2070), 0xFE0E, 0xFE0F, 0xFEFF,
)
_INVISIBLE = dict.fromkeys(_INVISIBLE_CODES)
_PRIVATE_RE = re.compile(f"[{chr(0xE000)}-{chr(0xF8FF)}]")  # 사설 영역 — 기호 글꼴의 글자
_HANGUL_RE = re.compile(r"[가-힣ㄱ-ㆎ]")
_LATIN_RE = re.compile(r"[A-Za-z]")
DOC_NO_LINE_RE = re.compile(r"\s*[A-Z]{2,}(?:-[A-Z0-9]{1,8})*-\d{1,6}\b")
MAX_REFERENCE_WORDS = 8  # 문서 번호 뒤 낱말이 이만큼까지면 참조 줄("SOP-QA-0004 Preventive Maintenance") — 두 언어가 같이 쓴다
_DASHES = {**dict.fromkeys((0x2010, 0x2011, 0x2012, 0x2013, 0x2014, 0x2015, 0x2212, 0xFE63, 0xFF0D), "-"), **dict.fromkeys((0x223C, 0x301C, 0xFF5E), "~")}


def clean_text(text: str) -> str:
    """빈칸은 하나로, 보이지 않는 글자는 빼고, 풀어 쓴 한글(맥에서 온 글)은 모아 쓴다 — 뜻이 같은 글로만 바꾼다."""
    return unicodedata.normalize("NFC", _SPACE_RE.sub(" ", text).translate(_INVISIBLE)).translate(_SWAPS)


def squash_text(text: str) -> str:
    """누락 대조가 견주는 꼴 — 빈칸만 빼고 부호 · 기호 · 첨자까지 모두 견준다("-20"의 줄표나 10⁶의 위 첨자가 빠지면 다른 글이다). 전각 · 줄표 모양은 같은 것으로 본다."""
    return "".join(unicodedata.normalize("NFKC", clean_text(text).translate(_SCRIPT_MARKS)).translate(_DASHES).split())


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


def map_symbols(text: str, font: str) -> tuple[str, list[str]]:
    """기호 글꼴 글자를 유니코드로 — (글, 못 바꾼 글자의 "글꼴 U+코드"). 사설 영역 글자는 글꼴 이름을 잃었어도 본다."""
    if not font and _PRIVATE_RE.search(text) is None:
        return text, []
    table = SYMBOL_TABLES.get(font)
    out: list[str] = []
    unknown: list[str] = []
    for char in text:
        code = ord(char)
        if char.isspace() or not (_PRIVATE_RE.match(char) or (table is not None and code <= 0xFF)):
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


def read_run_text(run: Run, before: str = "", after: str = "") -> tuple[str, list[Finding]]:
    """run 하나가 화면에 보일 글 — 기호 글꼴 · 첨자를 유니코드로 바꾼 것과 바꾸지 못한 까닭. before · after는 앞뒤 글(첨자의 뜻을 가린다)."""
    text, unknown = map_symbols(run.text, run.font)
    findings = [Finding("symbol_unknown", name) for name in unknown]
    text = clean_text(text)
    if run.vert:
        text, is_mapped = map_script(text, run.vert, before, after)
        if not is_mapped:
            findings.append(Finding("script_plain", text.strip()))
    return text, findings


def read_node_text(node: Node, *, is_live: bool = False) -> str:
    """노드 안의 모든 글을 한 줄로 — 판정과 머리 칸에 쓴다. 첨자 · 기호는 화면에 보일 글자로, 숨긴 글은 빼고, is_live면 취소선 글도 뺀다. 자동 번호는 없다."""
    if isinstance(node, Table):
        return " ".join(text for row in node.rows for cell in row.cells for child in cell.nodes if (text := read_node_text(child, is_live=is_live)))
    out: list[str] = []
    for index, item in enumerate(node.runs):
        if isinstance(item, Run):
            if not (item.hidden or is_live and item.strike):
                before = "".join(out[-3:]) if item.vert else ""
                out.append(read_run_text(item, before, _find_next_text(node.runs, index) if item.vert else "")[0])
        elif isinstance(item, TextBox):
            out.extend(f" {read_node_text(child, is_live=is_live)} " for child in item.nodes)
        elif isinstance(item, DrawingRef):
            out.extend(f" {read_node_text(child, is_live=is_live)} " for shape in item.drawing.shapes for child in shape.nodes)
        else:
            out.append(" ")
    return clean_text("".join(out)).strip()


def read_raw(paragraph: Paragraph) -> str:
    """W1이 다른 길로 모은 글(raw_texts)의 그 문단과 같은 글 — 글상자 · 각주는 저마다의 문단이라 여기 없다."""
    out: list[str] = []
    for item in paragraph.runs:
        if isinstance(item, Run):
            out.append("" if item.hidden else item.text)
        elif isinstance(item, Break):
            out.append(" ")
        elif isinstance(item, Placeholder):
            out.append(item.text.replace("/", "", 1) if item.kind == "f" else item.text)  # 분수의 원래 글에는 가름 줄이 없다 — 12가 1/2이다
    return "".join(out)


def keeps_bullet(label: str) -> bool:
    """글로 남길 글머리표인가 — "□ 확인"의 □는 사람이 표시하는 칸이라 "-"로 바꾸면 뜻이 사라진다. 글자("주")를 글머리표로 쓴 것도 남긴다."""
    return any(char in _CHECK_MARKS or char.isalnum() for char in label)


def read_number_label(paragraph: Paragraph) -> str:
    """Word가 문단 앞에 찍던 자동 번호 — 모양뿐인 글머리표는 번호가 아니라 ""."""
    number = paragraph.number
    return number.label.strip() if number is not None and (number.fmt != "bullet" or keeps_bullet(number.label)) else ""


def iter_paragraphs(nodes: Sequence[Node]) -> Iterator[Paragraph]:
    """표 칸 · 글상자 · 도형 안까지 문서 차례로 모든 문단 — 안에 든 것이 그것을 품은 문단보다 먼저다(raw_texts의 차례)."""
    for node in nodes:
        if isinstance(node, Table):
            for row in node.rows:
                for cell in row.cells:
                    yield from iter_paragraphs(cell.nodes)
            continue
        for item in node.runs:
            if isinstance(item, TextBox):
                yield from iter_paragraphs(item.nodes)
            elif isinstance(item, DrawingRef):
                for shape in item.drawing.shapes:
                    yield from iter_paragraphs(shape.nodes)
        yield node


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
        # sha256 → 사전에 없는 아이콘의 임시 열쇠. 사전의 열쇠와 겹치면 한 원문에서 두 아이콘이 같은 표시가 되어, 하나를 바꿀 때 아는 것까지 바뀐다
        self.icon_keys = _name_hashes(hashes, "w-", 12, reserved=icons.values())

    def read_parts(self, paragraph: Paragraph) -> list[Part]:
        lines: list[Part] = [Part("line")]
        asides: list[Part] = []  # 글 가운데 떠 있는 것 — 문장을 끊지 않게 문단 뒤에 놓는다
        runs = paragraph.runs
        for index, item in enumerate(runs):
            if isinstance(item, Run):
                if item.hidden:
                    continue
                for number, text in enumerate(item.text.split("\n")):
                    if number:
                        lines.append(Part("line"))
                    self._add_run(lines[-1], replace(item, text=text), _find_next_text(runs, index))
            elif isinstance(item, Break):
                lines.append(Part("line"))
            elif isinstance(item, NoteRef):
                self._add_note(lines[-1], item)
            elif isinstance(item, Placeholder):
                self._add_placeholder(lines[-1], item)
            elif isinstance(item, ImageRef):
                piece, findings = self.read_object(item)
                lines[-1].pieces.append(piece)
                lines[-1].findings.extend(findings)
            elif isinstance(item, DrawingRef):
                if asides and asides[-1].kind == "drawing":
                    asides[-1].drawings.append(item.drawing)  # 낱개로 띄운 도형들은 한 그림이다
                else:
                    asides.append(Part("drawing", drawings=[item.drawing]))
            elif isinstance(item, TextBox):
                asides.append(Part("box", nodes=item.nodes))
            elif isinstance(item, UnknownGraphic):
                asides.append(Part("lost", findings=[Finding("graphic_lost", item.kind)]))
        return [part for line in lines for part in _split_images(line)] + asides

    def read_object(self, ref: ImageRef, *, is_figure: bool = False) -> tuple[Piece, list[Finding]]:
        """그림 자리 하나 → 아이콘이나 그림 조각. is_figure면(도형 묶음 속 사진) 크기가 아이콘만 해도 그림이다."""
        image = self._images.get(ref.part or "")
        if image is None or image.kind not in READABLE_IMAGES or not image.data:
            return Piece("image"), [Finding("image_unusable", image.kind if image is not None else "linked")]
        findings = [*([Finding("image_cropped")] if ref.is_cropped else []), *([Finding("image_turned")] if ref.is_turned else [])]
        if not is_figure and ref.cx is not None and ref.cy is not None and ref.cx < ICON_MAX_EMU and ref.cy < ICON_MAX_EMU:
            return Piece("icon", key=self._icons.get(image.sha256) or self.icon_keys[image.sha256]), findings
        return Piece("image", key=self.asset_ids[image.sha256], width=ref.cx or 0), findings

    def read_note(self, ref: NoteRef) -> tuple[list[Piece], list[Finding]]:
        """각주 하나의 글 한 줄 — 그림은 그 자리에, 안의 표는 칸을 " | "로 이은 글로."""
        note = self._notes.get((ref.kind, ref.note_id))
        pieces: list[Piece] = []
        findings: list[Finding] = []
        for node in note.nodes if note is not None else ():
            if isinstance(node, Table):
                text = " / ".join(" | ".join(filter(None, (" ".join(map(read_node_text, cell.nodes)).strip() for cell in row.cells))) for row in node.rows)
                pieces.extend([Piece("text", text), Piece("text", " ")])
                findings.extend([Finding("table_reshaped", text), *find_flattened([node])])
                continue
            if label := read_number_label(node):
                pieces.append(Piece("text", f"{label} "))
            for part in self.read_parts(replace(node, runs=tuple(run for run in node.runs if not isinstance(run, NoteRef)))):
                findings.extend(part.findings)
                inner = [*part.nodes, *(child for drawing in part.drawings for shape in drawing.shapes for child in shape.nodes)]
                texts = [Piece("text", f"{read_node_text(child)} ") for child in inner]
                if part.kind in ("box", "drawing"):
                    findings.extend([Finding("textbox_placed" if part.kind == "box" else "graphic_lost", read_plain(texts).strip()), *find_flattened(inner)])
                pieces.extend([*part.pieces, *texts, *([] if part.pieces or texts else [Piece("image")]), Piece("text", " ")])
        return tidy_pieces(pieces), findings

    def read_shown(self, paragraph: Paragraph) -> str:
        """누락 대조가 원문에서 찾을 글 — 자동 번호를 앞에 붙이고, 첨자 · 기호를 바꾼 글. 각주는 빼고 따로 견준다. 바꿀 것이 없으면 run의 글 그대로다(읽는 길을 하나라도 덜 거치게)."""
        text = read_raw(paragraph)
        if any(_is_rewritten(item) for item in paragraph.runs):
            bare = replace(paragraph, runs=tuple(item for item in paragraph.runs if not isinstance(item, NoteRef)))
            text = " ".join(read_plain(part.pieces) for part in self.read_parts(bare) if part.kind == "line")
        label = read_number_label(paragraph)
        return f"{label}{'.' if label.isdigit() else ''} {text}".strip()  # "1 밸브"의 1이 글의 수가 아니라 번호였음을 점으로 남긴다

    def count_objects(self, nodes: Sequence[Node]) -> tuple[Counter[str], list[str]]:
        """본문에 놓인 그림 · 아이콘(원문에 적을 이름마다의 수, 쓰지 못하는 그림과 그래픽은 "")과 각주 글(그 안의 그림은 OBJECT_MARK) — 누락 대조가 원문과 견준다."""
        objects: Counter[str] = Counter()
        notes: list[str] = []
        for paragraph in iter_paragraphs(nodes):
            for item in paragraph.runs:
                if isinstance(item, ImageRef):
                    objects[self.read_object(item)[0].key] += 1
                elif isinstance(item, DrawingRef):
                    objects.update(self.read_object(ImageRef(shape.part), is_figure=True)[0].key for shape in item.drawing.shapes if shape.geom == "pic")
                elif isinstance(item, UnknownGraphic):
                    objects[""] += 1
                elif isinstance(item, NoteRef):
                    note = self._notes.get((item.kind, item.note_id))
                    objects.update(self.count_objects(note.nodes)[0] if note is not None else {})  # 각주 안의 표 · 글상자에 든 그림까지 나무에서 센다
                    pieces, _ = self.read_note(item)
                    notes.append("".join(piece.text if piece.kind == "text" else OBJECT_MARK for piece in pieces))
        return objects, [note for note in notes if note.strip(f"{OBJECT_MARK} ")]

    def _add_run(self, line: Part, run: Run, following: str) -> None:
        if _is_blank_line(run):
            line.pieces.append(Piece("text", BLANK_LINE))
            return
        text, findings = read_run_text(run, read_plain(line.pieces) if run.vert else "", following)
        line.findings.extend(findings)
        if text:
            href = run.href or ""
            if href and not href.startswith("#") and not href.lower().startswith(LINK_PREFIXES):  # 공유 폴더 주소 따위는 사람이 글로 적는다
                line.findings.append(Finding("link_lost", href))
                href = ""
            line.pieces.append(Piece("text", text, bold=run.bold, italic=run.italic, strike=run.strike, href=href, shows_number=run.shows_number))

    def _add_note(self, line: Part, ref: NoteRef) -> None:
        pieces, findings = self.read_note(ref)
        line.findings.extend(findings)
        if pieces:
            is_first = not any(piece.kind != "text" or piece.text.strip() for piece in line.pieces)
            line.inserted.append(read_plain(pieces))
            line.pieces.extend([Piece("text", "(" if is_first else " ("), *pieces, Piece("text", ") " if is_first else ")")])

    def _add_placeholder(self, line: Part, item: Placeholder) -> None:
        text = clean_text(item.text).strip()
        is_simple = item.kind == "f" and re.fullmatch(r"[\w.%]+/[\w.%]+", text) is not None  # 1/2처럼 그대로 적어도 뜻이 같은 분수
        line.pieces.append(Piece("text", text if is_simple else f"〔{text or item.kind}〕"))
        line.findings.append(Finding("equation_plain" if item.source == "math" else "field_empty", text or item.kind))


def find_flattened(nodes: Sequence[Node]) -> list[Finding]:
    """서식 없는 글로 펴는 덩이(도형 안 글 · 각주 안의 표)가 잃는 것 — 지운 글은 살아 있는 글로 읽히고, 링크는 주소가 사라진다."""
    runs = [run for paragraph in iter_paragraphs(nodes) for run in paragraph.runs if isinstance(run, Run) and not run.hidden]
    struck = [Finding("strike_lost", text) for run in runs if run.strike and (text := run.text.strip())]
    links = {run.href: run.text.strip() for run in reversed(runs) if run.href}  # 주소마다 처음 나온 글
    return [*struck, *(Finding("link_plain", text) if href.startswith("#") else Finding("link_lost", href) for href, text in reversed(links.items()))]


def _is_blank_line(run: Run) -> bool:
    """밑줄 친 빈칸 — 손으로 적는 자리."""
    return run.underline and not run.text.strip() and (len(run.text) > 1 or "\t" in run.text)


def _is_rewritten(item: Inline) -> bool:
    """화면 글이 run의 글자와 달라지는 조각인가."""
    if isinstance(item, Run):
        return not item.hidden and (bool(item.vert or item.font) or _is_blank_line(item) or _PRIVATE_RE.search(item.text) is not None)
    return isinstance(item, Placeholder)


def _name_hashes(hashes: Sequence[str], prefix: str, length: int, *, reserved: Iterable[str] = ()) -> dict[str, str]:
    """sha256마다 짧은 이름 — 앞 글자가 겹치면(일부러 맞춘 파일 · 이미 쓰는 이름 reserved) 뒤쪽 글자를 쓴다."""
    names: dict[str, str] = {}
    taken = set(reserved)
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
_LINE_START_RE = re.compile(r"(?:#{1,6}|[-+*])(?=\s|$)|>|:::|~{3}|[=-]+$")  # ~~~ — 글자 ~ 뒤에 취소선이 오면 울타리가 되어 문서 끝까지 코드로 읽힌다
_NUMBER_START_RE = re.compile(r"(\d{1,9})(?=[.)](?:\s|$))")
_PUNCTUATION_RE = re.compile(r"[!-/:-@\[-\x60{-~]")


def find_escapes(text: str) -> list[int]:
    """역슬래시를 달 자리 — 줄 전체에서 찾는다. 서식 조각마다 보면 조각 사이에 걸친 "](" 같은 꼴을 놓친다."""
    return [found.start() for found in _SPECIAL_RE.finditer(text)]


def escape_all(text: str) -> str:
    """ASCII 문장부호를 모두 — 골라 단 이스케이프가 듣지 않은 블록의 마지막 길."""
    return _PUNCTUATION_RE.sub(lambda found: "\\" + found.group(), text)


def escape_line_start(text: str) -> str:
    """줄 머리에서 제목 · 목록 · 인용 · 상자 · 울타리로 읽힐 글."""
    if _LINE_START_RE.match(text):
        return "\\" + text
    return _NUMBER_START_RE.sub(r"\1\\", text, count=1) if _NUMBER_START_RE.match(text) else text
