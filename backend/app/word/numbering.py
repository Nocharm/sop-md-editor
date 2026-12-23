"""스타일 · 목록 정의 · 자동 번호 — Word가 보여 주는 번호 글자를 문서 순서로 센다.

출처: sop-archivist backend/app/sop/extract/docx_reader.py의 _load_styles · _load_numbering · _Numbering · _read_para_style 등 (2026-12-22 복사 후 수정).
추가: 글자 스타일(w:type="character")의 글자 서식 요소를 들고 있다(reader가 run 서식을 풀 때), 번호를 ListNumber로 풀어 준다.
"""

import re
import zipfile
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from xml.etree.ElementTree import Element

from app.word import ooxml as x
from app.word.package import Relationship, find_targets, parse_xml, read_entry
from app.word.text import SYMBOL_FONTS, map_symbols
from app.word.types import MAX_STYLE_NAME_CHARS, ListNumber, WordLimits

MAX_NUMBER_LEVELS = 9  # Word 목록 수준 수(ilvl 0~8)
PLAIN_BULLET = "•"
MAX_NUMBER_START = 32767  # 번호 시작 값 상한(Word와 같다) — 조작한 큰 값이 글자 번호를 끝없이 늘리지 못하게
MAX_LETTER_REPEAT = 8  # "aa…" 되풀이 상한(8이면 208번째까지) — 넘으면 숫자로 쓴다
MAX_LEVEL_TEXT_CHARS = 255  # lvlText 길이 상한(Word가 받는 길이) — 문단마다 되풀이되는 글이라 넘는 것은 자른다
MAX_ROMAN = 3999
_ROMAN_PARTS = (
    (1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"), (50, "l"), (40, "xl"),
    (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i"),
)
_GANADA = "가나다라마바사아자차카타파하"
_CHOSUNG = "ㄱㄴㄷㄹㅁㅂㅅㅇㅈㅊㅋㅌㅍㅎ"
_KOREAN_DIGITS = "일이삼사오육칠팔구"
_KOREAN_UNITS = ((1000, "천"), (100, "백"), (10, "십"))
_CHECKED_BOXES = {("wingdings", 0xFE), ("wingdings2", 0x52)}  # ☑ — 글에서는 인쇄할 수 있는 ■로 쓰지만, 글머리표의 ■는 뜻 없는 네모와 가를 수 없다
MAX_STYLE_LAYERS = 10  # 글자 스타일이 이어받는 단 수 — 조작한 긴 사슬이 run마다 되풀이되지 않게
_HEADING_STYLE_RE = re.compile(r"(?:heading|제목)\s*([1-9])")
_LEVEL_REF_RE = re.compile(r"%([1-9])")  # lvlText 안의 수준 자리("%1.%2")
_CLAUSE_TEXT_RE = re.compile(r"%\d(?:\.%\d)*\.?")
_CLAUSE_DEEP_RE = re.compile(r"%\d(?:\.%\d)+\.?")
_TOC_STYLE_RE = re.compile(r"toc \d")  # Word 목차 스타일 이름(소문자로 견준다)
_INVISIBLE_CHARS = "\u200b\u200c\u200d\u2060\ufeff"  # ZWSP · ZWNJ · ZWJ · WORD JOINER · BOM


def has_visible_char(text: str) -> bool:
    """공백 · 보이지 않는 글자 말고 보이는 글자가 하나라도 있는가."""
    return any(not (ch.isspace() or ch in _INVISIBLE_CHARS) for ch in text)


@dataclass(frozen=True)
class NumRef:
    """numPr 하나 — 적지 않은 값은 None(문단이면 스타일을, 스타일이면 상위 스타일을 따른다)."""

    num_id: str | None
    level: int | None


@dataclass(frozen=True)
class Style:
    style_id: str
    kind: str  # w:type — paragraph | character | table | numbering
    name: str
    based_on: str | None
    outline_level: int | None
    num_ref: NumRef | None
    rpr: Element | None  # 글자 스타일의 글자 서식(w:rPr) — reader가 풀어 쓴다
    indent: Element | None  # 문단 들여쓰기(w:ind) — read_list_layout이 목록 수준의 것과 견준다
    page_break: Element | None  # 앞에서 쪽을 넘긴다(w:pageBreakBefore) — starts_new_page가 본다


@dataclass(frozen=True)
class ParaNumber:
    """문단에 걸린 자동 번호 — level이 None이면 스타일로 걸린 번호라 목록 정의의 pStyle과 스타일의 ilvl로 수준을 찾는다."""

    num_id: str
    level: int | None
    style_ids: tuple[str, ...]  # 문단 스타일이 맨 앞, 이어서 basedOn 조상
    style_level: int | None = None  # 스타일 조상 가운데 가장 가까운 것이 적은 ilvl


@dataclass(frozen=True)
class ParaStyle:
    run_props: tuple[Element, ...]  # 문단 스타일 사슬의 글자 서식(w:rPr) — 먼저 부모, 마지막이 자기 스타일. 이 문단의 모든 run의 바탕이다
    heading_level: int | None
    number: ParaNumber | None
    is_caption: bool
    is_toc: bool
    name: str  # 스타일 이름(적힌 대소문자 그대로, MAX_STYLE_NAME_CHARS까지) — 스타일이 걸리지 않은 문단은 ""


@dataclass(frozen=True)
class NumLevel:
    start: int
    fmt: str  # numFmt(decimal · lowerLetter · bullet …)
    text: str  # lvlText — "%1.%2"처럼 수준 자리를 담는다
    suffix: str  # 번호와 글 사이에 넣을 글자(탭 · 공백은 공백 하나, nothing이면 없음)
    style_id: str | None  # 이 수준에 묶인 문단 스타일(제목 스타일 번호)
    restart_after: int | None = None  # w:lvlRestart — 이 번호(1부터 센 수준)의 문단이 올 때만 다시 센다, 0이면 다시 세지 않는다. None이면 위 수준 어느 것이든
    is_legal: bool = False  # w:isLgl — 윗수준 번호도 모두 숫자(1 · 2 · 3)로 보인다
    indent: Element | None = None  # 이 수준의 문단 들여쓰기(w:pPr/w:ind)
    rpr: Element | None = None  # 번호 글자의 서식(w:rPr)
    has_tab: bool = True  # 번호 뒤가 탭이다(w:suff를 적지 않아도) — 보기용 사본만 쓴다


@dataclass(frozen=True)
class NumInstance:
    """w:num 하나 — 카운터는 abstract_id마다 하나라 같은 정의를 쓰는 목록은 번호가 이어진다."""

    abstract_id: str
    levels: dict[int, NumLevel]
    restarts: dict[int, int]  # 수준 → 이 목록이 처음 쓰일 때 다시 시작할 값(startOverride)


class Numbering:
    """자동 번호 계산 — 문서 순서로 문단마다 describe를 불러 Word가 보여 주는 번호를 얻는다."""

    def __init__(self, instances: dict[str, NumInstance]) -> None:
        self._instances = instances
        self._counters: dict[str, dict[int, int]] = {}
        self._restarted: set[tuple[str, int]] = set()

    def find_level(self, number: ParaNumber) -> tuple[NumInstance | None, int, NumLevel | None]:
        """번호가 걸린 목록 · 수준과 그 정의(못 찾으면 None) — 세지 않는다."""
        instance = self._instances.get(number.num_id)
        level = number.level if number.level is not None else (_pick_style_level(instance, number) if instance else 0)
        return instance, level, instance.levels.get(level) if instance is not None else None

    def describe(self, number: ParaNumber) -> ListNumber:
        """번호 문단마다 한 번만 부른다(부를 때마다 카운터가 나아간다)."""
        instance, level, spec = self.find_level(number)
        if instance is None or spec is None:
            return ListNumber("", "", level, "", False, False, False, is_resolved=False)
        label = self._take_label(instance, spec, level, number.num_id)
        refs = [int(n) - 1 for n in _LEVEL_REF_RE.findall(spec.text)]
        is_clause_text = _CLAUSE_TEXT_RE.fullmatch(spec.text) is not None and all(
            spec.is_legal or instance.levels[r].fmt in ("decimal", "decimalZero") for r in refs if r in instance.levels
        )
        has_clause_below = any(
            key > level and _CLAUSE_DEEP_RE.fullmatch(other.text) is not None for key, other in instance.levels.items()
        )
        return ListNumber(
            label=label.strip(), fmt=spec.fmt, level=level, list_id=instance.abstract_id, is_clause_text=is_clause_text,
            is_multi_level=len(refs) > 1, has_clause_below=has_clause_below,
        )

    def _take_label(self, instance: NumInstance, spec: NumLevel, level: int, num_id: str) -> str:
        """번호 글자(뒤 공백 포함, 번호가 안 보이는 수준이면 "")."""
        counters = self._counters.setdefault(instance.abstract_id, {})
        restart = instance.restarts.get(level)
        if restart is not None and (num_id, level) not in self._restarted:
            self._restarted.add((num_id, level))
            counters[level] = restart
        else:
            counters[level] = counters[level] + 1 if level in counters else spec.start
        for deeper in [key for key in counters if key > level]:
            # 위 수준이 나아가면 아래 수준은 처음부터 다시 센다 — lvlRestart가 있으면 그 수준(1부터) 이하가 올 때만, 0이면 다시 세지 않는다
            restart = instance.levels[deeper].restart_after if deeper in instance.levels else None
            if restart is None or (restart > 0 and level + 1 <= restart):
                del counters[deeper]
        if spec.rpr is not None and x.is_on(spec.rpr.find(x.W_VANISH)):
            return ""  # 번호 글자를 숨긴 목록 — 세기만 한다
        if spec.fmt == "bullet":
            label = _read_bullet(spec)
        else:
            label = _LEVEL_REF_RE.sub(
                lambda ref: _format_level(instance, counters, int(ref.group(1)) - 1, as_decimal=spec.is_legal), spec.text
            )
        return label + spec.suffix if has_visible_char(label) else ""


def _pick_style_level(instance: NumInstance, number: ParaNumber) -> int:
    """스타일로 걸린 번호의 수준 — 자기 스타일에 묶인 수준(pStyle) → 스타일이 적은 ilvl → 조상 스타일에 묶인 수준 → 0.

    조상에 묶인 수준을 먼저 잡으면 numId를 물려받은 아래 수준 스타일이 윗수준 번호를 받는다(6.1.1이 6.2로 읽히고 뒤가 밀린다).
    """
    linked = {spec.style_id: key for key, spec in sorted(instance.levels.items(), reverse=True)}
    own, ancestors = number.style_ids[:1], number.style_ids[1:]
    if own and own[0] in linked:
        return linked[own[0]]
    if number.style_level is not None:
        return number.style_level
    return next((linked[style_id] for style_id in ancestors if style_id in linked), 0)


def _format_level(instance: NumInstance, counters: dict[int, int], level: int, *, as_decimal: bool = False) -> str:
    spec = instance.levels.get(level)
    if spec is None:
        return ""
    # 아직 쓰이지 않은 위 수준은 Word처럼 시작 값으로 보이고, 보인 값은 센 것으로 남긴다 — 남기지 않으면 뒤에 오는
    # 위 수준 문단(장을 넘기는 숨긴 빈 문단)이 시작 값을 다시 받아 다음 장의 단계가 앞 장 번호로 나온다
    return format_number(counters.setdefault(level, spec.start), "decimal" if as_decimal and spec.fmt != "bullet" else spec.fmt)


def format_number(value: int, fmt: str) -> str:
    """numFmt대로 쓴 번호 — 모르는 형식(koreanLegal 등)은 숫자로 쓴다."""
    if fmt in ("none", "bullet"):
        return ""
    if value >= 1:
        if fmt in ("lowerLetter", "upperLetter") and (value - 1) // 26 < MAX_LETTER_REPEAT:
            # Word는 z 다음을 aa, bb…로 쓴다
            letters = chr(ord("a") + (value - 1) % 26) * ((value - 1) // 26 + 1)
            return letters if fmt == "lowerLetter" else letters.upper()
        if fmt in ("lowerRoman", "upperRoman") and value <= MAX_ROMAN:
            roman = _format_roman(value)
            return roman if fmt == "lowerRoman" else roman.upper()
        if fmt == "ganada":
            return _GANADA[(value - 1) % len(_GANADA)]
        if fmt == "chosung":
            return _CHOSUNG[(value - 1) % len(_CHOSUNG)]
        if fmt == "koreanCounting" and value < 10_000:
            return _format_korean(value)
        if fmt == "decimalEnclosedCircle" and value <= 20:
            return chr(ord("①") + value - 1)
    if fmt == "decimalZero":
        return f"{value:02d}"
    return str(value)


def _format_roman(value: int) -> str:
    pieces = []
    for amount, letters in _ROMAN_PARTS:
        count, value = divmod(value, amount)
        pieces.append(letters * count)
    return "".join(pieces)


def _format_korean(value: int) -> str:
    """일 · 십 · 십일 · 이십 · 백삼."""
    pieces = []
    for unit, name in _KOREAN_UNITS:
        count, value = divmod(value, unit)
        pieces.append(f"{_KOREAN_DIGITS[count - 1] if count > 1 else ''}{name}" if count else "")
    return "".join([*pieces, _KOREAN_DIGITS[value - 1] if value else ""])


def _read_bullet(level: NumLevel) -> str:
    """글머리표 글자 — 기호 글꼴의 글자는 같은 모양의 유니코드로(Wingdings의 네모와 체크는 뜻이 있다). 모양을 모르거나 그림 글머리표면 "•"."""
    text, font = level.text.strip(), read_symbol_font(level.rpr) or ""
    if len(text) == 1 and (font, ord(text) & 0xFF) in _CHECKED_BOXES:
        return "☑"
    shown, unknown = map_symbols(text, font)
    if unknown or not has_visible_char(shown):
        return PLAIN_BULLET
    return "○" if shown == "o" else shown  # Courier New의 o는 글자가 아니라 동그라미로 쓴 것이다


# --- 스타일 · 목록 정의 읽기 ---


def load_styles(archive: zipfile.ZipFile, relationships: Iterable[Relationship], limits: WordLimits) -> dict[str, Style]:
    """styleId → 스타일. 스타일 부분이 없으면 빈 사전(제목은 직접 지정한 개요 수준으로만 알아본다)."""
    styles: dict[str, Style] = {}
    for name in find_targets(relationships, "styles")[:1]:
        content = read_entry(archive, name, limits.max_xml_part_bytes)
        if content is None:
            continue
        for element in parse_xml(content, limits).findall(x.W_STYLE):
            style_id = element.get(x.W_STYLE_ID)
            if style_id is None:
                continue
            name_element, based_on, p_pr = element.find(x.W_NAME), element.find(x.W_BASED_ON), element.find(x.W_PPR)
            styles[style_id] = Style(
                style_id=style_id,
                kind=element.get(x.W_TYPE, "paragraph"),  # w:type을 안 적으면 문단 스타일
                name=name_element.get(x.W_VAL, "") if name_element is not None else "",
                based_on=based_on.get(x.W_VAL) if based_on is not None else None,
                outline_level=read_outline_level(p_pr),
                num_ref=read_num_ref(p_pr),
                rpr=element.find(x.W_RPR),
                indent=p_pr.find(x.W_IND) if p_pr is not None else None,
                page_break=p_pr.find(x.W_PAGE_BREAK_BEFORE) if p_pr is not None else None,
            )
    return styles


def load_numbering(
    archive: zipfile.ZipFile, relationships: Iterable[Relationship], styles: dict[str, Style], limits: WordLimits
) -> Numbering:
    """numbering.xml → numId마다 목록 정의. 번호 부분이 없으면 빈 정의(번호 문단은 못 푼 번호로 표시된다)."""
    instances: dict[str, NumInstance] = {}
    for name in find_targets(relationships, "numbering")[:1]:
        content = read_entry(archive, name, limits.max_xml_part_bytes)
        if content is None:
            continue
        root = parse_xml(content, limits)
        abstracts = {element.get(x.W_ABSTRACT_NUM_ID, ""): element for element in root.findall(x.W_ABSTRACT_NUM)}
        nums = root.findall(x.W_NUM)
        nums_by_id = {num.get(x.W_NUM_ID_ATTR, ""): num for num in nums}
        for num in nums:
            abstract_id = _read_abstract_id(num)
            abstract = abstracts.get(abstract_id)
            link = abstract.find(x.W_NUM_STYLE_LINK) if abstract is not None else None
            if link is not None:
                # 목록 스타일을 따르는 정의 — 수준은 그 스타일이 가리키는 목록 정의에 있다
                style = styles.get(link.get(x.W_VAL, ""))
                linked_id = style.num_ref.num_id if style is not None and style.num_ref is not None else None
                linked_num = nums_by_id.get(linked_id) if linked_id is not None else None
                abstract_id = _read_abstract_id(linked_num) if linked_num is not None else abstract_id
                abstract = abstracts.get(abstract_id)
            if abstract is None:
                continue
            levels = {
                level: _read_level(element)
                for element in abstract.findall(x.W_LVL)
                if (level := _read_level_index(element)) is not None
            }
            restarts: dict[int, int] = {}
            for override in num.findall(x.W_LVL_OVERRIDE):
                level = _read_level_index(override)
                if level is None:
                    continue
                redefined = override.find(x.W_LVL)
                if redefined is not None:
                    levels[level] = _read_level(redefined)  # 모양만 바꾼다 — 다시 시작은 startOverride가 있을 때만
                start = override.find(x.W_START_OVERRIDE)
                if start is not None:
                    restarts[level] = _read_number_start(start)
            instances[num.get(x.W_NUM_ID_ATTR, "")] = NumInstance(abstract_id, levels, restarts)
    return Numbering(instances)


def _read_abstract_id(num: Element) -> str:
    element = num.find(x.W_ABSTRACT_NUM_ID)
    return element.get(x.W_VAL, "") if element is not None else ""


def _read_level_index(element: Element) -> int | None:
    value = element.get(x.W_ILVL, "")
    return int(value) if x.is_digits(value, 3) and int(value) < MAX_NUMBER_LEVELS else None


def _read_level(level: Element) -> NumLevel:
    fmt, text, suffix, style = (
        level.find(x.W_NUM_FMT), level.find(x.W_LVL_TEXT), level.find(x.W_SUFF), level.find(x.W_PSTYLE),
    )
    restart, p_pr = level.find(x.W_LVL_RESTART), level.find(x.W_PPR)
    restart_value = restart.get(x.W_VAL, "") if restart is not None else ""
    return NumLevel(
        start=_read_number_start(level.find(x.W_START)),
        # numFmt가 없으면(새 형식을 mc:AlternateContent로 감싼 경우 포함) 숫자다
        fmt=fmt.get(x.W_VAL, "decimal") if fmt is not None else "decimal",
        text=text.get(x.W_VAL, "")[:MAX_LEVEL_TEXT_CHARS] if text is not None else "",
        suffix="" if suffix is not None and suffix.get(x.W_VAL) == "nothing" else " ",
        style_id=style.get(x.W_VAL) if style is not None else None,
        restart_after=int(restart_value) if x.is_digits(restart_value, 3) else None,
        is_legal=x.is_on(level.find(x.W_IS_LGL)),
        indent=p_pr.find(x.W_IND) if p_pr is not None else None,
        rpr=level.find(x.W_RPR),
        has_tab=suffix is None or suffix.get(x.W_VAL, "tab") == "tab",
    )


def _read_number_start(element: Element | None) -> int:
    return min(x.read_int(element, 1), MAX_NUMBER_START)


def read_outline_level(p_pr: Element | None) -> int | None:
    element = p_pr.find(x.W_OUTLINE_LVL) if p_pr is not None else None
    value = element.get(x.W_VAL, "") if element is not None else ""
    return int(value) if x.is_digits(value, 3) else None


def read_num_ref(p_pr: Element | None) -> NumRef | None:
    """numPr가 있으면 그 numId · ilvl(적지 않은 쪽은 None), numPr가 없으면 None(스타일을 따른다)."""
    num_pr = p_pr.find(x.W_NUM_PR) if p_pr is not None else None
    if num_pr is None:
        return None
    num_id, level = num_pr.find(x.W_NUM_ID), num_pr.find(x.W_ILVL)
    level_value = level.get(x.W_VAL, "") if level is not None else ""
    return NumRef(
        num_id=num_id.get(x.W_VAL) if num_id is not None else None,
        level=int(level_value) if x.is_digits(level_value, 3) else None,
    )


def iter_style_chain(style_id: str | None, styles: dict[str, Style]) -> Iterator[Style]:
    """스타일과 basedOn 조상들 — 순환이 있어도 한 번씩만."""
    seen: set[str] = set()
    while style_id is not None and style_id not in seen and style_id in styles:
        seen.add(style_id)
        style = styles[style_id]
        yield style
        style_id = style.based_on


def list_format_layers(rpr: Element | None, styles: dict[str, Style]) -> list[Element]:
    """run의 글자 서식이 쌓이는 차례 — 글자 스타일의 조상부터 자기 스타일, 맨 위에 직접 준 것. 읽기와 보기용 사본이 같은 것을 본다."""
    style = rpr.find(x.W_RSTYLE) if rpr is not None else None
    chain = [item.rpr for item in iter_style_chain(style.get(x.W_VAL) if style is not None else None, styles) if item.kind == "character"]
    return [layer for layer in (*reversed(chain[:MAX_STYLE_LAYERS]), rpr) if layer is not None]


def read_symbol_font(rpr: Element | None) -> str | None:
    """글자 서식이 고른 기호 글꼴의 열쇠 — 보통 글꼴이면 "", 글꼴을 적지 않았으면 None(스타일 · 상위 값이 남는다)."""
    fonts = rpr.find(x.W_RFONTS) if rpr is not None else None
    name = (fonts.get(x.w("ascii")) or fonts.get(x.w("hAnsi")) or "").lower() if fonts is not None else ""
    return SYMBOL_FONTS.get(name, "") if name else None


def _read_style_chain(p_pr: Element | None, styles: dict[str, Style]) -> tuple[str | None, list[Style]]:
    """문단 스타일의 id(styles.xml에 없어도)와 그 스타일 · 조상들."""
    style_element = p_pr.find(x.W_PSTYLE) if p_pr is not None else None
    style_id = style_element.get(x.W_VAL) if style_element is not None else None
    return style_id, list(iter_style_chain(style_id, styles))


def read_para_style(paragraph: Element, styles: dict[str, Style]) -> ParaStyle:
    """제목 수준 · 자동 번호 · 캡션 여부 — 문단에 직접 준 값이 먼저, 없으면 스타일과 그 조상을 본다."""
    p_pr = paragraph.find(x.W_PPR)
    style_id, chain = _read_style_chain(p_pr, styles)
    # styles.xml에 없는 스타일은 styleId를 이름 삼는다(Heading1 · 제목1처럼 이름이 id에 남는 경우가 많다)
    raw_name = (chain[0].name if chain and chain[0].name else style_id or "").strip()
    name = raw_name.lower()
    heading_match = _HEADING_STYLE_RE.fullmatch(name)
    if heading_match is not None:
        heading_level: int | None = int(heading_match.group(1))
    else:
        outline = read_outline_level(p_pr)
        if outline is None:
            outline = next((style.outline_level for style in chain if style.outline_level is not None), None)
        # 개요 수준 9는 "본문"이다
        heading_level = outline + 1 if outline is not None and outline < 9 else None
    number = _read_para_number(read_num_ref(p_pr), style_id, chain)
    return ParaStyle(
        run_props=tuple(style.rpr for style in reversed(chain) if style.rpr is not None and style.kind == "paragraph"),
        heading_level=heading_level, number=number, is_caption=name == "caption",
        is_toc=_TOC_STYLE_RE.fullmatch(name) is not None, name=raw_name[:MAX_STYLE_NAME_CHARS],
    )


def _read_para_number(direct: NumRef | None, style_id: str | None, chain: list[Style]) -> ParaNumber | None:
    """문단의 자동 번호 — numId는 문단, 없으면 스타일 조상 순. numId 0은 번호 끄기다.

    문단이 numId를 직접 적으면 수준은 ilvl(없으면 0)이다. 스타일로 걸린 번호는 문단이 ilvl을 적지 않는 한 None으로 두고,
    목록 정의의 pStyle 연결과 스타일이 적은 ilvl로 찾는다(_pick_style_level) — numId는 상위 스타일에서 물려받고 자기 ilvl만
    적는 스타일이 있어 가장 가까운 스타일의 ilvl을 함께 싣는다.
    """
    style_refs = [style.num_ref for style in chain if style.num_ref is not None]
    if direct is not None and direct.num_id is not None:
        num_id, level = direct.num_id, direct.level or 0
    else:
        num_id = next((ref.num_id for ref in style_refs if ref.num_id is not None), None)
        level = direct.level if direct is not None else None
    if num_id is None or num_id == "0":
        return None
    # 문단 스타일 id는 styles.xml에 없어도 싣는다 — 목록 정의의 pStyle과는 id로 견준다
    style_ids = dict.fromkeys([style_id, *(style.style_id for style in chain)])
    style_level = next((ref.level for ref in style_refs if ref.level is not None), None)
    return ParaNumber(num_id, level, tuple(item for item in style_ids if item), style_level)


INDENT_GROUPS = tuple(  # w:ind에서 서로를 대신하는 속성들 — 위층이 하나라도 적었으면 아래층의 그 무리는 쓰이지 않는다
    tuple(map(x.w, names))
    for names in (
        ("left", "start", "leftChars", "startChars"), ("right", "end", "rightChars", "endChars"), ("hanging", "firstLine", "hangingChars", "firstLineChars"),
    )
)


@dataclass(frozen=True)
class ListLayout:
    """목록이 문단에 주던 모양 — 번호를 글로 적으면 목록과 함께 사라지므로 보기용 사본이 문단에 옮겨 적는다."""

    indent: dict[str, str]  # 들여쓰기 w:ind의 속성 — 목록이 주는 것이 없으면 빈 사전
    rpr: Element | None  # 번호 글자의 서식(w:rPr)
    has_tab: bool  # 번호와 글 사이가 탭이다 — 글이 들여쓰기 자리에서 시작한다


def read_list_layout(paragraph: Element, styles: dict[str, Style], numbering: Numbering) -> ListLayout:
    """들여쓰기의 차례는 Word와 같다: 문단에 직접 적은 것 → 번호를 스타일이 걸었으면 그 스타일까지의 것 → 목록 수준의 것."""
    p_pr = paragraph.find(x.W_PPR)
    direct = read_num_ref(p_pr)
    style_id, chain = _read_style_chain(p_pr, styles)
    number = _read_para_number(direct, style_id, chain)
    level = numbering.find_level(number)[2] if number is not None else None
    if level is None:
        return ListLayout({}, None, has_tab=False)
    layers = [p_pr.find(x.W_IND) if p_pr is not None else None]
    if direct is None or direct.num_id is None:
        owner = next(index for index, style in enumerate(chain) if style.num_ref is not None and style.num_ref.num_id is not None)
        layers.extend(style.indent for style in chain[: owner + 1])
    merged: dict[str, str] = {}
    for layer in (*layers, level.indent) if level.indent is not None else ():
        for names in INDENT_GROUPS:
            if layer is not None and not any(name in merged for name in names):
                merged.update({name: value for name in names if (value := layer.get(name)) is not None})
    return ListLayout(merged, level.rpr, level.has_tab)


def starts_new_page(paragraph: Element, styles: dict[str, Style]) -> bool:
    """문단 앞에서 쪽을 넘기는가 — 문단에 직접 적은 것이 먼저, 없으면 스타일과 그 조상(제목 1을 늘 새 쪽에서 시작하는 양식)."""
    p_pr = paragraph.find(x.W_PPR)
    own = p_pr.find(x.W_PAGE_BREAK_BEFORE) if p_pr is not None else None
    settings = (own, *(style.page_break for style in _read_style_chain(p_pr, styles)[1]))
    return x.is_on(next((found for found in settings if found is not None), None))
