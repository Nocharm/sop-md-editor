"""EQUIS 판정 — 문서 번호 꼴 · EDW 행 읽기 · 현행 · 다음 · 폐기 · 사람이 적은 Rev.와의 대조. DB와 HTTP를 모르는 순수 함수.

EDW의 최신 표시(LATEST_VERSION__V)는 한 문서의 여러 행이 참이라 읽지 않는다 — 상태와 버전 번호로만 고른다.
"""
# 출처: sop-archivist v1-final backend/app/equis/rules.py (2026-12-23 복사 후 수정 — 옛 번호 따라가기 · 줄 판정을 빼고 승인일 · 다음 버전 · Rev. 대조를 더함)

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

from pydantic import TypeAdapter, ValidationError

from app.text_input import has_unstorable_char

Version = tuple[int, int]  # 5.0 = (5, 0)

MAX_TEXT_CHARS = 300  # 받아 두는 글 칸의 길이 — documents.title과 같다. 넘는 글은 자른다

# 웹훅이 값을 SQL 글에 끼워 넣으므로 문서 번호 꼴이 아닌 글은 보내지 않는다. 길이는 equis_lookups.doc_number(100)와 같다
_NUMBER_RE = re.compile(r"[A-Z0-9][A-Z0-9 ./_-]{1,99}")
# 글에 번호가 하나일 때만 읽는다("5" · "Rev. 5.0" · "v09") — "1.2.3" · 날짜처럼 숫자가 더 있으면 읽지 않는다. 틀리게 맞추면 발행 창에 다른 버전의 날짜가 들어간다
_VERSION_RE = re.compile(r"\D*(\d{1,4})(?:\.(\d{1,4}))?\D*")
_DAY_RE = re.compile(r"\d{4}-\d{2}-\d{2}")

# 생애주기 → 그 생애주기에서 지금 쓰는 버전의 상태
_END_STATUS = {
    "draft to effective lifecycle": "effective",
    "draft to approved lifecycle": "approved",
    "initial to final lifecycle": "final",
}
_AUTHORIZED = "authorized"  # 승인을 마치고 시행일을 기다리는 버전
_SUPERSEDED = "superseded"
_RETIRED = ("obsolete", "withdrawn")


@dataclass(frozen=True)
class EquisRow:
    """EDW 행에서 쓰는 칸만 — 표에는 사람 이름 칸도 있지만 여기에 자리가 없어 parse_row 밖으로 나가지 않는다."""

    number: str
    doc_id: str
    version: Version
    version_text: str  # EDW가 적은 그대로
    status: str
    lifecycle: str
    title: str
    department: str
    approved_on: date | None
    effective_on: date | None
    retired_on: date | None


@dataclass(frozen=True)
class VersionFact:
    version: str
    status: str
    approved_on: date | None = None  # 승인을 지난 버전만 — 초안의 행에는 앞 버전의 날짜가 그대로 적혀 있다
    effective_on: date | None = None
    retired_on: date | None = None  # 폐기 · 철회된 날


@dataclass(frozen=True)
class DocFacts:
    """EQUIS 문서 하나의 사실 — equis_lookups.facts에 이 꼴로 남는다. 칸을 더할 때는 기본값을 둔다(옛 줄도 읽히게)."""

    doc_id: str
    title: str
    department: str
    current: VersionFact | None = None
    in_progress: tuple[VersionFact, ...] = ()  # 현행보다 높은, 승인 · 시행을 향해 가는 버전 — 낮은 것부터
    retired: VersionFact | None = None

    @property
    def next_version(self) -> VersionFact | None:
        return self.in_progress[-1] if self.in_progress else None


@dataclass(frozen=True)
class RevMatch:
    state: Literal["current", "in_progress"]
    fact: VersionFact


_FACTS = TypeAdapter(DocFacts)


def dump_facts(facts: DocFacts) -> dict[str, Any]:
    return _FACTS.dump_python(facts, mode="json")


def load_facts(stored: object) -> DocFacts | None:
    """받아 둔 JSON → 사실. 못 읽으면 None — 옛 꼴로 남은 한 줄 때문에 문서 목록이나 확정의 응답이 실패하지 않게."""
    try:
        return _FACTS.validate_python(stored)
    except ValidationError:
        return None


# --- 읽기 ---


def read_number(text: str | None) -> str | None:
    """EQUIS에 물을 문서 번호(앞뒤 빈칸을 떼고 대문자로) — 비었거나 문서 번호 꼴이 아니면 None. 판정은 여기 한 곳이다."""
    number = (text or "").strip().upper()
    return number if _NUMBER_RE.fullmatch(number) else None


def parse_version(text: str) -> Version | None:
    found = _VERSION_RE.fullmatch(text)
    return (int(found[1]), int(found[2] or 0)) if found else None


def read_day(value: object) -> date | None:
    """`_KST` 칸의 날짜 — 자정 Z로 와도 적힌 날짜 그대로다(UTC로 보고 옮기면 하루가 밀린다)."""
    found = _DAY_RE.match(_read_text(value))
    try:
        return date.fromisoformat(found[0]) if found else None
    except ValueError:
        return None


