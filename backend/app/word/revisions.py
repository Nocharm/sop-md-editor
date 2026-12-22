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
    칸 지움(cellDel)은 칸을, 행 지움(trPr/del)은 행을 지운다. 문단 기호 지움은 문단을 합치지 않고 표지만 지운다 —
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

    def accept(self, parent: Element) -> None:
        holds_marks = parent.tag in _REVISION_MARK_HOLDERS
        kept: list[Element] = []
        changed = False
        for child in parent:
            tag = child.tag
            if holds_marks and tag in _TRACKED_CHANGE_TAGS:
                changed = True  # 문단 기호 · 행의 표지 — 문단 · 행을 어떻게 할지는 그 위에서 정했다
                continue
            if self._drops(child, tag):
                changed = True
                continue
            is_mark_deleted = tag == x.W_P and _is_paragraph_mark_deleted(child)
            self._count_marks(child, tag)
            self.accept(child)
            if tag in _UNWRAPPED_REVISION_TAGS:
                if tag == x.W_INS:
                    self.counts.insertions += 1
                else:
                    self.move_to_count += 1
                kept.extend(child)
                changed = True
            elif is_mark_deleted and not _has_visible_content(child):
                changed = True
            else:
                kept.append(child)
        if changed:
            parent[:] = kept

    def _count_marks(self, child: Element, tag: object) -> None:
        """문단 기호 · 행 표지의 변경을 센다 — 글 쪽에 같은 변경이 없을 때만(빈 줄을 지운 것처럼 표지가 그 변경의 전부일 때).
        글 쪽에 지움 · 삽입이 있으면 그것으로 이미 셌다. 이동(moveFrom · moveTo 표지)은 이동 범위로 센다."""
        if tag == x.W_P:
            marks = _read_paragraph_marks(child)
            if x.W_DEL in marks and not _has_tracked_content(child, _DROPPED_REVISION_TAGS):
                self.counts.deletions += 1
            if x.W_INS in marks and not _has_tracked_content(child, _UNWRAPPED_REVISION_TAGS):
                self.counts.insertions += 1
        elif tag == x.W_TR and _has_mark(child, x.W_TR_PR, x.W_INS) and not _has_tracked_content(
            child, _UNWRAPPED_REVISION_TAGS | {x.W_CELL_INS}
        ):
            self.counts.insertions += 1

    def _drops(self, child: Element, tag: object) -> bool:
        """child를 내용째 지우는가 — 센 값도 여기서 더한다."""
        if tag in _DROPPED_REVISION_TAGS:
            self.counts.deletions += tag == x.W_DEL  # 이동 전 자리(moveFrom)는 이동으로 센다
            return True
        if tag in _RANGE_MARK_TAGS:
            name = child.get(x.W_NAME)
            if name and tag in (x.W_MOVE_FROM_RANGE_START, x.W_MOVE_TO_RANGE_START):
                self.move_names.add(name)
            return True
        if tag in _FORMAT_CHANGE_TAGS:
            self.counts.format_changes += 1
            return True
        if tag == x.W_CELL_INS:
            self.counts.insertions += 1  # 칸은 남기고 표지만 지운다
            return True
        if (tag == x.W_TR and _has_mark(child, x.W_TR_PR, x.W_DEL)) or (tag == x.W_TC and _has_mark(child, x.W_TC_PR, x.W_CELL_DEL)):
            self.counts.deletions += 1
            return True
        return False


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


def _has_visible_content(paragraph: Element) -> bool:
    """수락한 뒤에도 글자나 그림이 남았는가 — 빈 문단은 지운 문단이다."""
    figure_tags = {x.W_DRAWING, x.W_PICT, x.W_OBJECT, x.W_SYM}
    return any(
        (element.tag in (x.W_T, x.M_T) and element.text) or element.tag in figure_tags for element in paragraph.iter()
    )
