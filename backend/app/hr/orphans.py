"""고아 부서 — 문서가 가리키는데 departments에 행이 없는 dept_code(HR 맞추기가 지운 부서). 판정은 find_orphan_codes 한 곳.

문서의 dept_code는 느슨한 참조라 HR 부서가 지워져도 문서는 그대로다 — 고치지 않고 표시해 사람이 보게 한다(bpm과 같은 방식,
사용자 결정 2026-12-22). 관리자 목록(GET /api/admin/hr-sync/orphans)과 미리 보기의 "맞춘 뒤 고아가 될 문서 수"가 같은 판정을 쓴다.
"""

from collections.abc import Iterable, Mapping, Set
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.documents.models import Document
from app.models import Department


@dataclass(frozen=True)
class OrphanDocument:
    id: int
    title: str
    doc_no: str | None  # 목록 사본(마지막 판의 머리) — 아직 번호가 없으면 None


@dataclass(frozen=True)
class OrphanDepartment:
    dept_code: str
    documents: list[OrphanDocument]  # 제목 차례(같으면 id)


def find_orphan_codes(document_codes: Iterable[str], department_codes: Set[str]) -> list[str]:
    """고아 부서 판정 — 문서가 가리키는 코드 가운데 부서 행이 없는 것, 코드 차례."""
    return sorted({code for code in document_codes if code not in department_codes})


def count_orphan_documents(document_counts: Mapping[str, int], department_codes: Set[str]) -> int:
    """부서 코드가 department_codes뿐일 때 고아 부서를 가리킬 문서 수 — 미리 보기가 맞춘 뒤의 코드로 부른다."""
    return sum(document_counts[code] for code in find_orphan_codes(document_counts, department_codes))


async def read_department_codes(session: AsyncSession) -> set[str]:
    return set(await session.scalars(select(Department.dept_code)))


async def read_document_dept_counts(session: AsyncSession) -> dict[str, int]:
    """부서 코드마다 그 코드를 가리키는 문서 수 — 부서가 없는 문서(dept_code null)는 고아가 아니라 뺀다."""
    rows = await session.execute(
        select(Document.dept_code, func.count()).where(Document.dept_code.is_not(None)).group_by(Document.dept_code)
    )
    return {code: count for code, count in rows.tuples() if code is not None}


async def list_orphan_departments(session: AsyncSession) -> list[OrphanDepartment]:
    """지금 고아 부서와 그 문서 — 코드 차례, 문서는 제목 차례. 우리 표만 읽어 HR 설정이 없어도 된다."""
    codes = find_orphan_codes(await read_document_dept_counts(session), await read_department_codes(session))
    if not codes:
        return []
    rows = (
        await session.execute(
            select(Document.dept_code, Document.id, Document.title, Document.doc_no).where(Document.dept_code.in_(codes))
        )
    ).tuples().all()
    grouped: dict[str, list[OrphanDocument]] = {code: [] for code in codes}
    # 차례는 파이썬에서 — 글 비교 규칙(collation)이 sqlite와 Postgres에서 달라 같은 자료가 다르게 줄 서지 않게
    for code, doc_id, title, doc_no in sorted(rows, key=lambda row: (row[0] or "", row[2], row[1])):
        if code is not None:
            grouped[code].append(OrphanDocument(id=doc_id, title=title, doc_no=doc_no))
    return [OrphanDepartment(dept_code=code, documents=grouped[code]) for code in codes]
