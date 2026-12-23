"""누락 대조와 보고 — Word에서 다른 길로 모은 글이 쓴 원문에 모두 있는지 보고(D64), 사람이 볼 것을 한 목록으로 묶는다.

"조용히 사라지지 않는다"를 지키는 마지막 문이다. 나무 읽기 · 블록 · 쓰기의 어느 걸음이 글을 떨어뜨려도 여기서 걸리도록, 블록이 아니라 다 쓴 원문을 되읽은 글과
견준다. 같은 글이 두 번 나오면 두 번 다 있어야 한다. 일부러 버린 글은 까닭과 함께 받은 것(dropped)만 봐준다. 글뿐 아니라 Word가 찍던 자동 번호, 그림 · 아이콘의 수,
각주도 여기서 견준다 — 이 셋은 raw_texts에 없어 나무에서 얻는다. 조항 번호는 원문에 없으니(앱이 센다) 쓰는 쪽이 적지 않았다고 넘긴 번호를 글 앞에 놓고 견준다 — 앱이 센 번호가
Word의 것과 다른지는 renumbered.py가 본다.
"""

import re
from collections import Counter, defaultdict, deque
from collections.abc import Iterable, Iterator, Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import Any

from app.dialect import DocTree
from app.dialect.positions import read_visible_text
from app.word.blocks import WHY_ICON_KEY
from app.word.draft import ReportItem
from app.word.markdown import PLACE_WORDS
from app.word.text import EMPTY_TITLE, OBJECT_MARK, Finding, InlineReader, clean_text, iter_paragraphs, read_raw, shorten_text, squash_text
from app.word.types import WordTree

MUST, NOTE = "must", "note"
MAX_REPORT_CHARS = 60  # 보고 한 줄에 싣는 글자 수 — 어느 글인지 알아볼 만큼만
MAX_ITEMS_PER_CODE = 200  # 한 코드의 줄 수 — 넘는 것은 수(counts의 report.<code>)로만 안다
NEAR_UNITS = 60  # 원래 차례의 앞뒤로 먼저 찾아볼 글의 수
MAX_COVER_STEPS = 2000  # 줄바꿈으로 나뉜 글 하나를 이어 볼 때의 걸음 수(문단 하나의 줄 수보다 넉넉히) — 조작한 문서가 갈래를 끝없이 늘리지 못하게
MAX_FAR_SCANS = 2000  # 문서 전체를 다시 훑는 횟수 — 조작한 문서가 줄마다 전체를 훑게 하지 못하게(넘으면 못 찾은 것으로 보고한다)

