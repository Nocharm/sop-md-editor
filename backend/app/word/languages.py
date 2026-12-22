"""두 언어 배치 — Word 하나에 국문과 영문이 어떻게 놓였는지 정하고 언어마다의 줄기로 가른다(D58).

배치는 한 언어 · 세트 둘(앞뒤로 한 벌씩) · 연달아(줄마다 번갈아) · 두 열 표다. 잘못 보면 문서가 통째로 틀리므로 근거가 모자라면 한 언어로 두고(글은 모두 한
원문에 남는다) 사람에게 알린다. 다른 언어 글이 섞였다는 것만으로는 두 언어로 보지 않는다 — 한국어 문서의 영어 제목 · 영어 표 · 약어 목록에는 번역 짝이 없다.
"""

import itertools
import re
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field, replace

from app.word.bilingual import HANGUL_RE, LENGTH_RATE, SplitLine, count_words, split_line
from app.word.blocks import Block
from app.word.pairing import (
    WEAK_SCORE,
    WINDOW,
    Row,
    Strand,
    align,
    group_neighbors,
    is_same_table,
    measure_likeness,
    pair_neighbors,
    pair_sets,
    read_section,
    score_pair,
    share_block,
)
from app.word.text import DOC_NO_LINE_RE, Finding, detect_lang, make_pieces, read_plain

KO_ONLY, EN_ONLY, SETS_KO_EN, SETS_EN_KO, INTERLEAVED, COLUMNS = "ko_only", "en_only", "sets_ko_en", "sets_en_ko", "interleaved", "columns"
LAYOUTS = (KO_ONLY, EN_ONLY, SETS_KO_EN, SETS_EN_KO, INTERLEAVED, COLUMNS)  # 사람이 고를 수 있는 배치 — docs/architecture/word-import-api.md의 ImportLayout
_SET_ORDERS = {SETS_KO_EN: ("ko", "en"), SETS_EN_KO: ("en", "ko")}

# 세트 둘
MIN_SET = 3  # 세트 하나의 블록 수
RESTART_PURITY = 0.78  # 조항 번호가 되돌아간 자리의 앞뒤가 저마다 한 언어인 정도 — 국문 세트의 제목 · 표 머리가 영어인 회사 템플릿이 0.8쯤이다
HALVES_PURITY = 0.65  # 앞뒤의 조항 번호가 거의 같거나 언어 절반을 가르는 스타일 이름 · 책갈피가 있으면 이만큼이어도 된다
PLAIN_PURITY = 0.9  # 번호로 확인할 수 없는 자리의 순도 — 번호가 있어도 이만큼이면 확신한다
OWN_SHARE = 0.4  # 세트 하나에서 제 언어의 비율 — 한 언어 문서에서 번호가 되풀이된 자리를 세트로 보지 않게
SAME_NUMBERS = 0.8  # 두 세트의 조항 번호가 거의 같다고 볼 비율(많은 쪽에 견줌)
MIN_LIKENESS = 0.95  # 짝들의 평균 글 점수 — 번역인 두 세트는 대개 1.5를 넘고(열 줄 남짓한 문서도 1.0), 장 번호만 같은 남남(국문 절차 + 영문 장비 설명서)은 0.3쯤이다
HEADING_WEIGHT = 0.34  # 언어를 셀 때 제목 하나의 무게(문단 = 1) — 본문은 국문인데 제목만 영어인 세트가 흔하다
# 연달아
MIN_SHARE = 0.15  # 적은 쪽 언어의 줄이 이보다 적으면 한 언어 문서다
TWIN_SHARE = 0.6  # 적은 쪽 언어의 줄 가운데 바로 곁에 번역 짝이 있는 비율 — 연달아 쓴 문서는 거의 모두, 이름 · 약어가 섞인 문서는 거의 없다
SURE_TWINS, SURE_SHARE = 4, 0.3  # 확신하려면 있어야 할 짝의 수와 적은 쪽 언어의 비율 — 화면 글을 군데군데 영어로 옮겨 적은 국문 문서도 짝처럼 보인다
MIN_TWIN_SCORE = -1.5  # 곁의 줄이 번역 짝으로 보이는 점수(pairing.score_pair) — 짝을 짓는 것이 아니라 꼴을 세는 것이라 너그럽게
# 한 언어
GUESS_SHARE = 0.2  # 한 언어로 봤는데 다른 언어 글(글자 수)이 이보다 많으면 사람에게 배치를 묻는다