def _read_text(value: object) -> str:
    """웹훅의 글 · 숫자 칸 → 글. DB나 응답에 담지 못하는 글자가 들었으면 빈 글 — 제목 하나 때문에 문서 목록 전체가 500이 되지 않게."""
    text = str(value).strip() if isinstance(value, str | int | float) else ""
    return "" if has_unstorable_char(text) else text[:MAX_TEXT_CHARS]


def parse_row(raw: object) -> EquisRow | None:
    """EDW 행 하나 — 객체가 아니거나 번호 · 문서 id · 버전 · 상태를 못 읽으면 None."""
    if not isinstance(raw, Mapping):
        return None
    number = _read_text(raw.get("DOC_DOCUMENT_NUMBER")).upper()
    doc_id = _read_text(raw.get("DOC_DOCUMENT_ID"))
    version_text = _read_text(raw.get("DOC_VERSION"))
    status = _read_text(raw.get("DOC_DOCUMENT_STATUS"))
    version = parse_version(version_text)
    if not (number and doc_id and status) or version is None:
        return None
    return EquisRow(
        number=number,
        doc_id=doc_id,
        version=version,
        version_text=version_text,
        status=status,
        lifecycle=_read_text(raw.get("DOC_LIFECYCLE")),
        title=_read_text(raw.get("DOC_DOCUMENT_NAME")),
        department=_read_text(raw.get("DOC_OWNING_DEPARTMENT")),
        approved_on=read_day(raw.get("DOC_APPROVED_DATE_KST")),
        effective_on=read_day(raw.get("DOC_EFFECTIVE_DATE_KST")),
        retired_on=read_day(raw.get("DOC_OBSOLETE_DATE_KST")) or read_day(raw.get("DOC_WITHDRAWN_DATE_KST")),
    )


# --- 판정 ---


def _is_in_use(row: EquisRow) -> bool:
    """그 행의 생애주기에서 끝 상태인가 — 모르는 생애주기면 끝 상태 셋 가운데 하나인가."""
    status = row.status.casefold()
    end_status = _END_STATUS.get(row.lifecycle.casefold())
    return status == end_status if end_status else status in _END_STATUS.values()


def _build_version_fact(row: EquisRow) -> VersionFact:
    is_approved = row.status.casefold() in (*_END_STATUS.values(), _AUTHORIZED)
    return VersionFact(
        version=row.version_text,
        status=row.status,
        approved_on=row.approved_on if is_approved else None,
        effective_on=row.effective_on if is_approved else None,
        retired_on=row.retired_on if row.status.casefold() in _RETIRED else None,
    )


def _build_document_facts(rows: Sequence[EquisRow]) -> DocFacts:
    ordered = sorted(rows, key=lambda row: row.version)
    top = ordered[-1]
    current = next((row for row in reversed(ordered) if _is_in_use(row)), None)
    is_retired = top.status.casefold() in _RETIRED
    # 현행보다 낮은 초안은 다음 정식 버전에 밀려 남은 것이다
    above = [row for row in ordered if current is None or row.version > current.version]
    in_progress = [] if is_retired else [row for row in above if row.status.casefold() not in (*_RETIRED, _SUPERSEDED)]
    named = current or top  # 제목 · 부서는 지금 쓰는 버전의 것 — 초안이 바꾼 이름은 아직 공식 이름이 아니다
    return DocFacts(
        doc_id=named.doc_id,
        title=named.title,
        department=named.department,
        current=_build_version_fact(current) if current else None,
        in_progress=tuple(_build_version_fact(row) for row in in_progress),
        retired=_build_version_fact(top) if is_retired else None,
    )


def build_facts(rows: Sequence[EquisRow]) -> DocFacts:
    """한 번호의 행들(비어 있지 않다) → 사실. 같은 번호의 EQUIS 문서가 둘이면(번호를 다시 쓴 것) 버전을 섞지 않고 하나만 — 현행이 있는 것, 폐기되지 않은 것, 버전이 높은 것 차례."""
    documents: dict[str, list[EquisRow]] = {}
    for row in rows:
        documents.setdefault(row.doc_id, []).append(row)

    def rank(group: Sequence[EquisRow]) -> tuple[bool, bool, Version]:
        facts = _build_document_facts(group)
        return facts.current is not None, facts.retired is None, max(row.version for row in group)

    return _build_document_facts(max(documents.values(), key=rank))


def is_same_version(rev: str | None, version: str) -> bool:
    """작성자가 적은 Rev.("5" · "5.0" · "Rev. 5.0")와 EQUIS 버전이 같은가 — 두 글을 견주는 곳은 여기 한 곳이다."""
    written = parse_version(rev or "")
    return written is not None and written == parse_version(version)


def match_rev(facts: DocFacts, rev: str | None) -> RevMatch | None:
    """이 Rev.가 EQUIS의 현행 버전인가, 아직 그리로 가는 버전인가 — 어느 쪽도 아니면(지난 버전 · EQUIS에 없는 번호) None."""
    if facts.current is not None and is_same_version(rev, facts.current.version):
        return RevMatch("current", facts.current)
    found = next((fact for fact in facts.in_progress if is_same_version(rev, fact.version)), None)
    return RevMatch("in_progress", found) if found else None