# 보고 코드 → 무게. 화면 문구는 import.<code>(en · ko) — 코드를 더하면 문구도 같은 커밋에서
REPORT_LEVELS: Mapping[str, str] = {
    "text_lost": MUST,  # Word에 있는데 원문에 없는 글(count = 글자 수)
    "image_lost": MUST,  # Word에 있는데 원문에 없는 그림 · 아이콘(count = 수)
    "symbol_unknown": MUST,  # 뜻을 모르는 기호 — 원문에는 U+FFFD
    "strike_lost": MUST,  # 취소선을 옮기지 못한 글 — 지운 글이 살아 있는 글로 읽힌다
    "link_lost": MUST,  # 주소를 옮기지 못한 링크 — 글만 남았다
    "script_plain": MUST,  # 유니코드에 없는 첨자 — ^x · _x로 적었다
    "equation_plain": MUST,  # 수식을 글로 적었다
    "field_empty": MUST,  # 값이 저장되지 않은 Word 필드 — 〔필드 이름〕을 두었다
    "image_unusable": MUST,  # 쓸 수 없는 그림(TIFF · 바깥에 연결된 그림) — 자리만 두었다
    "image_cropped": MUST,  # Word에서 자른 그림 — 자르기 전 그림이 들어간다
    "image_turned": MUST,  # Word에서 돌리거나 뒤집은 그림 — 그 전 그림이 들어간다
    "marks_on_picture_lost": MUST,  # 사진 위에 얹은 도형 — 글만 남았다(count = 도형 수)
    "graphic_lost": MUST,  # 도형 · 차트 — 자리와 글만 남았다(흐름도로 읽히면 flow_draft, 그 밖에 자리를 못 찾은 글도 이것)
    "flow_draft": MUST,  # 도형 흐름도를 Mermaid 초안으로 바꿨다(D63)
    "flow_guessed": MUST,  # 그 흐름도에서 짐작으로 이은 선 · 자리를 고른 글의 이름(count = 짐작 수)
    "flow_loose": MUST,  # 그 흐름도에서 상자에 잇지 못한 선(count = 선 수)
    "textbox_placed": MUST,  # 글상자의 글을 그 문단 뒤에 두었다
    "clause_renumbered": MUST,  # 앱이 센 번호가 Word와 달라진 조항 — 같은 조항 아래 잇달아 달라진 것끼리 한 줄(글 = 첫 조항의 "5.3.4 → 5.3.3", 번호를 잃었으면 "5.3.4 → —", count = 조항 수)
    "clause_out_of_order": MUST,  # 차례가 맞지 않아 조항으로 받지 않은 번호
    "value_not_clause": MUST,  # 단위가 붙거나 .0으로 끝나 조항으로 받지 않은 번호
    "chapter_unsure": MUST,  # 조항인지 앞 목록의 다음 항목(값)인지 번호만으로 가를 수 없던 줄 — 원문에는 한쪽으로 골라 두었다
    "number_unresolved": MUST,  # Word의 번호 정의를 찾지 못해 번호 없이 옮긴 문단
    "title_missing": MUST,  # 제목 글이 없는 조항
    "nested_table_moved": MUST,  # 표 안의 표를 바깥 표 아래로 옮겼다
    "table_reshaped": MUST,  # 병합 · 어긋난 칸을 그대로 옮기지 못한 표
    "step_head_dropped": MUST,  # 단계 표를 풀며 버린 머리 행
    "lang_columns_opened": MUST,  # 국문 | 영문 두 열로 보고 푼 표
    "layout_guessed": MUST,  # 언어 배치의 근거가 모자란다(count = 적은 쪽 언어의 블록 수)
    "pair_check": MUST,  # 번역 짝이 없거나 확실하지 않은 블록이 든 조항 — 그 조항의 다른 짝도 틀렸을 수 있다. 번호가 밀렸을 수 있는 조항도(count = 그런 블록 수)
    "head_line_dropped": NOTE,  # 문서 머리(번호 · 제목)로 옮긴 본문 앞 줄
    "toc_dropped": NOTE,
    "header_footer_dropped": NOTE,
    "comments_dropped": NOTE,
    "hidden_dropped": NOTE,  # count = 글자 수
    "hidden_object_dropped": NOTE,  # 숨긴 글에 든 그림 · 도형 · 각주(count = 수)
    "format_dropped": NOTE,  # 밑줄 · 글자색 · 쪽 나눔
    "tracked_accepted": NOTE,
    "letter_list_plain": NOTE,  # a. · 가. 항목 — 글자를 그대로 둔 문단
    "number_restyled": NOTE,  # 값이 같은 조항과 번호 목록에서 번호의 꼴이 바뀐 곳 — Chapter 1. → 1, 1) → 5.3.1.1, WI의 A → 5.3.1.2
    "number_added": NOTE,  # Word에서 번호가 없었는데 앱이 세는 제목 — 그 단계에 번호가 하나도 없는 문서, 제 번호를 잃은 장(count = 제목 수)
    "copied_to_both": NOTE,  # Word에 하나뿐이라 두 원문에 함께 넣은 표 · 그림 · 표지(count = 블록 수)
    "reference_linked": NOTE,  # 손으로 적은 조항 번호를 그 조항으로 가는 링크로 바꾼 곳("5.3.2 참조", count = 번호 수) — 맞게 이었는지 사람이 본다
    "link_plain": NOTE,  # 갈 곳이 원문에 없어 글로 둔 문서 안 링크와 쪽 번호 참조(PAGEREF) — 앱에는 쪽이 없다(count = 링크 수)
}


@dataclass(frozen=True)
class Unit:
    """원문에 보이는 글 한 덩이 — 문단 · 제목 · 캡션, 표는 칸의 줄마다."""

    text: str
    block_id: str
    label: str = ""  # 목록 표시("3." · "-") — 화면이 찍는 것이라 text에는 없다
    is_heading: bool = False  # 제목 — "2.0"과 "2"는 여기서만 같은 번호다(목록의 "5."와 값 5.0은 다르다)
    cell: int = 0  # 표에서 몇째 칸의 줄인가


