"""누락 대조와 보고 — Word에서 다른 길로 모은 글이 쓴 원문에 모두 있는지 보고(D64), 사람이 볼 것을 한 목록으로 묶는다.

"조용히 사라지지 않는다"를 지키는 마지막 문이다. 나무 읽기 · 블록 · 쓰기의 어느 걸음이 글을 떨어뜨려도 여기서 걸리도록, 블록이 아니라 다 쓴 원문을 되읽은 글과
견준다. 같은 글이 두 번 나오면 두 번 다 있어야 한다. 일부러 버린 글은 까닭과 함께 받은 것(dropped)만 봐준다.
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
from app.word.draft import ReportItem
from app.word.text import EMPTY_TITLE, Finding, clean_text, shorten_text, squash_text

MUST, NOTE = "must", "note"
MAX_REPORT_CHARS = 60  # 보고 한 줄에 싣는 글자 수 — 어느 글인지 알아볼 만큼만
MAX_ITEMS_PER_CODE = 200  # 한 코드의 줄 수 — 넘는 것은 수(counts의 report.<code>)로만 안다
NEAR_UNITS = 60  # 원래 차례의 앞뒤로 먼저 찾아볼 글의 수
MAX_COVER_STEPS = 2000  # 줄바꿈으로 나뉜 글 하나를 이어 볼 때의 걸음 수(문단 하나의 줄 수보다 넉넉히) — 조작한 문서가 갈래를 끝없이 늘리지 못하게
MAX_FAR_SCANS = 2000  # 문서 전체를 다시 훑는 횟수 — 조작한 문서가 줄마다 전체를 훑게 하지 못하게(넘으면 못 찾은 것으로 보고한다)

# 보고 코드 → 무게. 화면 문구는 import.<code>(en · ko) — 코드를 더하면 문구도 같은 커밋에서
REPORT_LEVELS: Mapping[str, str] = {
    "text_lost": MUST,  # Word에 있는데 원문에 없는 글(count = 글자 수)
    "symbol_unknown": MUST,  # 뜻을 모르는 기호 — 원문에는 U+FFFD
    "strike_lost": MUST,  # 취소선을 옮기지 못한 글 — 지운 글이 살아 있는 글로 읽힌다
    "script_plain": MUST,  # 유니코드에 없는 첨자 — ^x · _x로 적었다
    "equation_plain": MUST,  # 수식을 글로 적었다
    "field_empty": MUST,  # 값이 저장되지 않은 Word 필드 — 〔필드 이름〕을 두었다
    "image_unusable": MUST,  # 쓸 수 없는 그림(TIFF · 바깥에 연결된 그림) — 자리만 두었다
    "image_cropped": MUST,  # Word에서 자른 그림 — 자르기 전 그림이 들어간다
    "marks_on_picture_lost": MUST,  # 사진 위에 얹은 도형 — 글만 남았다(count = 도형 수)
    "graphic_lost": MUST,  # 도형 · 차트 — 자리와 글만 남았다
    "textbox_placed": MUST,  # 글상자의 글을 그 문단 뒤에 두었다
    "clause_out_of_order": MUST,  # 차례가 맞지 않아 조항으로 받지 않은 번호
    "value_not_clause": MUST,  # 단위가 붙어 조항으로 받지 않은 번호
    "number_unresolved": MUST,  # Word의 번호 정의를 찾지 못해 번호 없이 옮긴 문단
    "title_missing": MUST,  # 제목 글이 없는 조항
    "nested_table_moved": MUST,  # 표 안의 표를 바깥 표 아래로 옮겼다
    "table_reshaped": MUST,  # 병합 · 어긋난 칸을 그대로 옮기지 못한 표
    "step_head_dropped": MUST,  # 단계 표를 풀며 버린 머리 행
    "layout_guessed": MUST,  # 언어 배치의 근거가 모자란다(count = 적은 쪽 언어의 블록 수)
    "pair_check": MUST,  # 번역 짝이 없거나 확실하지 않은 블록이 든 조항 — 그 조항의 다른 짝도 틀렸을 수 있다(count = 그런 블록 수)
    "toc_dropped": NOTE,
    "header_footer_dropped": NOTE,
    "comments_dropped": NOTE,
    "hidden_dropped": NOTE,  # count = 글자 수
    "format_dropped": NOTE,  # 밑줄 · 글자색 · 쪽 나눔
    "tracked_accepted": NOTE,
    "letter_list_plain": NOTE,  # a. · 가. 항목 — 글자를 그대로 둔 문단
    "number_restyled": NOTE,  # 번호 모양이 바뀐 곳 — Chapter 1. → 1, ① → 1., WI의 A → 1.
    "copied_to_both": NOTE,  # Word에 하나뿐이라 두 원문에 함께 넣은 표 · 그림 · 표지(count = 블록 수)
}


@dataclass(frozen=True)
class Unit:
    """원문에 보이는 글 한 덩이 — 문단 · 제목 · 캡션, 표는 칸의 줄마다."""

    text: str
    block_id: str
    label: str = ""  # 목록 표시("3." · "-") — 화면이 찍는 것이라 text에는 없다
    cell: int = 0  # 표에서 몇째 칸의 줄인가


def list_units(tree: DocTree) -> list[Unit]:
    """되읽은 원문의 글 — 문서 차례대로. 빈 칸 · 캡션 없는 그림은 뺀다."""
    return [unit for unit in _iter_units(tree["blocks"], "") if unit.text.strip()]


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
            yield Unit(read_visible_text(block), block_id, own)


def merge_units(sides: Mapping[str, Sequence[Unit]], order: Mapping[str, int], shared: AbstractSet[str]) -> list[Unit]:
    """언어마다의 글을 Word 차례의 한 줄기로 — 표지는 "언어:표지"가 된다(order의 열쇠도). 한 문단 · 한 칸에 두 언어를 쓴 글이 다시 이웃해야 이어 볼 수 있다.

    Word에 하나뿐인데 두 원문에 넣은 블록(shared)의 똑같은 글은 하나로 센다 — 사본이 다른 자리에서 잃어버린 같은 글을 가려 주지 않게.
    """
    own = {(unit.block_id, unit.cell, unit.text) for unit in sides.get("ko", ())}
    units = [
        (replace(unit, block_id=f"{lang}:{unit.block_id}"), lang) for lang, side in sides.items() for unit in side
        if lang == "ko" or unit.block_id not in shared or (unit.block_id, unit.cell, unit.text) not in own
    ]
    units.sort(key=lambda item: (order.get(item[0].block_id, -1), item[0].cell, item[1] != "ko"))
    return [unit for unit, _ in units]


# --- 누락 대조 ---

# Word 글에 있던 번호 · 글머리표 — 옮기며 모양이 바뀔 수 있다. 숫자 앞의 줄표는 글머리표가 아니라 음수고, 글자 번호("가.")는 그대로 옮기므로 여기 없다
_NUMBER = r"\s*(?:(?:Chapter|제)\s*)?\(?(?:\d{1,4}(?:\.\d{1,4})*|[①-⑳])\s*(?:장(?=[\s.:]))?[.):]*\s*|\s*(?:[•·▪◦‣ㆍ･]\s*|[–—-](?!\s*\d)\s+)"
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
    """원문에 없는 Word 글 — (글, 그 앞에서 찾은 글의 블록 표지).

    dropped는 까닭과 함께 버린 글, inserted는 글 가운데 끼워 넣은 각주(이것도 원문에 있어야 한다), rewrites는 첨자 · 기호를 바꿔 달라진 글(squash_text 꼴 → 글),
    auto_numbered는 Word 글에 없던 자동 번호를 붙인 블록이다 — 그 번호가 잃어버린 숫자 칸을 가려 주지 않게 뺀다.
    """
    pool = _UnitPool(units, auto_numbered)
    lost = [(note, "") for note in inserted if squash_text(note) and not pool.take_note(note)]
    texts = [rewrites.get(squash_text(text), text) for text in raw_texts]
    keys = [squash_text(text) for text in texts]
    spare = Counter(squash_text(text) for text in dropped)
    spots: list[int | None] = [None] * len(keys)
    left = [index for index, key in enumerate(keys) if key]
    # 확실한 것부터 — 똑같은 글, 까닭과 함께 버린 글, 번호를 뺀 글. 차례를 바꾸면 버린 목차의 "준비"가 본문 제목 "1 준비"를 먼저 가져간다
    for index in left:
        spots[index] = pool.take_whole(keys[index])
    left = [index for index in left if spots[index] is None and not _take_spare(spare, keys[index])]
    for index in left:
        spots[index] = pool.take_bare(keys[index], texts[index])
    left = [index for index in left if spots[index] is None]
    near = 0
    missing: list[tuple[str, str]] = []
    waiting = deque(left)
    for index, spot in enumerate(spots):
        if not waiting or waiting[0] != index:
            near = near if spot is None else spot
            continue
        waiting.popleft()
        if _take_spare(pool.labels, keys[index]):
            continue
        found = pool.take_part(keys[index], texts[index], near)
        if found is None:
            missing.append((raw_texts[index], units[near].block_id if units else ""))
        else:
            near = found
    return [*lost, *(item for item in missing if pool.take_number(item[0]) is None)]


def rewrite_split_lines(texts: Iterable[str], splits: Mapping[str, str], rewrites: Mapping[str, str]) -> dict[str, str]:
    """한 줄에 두 언어를 쓴 글("목적 / Purpose")을 가르며 뺀 가름표를 Word 글에서도 뺀다 — squash_text 꼴 → 바꾼 글(rewrites에 더해 쓴다).

    splits는 가른 줄 → 두 글을 빈칸으로 이은 것. 그 줄이 번호 뒤에 있거나 한 문단의 여러 줄 가운데 하나여도 찾는다.
    """
    lines: dict[str, list[str]] = defaultdict(list)  # 첫 낱말 → 가른 줄
    for line in splits:
        lines[line.split(" ", 1)[0]].append(line)
    out: dict[str, str] = {}
    for text in texts:
        key = squash_text(text)
        clean = clean_text(rewrites.get(key, text)).strip()
        at, done = 0, ""
        for word in _WORD_START_RE.finditer(clean) if lines else ():
            found = next((line for line in lines.get(word.group(), ()) if word.start() >= at and clean.startswith(line, word.start())), None)
            if found is not None:
                done, at = done + clean[at : word.start()] + splits[found], word.start() + len(found)
        if at:
            out[key] = done + clean[at:]
    return out


def _take_spare(spare: Counter[str], key: str) -> bool:
    if not spare[key]:
        return False
    spare[key] -= 1
    return True


def _split_label(text: str, pattern: re.Pattern[str] = _LABEL_RE) -> tuple[str, str]:
    """(앞에 달린 번호 · 글머리표, 나머지)."""
    found = pattern.match(text)
    return (text[: found.end()], text[found.end() :]) if found else ("", text)


def _read_digits(label: str) -> list[str]:
    """번호의 마디 — "①"과 "1.", "2.0"과 "2"는 같은 번호다."""
    digits = re.findall(r"\d+", squash_text(label))
    while len(digits) > 1 and digits[-1].strip("0") == "":
        digits.pop()
    return digits


class _UnitPool:
    """아직 짝을 찾지 못한 원문 글 — 한 번 쓴 글은 다시 쓰지 않는다(같은 글이 둘이면 둘 다 있어야 한다)."""

    def __init__(self, units: Sequence[Unit], auto_numbered: AbstractSet[str]) -> None:
        self.units = units
        self.auto_numbered = auto_numbered
        self.texts = [(unit.text,) for unit in units]  # 줄마다 견줄 글 — 각주를 뺀 줄은 그 자리에 빈칸이 있던 꼴과 없던 꼴 둘
        self.rest = [""] * len(units)  # 아직 쓰지 않은 글 — 다 쓰면 ""
        self.where: dict[tuple[str, str], deque[int]] = defaultdict(deque)  # (꼴, 글) → 자리
        self.starts: dict[str, list[int]] = defaultdict(list)  # 첫 글자 → 자리
        self.labels: Counter[str] = Counter()  # 번호를 뺀 글로 찾은 제목들의 남은 번호 — 띠 표 · 단계 표의 번호 칸이 가져간다
        self.noted: set[int] = set()  # 각주를 뺀 줄 — where에 남은 옛 꼴은 믿지 않는다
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
        """그 줄이 Word에서 보이던 꼴 — full(화면이 찍는 목록 번호까지) · text(그대로) · bare(앞 번호를 뺀 글) · number(앞 번호만)."""
        if form == "number":
            return [".".join(_read_digits(_split_label(self.texts[index][0])[0]))]
        if form == "bare" and self._is_placeholder(index):
            return []
        label = self.units[index].label
        texts = dict.fromkeys(f"{label} {text}" if form == "full" else _split_label(text)[1] if form == "bare" else text for text in self.texts[index])
        return [squash_text(text) for text in texts]

    def _is_placeholder(self, index: int) -> bool:
        """번호 뒤에 우리가 넣은 — 뿐인 줄 — 이 줄표는 Word에 있던 글이 아니다."""
        label, rest = _split_label(self.texts[index][0])
        return rest == EMPTY_TITLE and bool(label or self.units[index].label)

    def take_note(self, note: str) -> bool:
        """각주 글을 찾아 그 줄에서 뺀다 — 남은 글이 원래 문단과 같아지게."""
        last = max(self.noted, default=0)
        for index in (*range(last, len(self.texts)), *range(last)):
            text = self.texts[index][0]
            if note in text:
                shown = f" ({note})" if f" ({note})" in text else note
                self.texts[index] = (text.replace(shown, " ", 1), text.replace(shown, "", 1))
                self._add_forms(index)
                self.noted.add(index)
                return True
        return False

    def take_whole(self, key: str) -> int | None:
        """글 전체가 같은 것 — 앞에서부터 하나. 목록이면 화면이 찍는 번호까지 친 글이거나(손 번호) 뺀 글(자동 번호)이다."""
        found = self._take("full", key)
        return found if found is not None else self._take("text", key)

    def take_bare(self, key: str, text: str) -> int | None:
        """옮기며 번호가 붙거나(자동 번호 · 옆 칸의 번호) 모양이 바뀐("Chapter 1." → "1") 글 — 두 쪽에 다 번호가 있으면 같은 번호여야 한다."""
        label, rest = _split_label(text, _WORD_LABEL_RE)
        rest_key = squash_text(rest)
        for form, wanted, own in (("bare", key, ""), ("bare", rest_key, label), ("text", rest_key, label)):
            spots = self.where.get((form, wanted), deque()) if wanted else deque()
            while spots and not self.rest[spots[0]]:
                spots.popleft()
            index = next((index for index in spots if self.rest[index] and self._has_number(index, own)), None)
            if index is None:
                continue
            self.rest[index] = ""
            if form == "bare" and not _read_digits(own) and self.units[index].block_id not in self.auto_numbered:
                self.labels[squash_text(_split_label(self.texts[index][0])[0])] += 1  # 이 번호는 다른 칸에 있던 글이다
            return index
        return None

    def _has_number(self, index: int, label: str) -> bool:
        """그 줄의 번호(목록이면 화면이 찍는 것, 아니면 글 앞의 것)가 label과 같은가 — label에 수가 없으면(글머리표) 묻지 않는다."""
        digits = _read_digits(label)
        return not digits or digits == _read_digits(self.units[index].label or _split_label(self.texts[index][0])[0])

    def take_number(self, raw: str) -> int | None:
        """글이 번호뿐이던 줄 — "Chapter 3."이 제목 "3 —"이 됐다. 다른 글이 모두 제자리를 찾은 뒤에 묻는다(남은 것이 제목 없던 장이다)."""
        label, rest = _split_label(raw, _WORD_LABEL_RE)
        digits = _read_digits(label)
        return self._take("number", ".".join(digits)) if digits and not squash_text(rest) else None

    def _take(self, form: str, key: str) -> int | None:
        spots = self.where.get((form, key))
        while spots:
            index = spots.popleft()
            if self.rest[index] and (index not in self.noted or key in self._read_form(index, form)):
                self.rest[index] = ""
                return index
        return None

    def take_part(self, key: str, text: str, near: int) -> int | None:
        """여러 블록으로 나뉜 글(문단 안 줄바꿈)이거나 다른 글에 합쳐진 글(띠 표의 번호 · 캡션 · 여러 줄 머리)."""
        window = range(max(near - NEAR_UNITS // 4, 0), min(near + NEAR_UNITS, len(self.rest)))
        label, rest = _split_label(text, _WORD_LABEL_RE)
        wholes = [(whole, own) for whole, own in ((key, ""), (squash_text(rest), label)) if whole]
        self.steps = MAX_COVER_STEPS
        if used := next(filter(None, (self._cover(whole, start, own) for whole, own in wholes for start in window)), []):
            return self._use(used)
        found = next((index for index in window if self._holds(index, key)), None)
        if found is None and self.far_scans < MAX_FAR_SCANS:  # 표 안의 표는 바깥 표 아래로 옮겨 차례가 멀리 어긋난다
            self.far_scans += 1
            if used := next(filter(None, (self._cover(whole, start, own) for whole, own in wholes for start in self.starts.get(whole[0], ()))), []):
                return self._use(used)
            found = next((index for index in range(len(self.rest)) if self._holds(index, key)), None)
        if found is not None:
            at = max(_find_part(self.rest[found], key), 0)
            self.rest[found] = self.rest[found][:at] + self.rest[found][at:].replace(key, "\n", 1)
        return found

    def _use(self, indexes: Sequence[int]) -> int:
        for index in indexes:
            self.rest[index] = ""
        return indexes[-1]

    def _list_forms(self, index: int) -> list[str]:
        """이어 볼 줄의 꼴들 — 번호 · 글머리표가 글에 있었는지(손 번호) 앱이 붙였는지는 원문만으로 모른다."""
        if index not in self.line_forms:
            forms = (key for form in ("full", "text", "bare") for key in self._read_form(index, form))
            self.line_forms[index] = [] if self._is_placeholder(index) else list(dict.fromkeys(filter(None, forms)))
        return self.line_forms[index]

    def _cover(self, key: str, start: int, own: str) -> list[int]:
        """key가 start부터 이어지는 줄들인가 — own은 key 앞에서 뗀 번호로, 첫 줄의 번호가 그것이어야 한다."""
        if not self._has_number(start, own):
            return []
        paths: list[tuple[int, int, int, tuple[Any, ...]]] = [(start, 0, 0, ())]  # (볼 줄, key에서 읽은 자리, 건너뛴 줄 수, 쓴 줄 — (앞의 것, 줄)로 겹친다)
        while paths and self.steps:
            self.steps -= 1
            index, at, skipped, used = paths.pop()
            if at == len(key):
                return _unwind(used)
            if index >= len(self.rest) or skipped > NEAR_UNITS:
                continue
            forms = self._list_forms(index) if self.rest[index] else []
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
