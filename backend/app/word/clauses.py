"""번호 — 문단 앞 번호를 조항 · 목록 · 글자 표지 · 부록으로 읽고, 문서 전체에서 조항 번호의 줄기를 찾는다(D54 · D55).

손으로 친 번호는 하나만 보고 조항인지 목록인지 알 수 없다("1. 수평 확인"은 6.1 아래 목록일 수도, 1장일 수도 있다). 앞 번호 하나와만 견주면 한 번 잘못
받은 뒤의 조항이 모두 글로 떨어지므로, 후보를 다 모아 먼저 한 마디 번호를 장과 목록으로 나누고(_find_chapters), 번호가 가장 많이 이어지는 줄기를 고른다.
어느 쪽으로 읽든 번호 글자는 바꾸지 않는다. 값("5.0 mL")은 번호가 아니다 — 끝의 0을 떼는 것은 장으로 받았을 때뿐이다.
번호 꼴과 부록 규칙의 출처: sop-archivist backend/app/sop/paragraphs.py (2026-12-22, 다시 씀).
"""

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Any, NamedTuple

from app.word.types import ListNumber

MAX_HEADING_DEPTH = 6  # 방언의 제목 단계 수(D4) — 더 깊은 조항은 그 아래의 단계(번호 목록)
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
_BULLET_RE = re.compile(r"[•·▪◦‣ㆍ･]\s*|[-–—]\s+(?![\s\d])")  # "- 80도"의 줄표는 떼면 영하가 영상이 될 수 있고, □ ■ ○ ●는 고르는 칸일 수 있어 글로 둔다
_AUTO_ITEM_RE = re.compile(r"\(?(\d{1,3})[.)]?|([①-⑳])")
LINE_LETTER_RE = re.compile(r"([A-Z])(?:-(\d{1,3}))?")  # WI 줄 글자 — A · A-1

_OPERATOR = r"[~±×xX*/=<>≤≥–-]\s*\d|\(\s*[±~]|\([wv]/[wv]\)"
_UNIT_RE = re.compile(  # 뒤에 한글이 바로 붙어도 단위다("mL를")
    r"(?:m[lLgmMVAS]|cm|nm|kg|ng|[µμu][LgmMS]|㎖|㎎|㎏|㎜|㎝|m?bar|psig?|[kM]?Pa|℃|℉|°\s?[CF]?|%|％|pp[mb]|CFU|EU(?=/)|cP|k[VW]|k?Hz|rpm|RPM|mins?|minutes?|secs?|seconds?"
    r"|hours?|hrs?|days?|weeks?|months?|years?|times?|cycles?|Abs|m?mol)(?![A-Za-z])|" + _OPERATOR
)
_JOSA = r"을|를|로|으로|씩|간|마다|동안|이상|이하|미만|초과|이내|까지|부터|에서|보다|정도|당"
_WEAK_UNITS = r"(?:[LgmVAWMNhs](?![A-Za-z])|배|회|분|초|시간|일|주|개월|년|개|명|도|톤|리터|그램|미터)"
_WEAK_UNIT_RE = re.compile(rf"{_WEAK_UNITS}(?:(?![A-Za-z가-힣])|(?={_JOSA}))")  # "6.1 일 점검"은 제목이다
_ATTACHED_UNIT_RE = re.compile(_WEAK_UNITS)  # 빈칸 없이 붙은 "7.5도에서" — "6.1일반사항"일 수도 있다
_AMOUNT_RE = re.compile(r"이상|이하|미만|초과|이내|정도|까지|부터|보다")  # "7.0 이상이어야 한다."
_ATTACHED_JOSA_RE = re.compile(rf"(?:{_JOSA}|은|는|이|가|에|과|와|의|도)(?=\s|$|[.,)])")  # "7.0에 맞춘다."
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
    is_weak: bool = False  # 번호 뒤가 단위로도 읽힌다 — 제목 스타일이 걸렸어도 앞 조항을 곧장 이을 때만 조항이다
    is_decimal: bool = False  # "2.0"처럼 적은 장 번호(마디는 끝의 0을 뗀 것) — 손 번호 · 띠는 장마다 그렇게 적은 문서에서만 장이다