def list_units(tree: DocTree, numbers: Mapping[str, str]) -> list[Unit]:
    """되읽은 원문의 글 — 문서 차례대로. 빈 칸 · 캡션 없는 그림은 뺀다(번호가 붙은 것은 그 번호 때문에 남긴다). numbers는 표지 → 원문에 적지 않은 Word의 조항 번호로,
    Word에 보이던 대로 글 앞에 놓는다 — 단계가 된 깊은 조항은 목록 표시 대신이다."""
    units = (unit if unit.block_id not in numbers else replace(unit, text=f"{numbers[unit.block_id]} {unit.text}", label="") for unit in _iter_units(tree["blocks"], ""))
    return [unit for unit in units if unit.text.strip() or unit.label not in ("", "-")]


def _iter_units(blocks: Sequence[dict[str, Any]], label: str) -> Iterator[Unit]:
    for index, block in enumerate(blocks):
        block_id, own = block.get("id") or "", label if index == 0 else ""
        if block["t"] == "table":
            for number, cell in enumerate(cell for row in block["rows"] for cell in row["cells"]):
                for line in read_visible_text({"t": "para", "c": cell["c"]}).split("\n"):
                    yield Unit(line, block_id, cell=number)
        elif block["t"] == "list":
            for number, item in enumerate(block["items"]):
                yield from _iter_units(item["blocks"], f"{block['start'] + number}." if block["ordered"] else "-")
        elif "blocks" in block:
            yield from _iter_units(block["blocks"], own)
        elif "c" in block or "v" in block:
            yield Unit(read_visible_text(block), block_id, own, is_heading=block["t"] == "heading")


def list_word_texts(tree: WordTree, reader: InlineReader) -> list[str]:
    """원문에 있어야 하는 Word 글 — 문단마다 하나, 문서 차례대로. 나무에서만 아는 것(자동 번호 · 첨자 · 기호를 바꾼 글자)은 나무에서 읽되, 다른 길로 모은
    raw_texts에 있는데 나무에 없는 문단은 그 글 그대로 넣어 걸리게 한다."""
    waiting = Counter(map(squash_text, tree.raw_texts))
    out: list[str] = []
    for paragraph in iter_paragraphs(tree.body):
        waiting[squash_text(read_raw(paragraph))] -= 1
        if text := reader.read_shown(paragraph):
            out.append(text)
    for text in tree.raw_texts:
        if _take_spare(waiting, squash_text(text)):
            out.append(text)
    return out


def count_shown_objects(tree: DocTree) -> Counter[str]:
    """되읽은 원문의 그림 · 아이콘 — 이름마다의 수. 그림을 넣으라고 비워 둔 자리는 ""(InlineReader.count_objects와 같은 셈)."""
    counts: Counter[str] = Counter()
    waiting: list[Any] = list(tree["blocks"])
    while waiting:
        node = waiting.pop()
        kind = node.get("t")  # 목록의 항목 · 표의 줄과 칸에는 종류가 없다
        if kind in ("figure", "img", "icon"):
            counts[node["key"] if kind == "icon" else node["asset"]] += 1
        elif kind == "box" and node["kind"] == WHY_ICON_KEY:
            counts[WHY_ICON_KEY] += len(node["blocks"])  # Why 표시로 시작하던 문단들 — 표시는 상자가 대신한다
        elif kind == "text":
            counts[""] += sum(node["v"].count(f"〔{missing}〕") for _, missing in PLACE_WORDS.values())
        waiting.extend(child for name in ("blocks", "items", "rows", "cells", "c") for child in node.get(name, ()) if isinstance(child, dict))
    return counts


def merge_units(sides: Mapping[str, Sequence[Unit]], order: Mapping[str, int]) -> list[Unit]:
    """언어마다의 글을 Word 차례의 한 줄기로 — 표지는 "언어:표지"가 된다(order의 열쇠도). 한 문단 · 한 칸에 두 언어를 쓴 글이 다시 이웃해야 이어 볼 수 있다."""
    units = [(replace(unit, block_id=f"{lang}:{unit.block_id}"), lang) for lang, side in sides.items() for unit in side]
    units.sort(key=lambda item: (order.get(item[0].block_id, -1), item[0].cell, item[1] != "ko"))
    return [unit for unit, _ in units]


# --- 누락 대조 ---

