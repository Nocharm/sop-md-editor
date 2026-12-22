"""번호 — 문단 앞 번호를 조항 · 목록 · 글자 표지 · 부록으로 읽고, 문서 전체에서 조항 번호의 줄기를 찾는다(D54 · D55).

손으로 친 번호는 하나만 보고 조항인지 목록인지 알 수 없다("1. 수평 확인"은 6.1 아래 목록일 수도, 1장일 수도 있다). 앞 번호 하나와만 견주면 한 번 잘못
받은 뒤의 조항이 모두 글로 떨어지므로, 후보를 다 모아 번호가 가장 많이 이어지는 줄기를 고른다. 어느 쪽으로 읽든 번호 글자는 바꾸지 않는다.
번호 꼴과 부록 규칙의 출처: sop-archivist backend/app/sop/paragraphs.py (2026-12-22, 다시 씀).
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from app.word.types import ListNumber

MAX_HEADING_DEPTH = 6  # 방언의 제목 단계 수(D4) — 더 깊은 조항은 번호로 시작하는 문단
MAX_TITLE_CHARS = 60  # 손으로 친 한 마디 번호("5. …")가 장 제목일 수 있는 글자 수 — 넘으면 목록 문장으로 본다
MAX_CHAPTER = 99  # 이보다 큰 첫 마디는 조항이 아니라 날짜 · 연도(2026.12.22)다
MAX_LABELED_CHARS = 80  # "Appendix 1 …"이 부록 제목일 수 있는 글자 수

CHAPTER_RE = re.compile(r"(?:Chapter\s*(\d{1,3})|제\s*(\d{1,3})\s*장)(?=[.:\s]|$)[.:]?\s*", re.IGNORECASE)  # "제1공장"은 장이 아니다
APPENDIX_RE = re.compile(r"(?:Appendix|Attachment|Annex|부록|첨부|별첨|별지)\s*(\d{1,3}|[A-Z])?(?=[.:)\s]|$)[.:)]?\s*", re.IGNORECASE)
_TYPED_RE = re.compile(r"(\d{1,4}(?:\.\d{1,4}){1,8})\.?(?=\s|$|[가-힣A-Za-z(\[])\s*")
_TYPED_ONE_RE = re.compile(r"(\d{1,3})\.(?=\s|$|[가-힣A-Za-z(\[])\s*")
_BARE_ONE_RE = re.compile(r"(\d{1,3})(?=\s)\s*")
_ITEM_RE = re.compile(r"(?:(\()(\d{1,3})\)|(\d{1,3})\)|([①-⑳]))\s*")
_LETTER_RE = re.compile(r"(?:\([a-zA-Z가-하ㄱ-ㅎ]\)|[a-zA-Z가-하ㄱ-ㅎ]\)|[a-z가나다라마바사아자차카타파하ㄱ-ㅎ]\.(?=\s))\s*")
_BULLET_RE = re.compile(r"[•·▪◦‣ㆍ･]\s*|[-–—]\s+")  # □ ■ ○ ●는 고르는 칸이나 표시일 수 있어 글로 둔다
_MINUS_RE = re.compile(r"[-–—]\s+\d+(?:\.\d+)?\s*(?:$|[~±]|[a-zA-Z°℃℉%µμ㎎㎏㎖㎜㎝])")  # "- 20 °C" — 글머리표로 떼면 영하가 영상이 된다
_AUTO_ITEM_RE = re.compile(r"\(?(\d{1,3})[.)]?|([①-⑳])")
LINE_LETTER_RE = re.compile(r"([A-Z])(?:-(\d{1,3}))?")  # WI 줄 글자 — A · A-1

_OPERATOR = r"[~±×xX*/=<>≤≥–-]\s*\d"
_UNIT_RE = re.compile(
    r"(?:m[lLgmMVAS]|cm|nm|kg|ng|[µμu][LgmMS]|㎖|㎎|㎏|㎜|㎝|m?bar|psig?|[kM]?Pa|℃|℉|°\s?[CF]?|%|％|pp[mb]|CFU|EU|cP|k[VW]|k?Hz|rpm|RPM|mins?|minutes?|secs?|seconds?"
    r"|hours?|hrs?|days?|weeks?|months?|years?|times?|cycles?|Abs|m?mol)(?![A-Za-z가-힣])|" + _OPERATOR
)
_WEAK_UNIT_RE = re.compile(r"(?:[LgmVAWMNhs]|배|회|분|초|시간|일|주|개월|년|개|명|도|톤|리터|그램|미터)(?![A-Za-z가-힣])")  # "6.1 일 점검"은 제목이다
_MEASURE_RE = re.compile(rf"\d\s?(?:{_UNIT_RE.pattern}|{_WEAK_UNIT_RE.pattern})")
_SENTENCE_END_RE = re.compile(r"(?:[.!?。]|다|세요|시오|것)[)\]\"'”’]*$")

FIRST_SECTIONS = frozenset({
    "목적", "개요", "서론", "일반", "일반사항", "목적및범위", "목적및적용범위", "purpose", "objective", "objectives", "aim", "introduction", "overview", "general",
    "purposeandscope",
})  # 1장의 흔한 이름 — 번호가 1로 돌아간 곳이 둘째 언어 세트의 시작인지 본다
_KNOWN_SECTIONS = FIRST_SECTIONS | {
    "범위", "적용범위", "정의", "용어", "용어정의", "용어의정의", "약어", "책임", "책임과권한", "책임및권한", "정책", "안전", "준비물", "일반요구사항", "절차", "작업절차",
    "참고", "참고문헌", "참고문서", "관련문서", "기록", "부록", "첨부", "개정이력", "scope", "definition", "definitions", "abbreviations", "responsibility",
    "responsibilities", "policy", "safety", "materials", "generalrequirements", "procedure", "procedures", "reference", "references", "record", "records",
    "documentrelationships", "attachment", "attachments", "appendix", "appendices", "form", "forms", "revisionhistory", "changehistory",
}


@dataclass(frozen=True)
class NumberMark:
    """글 앞(이나 Word 자동 번호)에서 읽은 번호 하나."""

    kind: str  # clause(조항일 수 있다) | value(단위가 붙은 수) | item(목록) | bullet | letter | appendix
    parts: tuple[int, ...] = ()  # 조항 마디, item이면 값 하나
    label: str = ""  # 보이던 번호 글자 그대로
    length: int = 0  # 글 앞에서 뗄 글자 수 — 자동 번호는 글에 없어 0
    source: str = "typed"  # typed | auto | list(한 단짜리 자동 번호 — 손으로 친 "1."만큼만 믿는다) | chapter | band(띠 표) | letter(WI 줄 글자)
    key: tuple[str, ...] = ()  # 이어 세는 목록 — 자동 번호는 목록 정의, 손 번호는 꼴
    level: int = 0
    is_weak: bool = False  # 번호 뒤가 단위로도 읽힌다 — 앞 조항을 곧장 이을 때만 조항이다


@dataclass(frozen=True)
class Candidate:
    """줄기 찾기의 재료 — 조항일 수 있는 줄, 또는 부록 제목(mark.kind == "appendix")."""

    mark: NumberMark
    rest: str  # 번호 뒤 글
    lang: str
    is_styled: bool  # 제목 스타일 · 개요 수준이 걸렸다
    line: int  # 문서 안 줄 차례


def is_sentence(text: str) -> bool:
    return _SENTENCE_END_RE.search(text) is not None


def is_unit(text: str) -> bool:
    """번호 옆 글이 제목이 아니라 단위인가 — "7.2 | kg"."""
    return _UNIT_RE.match(text) is not None or _WEAK_UNIT_RE.fullmatch(text) is not None


def has_measure(text: str) -> bool:
    """단위가 붙은 수가 들었나 — "10 °C 이하" · "300 L"."""
    return _MEASURE_RE.search(text) is not None


def read_parts(label: str) -> tuple[int, ...] | None:
    """점 번호 글자 → 마디("6.1.2." → (6, 1, 2)) — 숫자와 점뿐일 때만."""
    parts = label.strip().removesuffix(".").split(".")
    return tuple(int(part) for part in parts) if all(part.isascii() and part.isdigit() and len(part) <= 4 for part in parts) else None


def format_parts(parts: Sequence[int]) -> str:
    return ".".join(map(str, parts))


def read_mark(text: str, number: ListNumber | None, *, is_styled: bool) -> NumberMark | None:
    """줄 하나의 번호 — 자동 번호가 있으면 그것, 없으면 글 앞의 손 번호."""
    if number is not None and number.label:
        return _read_auto_mark(text, number, is_styled=is_styled)
    return _read_typed_mark(text, is_styled=is_styled)


def _read_auto_mark(text: str, number: ListNumber, *, is_styled: bool) -> NumberMark:
    label, key, level = number.label, ("auto", number.list_id), number.level
    if number.fmt == "bullet":
        return NumberMark("bullet", label=label, source="auto", key=key, level=level)
    parts = read_parts(label)
    if parts and parts[0] and (number.is_clause_text or len(parts) > 1):
        is_outline = number.is_multi_level or number.has_clause_below or is_styled or len(parts) > 1
        typed = _TYPED_RE.match(text) or _TYPED_ONE_RE.match(text)  # 자동 번호를 손으로 한 번 더 친 줄
        length = typed.end() if typed is not None and read_parts(typed.group(1)) == parts else 0
        return NumberMark("clause", parts, label, length, "auto" if is_outline else "list", key, level)
    if chapter := CHAPTER_RE.fullmatch(label + " "):
        return NumberMark("clause", (int(chapter.group(1) or chapter.group(2)),), label, 0, "chapter", key, level)
    if APPENDIX_RE.fullmatch(label + " "):
        return NumberMark("appendix", label=label, source="auto", key=key, level=level)
    if item := _AUTO_ITEM_RE.fullmatch(label):
        return NumberMark("item", (_read_item_value(item.group(1), item.group(2)),), label, 0, "auto", key, level)
    return NumberMark("letter", label=label, source="auto", key=key, level=level)


def _read_typed_mark(text: str, *, is_styled: bool) -> NumberMark | None:
    if (found := CHAPTER_RE.match(text)) and not is_sentence(text[found.end() :]) and len(text) <= 2 * MAX_TITLE_CHARS:
        return NumberMark("clause", (int(found.group(1) or found.group(2)),), found.group().strip(), found.end(), "chapter")
    if (found := APPENDIX_RE.match(text)) and (found.group(1) or found.end() == len(text)) and len(text) < MAX_LABELED_CHARS and not is_sentence(text):
        return NumberMark("appendix", label=found.group().strip())
    if found := _TYPED_RE.match(text) or _TYPED_ONE_RE.match(text) or (_BARE_ONE_RE.match(text) if is_styled else None):
        return _read_dotted_mark(text, found)
    if found := _ITEM_RE.match(text):
        value = _read_item_value(found.group(2) or found.group(3), found.group(4))
        shape = "(1)" if found.group(1) else "①" if found.group(4) else "1)"
        return NumberMark("item", (value,), found.group().strip(), found.end(), key=("typed", shape))
    if found := _LETTER_RE.match(text):
        label = found.group().strip()
        return NumberMark("letter", label=label, key=("typed", "ㄱ" if "ㄱ" <= label.strip("().") <= "힣" else "a", label[-1]))
    if (found := _BULLET_RE.match(text)) and not _MINUS_RE.match(text):
        return NumberMark("bullet", label=found.group().strip(), length=found.end(), key=("typed", found.group().strip()))
    return None


def _read_dotted_mark(text: str, found: re.Match[str]) -> NumberMark | None:
    label, rest = found.group().strip(), text[found.end() :]
    parts = read_parts(found.group(1)) or ()
    if not parts or parts[0] > MAX_CHAPTER:
        return None
    if parts[0] == 0 or _UNIT_RE.match(rest):
        return NumberMark("value", parts, label, found.end())
    while len(parts) > 1 and parts[-1] == 0:  # "2.0 적용" — 장을 n.0으로 적는 문서
        parts = parts[:-1]
    return NumberMark("clause", parts, label, found.end(), key=("typed", "1."), is_weak=_WEAK_UNIT_RE.match(rest) is not None)


def _read_item_value(digits: str | None, circled: str | None) -> int:
    return int(digits) if digits else ord(circled or "①") - ord("①") + 1


def _fold_name(text: str) -> str:
    return re.sub(r"\s+", "", text).casefold()


def _has_name(rest: str, names: frozenset[str]) -> bool:
    """제목이 그 이름인가 — "목적 (Purpose)" · "Purpose / 목적"은 나눈 한쪽만 맞아도."""
    return any(_fold_name(part) in names for part in [rest, *re.split(r"[()/|]", rest)] if part.strip())


# --- 줄기 ---

_GAP_LIMIT = 3  # 번호를 이만큼까지 건너뛰어도 같은 줄기다 — 원문에서 조항을 지우고 번호를 그대로 둔 문서
_GAP_COST = 0.5  # 건너뛴 번호 하나의 값 — 올리면 빠진 번호 뒤의 조항이 글로 떨어진다
_SKIP_LEVEL_COST = 1.5  # 6 다음에 바로 6.1.1 — 가운데 조항이 없다
_JUMP_COST = 3.0  # 뜬금없이 앞으로 뛴 번호 — 자동 번호 · 띠 표 · 제목 스타일만
_RESTART_COST = 0.5  # 둘째 언어 세트로 넘어가 처음 번호로 돌아간다
_START_COST = 1.0  # 1이 아닌 번호에서 시작하는 문서(발췌)
_TWIN_LINES = 4  # 한/영을 연달아 쓴 문서에서 같은 번호의 두 줄 사이 거리
_WEIGHTS = {"band": 3.0, "chapter": 3.0, "auto": 2.0, "list": 1.0, "typed": 1.0}


def find_clauses(candidates: Sequence[Candidate], *, has_titles: bool = False) -> frozenset[int]:
    """조항으로 받을 후보의 자리 — 제목 스타일이 걸린 번호는 줄기 밖이어도 받는다(차례는 번호 검사가 본다). 부록 안의 번호는 받지 않는다.

    has_titles는 번호 없는 제목 스타일로 장을 여는 문서인지 — 그런 문서에서 "1. 보안경"은 장이 아니라 목록이다.
    """
    return _ChainFinder(candidates, has_titles=has_titles).find()


class _ChainFinder:
    """점수가 가장 큰 번호 줄기 — 후보마다 "이 번호로 끝나는 가장 좋은 줄기"를 앞에서부터 적어 간다(후보 수에 비례하는 시간)."""

    def __init__(self, items: Sequence[Candidate], *, has_titles: bool) -> None:
        self.items = items
        self.has_titles = has_titles
        self.scores: dict[int, float] = {}
        self.back: dict[int, int | None] = {}
        self.exact: dict[tuple[int, ...], int] = {}  # 그 번호로 끝나는 가장 좋은 줄기의 끝
        self.under: dict[tuple[int, ...], int] = {}  # 그 번호와 그 아래 조항으로 끝나는 것 — 6.1.3 다음의 6.2를 6.1에서 잇는다
        self.best: int | None = None
        clauses = [item for item in items if item.mark.kind == "clause"]
        self.origin = next((item for item in clauses if item.mark.parts == (1,)), clauses[0] if clauses else None)
        self.has_styled = sum(item.is_styled for item in clauses) >= 2  # 스타일로 장을 여는 문서에서 스타일 없는 "1."은 목록이다
        self.list_runs: dict[int, bool] = {}

    def find(self) -> frozenset[int]:
        in_appendix = False
        styled: set[int] = set()
        for index, item in enumerate(self.items):
            if item.mark.kind == "appendix":
                in_appendix = True
                continue
            if in_appendix and not self._resumes(item):
                continue  # 부록은 번호를 1부터 다시 매긴다 — 받으면 본문 조항과 겹쳐 얼림이 막힌다
            in_appendix = False
            if item.is_styled:
                styled.add(index)
            weight = self._weigh(index, item)
            if weight is None:
                continue
            value, source = self._find_link(item)
            self._keep(index, item.mark.parts, weight + value, source)
        chain: set[int] = set()
        at = self.best if self.best is not None and self.scores[self.best] > 0 else None
        while at is not None:
            chain.add(at)
            at = self.back[at]
        return frozenset(chain | styled)

    def _keep(self, index: int, parts: tuple[int, ...], score: float, source: int | None) -> None:
        self.scores[index], self.back[index] = score, source
        tables = [(self.exact, parts), *((self.under, parts[:depth]) for depth in range(1, len(parts) + 1))]
        for table, key in tables:
            if key not in table or score >= self.scores[table[key]]:
                table[key] = index
        if self.best is None or score >= self.scores[self.best]:
            self.best = index

    def _is_strong(self, item: Candidate) -> bool:
        return item.is_styled or item.mark.source not in ("typed", "list")

    def _starts_set(self, item: Candidate) -> bool:
        """처음 번호로 돌아온 곳이 둘째 언어 세트의 시작인가 — 띠 표 · Chapter이거나, 1장 이름이거나, 같은 꼴로 언어만 바뀌었다."""
        origin = self.origin
        if origin is None or item is origin or item.mark.parts != origin.mark.parts:
            return False
        if item.mark.source in ("band", "chapter") or _has_name(item.rest, FIRST_SECTIONS):
            return True
        same_form = (item.mark.source, item.is_styled) == (origin.mark.source, origin.is_styled)
        return same_form and bool(item.lang and origin.lang) and item.lang != origin.lang

    def _resumes(self, item: Candidate) -> bool:
        """부록이 끝나고 본문 번호로 돌아왔나 — 둘째 세트이거나, 본문의 다음 장이다."""
        if self._starts_set(item):
            return True
        return self.best is not None and self._is_strong(item) and item.mark.parts == (self.items[self.best].mark.parts[0] + 1,)

    def _weigh(self, index: int, item: Candidate) -> float | None:
        mark = item.mark
        weight = _WEIGHTS[mark.source] + (1.5 if item.is_styled else 0.0) + (0.5 if len(mark.parts) > 1 else 0.0)
        if self._is_strong(item):
            return weight
        if mark.is_weak:
            return 0.3
        if len(mark.parts) > 1:
            return weight
        is_known = _has_name(item.rest, _KNOWN_SECTIONS)
        is_listed = is_sentence(item.rest) or len(item.rest) > MAX_TITLE_CHARS or not item.rest or (self.has_titles and not is_known)
        self.list_runs[index] = is_listed or self._is_in_list_run(index, item)
        if is_listed:
            return None
        weight -= (0.8 if self.has_styled else 0.0) + (1.2 if self.list_runs[index] else 0.0)
        return weight + (1.0 if is_known else 0.0)

    def _is_in_list_run(self, index: int, item: Candidate) -> bool:
        """1. 2. 3. …의 목록 줄인가 — 줄기가 선 뒤 1에서 다시 시작했거나, 앞뒤 번호와 사이에 글 없이 붙어 있거나, 그런 줄을 잇는 번호다."""
        value = item.mark.parts[0]
        before = self.items[index - 1] if index else None
        after = self.items[index + 1] if index + 1 < len(self.items) else None
        for other, step in ((before, -1), (after, 1)):
            if other is not None and other.mark.parts == (value + step,) and abs(other.line - item.line) == 1:
                return True  # 장이라면 제목 아래에 글이 있다
        if value == 1:
            return self.best is not None and not self._starts_set(item)
        return before is not None and before.mark.parts == (value - 1,) and self.list_runs.get(index - 1, False)

    def _find_link(self, item: Candidate) -> tuple[float, int | None]:
        """이 번호 앞에 올 가장 좋은 줄기 — (그 줄기의 점수 − 잇는 값, 끝 자리). 이을 수 없으면 새로 시작한다."""
        parts = item.mark.parts
        options: list[tuple[float, int]] = []

        def offer(table: dict[tuple[int, ...], int], key: tuple[int, ...], cost: float) -> None:
            if (found := table.get(key)) is not None:
                options.append((self.scores[found] - cost, found))

        twin = self.exact.get(parts)
        if twin is not None and self.items[twin].lang != item.lang and item.line - self.items[twin].line <= _TWIN_LINES:
            options.append((self.scores[twin], twin))
        for gap in range(0 if item.mark.is_weak else _GAP_LIMIT, -1, -1):
            if parts[-1] - 1 == gap and len(parts) > 1:
                offer(self.exact, parts[:-1], gap * _GAP_COST)
            if parts[-1] - 1 - gap >= 1:
                offer(self.under, (*parts[:-1], parts[-1] - 1 - gap), gap * _GAP_COST)
        if len(parts) > 1 and parts[-1] == 1 and not item.mark.is_weak:
            parent = parts[:-1]
            if parent[-1] > 1:
                offer(self.under, (*parent[:-1], parent[-1] - 1), _SKIP_LEVEL_COST)
            elif len(parent) > 1:
                offer(self.exact, parent[:-1], _SKIP_LEVEL_COST)
        if self.best is not None:
            if self._starts_set(item):
                options.append((self.scores[self.best] - _RESTART_COST, self.best))
            if self._is_strong(item) and self.items[self.best].mark.parts < parts:
                options.append((self.scores[self.best] - _JUMP_COST, self.best))
        start = 0.0 if parts in ((1,), (1, 1)) else -_START_COST
        value, source = max(options, default=(start, -1))
        return (value, source) if source >= 0 and value >= start else (start, None)