@dataclass(frozen=True)
class Candidate:
    """줄기 찾기의 재료 — 조항일 수 있는 줄, 또는 부록 제목(mark.kind == "appendix")."""

    mark: NumberMark
    rest: str  # 번호 뒤 글
    lang: str
    is_styled: bool  # 제목 스타일 · 개요 수준이 걸렸다
    line: int  # 문서 안 줄 차례


@dataclass(frozen=True)
class Chain:
    """줄기 찾기의 답 — 모두 후보의 자리다."""

    clauses: frozenset[int] = frozenset()  # 조항으로 받은 것
    lines: frozenset[int] = frozenset()  # 부록 제목이 아니라 본문의 한 줄인 "첨부 1 …"
    unsure: frozenset[int] = frozenset()  # 조항인지 목록의 항목이나 값인지 번호만으로 가를 수 없어 사람이 볼 것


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
        is_decimal = len(parts) > 1 and parts[-1] == 0
        if is_decimal and (number.is_multi_level or len(parts) > 2):
            return NumberMark("value", parts, label, source="auto", key=key, level=level)  # 0부터 세는 하위 번호(1.0 · 1.1) — 1장이 아니다
        is_outline = number.is_multi_level or number.has_clause_below or is_styled or len(parts) > 1
        typed = _TYPED_RE.match(text) or _TYPED_ONE_RE.match(text)  # 자동 번호를 손으로 한 번 더 친 줄
        length = typed.end() if typed is not None and read_parts(typed.group(1)) == parts else 0
        return NumberMark("clause", parts[:1] if is_decimal else parts, label, length, "auto" if is_outline else "list", key, level, is_decimal=is_decimal)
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
    if found := _BULLET_RE.match(text):
        return NumberMark("bullet", label=found.group().strip(), length=found.end(), key=("typed", found.group().strip()))
    return None


def _read_dotted_mark(text: str, found: re.Match[str]) -> NumberMark | None:
    label, rest = found.group().strip(), text[found.end() :]
    parts = read_parts(found.group(1)) or ()
    if not parts or parts[0] > MAX_CHAPTER:
        return None
    is_attached = len(parts) > 1 and not found.group()[-1].isspace()
    is_decimal = len(parts) > 1 and parts[-1] == 0
    is_amount = _WEAK_UNIT_RE.match(rest) or _AMOUNT_RE.match(rest) or is_attached and _ATTACHED_JOSA_RE.match(rest)
    if parts[0] == 0 or _UNIT_RE.match(rest) or is_decimal and (len(parts) > 2 or is_amount):
        return NumberMark("value", parts, label, found.end())
    is_weak = _WEAK_UNIT_RE.match(rest) is not None or is_attached and _ATTACHED_UNIT_RE.match(rest) is not None
    if is_weak and len(parts) > 1 and is_sentence(rest):  # "2.2 배로 희석한다."
        return NumberMark("value", parts, label, found.end())
    if is_decimal:  # "2.0 적용 범위" — 장을 n.0으로 적는 문서
        return NumberMark("clause", parts[:1], label, found.end(), key=("typed", "1.0"), is_decimal=True)
    return NumberMark("clause", parts, label, found.end(), key=("typed", "1."), is_weak=is_weak)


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

