"""문서 안 링크 되살리기(S13) — Word의 책갈피 링크(하이퍼링크 · 상호 참조)를 가리킨 블록에 잇고, 손으로 적은 "5.3.2 참조"를 그 조항에 잇는다.

원문을 쓰기 앞에 언어마다 부른다. 저장이 표지를 달기 전이지만 블록의 표지는 이미 있다 — 번역 짝이 같은 표지를 쓰려고 미리 뽑는다(convert._draw_ids). 링크는 번호가 아니라 블록에 건다:
Word의 번호와 앱이 셀 번호는 다를 수 있다(clause_renumbered). 이름표의 번호는 원문을 다 써서 번호를 센 뒤에 바꾼다(write_numbers).

손으로 적은 번호는 **확실할 때만** 잇는다 — 틀린 링크는 번호가 밀릴 때 글까지 틀리게 고친다. 값(2.5 mL) · 그림과 표의 번호 · 딴 문서의 조항("SOP-QA-0095 5.3.2")은 글로 둔다.
"""

import itertools
import re
from collections import defaultdict, deque
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import lru_cache

from app.dialect.link_labels import find_label_number
from app.dialect.units import UNIT_RE, WEAK_UNIT_RE
from app.word.blocks import Block
from app.word.clauses import REFERENCE_RE, format_parts
from app.word.text import DOC_NO_LINE_RE, Finding, Piece, iter_paragraphs, read_plain, tidy_pieces
from app.word.types import Node

SENTENCE_WINDOW = 300  # 딴 문서의 이름이 있는지 볼 앞뒤 글자 수 — 문장이 이보다 길면 거기까지만 본다

_NUMBER = r"\d{1,3}(?:\.\d{1,3}){1,8}"
_NUMBER_RE = re.compile(_NUMBER)
_JOINER = r"(?:,?\s(?:and|or|to|through)\s|\s?(?:및|와|과|또는|[,·~∼–&/-])\s?)"
# 번호 하나나 나란히 적은 번호들("5.3.1 및 5.3.2") — 더 긴 수나 딴 이름의 일부가 아니다
_RUN_RE = re.compile(rf"(?<![\w.,:#/±~∼–−-])(?:제\s?)?(?P<numbers>{_NUMBER}(?:{_JOINER}{_NUMBER})*)(?!\.?\d|[A-Za-z%℃°])")
_BEFORE_RE = re.compile(r"(?<![A-Za-z])(?:sections?|clauses?|steps?|see(?:\salso)?|refer\sto|according\sto|per)\s$", re.IGNORECASE)
_PER_RE = re.compile(r"(?<![A-Za-z])per\s$", re.IGNORECASE)
_STOP_RE = re.compile(r"\s?(?:$|[.,;:)\]])")
# 바로 앞에 이 말이 있으면 조항이 아니라 그것의 번호나 값이다
_NAMED_RE = re.compile(
    r"(?:그림|사진|표|도면|첨부|별첨|별지|부록|붙임|서식|양식|식|버전|판|규격|기준|농도|온도|압력|유량|속도|시간|비율|배율|점수|평균|약|최대|최소"
    r"|(?<![A-Za-z])(?:pH|fig(?:ure)?s?\.?|tables?|photos?|drawings?|charts?|appendi(?:x|ces)|attachments?|annex|forms?|eq(?:uation)?s?\.?|rev(?:ision)?\.?|ver(?:sion)?\.?|no\.?|specifications?|standards?)"
    r"|[<>=≤≥+×*])\s?$",
    re.IGNORECASE,
)
_SENTENCE_END_RE = re.compile(r"(?<=[^\d\s])[.!?。](?=\s|$)|;")
# 같은 문장에 이것이 있으면 딴 문서의 조항일 수 있다 — 문서 번호 · 규격 이름 · 설명서 따위
_OTHER_DOCUMENT_RE = re.compile(
    r"(?<![A-Za-z0-9])[A-Z]{2,}(?:[-/][A-Z0-9]{1,8})*[-/\s]?\d{2,6}(?![A-Za-z0-9])"
    r"|(?<![A-Za-z])(?:ISO|IEC|ICH|USP|CFR|FDA|EMA|[cK]?GMP|PIC/S|WHO|ASTM|ANSI|GAMP|PDA|KP|EP|JP|BP)(?![A-Za-z])"
    r"|(?<![A-Za-z])(?i:manuals?|guidelines?|guidance|pharmacop\w+|protocols?)(?![A-Za-z])"
    r"|설명서|매뉴얼|고시|약전|가이드라인|지침|시행규칙|별표|프로토콜|계획서|(?<![본이]\s)(?<![본이])절차서|(?:관련|참고|다른|해당)\s?(?:문서|절차|규정)"
)