_FUNCTION_WORD_RE = re.compile(r"(?<![A-Za-z])(?:the|an?|of|to|in|on|for|and|or|is|are|with|by|at|from|be|shall|must|not)(?![A-Za-z])", re.IGNORECASE)
_KOREAN_END_RE = re.compile(r"(?:다|요|오|것|함|음|임)[.!?)\]\"'”’\s]*$")
_JOINED_WORD_RE = re.compile(r"[A-Za-z0-9][가-힣]")  # "START를" — 영어 이름에 조사가 붙었으면 한국어 문장이다
_TEXT_KINDS = ("heading", "para")


@dataclass(frozen=True)
class Layout:
    """읽은 배치 — counts는 판정에 쓴 수(이름은 layout.…, 글은 없다)."""

    name: str
    is_sure: bool = True
    counts: Counter[str] = field(default_factory=Counter)

    @property
    def langs(self) -> tuple[str, ...]:
        """만들 원문의 언어 — PDF가 찍는 차례(영어 → 국문)."""
        return {KO_ONLY: ("ko",), EN_ONLY: ("en",)}.get(self.name, ("en", "ko"))

    @property
    def has_sets(self) -> bool:
        """앞뒤로 두 세트인가 — 언어마다 번호를 따로 센다."""
        return self.name in _SET_ORDERS


def split_languages(blocks: Sequence[Block], *, pinned: str | None = None, has_halves: bool = False) -> tuple[Layout, list[Row]]:
    """블록 줄기 → (배치, 번역 짝의 행). pinned는 사람이 고른 배치, has_halves는 문서에 언어 절반을 가르는 스타일 · 책갈피가 있는지."""
    strands = [Strand(block, _read_block_lang(block), block.pair_row) for block in blocks]
    counts = Counter({f"layout.{lang}_blocks": sum(strand.lang == lang for strand in strands) for lang in ("ko", "en")})
    if pinned in (KO_ONLY, EN_ONLY):
        return Layout(pinned, counts=counts), _make_single_rows(strands, pinned)
    halves = _find_halves(strands, _SET_ORDERS.get(pinned or ""), has_halves=has_halves) if pinned in (None, *_SET_ORDERS) else None
    if halves is not None:
        rows = _pair_halves(strands, halves)
        likeness = measure_likeness(rows)
        counts.update({"layout.set_purity": round(halves.purity * 100), "layout.likeness": max(round(likeness * 100), 0)})
        return Layout(halves.name, pinned is not None or halves.is_sure and likeness >= MIN_LIKENESS, counts), rows
    lines = _split_lines(strands, takes_all=False)
    columns, plain = ([strand for strand in lines if bool(strand.block.pair_row) is is_column] for is_column in (True, False))
    has_columns = len({strand.block.pair_row for strand in columns}) > sum(bool(strand.lang) for strand in plain)
    seen = columns if has_columns else plain  # 용어집 표 하나가 두 언어라고 문서가 두 언어는 아니다
    twins, others = _count_twins(seen)
    counts.update({"layout.twins": twins, "layout.others": others, "layout.column_blocks": len(columns)})
    size = sum(bool(strand.lang) for strand in seen)
    is_mixed = others >= MIN_SHARE * size and twins >= TWIN_SHARE * others and twins >= (1 if any(strand.tie for strand in seen) else 2)
    if pinned is None and not is_mixed:
        return _choose_single(strands, counts)
    name = pinned or (COLUMNS if has_columns else INTERLEAVED)
    is_sure = pinned is not None or twins >= SURE_TWINS and others >= SURE_SHARE * size
    lines = _split_lines(strands, takes_all=True)
    return Layout(name, is_sure, counts), pair_neighbors(lines, _find_lead(lines))


def _choose_single(strands: Sequence[Strand], counts: Counter[str]) -> tuple[Layout, list[Row]]:
    texts = [strand for strand in strands if strand.block.kind in _TEXT_KINDS] or strands  # 표지 · 자료 표는 한국어 문서에서도 흔히 영어다
    texts = [strand for strand in texts if strand.lang == "ko" or count_words(strand.traits.text)]  # "CONFIDENTIAL" 같은 표시는 번역할 글이 아니다
    ko, en = (sum(strand.traits.size * _weigh(strand) for strand in texts if strand.lang == lang) for lang in ("ko", "en"))
    en /= LENGTH_RATE  # 같은 말을 영문으로 쓰면 그만큼 길다
    name = EN_ONLY if en > ko else KO_ONLY
    return Layout(name, min(ko, en) <= GUESS_SHARE * (ko + en), counts), _make_single_rows(strands, name)


