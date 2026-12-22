"""PDF test helpers — a doc tree from source text, the text and images read back out of a PDF (whole or page by page), a frozen revision."""

import asyncio
import io

from pypdf import PdfReader
from sqlalchemy import update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.dialect import DocTree, build_doc_tree, parse_document
from app.documents.models import Revision
from app.pdf.service import store_revision_pdf
from app.settings import settings

# 문서 머리 — 제목은 본문 글("원료 칭량")과 다르게 두어 본문이 찍혔는지 따로 본다
FRONT = '---\ndoc_no: "SOP-QA-001"\ntitle: "칭량 SOP"\ntype: SOP\nlang: ko\nrev: "4"\n---\n\n'
FRONT_EN = '---\ndoc_no: "SOP-QA-001"\ntitle: "Weighing SOP"\ntype: SOP\nlang: en\nrev: "4"\n---\n\n'  # 같은 판의 영어 세트 머리


def tree_of(source: str) -> DocTree:
    return build_doc_tree(parse_document(source))


def read_pdf_text(data: bytes) -> str:
    return "\n".join(read_pdf_pages(data))


def read_pdf_pages(data: bytes) -> list[str]:
    """쪽마다 글 — 두 세트 PDF에서 세트의 머리말 · 쪽 번호가 어느 쪽에 찍혔는지 본다."""
    return [page.extract_text() for page in PdfReader(io.BytesIO(data)).pages]


def count_page_images(data: bytes, index: int) -> int:
    return len(PdfReader(io.BytesIO(data)).pages[index].images)


def count_first_page_images(data: bytes) -> int:
    return count_page_images(data, 0)


def count_pages(data: bytes) -> int:
    return len(PdfReader(io.BytesIO(data)).pages)


def freeze_revision(revision_id: int, *, stored: bytes | None = None) -> None:
    """얼림 API를 거치지 않고 판 상태를 직접 바꾼다 — stored가 있으면 그 바이트를 보관본으로 두어 받기가 보관본을 주는지 본다."""

    async def run() -> None:
        engine = create_async_engine(settings.database_url, hide_parameters=True)
        try:
            async with async_sessionmaker(engine, expire_on_commit=False)() as session:
                await session.execute(update(Revision).where(Revision.id == revision_id).values(state="frozen"))
                if stored is not None:
                    await store_revision_pdf(session, revision_id=revision_id, data=stored, actor="qa.member")
                await session.commit()
        finally:
            await engine.dispose()

    asyncio.run(run())