@dataclass(frozen=True)
class Reference:
    """글에 적힌 조항 번호 하나 — 이어도 되는 것만."""

    start: int
    end: int
    target: str  # 그 조항의 표지
    phrase: str  # 알림에 보일 글 — 번호와 그것을 참조로 만든 말


def index_bookmarks(nodes: Sequence[Node], items: Sequence[tuple[str, Block]]) -> dict[str, str]:
    """책갈피 이름(대소문자를 가리지 않는다) → 그 문단이 들어간 블록의 표지 — items는 두 언어의 (표지, 블록) 모두. 번역 짝은 표지가 같으니, 국문을 베껴 옮긴 영문의 상호 참조가 아직 국문의
    책갈피를 가리켜도 영문의 그 조항으로 간다."""
    owners = _index_paragraphs(items)
    places: dict[str, str] = {}
    for paragraph in iter_paragraphs(nodes):
        if paragraph.index in owners:
            for name in paragraph.bookmarks:
                places.setdefault(name.casefold(), owners[paragraph.index])
    return places


def link_blocks(items: Sequence[tuple[str, Block]], bookmarks: Mapping[str, str], *, doc_no: str) -> None:
    """한 언어의 (표지, 블록)들에 링크를 단다 — 블록의 조각을 고쳐 쓰고 알림(link_plain · reference_linked)을 붙인다. 그 언어의 원문에 없는 곳으로는 잇지 않는다."""
    own = {block_id for block_id, _ in items}
    places = {name: target for name, target in bookmarks.items() if target in own}
    numbers = _index_numbers(items)
    before = ""  # 앞 블록의 글
    for block_id, block in items:
        linker = _Linker(block_id, places, numbers, doc_no)
        text = read_plain(block.pieces)
        # "SOP-QA-0095 세척" 바로 다음 줄이 "5.3.2 참조"로 시작하면 어느 문서의 조항인지 모른다 — 앞줄도 함께 본다
        _rewrite_lines(block, linker.link, before if DOC_NO_LINE_RE.match(before) and _RUN_RE.match(text) else "")
        before = text
        if not block.is_copy:  # 두 원문에 함께 넣은 것은 한 번만 센다
            block.findings.extend(linker.list_findings())


def _index_paragraphs(items: Sequence[tuple[str, Block]]) -> dict[int, str]:
    """Word의 문단 → 그것이 들어간 블록의 표지 — 한 문단이 여러 블록이 됐으면 첫 블록, 합쳐진 문단(캡션 · 표의 칸)은 합쳐진 블록."""
    owners: dict[int, str] = {}
    for block_id, block in items:
        owners.setdefault(block.paragraph, block_id)
    for block_id, block in items:
        for paragraph in block.others:
            owners.setdefault(paragraph, block_id)
    return owners


def _index_numbers(items: Sequence[tuple[str, Block]]) -> dict[str, str]:
    """두 마디부터의 조항 번호(Word의 것) → 표지 — 같은 번호가 둘이면 어느 것인지 몰라 뺀다."""
    owners: defaultdict[str, list[str]] = defaultdict(list)
    for block_id, block in items:
        if len(block.parts) > 1:
            owners[format_parts(block.parts)].append(block_id)
    return {number: ids[0] for number, ids in owners.items() if len(ids) == 1}