# 스타일 없는 한 마디 번호("3. …")가 장인지 목록의 항목인지 — 문서 전체를 두 뜻으로 읽어 보고 값이 큰 쪽을 고른다
_KNOWN_GAIN = 1.0  # 흔한 장 이름
_PROSE_COST = 0.7  # 문장이거나 긴 글 — 제목보다 항목에 가깝다
_UNTITLED_COST = 1.5  # 번호 없는 제목 스타일로 장을 여는 문서의 번호
_PLAIN_COST = 0.8  # 다른 장은 스타일 · 띠 · 여러 단 번호로 섰는데 이 줄만 아니다
_BODY_GAIN = 0.3  # 바로 아래에 글이 있다
_CUT_COST = 0.5  # 이어지던 목록을 여기서 끊고 장으로 본다 — 뒤에 번호가 하나 더 이어져야 이 값을 넘는다
_ITEM_NAME_COST = 0.5  # 흔한 장 이름을 목록 항목으로 본다
_ITEM_PROSE_GAIN = 0.3  # 문장인 항목
_TIGHT_GAIN = 0.3  # 앞 항목 바로 아래 줄이다
_LONELY_COST = 0.5  # 장이 하나도 없이 항목마다 글이 딸린 목록 — 그 번호가 장일 것이다
_LOOSE_COST = 0.8  # 붙여 쓰던 목록인데 이 항목만 글을 사이에 두고 떨어져 있다
_TAIL_COST = 0.5  # 붙여 쓰던 목록인데 이 항목 아래에만 글이 있다
_ODD_COST = 0.7  # 장도 목록도 아닌 번호 — 같은 "3. …"이 둘이면 하나는 목록의 셋째 항목이다
_AGREE_GAIN = 0.5  # 지금 장의 하위 조항이 나왔다
_DISAGREE_COST = 1.0  # 다른 장의 하위 조항이 나왔다
_SURE_MARGIN = 1.0  # 두 뜻의 값이 이만큼 벌어지면 묻지 않는다
_MAX_PATHS = 6  # 함께 따라가는 읽는 법의 수 — 갈래는 목록 길이가 장 번호와 같을 때만 생겨 보통 한둘이다


def find_clauses(candidates: Sequence[Candidate], *, has_titles: bool = False, line_count: int = 0) -> Chain:
    """조항으로 받을 후보 — 제목 스타일이 걸린 번호는 줄기 밖이어도 받는다(차례는 번호 검사가 본다). 부록 안의 번호와 값일 수 있는 번호("10 분")는 줄기에 있을 때만.

    has_titles는 번호 없는 제목 스타일로 장을 여는 문서인지 — 그런 문서에서 "1. 보안경"은 장이 아니라 목록이다. line_count는 문서의 줄 수(마지막 후보 아래에
    글이 있는지 본다).
    """
    return _ChainFinder(candidates, has_titles=has_titles, line_count=line_count).find()


class _Path(NamedTuple):
    """번호를 여기까지 장과 목록으로 나눠 읽은 한 가지 길."""

    score: float = 0.0
    chapter: int = 0  # 지금 장(아직 없으면 0)
    at: int = -1  # 그 장을 연 후보의 자리
    is_strong: bool = False  # 그 장이 스타일 · 띠 · 여러 단 자동 번호로 섰다
    run: int = 0  # 열린 목록의 마지막 번호(없으면 0)
    key: tuple[str, ...] = ()  # 그 목록
    line: int = 0  # 그 마지막 항목의 줄
    is_tight: bool = True  # 그 목록의 항목들이 사이에 글 없이 붙어 있다
    trail: tuple[Any, ...] = ()  # (앞의 것, 자리, chapter | item | sub, 그 앞의 장, 장으로 본 값 − 목록으로 본 값(한 뜻뿐이면 None))