def _make_single_rows(strands: Sequence[Strand], name: str) -> list[Row]:
    return [Row(strand.block, None) if name == EN_ONLY else Row(None, strand.block) for strand in strands]


# --- 블록의 언어 ---


def _read_block_lang(block: Block) -> str:
    """블록의 언어 — 두 열 표에서 온 것은 열이 정했고, 표는 칸의 다수다."""
    if block.pair_row or not block.lang:
        return block.lang
    if block.table is None:
        return _read_text_lang(read_plain(block.pieces) or " ".join([*map(read_plain, block.captions), *block.texts]))
    texts = [" ".join(map(read_plain, cell.lines)) for row in block.table.rows for cell in row]
    votes = Counter(_read_text_lang(text) for text in texts if HANGUL_RE.search(text) or count_words(text))  # "20 °C" · "10 min"은 어느 언어도 아니다 — 세면 국문 규격 표가 영문이 된다
    return "en" if votes["en"] > votes["ko"] else "ko" if votes["ko"] else ""


def _read_text_lang(text: str) -> str:
    """detect_lang은 한글이 하나라도 있으면 국문이다 — 영문 속의 한글 이름("Contact 홍길동 for help." · "Manufacturer: 한일과학")은 영문으로 돌린다."""
    lang = detect_lang(text)
    if lang != "ko" or _JOINED_WORD_RE.search(text) or not re.search(r"[A-Za-z]{3}", text):
        return lang
    words = text.split()
    hangul = sum(HANGUL_RE.search(word) is not None for word in words)
    latin = sum(re.search(r"[A-Za-z]{2}", word) is not None and HANGUL_RE.search(word) is None for word in words)
    label, colon, _ = text.partition(":")
    has_english_label = bool(colon) and hangul == 1 and HANGUL_RE.search(label) is None and re.search(r"[A-Za-z]{3}", label) is not None
    function_words = len(_FUNCTION_WORD_RE.findall(text))
    is_mostly_latin = latin > 2 * hangul or function_words > 1 and not _KOREAN_END_RE.search(text)  # "applies to 서울 공장 and 대전 연구소." — 이름이 여럿인 영문
    is_english = is_mostly_latin and function_words > 0 and split_line(make_pieces(text)) is None
    return "en" if has_english_label or is_english else "ko"


# --- 세트 둘 ---


@dataclass(frozen=True)
class _Halves:
    name: str
    start: int  # 첫 세트의 첫 블록 — 그 앞(표지 · 변경 요약)은 두 언어가 함께 쓴다
    end: int  # 첫 세트가 끝나는 자리
    middle: int  # 둘째 세트의 첫 블록 — end보다 앞이면 그 사이의 줄은 어느 세트의 것인지 몰라 두 세트에 다 둔다
    purity: float
    is_sure: bool


def _find_halves(strands: Sequence[Strand], order: tuple[str, str] | None, *, has_halves: bool) -> _Halves | None:
    """앞뒤로 나뉜 두 세트의 경계 — 조항 번호가 되돌아가고 앞뒤의 언어가 다른 자리. order는 사람이 고른 차례로, 그때는 꼴을 묻지 않고 가장 나은 경계를 쓴다."""
    heads = [index for index, strand in enumerate(strands) if strand.block.parts]
    restarts = {at for before, at in itertools.pairwise(heads) if strands[at].block.parts <= strands[before].block.parts}
    cuts = _iter_cuts(strands, heads[0] if heads else 0, [order] if order else list(_SET_ORDERS.values()))
    for cut in sorted(cuts, key=lambda cut: (cut.at not in restarts or cut.purity < HALVES_PURITY, -cut.purity, cut.at)):  # 번호가 되돌아간 자리부터
        is_restart, has_same = cut.at in restarts, cut.alike >= SAME_NUMBERS
        limit = PLAIN_PURITY if not is_restart else HALVES_PURITY if has_halves or has_same else RESTART_PURITY
        is_twin = cut.is_even or is_restart and (has_halves or cut.alike >= 0.5)  # 글의 양도 조항도 반이 안 되면 번역이 아니라 붙임이다
        is_split = min(cut.shares) >= OWN_SHARE and min(cut.at - cut.start, len(strands) - cut.at) >= MIN_SET and is_twin
        if not order and not (cut.purity >= limit and is_split):
            continue
        if not order and cut.overlap < 0.5:
            return None  # 앞은 1 ~ 5장, 뒤는 6 ~ 9장 — 언어가 바뀌었을 뿐 번역이 아니다
        start, end, middle = _find_starts(strands, cut.start, cut.at, cut.langs)
        name = next(name for name, langs in _SET_ORDERS.items() if langs == cut.langs)
        return _Halves(name, start, end, middle, cut.purity, has_halves or is_restart and cut.purity >= (RESTART_PURITY if has_same else PLAIN_PURITY))
    return None