def _rewrite_lines(block: Block, change: Callable[[Sequence[Piece], str], list[Piece]], lead: str = "") -> None:
    """블록의 글줄마다 조각을 바꾼다 — change는 (조각들, 함께 볼 글)을 받는다. 함께 볼 글은 표면 그 줄 전체: 옆 칸에 딴 문서의 번호가 적혀 있을 수 있다."""
    block.pieces = change(block.pieces, lead)
    block.captions = [change(line, "") for line in block.captions]
    if block.table is None:
        return
    rows = []
    for row in block.table.rows:
        shown = " ".join(read_plain(line) for cell in row for line in cell.lines)
        rows.append(tuple(replace(cell, lines=tuple(tuple(change(line, shown)) for line in cell.lines)) if cell.lines else cell for cell in row))
    block.table = replace(block.table, rows=tuple(rows))


@dataclass
class _Linker:
    """블록 하나의 글줄들에 링크를 단다."""

    block_id: str
    places: Mapping[str, str]  # 책갈피 → 표지
    numbers: Mapping[str, str]  # 조항 번호 → 표지
    doc_no: str
    plain: list[str] = field(default_factory=list)  # 갈 곳이 없어 글로 둔 링크의 글
    phrases: list[str] = field(default_factory=list)  # 이은 번호마다 그 참조의 글

    def link(self, pieces: Sequence[Piece], around: str) -> list[Piece]:
        return self._link_numbers(self._link_bookmarks(pieces), around)

    def list_findings(self) -> Iterator[Finding]:
        if self.phrases:
            yield Finding("reference_linked", self.phrases[0], len(self.phrases))
        if self.plain:
            yield Finding("link_plain", self.plain[0], len(self.plain))

    def _link_bookmarks(self, pieces: Sequence[Piece]) -> list[Piece]:
        """책갈피 이름으로 가는 링크를 그 블록의 표지로 — 갈 곳이 없으면 글만 둔다."""
        if not any(piece.href.startswith("#") for piece in pieces):
            return list(pieces)
        out: list[Piece] = []
        for (href, _), group in _group_links(pieces):
            run = list(group)
            text = read_plain(run).strip()
            target = self.places.get(href[1:].casefold()) if href.startswith("#") else None
            if not href.startswith("#"):
                out.extend(run)
            elif target is None or not text:
                out.extend(replace(piece, href="", shows_number=False) for piece in run)
                self.plain.extend([text] if text else [])
            else:
                out.extend(replace(piece, href=f"#{target}") for piece in run)
        return tidy_pieces(out)

    def _link_numbers(self, pieces: list[Piece], around: str) -> list[Piece]:
        """손으로 적은 번호를 그 조항으로 — 그 번호의 제목 안에 있는 것, 이미 링크거나 지운 글, 서식이 가른 번호(나중에 바꿔 쓸 수 없다)는 둔다."""
        waiting = deque(find_references(read_plain(pieces), self.numbers, around=around, doc_no=self.doc_no))
        out: list[Piece] = []
        offset = 0  # 이 조각이 시작하는 자리
        for piece in pieces:
            done, stop = 0, offset + len(piece.text)
            while waiting and waiting[0].start < stop:
                found = waiting.popleft()
                start, end = found.start - offset, found.end - offset
                if start < done or found.end > stop or found.target == self.block_id or piece.href or piece.strike:
                    continue
                if start > done:
                    out.append(replace(piece, text=piece.text[done:start]))
                out.append(replace(piece, text=piece.text[start:end], href=f"#{found.target}", shows_number=True))
                self.phrases.append(found.phrase)
                done = end
            if done < len(piece.text) or not piece.text:
                out.append(replace(piece, text=piece.text[done:]) if done else piece)
            offset = stop
        return out


def _group_links(pieces: Sequence[Piece]) -> Iterator[tuple[tuple[str, bool], Iterator[Piece]]]:
    """같은 곳으로 가는 이웃한 조각끼리."""
    return itertools.groupby(pieces, key=lambda piece: (piece.href, piece.shows_number))


def _find_piece(pieces: Sequence[Piece], offset: int) -> tuple[int, int]:
    """글의 offset번째 글자가 든 (조각, 그 안의 자리)."""
    for at, piece in enumerate(pieces):
        if offset < len(piece.text):
            return at, offset
        offset -= len(piece.text)
    raise IndexError("offset is past the last piece")


