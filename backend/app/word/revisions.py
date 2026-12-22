"""변경 추적 수락 — 나무를 읽기 전에 제자리에서 모두 수락한 모습으로 고친다.

출처: sop-archivist backend/app/sop/extract/docx_reader.py의 RevisionCounts · _accept_revisions · _RevisionAcceptor (2026-12-22 복사 후 수정).
"""

from dataclasses import dataclass
from xml.etree.ElementTree import Element

from app.word import ooxml as x
from app.word.types import RevisionSummary

_TRACKED_CHANGE_TAGS = frozenset({x.W_INS, x.W_DEL, x.W_MOVE_FROM, x.W_MOVE_TO})
_DROPPED_REVISION_TAGS = frozenset({x.W_DEL, x.W_MOVE_FROM})  # 내용째 지운다
_UNWRAPPED_REVISION_TAGS = frozenset({x.W_INS, x.W_MOVE_TO})  # 껍데기만 벗긴다
# 이 요소 안의 ins · del · moveFrom · moveTo는 글을 감싼 것이 아니라 문단 기호 · 행의 표지다 — 문단 · 행에서 정한다
_REVISION_MARK_HOLDERS = frozenset({x.W_RPR, x.W_TR_PR})
_RANGE_MARK_TAGS = frozenset(
    x.w(f"{kind}Range{edge}") for kind in ("moveFrom", "moveTo", "customXmlDel", "customXmlIns") for edge in ("Start", "End")
)
_FORMAT_CHANGE_TAGS = frozenset(
    x.w(name)
    for name in (
        "rPrChange", "pPrChange", "sectPrChange", "tblPrChange", "tblGridChange", "trPrChange", "tcPrChange", "numberingChange",
    )
)


@dataclass
class _Counts:
    insertions: int = 0
    deletions: int = 0
    moves: int = 0
    format_changes: int = 0


def accept_revisions(root: Element) -> RevisionSummary:
    """변경 추적을 모두 수락한 나무로 고친다(읽기 전에, 제자리에서) — 고친 뒤 자동 번호를 세므로 지워진 문단은 번호를 먹지 않는다.

    지움(w:del · w:moveFrom)과 범위 표시는 내용째 지우고, 삽입(w:ins · w:moveTo)은 껍데기만 벗기며, 서식 바꿈 기록은 지운다.
    칸 지움(cellDel)은 칸을, 행 지움(trPr/del)은 행의 내용을 지운다(칸 자리는 숨긴 행으로 남는다 — _blank_row). 문단 기호 지움은 문단을 합치지 않고 표지만 지운다 —
    다만 수락하면 글이 하나도 남지 않는 문단(통째로 지운 문단)은 문단째 지운다(Word도 빈 문단을 남기지 않는다).
    """
    acceptor = _RevisionAcceptor()
    acceptor.accept(root)
    counts = acceptor.counts
    # 이동 범위에 이름이 없으면(드문 저장 꼴) 이동 뒤 자리 수로 센다
    counts.moves = len(acceptor.move_names) or acceptor.move_to_count
    return RevisionSummary(counts.insertions, counts.deletions, counts.moves, counts.format_changes)