# Word 글에 있던 번호 · 글머리표 — 옮기며 모양이 바뀔 수 있다. 숫자 앞의 줄표는 글머리표가 아니라 음수고, 글자 번호("가.")는 그대로 옮기므로 여기 없다
_NUMBER = r"\s*(?:(?:Chapter|제)\s*)?\(?(?:\d{1,4}(?:\.\d{1,4}){0,8}|[①-⑳])\s*(?:장(?=[\s.:]))?[.):]*\s*|\s*(?:[•·▪◦‣ㆍ･]\s*|[–—-](?!\s*\d)\s+)"
_WORD_LABEL_RE = re.compile(_NUMBER, re.IGNORECASE)
# 원문의 줄 앞에 앱이 붙였을 수 있는 것 — Word의 자동 번호에는 글자 · 부록 번호도 있다
_LABEL_RE = re.compile(rf"\s*(?:Appendix|Attachment|Annex|Step|부록|첨부|별첨|별지)\s*(?:\d{{1,3}}|[A-Z])[.):]*\s+|{_NUMBER}|\s*\(?[A-Za-z가-힣ㄱ-ㅎ]{{1,4}}[.)]\s+", re.IGNORECASE)
_WORD_START_RE = re.compile(r"(?<!\S)\S+")
FORMS = ("full", "text", "bare", "number")


def find_lost(
    raw_texts: Sequence[str],
    units: Sequence[Unit],
    *,
    dropped: Iterable[str] = (),
    inserted: Iterable[str] = (),
    rewrites: Mapping[str, str] = MappingProxyType({}),
    auto_numbered: AbstractSet[str] = frozenset(),
) -> list[tuple[str, str]]:
    """원문에 없는 Word 글 — (글, 그 앞에서 찾은 글의 블록 표지). raw_texts는 list_word_texts가 준 것.

    dropped는 까닭과 함께 버린 글, inserted는 글 가운데 끼워 넣은 각주(이것도 원문에 있어야 한다), rewrites는 옮기며 달라진 글(squash_text 꼴 → 글),
    auto_numbered는 번호가 Word에 하나뿐인데 그 번호를 한 번 더 쓴 블록이다 — 그 번호가 잃어버린 숫자 칸을 가려 주지 않게 뺀다.
    """
    pool = _UnitPool(units, auto_numbered)
    lost = [(note.replace(OBJECT_MARK, "").strip(), "") for note in inserted if squash_text(note) and not pool.take_note(note)]
    texts = [rewrites.get(squash_text(text), text) for text in raw_texts]
    keys = [squash_text(text) for text in texts]
    spare = Counter(squash_text(text) for text in dropped)
    spots: list[int | None] = [None] * len(keys)
    # 확실한 것부터 — 까닭과 함께 버린 글, 똑같은 글, 번호를 뺀 글. 뒤의 것을 먼저 물으면 버린 목차의 "준비"가 본문 제목 "1 준비"를 가져간다
    left = [index for index, key in enumerate(keys) if key and not _take_spare(spare, key)]
    for index in left:
        spots[index] = pool.take_whole(keys[index])
    left = [index for index in left if spots[index] is None]
    for index in left:
        spots[index] = pool.take_bare(keys[index], texts[index])
    left = [index for index in left if spots[index] is None]
    nears: dict[int, int] = {}  # 못 찾은 글 → 그 앞에서 찾은 글의 자리
    for take in (pool.take_label, pool.take_lines, pool.take_number, pool.take_words):  # 줄을 통째로 쓰는 글이 모두 제 줄을 가져간 뒤에야 남은 줄 속의 낱말을 본다
        waiting, left, near = deque(left), [], 0
        for index, spot in enumerate(spots):
            if waiting and waiting[0] == index:
                waiting.popleft()
                spot = spots[index] = take(keys[index], texts[index], near)
                if spot is None:
                    left.append(index)
                    nears[index] = near
            near = near if spot is None else spot
    return [*lost, *((raw_texts[index], units[nears[index]].block_id if units else "") for index in left)]


def rewrite_split_lines(texts: Iterable[str], splits: Mapping[str, str]) -> dict[str, str]:
    """한 줄에 두 언어를 쓴 글("목적 / Purpose")을 가르며 뺀 가름표를 Word 글에서도 뺀다 — squash_text 꼴 → 바꾼 글(find_lost의 rewrites).

    splits는 가른 줄 → 두 글을 빈칸으로 이은 것. 그 줄이 번호 뒤에 있거나 한 문단의 여러 줄 가운데 하나여도 찾는다.
    """
    lines: dict[str, list[str]] = defaultdict(list)  # 첫 낱말 → 가른 줄
    for line in splits:
        lines[line.split(" ", 1)[0]].append(line)
    out: dict[str, str] = {}
    for text in texts:
        clean = clean_text(text).strip()
        at, done = 0, ""
        for word in _WORD_START_RE.finditer(clean) if lines else ():
            found = next((line for line in lines.get(word.group(), ()) if word.start() >= at and clean.startswith(line, word.start())), None)
            if found is not None:
                done, at = done + clean[at : word.start()] + splits[found], word.start() + len(found)
        if at:
            out[squash_text(text)] = done + clean[at:]
    return out