@dataclass(frozen=True)
class _Cut:
    """앞뒤로 나눠 본 자리 하나 — at 바로 앞에 이어진 뒤 언어의 글(둘째 세트의 표지)은 뒤쪽으로 센다."""

    start: int  # 앞쪽의 첫 조항 — 그 앞의 표지는 흔히 영어뿐이라 세지 않는다
    at: int
    langs: tuple[str, str]
    purity: float  # 앞의 앞 언어 + 뒤의 뒤 언어가 전체에서 차지하는 비율
    shares: tuple[float, float]  # 앞 · 뒤에서 제 언어의 비율
    is_even: bool  # 앞뒤의 글도 제목도 두 배 넘게 차이 나지 않는다 — 국문 문서 끝의 영어 참고 목록 · 붙임은 제목이 없거나 짧다
    overlap: float  # 앞뒤에 다 있는 조항 번호의 비율 — 적은 쪽에 견줌(_compare_numbers)
    alike: float  # 같은 수를 많은 쪽에 견줌


def _iter_cuts(strands: Sequence[Strand], head: int, orders: Sequence[tuple[str, str]]) -> Iterator[_Cut]:
    """나눌 수 있는 자리 모두 — 뒤 언어의 블록이 시작하는 곳마다. head는 번호 있는 첫 제목의 자리."""
    sums = {
        lang: list(itertools.accumulate((_weigh(strand) if strand.lang == lang else 0.0 for strand in strands), initial=0.0)) for lang in ("ko", "en")
    }
    titles = list(itertools.accumulate((strand.block.kind == "heading" for strand in strands), initial=0))
    same = _compare_numbers(strands)
    edges = {"ko": 0, "en": 0}  # 그 언어의 글만 이어진 마지막 구간의 시작
    for at in range(1, len(strands)):
        start = head if head < at else 0
        if strands[at - 1].lang:
            edges["ko" if strands[at - 1].lang == "en" else "en"] = at
        for langs in orders:
            edge = max(edges[langs[1]], start)
            left, right = ({lang: values[edge] - values[start] for lang, values in sums.items()}, {lang: values[-1] - values[edge] for lang, values in sums.items()})
            before, after = sum(left.values()), sum(right.values())
            first, second = left[langs[0]], right[langs[1]]
            counts = (titles[at] - titles[start], titles[-1] - titles[at])
            is_even = all(min(pair) * 2 >= max(pair) for pair in ((first, second), counts))
            if before and after and (strands[at].block.parts or strands[at].lang == langs[1]):
                yield _Cut(start, at, langs, (first + second) / (before + after), (first / before, second / after), is_even, *same[at])


def _compare_numbers(strands: Sequence[Strand]) -> list[tuple[float, float]]:
    """자리마다 그 앞과 뒤의 조항 번호가 얼마나 같은가 — (적은 쪽에 견준 비율, 많은 쪽에 견준 비율). 한쪽에 번호가 없으면 막지도 돕지도 않게 (1, 0)."""
    spots: dict[tuple[int, ...], list[int]] = {}
    for index, strand in enumerate(strands):
        if strand.block.parts:
            spots.setdefault(strand.block.parts, []).append(index)
    firsts, lasts = (Counter(places[end] for places in spots.values()) for end in (0, -1))
    before, after = 0, len(spots)  # 앞 · 뒤에 있는 번호의 가짓수
    out = [(1.0, 0.0)]
    for index in range(len(strands)):
        before, after = before + firsts[index], after - lasts[index]
        both = before + after - len(spots)
        out.append((both / min(before, after), both / max(before, after)) if before and after else (1.0, 0.0))
    return out