class _RevisionAcceptor:
    def __init__(self) -> None:
        self.counts = _Counts()
        self.move_names: set[str] = set()
        self.move_to_count = 0
        self.muted = 0  # > 0이면 세지 않는다 — mc:AlternateContent의 Fallback은 Choice와 같은 글이라 한 번만 센다

    def accept(self, parent: Element) -> None:
        holds_marks = parent.tag in _REVISION_MARK_HOLDERS
        children = list(parent)
        kept: list[Element] = []
        carry: list[Element] = []  # 문단 기호만 지운 문단의 내용 — 다음 문단 앞에 합친다
        changed = False
        for index, child in enumerate(children):
            tag = child.tag
            if holds_marks and tag in _TRACKED_CHANGE_TAGS:
                changed = True  # 문단 기호 · 행의 표지 — 문단 · 행을 어떻게 할지는 그 위에서 정했다
                continue
            if self._drops(child, tag):
                changed = True
                continue
            if tag == x.W_TR and _has_mark(child, x.W_TR_PR, x.W_DEL):
                self._count("deletions")
                kept.append(_blank_row(child))
                changed = True
                continue
            is_mark_deleted = tag == x.W_P and _is_paragraph_mark_deleted(child)
            self._count_marks(child, tag)
            self._accept_inside(child, tag)
            if tag in _UNWRAPPED_REVISION_TAGS:
                if tag == x.W_INS:
                    self._count("insertions")
                else:
                    self.move_to_count += 0 if self.muted else 1
                kept.extend(child)
                changed = True
            elif is_mark_deleted:
                # Word는 지운 문단 기호 앞 글을 다음 문단 앞에 붙인다(다음 문단의 모양을 따른다) — 번호도 다음 문단의 것 하나만 남는다.
                # 다음이 문단이 아니면(표 · 끝) 글이 있는 문단은 그대로 두고, 글이 없는 문단은 지우되 필드 표지 run은 다음 문단으로 넘긴다
                following = children[index + 1] if index + 1 < len(children) else None
                content = [el for el in child if el.tag != x.W_PPR]
                if following is not None and following.tag == x.W_P:
                    carry.extend(content)
                    changed = True
                elif _has_visible_content(child):
                    kept.append(child)
                else:
                    carry.extend(el for el in content if _has_field_char(el))
                    changed = True
            else:
                if tag == x.W_P and carry:
                    child[_content_start(child) : _content_start(child)] = carry
                    carry = []
                    changed = True
                kept.append(child)
        if carry:
            # 뒤따를 문단이 없다 — 필드 표지가 사라져 번호 · 목차 판정이 어긋나지 않게 빈 문단으로 남긴다
            tail = Element(x.W_P)
            tail.extend(carry)
            kept.append(tail)
            changed = True
        if changed:
            parent[:] = kept

    def _accept_inside(self, child: Element, tag: object) -> None:
        if tag != x.MC_ALTERNATE_CONTENT:
            self.accept(child)
            return
        for alternative in child:
            is_fallback = alternative.tag == x.MC_FALLBACK and child.find(x.MC_CHOICE) is not None
            self.muted += is_fallback
            self.accept(alternative)
            self.muted -= is_fallback

    def _count(self, name: str, amount: int = 1) -> None:
        if not self.muted:
            setattr(self.counts, name, getattr(self.counts, name) + amount)

    def _count_marks(self, child: Element, tag: object) -> None:
        """문단 기호 · 행 표지의 변경을 센다 — 글 쪽에 같은 변경이 없을 때만(빈 줄을 지운 것처럼 표지가 그 변경의 전부일 때).
        글 쪽에 지움 · 삽입이 있으면 그것으로 이미 셌다. 이동(moveFrom · moveTo 표지)은 이동 범위로 센다."""
        if tag == x.W_P:
            marks = _read_paragraph_marks(child)
            if x.W_DEL in marks and not _has_tracked_content(child, _DROPPED_REVISION_TAGS):
                self._count("deletions")
            if x.W_INS in marks and not _has_tracked_content(child, _UNWRAPPED_REVISION_TAGS):
                self._count("insertions")
        elif tag == x.W_TR and _has_mark(child, x.W_TR_PR, x.W_INS) and not _has_tracked_content(
            child, _UNWRAPPED_REVISION_TAGS | {x.W_CELL_INS}
        ):
            self._count("insertions")

    def _drops(self, child: Element, tag: object) -> bool:
        """child를 내용째 지우는가 — 센 값도 여기서 더한다."""
        if tag in _DROPPED_REVISION_TAGS:
            self._count("deletions", int(tag == x.W_DEL))  # 이동 전 자리(moveFrom)는 이동으로 센다
            return True
        if tag in _RANGE_MARK_TAGS:
            name = child.get(x.W_NAME)
            if name and tag in (x.W_MOVE_FROM_RANGE_START, x.W_MOVE_TO_RANGE_START) and not self.muted:
                self.move_names.add(name)
            return True
        if tag in _FORMAT_CHANGE_TAGS:
            self._count("format_changes")
            return True
        if tag == x.W_CELL_INS:
            self._count("insertions")  # 칸은 남기고 표지만 지운다
            return True
        if tag == x.W_TC and _has_mark(child, x.W_TC_PR, x.W_CELL_DEL):
            self._count("deletions")
            return True
        return False


def _blank_row(row: Element) -> Element:
    """지운 행의 칸 자리만 숨긴 행으로 — 표를 읽을 때(reader.read_table) 빠지되, 이 행에서 시작한 세로 병합의 나머지가 위의 딴 칸에 붙지 않게."""
    blank, props = Element(x.W_TR), Element(x.W_TR_PR)
    props.extend([*row.findall(f"{x.W_TR_PR}/{x.W_GRID_BEFORE}"), Element(x.W_HIDDEN)])
    blank.append(props)
    for cell, _path in x.iter_tagged(row, "", x.CELL_TAGS):
        place = Element(x.W_TC)
        place.extend(cell.findall(x.W_TC_PR))
        blank.append(place)
    return blank


def _has_tracked_content(element: Element, tags: frozenset[str]) -> bool:
    """속성(w:pPr · w:trPr) 밖, 글 쪽에 그 변경 추적 요소가 있는가 — 표지만 바뀐 문단 · 행을 가린다."""
    return any(node.tag in tags for child in element if child.tag not in (x.W_PPR, x.W_TR_PR) for node in child.iter())


def _read_paragraph_marks(paragraph: Element) -> set[str]:
    """문단 기호의 변경 추적 표지(w:pPr/w:rPr 아래 ins · del · moveFrom · moveTo)."""
    p_pr = paragraph.find(x.W_PPR)
    r_pr = p_pr.find(x.W_RPR) if p_pr is not None else None
    return {mark.tag for mark in r_pr if mark.tag in _TRACKED_CHANGE_TAGS} if r_pr is not None else set()


def _has_mark(element: Element, holder_tag: str, mark_tag: str) -> bool:
    holder = element.find(holder_tag)
    return holder is not None and holder.find(mark_tag) is not None


def _is_paragraph_mark_deleted(paragraph: Element) -> bool:
    """문단 기호가 지워졌다(w:pPr/w:rPr/w:del · w:moveFrom)."""
    p_pr = paragraph.find(x.W_PPR)
    r_pr = p_pr.find(x.W_RPR) if p_pr is not None else None
    return r_pr is not None and any(mark.tag in _DROPPED_REVISION_TAGS for mark in r_pr)


def _has_field_char(element: Element) -> bool:
    """필드 표지(begin · separate · end)가 든 run인가."""
    return any(node.tag == x.W_FLD_CHAR for node in element.iter())


def _content_start(paragraph: Element) -> int:
    """문단 안에서 속성(w:pPr) 뒤 첫 자리."""
    return 1 if len(paragraph) and paragraph[0].tag == x.W_PPR else 0


def _has_visible_content(paragraph: Element) -> bool:
    """수락한 뒤에도 글자나 그림이 남았는가 — 빈 문단은 지운 문단이다."""
    figure_tags = {x.W_DRAWING, x.W_PICT, x.W_OBJECT, x.W_SYM}
    return any(
        (element.tag in (x.W_T, x.M_T) and element.text) or element.tag in figure_tags for element in paragraph.iter()
    )