def _take_spare(spare: Counter[str], key: str) -> bool:
    if spare[key] <= 0:
        return False
    spare[key] -= 1
    return True


def _split_label(text: str, pattern: re.Pattern[str] = _LABEL_RE) -> tuple[str, str]:
    """(앞에 달린 번호 · 글머리표, 나머지)."""
    found = pattern.match(text)
    return (text[: found.end()], text[found.end() :]) if found else ("", text)


def _read_number(label: str) -> str:
    """번호를 견주는 꼴 — 수뿐인 번호는 마디로("①"과 "1.", "제2장"과 "2"는 같고 "2.0"과 "2"는 다르다), 낱말이나 글자가 든 번호("Appendix 1." · "가.")는 그대로.
    글머리표는 번호가 아니라 ""."""
    key = squash_text(label)
    return ".".join(re.findall(r"\d+", key)) if _WORD_LABEL_RE.fullmatch(label) else key if re.search(r"\w", key) else ""


def _drop_zero(digits: str) -> str:
    """장마다 .0을 붙이는 문서의 "2.0" → "2"."""
    return re.sub(r"(?:\.0+)+$", "", digits)


class _UnitPool:
    """아직 짝을 찾지 못한 원문 글 — 한 번 쓴 글은 다시 쓰지 않는다(같은 글이 둘이면 둘 다 있어야 한다)."""

    def __init__(self, units: Sequence[Unit], auto_numbered: AbstractSet[str]) -> None:
        self.units = units
        self.auto_numbered = auto_numbered
        self.texts = [(unit.text,) for unit in units]  # 줄마다 견줄 글 — 각주를 뺀 줄은 그 자리에 빈칸이 있던 꼴과 없던 꼴 둘
        self.rest = [""] * len(units)  # 아직 쓰지 않은 글 — 다 쓰면 ""
        self.where: dict[tuple[str, str], deque[int]] = defaultdict(deque)  # (꼴, 글) → 자리
        self.starts: dict[str, list[int]] = defaultdict(list)  # 첫 글자 → 자리
        self.labels: Counter[tuple[str, bool]] = Counter()  # 번호 없는 글로 찾은 줄의 남은 (번호, 제목인가) — 띠 표 · 단계 표의 번호 칸이 가져간다
        self.noted: set[int] = set()  # 각주를 뺀 줄 — where에 남은 옛 꼴은 믿지 않는다
        self.owners: dict[int, tuple[str, str]] = {}  # 똑같은 글로 쓴 줄 → 그 열쇠 — 같은 글이 또 남아 있으면 자리를 바꿔 줄 수 있다
        self.line_forms: dict[int, list[str]] = {}  # _list_forms의 값
        self.far_scans = 0
        self.steps = 0  # 지금 찾는 글에 남은 걸음 수(_cover)
        for index in range(len(units)):
            self._add_forms(index)

    def _add_forms(self, index: int) -> None:
        self.rest[index] = squash_text(self.texts[index][0])
        for form in FORMS:
            for key in filter(None, self._read_form(index, form)):
                self.where[(form, key)].append(index)
                if form != "number":
                    self.starts[key[0]].append(index)

    def _read_form(self, index: int, form: str) -> list[str]:
        """그 줄이 Word에서 보이던 꼴 — full(화면이 찍는 목록 번호까지) · text(그대로) · bare(앞 번호를 뺀 글) · number(번호뿐이던 줄의 번호 — 제목은 목차 표에서
        글을 채웠을 수 있다)."""
        if form == "number":
            is_number_line = self.units[index].is_heading or self._is_placeholder(index) or not squash_text(_split_label(self.texts[index][0])[1])
            return [self._get_number(index)] if is_number_line else []
        if form == "bare" and self._is_placeholder(index):
            return []
        label = self.units[index].label
        texts = dict.fromkeys(f"{label} {text}" if form == "full" else _split_label(text)[1] if form == "bare" else text for text in self.texts[index])
        return [squash_text(text) for text in texts]

    def _get_number(self, index: int) -> str:
        """그 줄에 보이는 번호 — 목록이면 화면이 찍는 것, 아니면 글 앞의 것."""
        return _read_number(self.units[index].label or _split_label(self.texts[index][0])[0])

    def _is_placeholder(self, index: int) -> bool:
        """번호 뒤에 우리가 넣은 — 뿐인 줄이나 글 없이 번호만 붙은 그림 — 이 줄표는 Word에 있던 글이 아니다."""
        label, rest = _split_label(self.texts[index][0])
        own = self.units[index].label
        return rest == EMPTY_TITLE and bool(label or own) or not self.texts[index][0].strip() and bool(own)

    def _use(self, index: int, *, is_numbered: bool) -> int:
        """줄 하나를 쓴다 — 번호 없는 글로 찾았으면 그 줄의 번호는 다른 칸에 있던 글이라 따로 남긴다."""
        self.rest[index] = ""
        unit = self.units[index]
        if not is_numbered and unit.block_id not in self.auto_numbered and (number := self._get_number(index)):
            self.labels[(number, unit.is_heading)] += 1
        return index

    def take_note(self, note: str) -> bool:
        """각주 글을 찾아 그 줄에서 뺀다 — 남은 글이 원래 문단과 같아지게. 각주 안의 못 쓰는 그림 자리에는 "〔그림을 넣으세요〕"가 있다."""
        last = max(self.noted, default=0)
        parts = note.split(OBJECT_MARK)
        whole = "(?:〔[^〕]*〕)?".join(map(re.escape, parts))
        for pattern in (re.compile(rf" \({whole}\)|\({whole}\) ?"), re.compile(whole)):  # 괄호에 넣어 둔 것부터 — 짧은 각주는 다른 글의 낱말일 수 있다
            for index in (*range(last, len(self.texts)), *range(last)):
                text = self.texts[index][0]
                if parts[0] in text and (found := pattern.search(text)) is not None:
                    self.texts[index] = (f"{text[: found.start()]} {text[found.end() :]}", text[: found.start()] + text[found.end() :])
                    self._add_forms(index)
                    self.noted.add(index)
                    return True
        return False

    def take_whole(self, key: str) -> int | None:
        """글 전체가 같은 것 — 앞에서부터 하나. 목록이면 번호까지 같거나(full) 번호 없는 글(text — 번호는 옆 칸에 있었다)이다."""
        for form in ("full", "text"):
            found = self._take(form, key)
            if found is not None:
                self.owners[found] = (form, key)
                return found if form == "full" or not self.units[found].label else self._use(found, is_numbered=False)
        return None

    def _can_release(self, index: int) -> bool:
        """똑같은 글로 이미 쓴 줄을 내줄 수 있나 — 줄바꿈으로 이어진 글이 이 줄을 써야 할 때, 가져간 글은 똑같은 다른 줄이나 옆 칸 글 앞에 붙은 같은 번호로 간다."""
        if index not in self.owners:
            return False
        form, key = self.owners[index]
        return bool(self._list_free(form, key)) or self._find_label(key) is not None

    def _list_free(self, form: str, key: str) -> deque[int]:
        """그 꼴로 찾을 수 있는 줄들 — 맨 앞은 늘 아직 쓰지 않은 줄이다(다 쓴 줄을 다시 훑지 않게 앞에서 버린다)."""
        spots = self.where.get((form, key), deque()) if key else deque()
        while spots and not self.rest[spots[0]] and not (form == "number" and self._is_placeholder(spots[0])):
            spots.popleft()
        return spots

    def _release(self, index: int) -> None:
        form, key = self.owners.pop(index)
        other = next(iter(self._list_free(form, key)), None)
        if other is None:
            self.labels[self._find_label(key) or ("", False)] -= 1
        else:
            self.rest[other] = ""
            self.owners[other] = (form, key)

    def take_bare(self, key: str, text: str) -> int | None:
        """옮기며 번호가 붙거나(옆 칸의 번호) 모양이 바뀐("Chapter 1." → "1") 글 — 두 쪽에 다 번호가 있으면 같은 번호여야 한다."""
        label, rest = _split_label(text, _WORD_LABEL_RE)
        rest_key = squash_text(rest)
        for form, wanted, own in (("bare", key, ""), ("bare", rest_key, label), ("text", rest_key, label)):
            index = next((index for index in self._list_free(form, wanted) if self.rest[index] and self._has_number(index, own)), None)
            if index is not None:
                return self._use(index, is_numbered=bool(_read_number(own)))
        return None

    def _has_number(self, index: int, label: str) -> bool:
        """그 줄의 번호가 label과 같은가 — label에 수가 없으면(글머리표) 묻지 않는다. "5 mL"의 5는 번호가 아니라 값이라 목록의 "5."일 수 없다."""
        digits, unit = _read_number(label), self.units[index]
        if not digits:
            return True
        if unit.label and label.strip().isdecimal():
            return False
        shown = self._get_number(index)
        return digits == shown or unit.is_heading and _drop_zero(digits) == shown

    def _find_label(self, text: str) -> tuple[str, bool] | None:
        number = _read_number(text)
        return next((key for key in ((number, False), (number, True), (_drop_zero(number), True)) if number and self.labels[key] > 0), None)

    def take_label(self, _key: str, text: str, near: int) -> int | None:
        """번호뿐이던 칸 — 그 번호가 옆 칸 글 앞으로 갔다."""
        label = self._find_label(text)
        if label is None:
            return None
        self.labels[label] -= 1
        return near

    def take_number(self, key: str, text: str, near: int) -> int | None:
        """번호뿐이던 줄 — 글 없는 제목 · 항목("3 —")이나 번호만 든 칸이 됐다."""
        if (found := self.take_label(key, text, near)) is not None:
            return found
        number = _read_number(text) if _WORD_LABEL_RE.fullmatch(text) else ""
        found = self._take_number(number)
        return found if found is not None or _drop_zero(number) == number else self._take_number(_drop_zero(number), headings_only=True)

    def _take(self, form: str, key: str) -> int | None:
        while spots := self._list_free(form, key):
            index = spots.popleft()
            if index not in self.noted or key in self._read_form(index, form):
                self.rest[index] = ""
                return index
        return None

    def _take_number(self, number: str, *, headings_only: bool = False) -> int | None:
        """번호만 가져간다 — 그 줄의 나머지 글은 다른 칸에서 온 것이라 남겨 둔다."""
        spots = self._list_free("number", number)
        index = next((spot for spot in spots if (self.rest[spot] or self._is_placeholder(spot)) and (self.units[spot].is_heading or not headings_only)), None)
        if index is not None:
            spots.remove(index)
            self.rest[index] = self.rest[index].replace(number, "\n", 1)
        return index

    def take_lines(self, key: str, text: str, near: int) -> int | None:
        """여러 줄로 나뉜 글(문단 안 줄바꿈) — 이어지는 줄들이 모두 쓰이지 않았어야 한다. 번호뿐인 글은 여기서 찾지 않는다(take_number)."""
        if _WORD_LABEL_RE.fullmatch(text):
            return None
        label, rest = _split_label(text, _WORD_LABEL_RE)
        wholes = [(whole, own) for whole, own in ((key, ""), (squash_text(rest), label)) if whole]
        self.steps = MAX_COVER_STEPS
        near_covers = (self._cover(whole, start, own, gap) for gap in (0, NEAR_UNITS) for whole, own in wholes for start in self._get_window(near))  # 붙어 있는 줄부터
        used = next(filter(None, near_covers), [])
        if not used and self.far_scans < MAX_FAR_SCANS:  # 표 안의 표는 바깥 표 아래로 옮겨 차례가 멀리 어긋난다
            self.far_scans += 1
            used = next(filter(None, (self._cover(whole, start, own, NEAR_UNITS) for whole, own in wholes for start in self.starts.get(whole[0], ()))), [])
        return self._use_lines(used, key) if used else None

    def take_words(self, key: str, _text: str, near: int) -> int | None:
        """다른 글에 합쳐진 글 — 언어마다의 캡션 · 여러 줄 머리 · 도형 안 글."""
        found = next((index for index in self._get_window(near) if self._holds(index, key)), None)
        if found is None and self.far_scans < MAX_FAR_SCANS:
            self.far_scans += 1
            found = next((index for index in range(len(self.rest)) if self._holds(index, key)), None)
        if found is not None:
            at = max(_find_part(self.rest[found], key), 0)
            self.rest[found] = self.rest[found][:at] + self.rest[found][at:].replace(key, "\n", 1)
        return found

    def _get_window(self, near: int) -> range:
        return range(max(near - NEAR_UNITS // 4, 0), min(near + NEAR_UNITS, len(self.rest)))

    def _use_lines(self, indexes: Sequence[int], key: str) -> int:
        for order, index in enumerate(indexes):
            if not self.rest[index]:
                self._release(index)
            number = self._get_number(index)
            has_own = bool(number) and re.match(rf"(?:Chapter|제|\()?{re.escape(number)}(?!\d)", key, re.IGNORECASE) is not None
            self._use(index, is_numbered=order > 0 or has_own)
        return indexes[-1]

    def _list_forms(self, index: int) -> list[str]:
        """이어 볼 줄의 꼴들 — 번호 · 글머리표가 글에 있었는지(손 번호) 앱이 붙였는지는 원문만으로 모른다."""
        if index not in self.line_forms:
            forms = (key for form in ("full", "text", "bare") for key in self._read_form(index, form))
            self.line_forms[index] = [] if self._is_placeholder(index) else list(dict.fromkeys(filter(None, forms)))
        return self.line_forms[index]

    def _cover(self, key: str, start: int, own: str, gap: int) -> list[int]:
        """key가 start부터 이어지는 줄들인가 — own은 key 앞에서 뗀 번호로, 첫 줄의 번호가 그것이어야 한다. gap은 사이에 낀 다른 줄의 수."""
        if not self._has_number(start, own):
            return []
        paths: list[tuple[int, int, int, tuple[Any, ...]]] = [(start, 0, 0, ())]  # (볼 줄, key에서 읽은 자리, 건너뛴 줄 수, 쓴 줄 — (앞의 것, 줄)로 겹친다)
        while paths and self.steps:
            self.steps -= 1
            index, at, skipped, used = paths.pop()
            if at == len(key):
                return _unwind(used)
            if index >= len(self.rest) or skipped > gap:
                continue
            forms = self._list_forms(index) if self.rest[index] or self._can_release(index) else []
            ends = [at + len(form) for form in forms if key.startswith(form, at)]
            label = _WORD_LABEL_RE.match(key, at)
            if label is not None and self._has_number(index, label.group()):  # "• 장갑"이 "- 장갑"으로, "2) 압력"이 "2. 압력"으로
                ends.extend(label.end() + len(form) for form in forms if key.startswith(form, label.end()))
            if used and not ends:  # 두 열 표에서는 다른 언어의 줄이 사이에 낀다
                paths.append((index + 1, at, skipped + 1, used))
            paths.extend((index + 1, end, skipped, (used, index)) for end in reversed(list(dict.fromkeys(ends))))
        return []

    def _holds(self, index: int, key: str) -> bool:
        """그 줄의 낱말 몇 개가 key인가 — 합친 글은 늘 빈칸으로 이으므로, "81.2" 속의 "1.2"는 아니다."""
        if key not in self.rest[index]:
            return False
        text = self.texts[index][0]
        for words in (text.split(), text.strip("〔〕").split()):  # 도형 안 글은 〔도형: 시작 / 끝〕으로 묶여 있다
            for start in range(len(words)):
                found = ""
                for word in words[start:]:
                    found += squash_text(word)
                    if found == key:
                        return True
                    if not key.startswith(found):
                        break
        return False


def _unwind(used: tuple[Any, ...]) -> list[int]:
    out: list[int] = []
    while used:
        used, index = used
        out.append(index)
    return out[::-1]


def _find_part(text: str, key: str) -> int:
    """key가 든 자리 — 더 긴 수의 일부("81.2" 속 "1.2")는 아니다."""
    at = text.find(key)
    while at >= 0:
        before, after = text[max(at - 2, 0) : at], text[at + len(key) : at + len(key) + 2]
        is_cut = key[0].isdigit() and re.search(r"\d[.,]?$", before) or key[-1].isdigit() and re.match(r"[.,]?\d", after)
        if not is_cut:
            return at
        at = text.find(key, at + 1)
    return -1


# --- 보고 ---


def build_report(findings: Sequence[tuple[str, Finding]]) -> tuple[ReportItem, ...]:
    """("언어:블록 표지", 까닭)들 → 보고 목록 — 꼭 볼 것은 자리마다 한 줄, 알림은 코드마다 한 줄."""
    items: dict[tuple[str, str, str], ReportItem] = {}
    for place, finding in findings:
        level = REPORT_LEVELS[finding.code]
        text = shorten_text(finding.text, MAX_REPORT_CHARS)
        key = (finding.code, place, text) if level == MUST else (finding.code, "", "")
        known = items.get(key)
        lang, _, block_id = (f"{known.lang}:{known.block_id}" if known and known.block_id else place).rpartition(":")
        items[key] = ReportItem(finding.code, level, lang, block_id, known.text or text if known else text, finding.count + (known.count if known else 0))
    seen: Counter[str] = Counter()
    kept: list[ReportItem] = []
    for item in sorted(items.values(), key=lambda item: item.level != MUST):
        seen[item.code] += 1
        if seen[item.code] <= MAX_ITEMS_PER_CODE:
            kept.append(item)
    return tuple(kept)