def find_references(text: str, numbers: Mapping[str, str], *, around: str = "", doc_no: str = "") -> list[Reference]:
    """글에서 이 문서의 조항을 가리킨 번호들 — numbers는 있는 조항의 번호 → 표지, around는 함께 볼 글(표의 그 줄), doc_no는 이 문서의 번호."""
    if not numbers or "." not in text:
        return []
    names_other = _names_other_document(around, doc_no)
    found: list[Reference] = []
    for run in _RUN_RE.finditer(text) if not names_other else ():
        spots = list(_NUMBER_RE.finditer(text, *run.span("numbers")))
        if any(spot.group() not in numbers for spot in spots) or _NAMED_RE.search(text, max(0, run.start() - 20), run.start()):
            continue
        rest = text[run.end() : run.end() + 20].lstrip()
        if UNIT_RE.match(rest) or WEAK_UNIT_RE.match(rest):
            continue
        after, before = REFERENCE_RE.match(text, run.end()), _BEFORE_RE.search(text, max(0, run.start() - 20), run.start())
        if after is None and (before is None or _is_rate(text, run)):
            continue
        if _names_other_document(_cut_sentence(text, run.start(), run.end()), doc_no):
            continue
        phrase = text[before.start() if after is None and before is not None else run.start() : after.end() if after is not None else run.end()]
        found.extend(Reference(spot.start(), spot.end(), numbers[spot.group()], phrase) for spot in spots)
    return found


def _is_rate(text: str, run: re.Match[str]) -> bool:
    """"per 1.5 tablets"처럼 앞의 per가 "마다"인가 — 두 마디 수는 뒤에 글이 이어지면 값일 수 있다."""
    return _PER_RE.search(text, max(0, run.start() - 20), run.start()) is not None and run.group("numbers").count(".") == 1 and not _STOP_RE.match(text, run.end())


def _cut_sentence(text: str, start: int, end: int) -> str:
    """그 번호가 든 문장 — 번호 바로 뒤의 점은 문장의 끝인지 모르니 이어 본다."""
    low, high = max(0, start - SENTENCE_WINDOW), min(len(text), end + SENTENCE_WINDOW)
    stops = [found.end() for found in _SENTENCE_END_RE.finditer(text, low, start)]
    stop = _SENTENCE_END_RE.search(text, end, high)
    return text[stops[-1] if stops else low : stop.start() if stop is not None else high]


@lru_cache(maxsize=8)  # 표의 한 줄은 그 줄의 글줄마다 다시 묻는다 — 칸 하나에 문단이 수백 개인 단계 표에서 줄 수만큼 되풀이하지 않게
def _names_other_document(text: str, doc_no: str) -> bool:
    return _OTHER_DOCUMENT_RE.search(text.replace(doc_no, "") if doc_no else text) is not None


def write_numbers(block: Block, numbers: Mapping[str, str]) -> Block:
    """링크 이름표의 번호를 앱이 센 것으로 바꾼 블록 — numbers는 표지 → 번호. 번호만 보이는 링크("1)" · "제3장")는 통째로, 그 밖의 이름표는 앱의 규칙(link_labels.py)대로 맨 앞의 번호만."""

    def write(pieces: Sequence[Piece], _: str) -> list[Piece]:
        out: list[Piece] = []
        for (href, shows_number), group in _group_links(pieces):
            run = list(group)
            number = numbers.get(href[1:]) if href.startswith("#") else None
            out.extend(run if number is None else [replace(run[0], text=number)] if shows_number else _follow_number(run, number))
        return out

    changed = replace(block)
    _rewrite_lines(changed, write)
    return changed


def _follow_number(pieces: list[Piece], number: str) -> list[Piece]:
    spot = find_label_number(read_plain(pieces), number)
    if spot is not None:
        at, start = _find_piece(pieces, spot[0])
        piece, end = pieces[at], start + spot[1] - spot[0]
        if end <= len(piece.text):
            pieces[at] = replace(piece, text=piece.text[:start] + number + piece.text[end:])
    return pieces