def _weigh(strand: Strand) -> float:
    """언어를 셀 때의 무게 — 그림 · 도형은 세지 않는다."""
    return {"heading": HEADING_WEIGHT, "para": 1.0, "table": 1.0}.get(strand.block.kind, 0.0)


def _find_starts(strands: Sequence[Strand], first: int, second: int, langs: tuple[str, str]) -> tuple[int, int, int]:
    """(첫 세트의 시작, 첫 세트의 끝, 둘째 세트의 시작) — first · second는 두 세트의 첫 조항이다.

    둘째 세트의 첫 조항 바로 앞에 있는 줄은 그 세트의 표지("Process Flow" · 문서 이름)일 수도, 앞 세트의 마지막 줄(영어 참고 목록)일 수도 있다. 앞의 표지와 둘째 세트의
    마지막 조항에 맞춰 보고 짝이 더 생기는 쪽에 둔다. 그래도 모르는 줄은 두 세트에 다 둔다 — 한 언어에서 조용히 사라지는 것보다 사람이 하나를 지우는 것이 낫다.
    """
    low = second
    while low - 1 > first and _can_open_set(strands[low - 1], langs[1]):
        low -= 1
    region = strands[low:second]
    covers = _match_covers(strands[:first], region, langs)
    tails = _match_tails(strands, first, low, second, langs)
    gains = [len(covers) + sum(strand.block.is_title and index not in covers for index, strand in enumerate(region))]  # 모두 둘째 세트의 표지로 볼 때 생기는 짝 — 제목 줄은 짝이 머리 칸에 있다
    for index, strand in enumerate(region):
        gains.append(gains[-1] + (index in tails) - (index in covers or strand.block.is_title))
    best = [index for index, gain in enumerate(gains) if gain == max(gains)]
    low_cut, high_cut = best[0], best[-1]
    if low_cut == 0 and strands[low - 1].block.kind == "heading":
        low_cut = high_cut  # 앞 세트 마지막 제목의 본문이다(약어 목록)
    while low_cut < high_cut and region[low_cut].block.kind not in _TEXT_KINDS:
        low_cut += 1  # 앞 세트 끝의 표 · 그림이다
    return min((cover for index, cover in covers.items() if index >= low_cut), default=first), low + high_cut, low + low_cut


def _can_open_set(strand: Strand, lang: str) -> bool:
    """lang 세트의 표지일 수 있는 블록인가 — 그 언어의 글이거나 표 · 그림이다. "20 ~ 25 °C" · "FRM-QA-0001"처럼 어느 언어도 아닌 줄은 앞 조항의 값이다."""
    if strand.lang not in (lang, ""):
        return False
    return strand.block.kind not in _TEXT_KINDS or lang == "ko" or count_words(strand.traits.text) > 0


def _score_sides(first: Strand, second: Strand, langs: tuple[str, str]) -> float | None:
    """앞 세트의 블록과 둘째 세트의 블록이 짝일 점수 — 경계를 정하는 근거라, 차례로만 짝인 것(WEAK_SCORE 아래)은 짝으로 보지 않는다."""
    value = score_pair(second, first) if langs[1] == "en" else score_pair(first, second)
    return value if value is not None and value >= WEAK_SCORE else None


def _match_covers(cover: Sequence[Strand], region: Sequence[Strand], langs: tuple[str, str]) -> dict[int, int]:
    """region의 자리 → 짝인 앞 표지의 자리. 표지 표는 모양이 흔하니 글이 같거나 두 세트의 언어로 하나씩일 때만 짝이다."""

    def score(row: int, col: int) -> float | None:
        a, b = cover[row], region[col]
        is_translated = a.lang != b.lang and a.lang in (langs[0], "") and b.lang in (langs[1], "")
        return _score_sides(a, b, langs) if is_translated or a.traits.text == b.traits.text else None

    return {col: row for row, col, _ in align(len(cover), len(region), score)}