class _ChainFinder:
    """점수가 가장 큰 번호 줄기 — 후보마다 "이 번호로 끝나는 가장 좋은 줄기"를 앞에서부터 적어 간다(후보 수에 비례하는 시간)."""

    def __init__(self, items: Sequence[Candidate], *, has_titles: bool, line_count: int) -> None:
        self.items = items
        self.has_titles = has_titles
        self.line_count = line_count
        self.scores: dict[int, float] = {}
        self.back: dict[int, int | None] = {}
        self.exact: dict[tuple[int, ...], int] = {}  # 그 번호로 끝나는 가장 좋은 줄기의 끝
        self.under: dict[tuple[int, ...], int] = {}  # 그 번호와 그 아래 조항으로 끝나는 것 — 6.1.3 다음의 6.2를 6.1에서 잇는다
        self.best: int | None = None
        clauses = [item for item in items if item.mark.kind == "clause"]
        self.origin = next((item for item in clauses if item.mark.parts == (1,)), clauses[0] if clauses else None)
        self.has_styled = sum(item.is_styled for item in clauses) >= 2  # 스타일로 장을 여는 문서에서 스타일 없는 "1."은 목록이다
        self.set_starts = {index for index, item in enumerate(items) if self._starts_set(item)}
        self.unsure: set[int] = set()
        self.chapters = self._find_chapters()  # 한 마디 번호 가운데 장으로 읽은 것

    def find(self) -> Chain:
        styled: set[int] = set()
        lines: set[int] = set()
        opened: list[int] = []  # 열린 부록 제목들 — 본문 번호가 이어지면 그 가운데 스타일 없는 줄은 본문이었다
        own: dict[tuple[int, ...], bool] = {}  # 부록 안에서 센 번호(윗마디까지) → 스타일 · 띠로 센 것인가
        inside: set[int] = set()  # 부록의 번호로 둔 것 — 본문의 장인지는 묻지 않는다
        torn: set[int] = set()  # 부록의 번호로도 본문의 번호로도 이어지는 것
        for index, item in enumerate(self.items):
            if item.mark.kind == "appendix":
                if self._is_lone_line(index):
                    lines.add(index)
                else:
                    opened.append(index)
                    own = {}
                continue
            if opened:
                resumes = self._resumes(index, opened, own)
                if not resumes:  # 부록은 번호를 1부터 다시 매긴다 — 받으면 본문 조항과 겹쳐 얼림이 막힌다
                    (torn if resumes is None else inside).add(index)
                    own.update({item.mark.parts[:depth]: self._is_strong(item) for depth in range(1, len(item.mark.parts) + 1)})
                    continue
                if index not in self.set_starts:
                    lines.update(spot for spot in opened if not self._is_strong(self.items[spot]))
                opened = []
            weight = self._weigh(index)
            if weight is None:
                continue
            if item.is_styled and not item.mark.is_weak:
                styled.add(index)
            value, source = self._find_link(index)
            self._keep(index, item.mark.parts, weight + value, source)
        chain: set[int] = set()
        at = self.best if self.best is not None and self.scores[self.best] > 0 else None
        while at is not None:
            chain.add(at)
            at = self.back[at]
        kept = chain | styled
        values = {index for index in kept if self.items[index].mark.is_weak and not self.items[index].mark.label.endswith(".")}  # "2.2 배 희석액" — 값일 수도 있다
        return Chain(frozenset(kept), frozenset(lines), frozenset(self.unsure - inside | torn | values))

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

    def _has_body(self, index: int) -> bool:
        """바로 아래 줄이 다른 번호가 아니라 글 · 표 · 그림인가."""
        following = self.items[index + 1].line if index + 1 < len(self.items) else self.line_count
        return following - self.items[index].line > 1

    def _starts_set(self, item: Candidate) -> bool:
        """처음 번호로 돌아온 곳이 둘째 언어 세트의 시작인가 — 띠 표 · Chapter이거나, 1장 이름이거나, 같은 꼴로 언어만 바뀌었다."""
        origin = self.origin
        if origin is None or item is origin or item.mark.parts != origin.mark.parts:
            return False
        if item.mark.source in ("band", "chapter") or _has_name(item.rest, FIRST_SECTIONS):
            return True
        same_form = (item.mark.source, item.is_styled) == (origin.mark.source, origin.is_styled)
        return same_form and bool(item.lang and origin.lang) and item.lang != origin.lang

    def _is_twin(self, first: int, index: int) -> bool:
        """한/영을 연달아 쓴 문서에서 같은 번호의 두 줄인가 — "1. 목적" 바로 아래의 "1. Purpose"."""
        before, item = self.items[first], self.items[index]
        return first >= 0 and before.mark.parts == item.mark.parts and before.lang != item.lang and item.line - before.line <= _TWIN_LINES

    def _is_amount(self, item: Candidate) -> bool:
        """ "5.0 염산"은 장마다 .0을 붙이는 문서에서만 장이다 — 자동 번호와 제목 스타일은 꼴로 정한 것이라 믿는다."""
        is_typed = item.mark.source != "auto" and not item.is_styled
        return item.mark.is_decimal and is_typed and not (self.origin is not None and self.origin.mark.is_decimal)

    # --- 부록 ---

    def _is_lone_line(self, index: int) -> bool:
        """아래에 아무것도 없는 "첨부 1 …" — 첨부 목록의 한 줄이다. 바로 아래의 다른 언어 짝("Appendix 1 …")은 그 짝의 아래를 본다."""
        item = self.items[index]
        if self._is_strong(item) or self._has_body(index):
            return False
        after = self.items[index + 1] if index + 1 < len(self.items) else None
        if after is None or after.mark.kind != "appendix":
            return after is None
        is_twin = after.lang != item.lang and re.findall(r"\d+", after.mark.label) == re.findall(r"\d+", item.mark.label)
        return not (is_twin and (self._is_strong(after) or self._has_body(index + 1)))

    def _resumes(self, index: int, opened: Sequence[int], own: dict[tuple[int, ...], bool]) -> bool | None:
        """부록이 끝나고 본문 번호로 돌아왔나 — 둘째 세트이거나, 부록이 제 번호로 센 것이 아닌데 앞 조항을 잇는 번호다. 두 쪽을 다 이으면 None(부록에 둔다)."""
        item = self.items[index]
        parts, is_strong = item.mark.parts, self._is_strong(item)
        if not is_strong and (index not in self.chapters if len(parts) == 1 else item.mark.is_weak):
            return None if index in self.unsure and self._continues(parts) else False
        if index in self.set_starts:
            return True
        if not self._continues(parts):
            return False
        if set(parts) == {1}:
            return not own and not any(self._is_strong(self.items[spot]) for spot in opened)
        before = parts[:-1] if parts[-1] == 1 else (*parts[:-1], parts[-1] - 1)
        is_own = own.get(before, own.get(parts[:-1]) if len(parts) > 1 and not self._continues(parts, gap=0) else None)
        if is_own is None or is_strong and not is_own:
            return True
        is_sure = index in self.chapters and index not in self.unsure and not is_strong  # 부록 번호도 잇지만 흔한 장 이름이거나 하위 조항이 따른다
        return True if is_sure else None

    def _continues(self, parts: tuple[int, ...], gap: int = _GAP_LIMIT) -> bool:
        """부록 앞의 줄기 끝에서 이어지는 번호인가 — 5.1 다음의 5.1.1 · 5.2 · 6. gap은 건너뛴 것으로 볼 번호 수."""
        last = self.items[self.best].mark.parts if self.best is not None else ()
        depth = len(parts) - 1
        return parts[:depth] == last[:depth] and 0 < parts[depth] - (last[depth] if depth < len(last) else 0) <= gap + 1

    # --- 장과 목록 가르기 ---

    def _find_chapters(self) -> set[int]:
        """한 마디 번호 가운데 장 — N장의 목록이 N번에서 끝나면 다음 장 N+1은 그 목록의 항목으로도 읽힌다. 두 뜻을 함께 따라가, 뒤의 번호까지 가장 잘 설명하는
        쪽을 고른다(목록이었다면 진짜 N+1장이 뒤에 또 나온다). 값이 비슷하고 뒤의 번호도 가려 주지 않으면 unsure에 남긴다."""
        paths = [_Path()]
        for index, item in enumerate(self.items):
            if item.mark.kind != "clause" or self._is_amount(item):
                continue
            found: dict[tuple[int, int, tuple[str, ...]], _Path] = {}
            for path in paths:
                for option in self._extend(path, index):
                    state = (option.chapter, option.run, option.key)
                    if state not in found or option.score > found[state].score:
                        found[state] = option
            paths = sorted(found.values(), key=lambda path: -path.score)[:_MAX_PATHS]
        return self._pick_chapters(paths[0].trail)

    def _pick_chapters(self, trail: tuple[Any, ...]) -> set[int]:
        chapters: set[int] = set()
        following = below = 0  # 이 뒤에 처음 나오는 장, 그 전에 나오는 하위 조항의 장
        while trail:
            trail, index, kind, before, margin = trail
            value = self.items[index].mark.parts[0]
            if kind == "sub":
                following, below = following if before == value else value, value
            elif kind == "item":
                if margin is not None and margin > -_SURE_MARGIN and not 0 < following <= value and below != before:
                    self.unsure.add(index)
            else:
                chapters.add(index)
                if margin is not None and margin < _SURE_MARGIN and below != value:
                    self.unsure.add(index)
                following, below = 0 if index in self.set_starts else value, 0
        return chapters

    def _extend(self, path: _Path, index: int) -> Iterator[_Path]:
        """이 번호를 읽는 법마다 길 하나."""
        item = self.items[index]
        mark, value = item.mark, item.mark.parts[0]
        if len(mark.parts) > 1 or self._is_strong(item):
            yield self._pass_anchor(path, index)
            return
        continues = path.run > 0 and value == path.run + 1 and mark.key == path.key
        chapter = self._weigh_chapter(path, index, continues=continues)
        listed = self._weigh_item(path, index, continues=continues) if continues or value == 1 else None
        margin = chapter - listed if continues and chapter is not None and listed is not None else None
        if listed is not None:
            is_tight = value == 1 or path.is_tight and item.line - path.line == 1
            yield path._replace(
                score=path.score + listed, run=value, key=mark.key, line=item.line, is_tight=is_tight, trail=(path.trail, index, "item", path.chapter, margin)
            )
        if chapter is not None and chapter > 0:
            yield _Path(path.score + chapter, value, index, trail=(path.trail, index, "chapter", path.chapter, margin))
        elif listed is None:
            yield path._replace(score=path.score - _ODD_COST)

    def _pass_anchor(self, path: _Path, index: int) -> _Path:
        """여러 마디 조항과 스타일 · 띠로 선 장 — 뜻이 하나라 갈래가 없고, 앞에서 고른 뜻이 맞았는지 알려 준다."""
        item = self.items[index]
        value, gap, is_strong = item.mark.parts[0], item.mark.parts[0] - path.chapter - 1, self._is_strong(item)
        is_new = not path.chapter or gap >= 0 or index in self.set_starts or self._is_twin(path.at, index)
        if item.mark.is_weak and value not in (path.chapter, path.chapter + 1):
            return path  # 제목 스타일이 걸린 "10 분 동안 젓는다" — 앞 장을 곧장 잇지 않으면 값이다
        if len(item.mark.parts) == 1:
            gain = _WEIGHTS["auto"] if is_new else -_DISAGREE_COST
            return _Path(path.score + gain, value, index, True, trail=(path.trail, index, "chapter", path.chapter, None))
        if not is_strong and (item.mark.is_weak or is_sentence(item.rest) or gap > _GAP_LIMIT):
            return path  # "2.5 배로 묽힌다." — 조항인지 모르는 번호는 근거가 아니다
        trail = (path.trail, index, "sub", path.chapter, None)
        if value == path.chapter:
            keeps_run = path.key[:1] == ("auto",)  # 자동 번호 목록은 하위 조항을 넘어서도 이어 센다
            return path._replace(score=path.score + _AGREE_GAIN, run=path.run if keeps_run else 0, trail=trail)
        cost = _DISAGREE_COST if path.chapter and index not in self.set_starts else 0.0
        if is_new or is_strong:
            return _Path(path.score - cost, value, index, is_strong, trail=trail)
        return path._replace(score=path.score - cost, trail=trail)

    def _weigh_title(self, index: int) -> float:
        """한 마디 번호의 글이 얼마나 장 제목다운가."""
        item = self.items[index]
        is_known = _has_name(item.rest, _KNOWN_SECTIONS)
        is_prose = is_sentence(item.rest) or len(item.rest) > MAX_TITLE_CHARS or item.mark.is_weak
        return 1.0 + (_KNOWN_GAIN if is_known else 0.0) - (_PROSE_COST if is_prose else 0.0) - (_UNTITLED_COST if self.has_titles and not is_known else 0.0)

    def _weigh_chapter(self, path: _Path, index: int, *, continues: bool) -> float | None:
        """장으로 읽는 값 — 이 길에서 장일 수 없으면 None."""
        item = self.items[index]
        value, gap = item.mark.parts[0], item.mark.parts[0] - path.chapter - 1
        if not item.rest:
            return None
        if self._is_twin(path.at, index):
            cost = 0.0
        elif index in self.set_starts:
            cost = _RESTART_COST
        elif not path.chapter:
            cost = 0.0 if value == 1 else _START_COST
        elif 0 <= gap <= _GAP_LIMIT:
            cost = gap * _GAP_COST
        else:
            return None
        cost += (_PLAIN_COST if path.is_strong or self.has_styled else 0.0) + (_CUT_COST if continues else 0.0)
        return self._weigh_title(index) + (_BODY_GAIN if self._has_body(index) else 0.0) - cost

    def _weigh_item(self, path: _Path, index: int, *, continues: bool) -> float:
        """목록의 항목으로 읽는 값."""
        item = self.items[index]
        gain = 1.0 + (_ITEM_PROSE_GAIN if is_sentence(item.rest) else 0.0) - (_ITEM_NAME_COST if _has_name(item.rest, _KNOWN_SECTIONS) else 0.0)
        if not path.chapter and self._has_body(index):
            gain -= _LONELY_COST
        if not continues:
            return gain
        is_tight_list = path.is_tight and path.run > 1
        if item.line - path.line != 1:
            return gain - (_LOOSE_COST if is_tight_list else 0.0)
        return gain + _TIGHT_GAIN - (_TAIL_COST if is_tight_list and self._has_body(index) else 0.0)

    # --- 잇기 ---

    def _weigh(self, index: int) -> float | None:
        """줄기에 넣을 값 — 조항일 수 없으면 None."""
        item, mark = self.items[index], self.items[index].mark
        if self._is_amount(item):
            return None
        weight = _WEIGHTS[mark.source] + (1.5 if item.is_styled else 0.0) + (0.5 if len(mark.parts) > 1 else 0.0)
        if len(mark.parts) == 1 and not self._is_strong(item):
            if index not in self.chapters:
                return None
            weight = max(self._weigh_title(index) - (_PLAIN_COST if self.has_styled else 0.0), 0.1)
        return min(weight, 0.3) if mark.is_weak else weight

    def _find_link(self, index: int) -> tuple[float, int | None]:
        """이 번호 앞에 올 가장 좋은 줄기 — (그 줄기의 점수 − 잇는 값, 끝 자리). 이을 수 없으면 새로 시작한다."""
        item = self.items[index]
        parts = item.mark.parts
        options: list[tuple[float, int]] = []

        def offer(table: dict[tuple[int, ...], int], key: tuple[int, ...], cost: float) -> None:
            if (found := table.get(key)) is not None:
                options.append((self.scores[found] - cost, found))

        twin = self.exact.get(parts)
        if twin is not None and self._is_twin(twin, index):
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
            if index in self.set_starts:
                options.append((self.scores[self.best] - _RESTART_COST, self.best))
            if self._is_strong(item) and not item.mark.is_weak and self.items[self.best].mark.parts < parts:
                options.append((self.scores[self.best] - _JUMP_COST, self.best))
        start = 0.0 if parts in ((1,), (1, 1)) else -_START_COST
        value, source = max(options, default=(start, -1))
        return (value, source) if source >= 0 and value >= start else (start, None)