def _match_tails(strands: Sequence[Strand], first: int, low: int, second: int, langs: tuple[str, str]) -> set[int]:
    """strands[low:second] 가운데 앞 세트 마지막 조항의 줄로 보면 둘째 세트의 같은 조항에 짝이 있는 것(low부터 센 자리)."""
    head = next((index for index in range(low - 1, first - 1, -1) if strands[index].block.kind == "heading"), None)
    if head is None:
        own, twin = strands[max(first, low - WINDOW // 2) : low], strands[max(second, len(strands) - WINDOW // 2) :]
    else:
        section = read_section(strands[head].block)
        others = [index for index in range(second, len(strands)) if strands[index].block.kind == "heading"]
        at = next((index for index in others if read_section(strands[index].block) == section), None) if section else next(reversed(others), None)
        if at is None:
            return set()
        own, twin = strands[head + 1 : low], strands[at + 1 : next((index for index in others if index > at), len(strands))]
    lines = [*own, *strands[low:second]]
    return {row - len(own) for row, _, _ in align(len(lines), len(twin), lambda row, col: _score_sides(lines[row], twin[col], langs)) if row >= len(own)}


def _pair_halves(strands: Sequence[Strand], halves: _Halves) -> list[Row]:
    first, second = list(strands[halves.start : halves.end]), list(strands[halves.middle :])
    for index in range(halves.end - halves.middle):  # 두 세트에 다 두는 줄 — 까닭은 한 번만 알린다
        second[index] = replace(second[index], block=replace(second[index].block, findings=[], inserted=[], is_copy=True))
    if halves.name == SETS_KO_EN:
        last = next((index for index in range(len(second), 0, -1) if second[index - 1].lang == "en"), 0)
        stray = next((index for index in range(last, len(second)) if second[index].lang == "ko" and second[index].block.kind in _TEXT_KINDS), len(second))
        first, second = [*first, *second[stray:]], second[:stray]  # 영문 세트 뒤에 붙은 국문 부록은 국문의 것이다
    en, ko = (second, first) if halves.name == SETS_KO_EN else (first, second)
    return [*(share_block(strand.block) for strand in strands[: halves.start]), *_share_tail(pair_sets(en, ko), _SET_ORDERS[halves.name][1])]


def _share_tail(rows: list[Row], lang: str) -> list[Row]:
    """둘째 세트 뒤의 표지(관계 문서 표)는 두 언어가 함께 쓴다 — 번호 있는 조항이 남은 것은 꼬리가 아니라 번역이 없는 조항이다."""
    at = len(rows)
    while at and rows[at - 1].is_open and not ((block := rows[at - 1].get(lang)) is not None and block.parts):
        at -= 1
    tail = [block for row in rows[at:] if (block := row.get(lang)) is not None]
    starts = ("heading",) if at and rows[at - 1].is_open else ("heading", "table")  # 번역 없는 조항의 표는 그 조항의 것이다 — 제 제목이 있어야 꼬리다
    offset = next((index for index, block in enumerate(tail) if block.kind in starts), len(tail))
    has_twin = any(row.get(lang) is None and (row.en or row.ko).kind == "table" for row in rows[at:])  # 첫 세트에도 짝 없는 표가 남았다 — 꼬리가 아니라 모양이 다른 번역일 수 있다
    if at == 0 or has_twin or all(block.table is None for block in tail[offset:]):
        return rows
    is_kept = {id(block) for block in tail[offset:]}
    return [*(row for row in rows if id(row.get(lang)) not in is_kept), *map(share_block, tail[offset:])]


# --- 연달아 ---


def _split_lines(strands: Sequence[Strand], *, takes_all: bool) -> list[Strand]:
    """한 줄에 두 언어가 든 문단을 두 칸으로 가르고, 이웃한 짝을 묶는다 — 배치를 정하기 전에는 확실한 문단만, 정한 뒤(takes_all)에는 제목과, 줄마다 두 언어를 쓴 문서면
    짧은 줄도. 짐작으로 가른 것은 그렇게 적어 둔다(is_guess) — 이름을 번역으로 보면 값이 국문에서 빠진다."""
    lead = _find_lead(strands)
    parts = [_split_strand(strand) for strand in strands]
    paragraphs = [part for strand, part in zip(strands, parts, strict=True) if strand.block.kind == "para" and strand.lang == "ko"]
    is_inline = sum(part is not None and not part.keeps_all for part in paragraphs) >= max(TWIN_SHARE * len(paragraphs), MIN_SET)
    orders = Counter(part.is_ko_first for part in parts if part is not None and part.is_sure)
    is_ko_led = orders[True] >= orders[False]
    ties = itertools.count(-1, -1)  # 두 열 표의 행 번호(양수)와 겹치지 않게
    out: list[Strand] = []
    for index, (strand, part) in enumerate(zip(strands, parts, strict=True)):
        is_line = strand.block.kind == "para"
        can_split = part is not None and (takes_all or is_line) and (part.is_sure or (is_inline or not is_line) and part.is_ko_first is is_ko_led)  # 국문이 앞서는 문서의 "Filter 교체"는 영어로 시작하는 국문이다
        if part is None or not can_split or _has_own_line(strands, index, lead):
            out.append(replace(strand))
            continue
        tie = next(ties)
        out.extend(Strand(block, block.lang, tie, is_guess=not part.is_sure) for block in _halve_block(strand.block, part))
    _tie_twins(out, ties)
    if takes_all:
        _tie_repeats(out, ties, lead or "ko")
    return out


def _split_strand(strand: Strand) -> SplitLine | None:
    block = strand.block
    is_line = block.kind in _TEXT_KINDS and strand.lang == "ko" and not strand.tie and not block.inserted
    return split_line(block.pieces) if is_line else None


def _has_own_line(strands: Sequence[Strand], index: int, lead: str) -> bool:
    """번역이 바로 곁의 줄에 따로 있나 — 있으면 이 줄의 영문은 이름이거나 되풀이다("1 Purpose" 다음의 "1 목적 (Purpose)"). 앞선 언어가 영어면 앞줄을 본다."""
    sides = [strands[index + 1 : index + 4]] if lead != "en" else []
    if lead != "ko":
        sides.append(strands[max(index - 3, 0) : index][::-1])
    nearest = (next((strand for strand in side if strand.lang and strand.block.kind in _TEXT_KINDS), None) for side in sides)
    return any(strand is not None and strand.lang == "en" and _is_twin(strand, strands[index]) for strand in nearest)


def _halve_block(block: Block, part: SplitLine) -> tuple[Block, Block]:
    ko_text, en_text = read_plain(part.ko), read_plain(part.en)
    findings: dict[bool, list[Finding]] = {True: [], False: []}
    for item in block.findings:
        findings[bool(item.text) and item.text in en_text and item.text not in ko_text].append(item)
    ko = replace(block, lang="ko", pieces=part.ko, findings=findings[False])
    return ko, replace(block, lang="en", pieces=part.en, findings=findings[True], is_auto_numbered=True)  # 번호는 Word에 하나다 — 누락 대조가 둘로 세지 않게


def _tie_twins(lines: Sequence[Strand], ties: Iterator[int]) -> None:
    """바로 이웃한 두 칸이 번역 짝임이 확실한 것 — 번호가 같은 두 언어의 제목."""
    for a, b in itertools.pairwise(lines):
        if not a.tie and not b.tie and _is_same_clause(a, b):
            a.tie = b.tie = next(ties)


def _is_same_clause(a: Strand, b: Strand) -> bool:
    """번호가 같은 두 언어의 제목인가."""
    return bool(a.block.parts) and a.block.parts == b.block.parts and {a.lang, b.lang} == {"ko", "en"}


def _tie_repeats(lines: Sequence[Strand], ties: Iterator[int], lead: str) -> None:
    """언어마다 한 번씩 적은 같은 것 — 표 둘(국문 표의 이름이 거의 영어라도) · 값과 참조 줄 · 그림. 하나로 보고 두 원문에 다 넣으면 원문마다 두 벌이 된다."""
    other = "ko" if lead == "en" else "en"
    for a, b in itertools.pairwise(lines):
        if a.tie or b.tie or a.block.kind != b.block.kind:
            continue
        if a.block.kind == "table" and a.traits.is_ko != b.traits.is_ko and is_same_table(a, b):
            a.lang, b.lang = ("ko", "en") if a.traits.is_ko else ("en", "ko")
        elif a.lang == b.lang and (not a.lang or a.block.kind != "para") and _is_same(a, b):
            a.lang, b.lang = lead, other
        else:
            continue
        a.tie = b.tie = next(ties)
    for is_break, group in itertools.groupby(lines, key=lambda strand: strand.block.kind == "heading"):
        if not is_break:
            _tell_sides(list(group), lead, other)


def _tell_sides(lines: Sequence[Strand], lead: str, other: str) -> None:
    """한 조항 안에서 국문 줄들 뒤에 영문 줄들이 몰린 문서 — 참조 줄이 두 무리에 하나씩 있거나, 같은 차례로 두 번 이어지거나, 같은 문서 번호의 국문 줄이 있으면
    두 언어가 함께 쓰는 것이 아니라 언어마다의 것이다."""
    side = ""
    spots: dict[str, list[Strand]] = {"ko": [], "en": []}
    run: list[Strand] = []
    for strand in [*lines, None]:
        if strand is not None and not strand.lang and not strand.tie:
            run.append(strand)
            if side:
                spots[side].append(strand)
            continue
        half = len(run) // 2
        if half and len(run) == 2 * half and all(map(_is_same, run[:half], run[half:])):
            for index, item in enumerate(run):
                item.lang = lead if index < half else other
        run = []
        side = strand.lang if strand is not None and strand.lang else side
    for a in spots["ko"]:
        b = next((strand for strand in spots["en"] if not strand.lang and _is_same(a, strand)), None) if not a.lang else None
        if b is not None:
            a.lang, b.lang = "ko", "en"
    numbers = {found.group().strip() for strand in lines if strand.lang == "ko" and not strand.tie and (found := DOC_NO_LINE_RE.match(strand.traits.text))}
    for strand in lines:
        if not strand.lang and not strand.tie and count_words(strand.traits.text) and (found := DOC_NO_LINE_RE.match(strand.traits.text)) and found.group().strip() in numbers:
            strand.lang = "en"  # "SOP-QA-0004 기록 관리"의 영문 줄 — 이름만 옮긴 참조 줄은 어느 언어도 아닌 것으로 읽힌다


def _is_same(a: Strand, b: Strand) -> bool:
    """두 블록이 글 · 모양 · 그림까지 같은가."""
    images = [strand.block.image.key if strand.block.image is not None else "" for strand in (a, b)]
    is_alike = a.block.kind == b.block.kind and a.traits.text == b.traits.text and images[0] == images[1] and a.block.table == b.block.table and a.block.flow == b.block.flow
    return is_alike and bool(a.traits.text or images[0])


def _is_twin(a: Strand, b: Strand) -> bool:
    """바로 곁의 두 줄이 번역 짝으로 보이나 — 제목과 그 아래 본문("9 Document Change History" · "개정 내용을 적는다.")은 한쪽만 문장이라 걸러진다."""
    if a.traits.is_sentence != b.traits.is_sentence or {a.lang, b.lang} != {"ko", "en"}:
        return False
    value = score_pair(a, b, can_inherit=True) if a.lang == "en" else score_pair(b, a, can_inherit=True)
    return value is not None and value > MIN_TWIN_SCORE


def _find_lead(lines: Sequence[Strand]) -> str:
    """앞서는 언어 — 이웃한 짝이 어느 차례인지 센다. 줄마다 번갈아 쓰면 짝과 짝 사이도 짝처럼 보이므로, 조항의 첫 줄과 한쪽에만 번호가 있는 짝만 본다."""
    texts = [strand for strand in lines if strand.lang and strand.block.kind in _TEXT_KINDS]
    votes: Counter[str] = Counter()
    for before, a, b in zip([None, *texts], texts, texts[1:], strict=False):
        is_tied = _is_same_clause(a, b) or a.tie != 0 and a.tie == b.tie
        if not is_tied and not _is_twin(a, b):
            continue
        is_first = before is None or before.block.kind == "heading"
        has_mark = bool(a.block.parts or a.block.marker) and not (b.block.parts or b.block.marker)
        votes[a.lang] += 2 if is_tied or has_mark else 1 if is_first else 0
    best = votes.most_common(1)
    return best[0][0] if best and best[0][1] >= TWIN_SHARE * votes.total() else ""


def _count_twins(lines: Sequence[Strand]) -> tuple[int, int]:
    """(곁에 번역 짝이 있는 줄의 수, 적은 쪽 언어의 줄 수) — 제목 · 문단만."""
    texts = [strand for strand in lines if strand.lang and strand.block.kind in _TEXT_KINDS]
    lead = _find_lead(texts)
    twins = 0
    for group in group_neighbors(texts, lead):
        en, ko = group.pick("en"), group.pick("ko")
        if group.is_tied:
            twins += min(len(en), len(ko))
        elif len(en) == len(ko):
            twins += sum(map(_is_twin, en, ko))
        elif en and ko:
            twins += _is_twin(en[-1], ko[0]) if lead == "en" else _is_twin(ko[-1], en[0])
    langs = Counter(strand.lang for strand in texts)
    return twins, min(langs["ko"], langs["en"])
