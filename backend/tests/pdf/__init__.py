"""PDF test helpers — a doc tree from source text, the text, images and links read back out of a PDF (whole or page by page), a frozen revision."""

import asyncio
import io
import math
from dataclasses import dataclass

from pypdf import PdfReader
from sqlalchemy import update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.dialect import DocTree, build_doc_tree, parse_document
from app.documents.models import Revision
from app.pdf.service import store_revision_pdf
from app.settings import settings

MM_PER_POINT = 25.4 / 72
PAGE_MARGIN_MM = 20  # sop.typ · wi.typ의 왼쪽 여백
# 문서 머리 — 제목은 본문 글("원료 칭량")과 다르게 두어 본문이 찍혔는지 따로 본다
FRONT = '---\ndoc_no: "SOP-QA-001"\ntitle: "칭량 SOP"\ntype: SOP\nlang: ko\nrev: "4"\n---\n\n'
FRONT_EN = '---\ndoc_no: "SOP-QA-001"\ntitle: "Weighing SOP"\ntype: SOP\nlang: en\nrev: "4"\n---\n\n'  # 같은 판의 영어 세트 머리


def tree_of(source: str) -> DocTree:
    return build_doc_tree(parse_document(source), steps="clause")


def read_pdf_text(data: bytes) -> str:
    return "\n".join(read_pdf_pages(data))


def read_pdf_pages(data: bytes) -> list[str]:
    """쪽마다 글 — 두 세트 PDF에서 세트의 머리말 · 쪽 번호가 어느 쪽에 찍혔는지 본다."""
    return [page.extract_text() for page in PdfReader(io.BytesIO(data)).pages]


def read_text_sizes(data: bytes, text: str) -> list[float]:
    """PDF에서 `text`가 든 글줄의 실제 글자 크기(pt) — 글 크기 × 글줄 행렬 × 그림 변환(Typst가 SVG를 줄여 끼우면 변환에 배율이 든다)."""
    found: list[float] = []
    for page in PdfReader(io.BytesIO(data)).pages:

        def visit(piece: str, cm: list[float], tm: list[float], _font: object, font_size: float) -> None:
            if text in piece:
                found.append(font_size * math.hypot(cm[0] * tm[0] + cm[2] * tm[1], cm[1] * tm[0] + cm[3] * tm[1]))

        page.extract_text(visitor_text=visit)
    return found


def read_line_starts(data: bytes) -> list[tuple[str, float]]:
    """글줄 조각마다 (글, 왼쪽 여백에서 떨어진 mm) — 쪽 차례. 번호와 글은 따로 놓여 조각도 따로다."""
    found: list[tuple[str, float]] = []
    for page in PdfReader(io.BytesIO(data)).pages:

        def visit(piece: str, cm: list[float], tm: list[float], _font: object, _size: float) -> None:
            if piece.strip():
                x = tm[4] * cm[0] + tm[5] * cm[2] + cm[4]
                found.append((piece.strip(), round(x * MM_PER_POINT - PAGE_MARGIN_MM, 1)))

        page.extract_text(visitor_text=visit)
    return found


def read_bookmarks(data: bytes) -> list[str]:
    """PDF 책갈피의 이름 — 겹까지 펴서 차례로."""

    def walk(items: list[object]) -> list[str]:
        return [name for item in items for name in (walk(item) if isinstance(item, list) else [str(item.title)])]  # type: ignore[attr-defined]

    return walk(PdfReader(io.BytesIO(data)).outline)


@dataclass(frozen=True)
class PdfLink:
    page: int
    text: str  # 눌리는 자리에 찍힌 글
    target_page: int
    target_text: str  # 이어진 자리에서 시작하는 글줄


def read_links(data: bytes) -> list[PdfLink]:
    """문서 안 링크의 주석(annotation) — 어느 쪽의 무슨 글을 누르면 어느 쪽의 무슨 글로 가는지, 쪽 차례."""
    reader = PdfReader(io.BytesIO(data))
    pieces = read_pieces(data)
    indexes = {page.indirect_reference: number for number, page in enumerate(reader.pages)}
    found: list[PdfLink] = []
    for number, page in enumerate(reader.pages):
        for annotation in map(lambda item: item.get_object(), page.get("/Annots") or []):
            if "/Dest" not in annotation:
                continue
            left, bottom, right, top = map(float, annotation["/Rect"])
            text = "".join(piece for piece, x, y in pieces[number] if left - 1 <= x < right and bottom <= y <= top)
            target, _, x, y, *_ = annotation["/Dest"]
            below = [piece for piece in pieces[indexes[target]] if piece[2] <= float(y)]
            line = max((piece[2] for piece in below), default=0.0)
            found.append(PdfLink(number, text.strip(), indexes[target], "".join(piece for piece, at, base in below if abs(base - line) < 2 and at >= float(x) - 1).strip()))
    return found


def read_pieces(data: bytes) -> list[list[tuple[str, float, float]]]:
    """쪽마다 글 조각의 (글, 왼쪽, 밑줄) — pt, 쪽의 왼쪽 아래가 0."""
    pages: list[list[tuple[str, float, float]]] = []
    for page in PdfReader(io.BytesIO(data)).pages:
        found: list[tuple[str, float, float]] = []

        def visit(piece: str, cm: list[float], tm: list[float], _font: object, _size: float, _found: list[tuple[str, float, float]] = found) -> None:
            if piece.strip():
                _found.append((piece.strip("\n"), tm[4] * cm[0] + tm[5] * cm[2] + cm[4], tm[4] * cm[1] + tm[5] * cm[3] + cm[5]))

        page.extract_text(visitor_text=visit)
        pages.append(found)
    return pages


def read_image_widths(data: bytes) -> list[float]:
    """그림마다 쪽에 찍힌 폭(mm) — 그릴 때의 변환 행렬에서 읽는다."""
    found: list[float] = []
    for page in PdfReader(io.BytesIO(data)).pages:

        def visit(operator: bytes, _operands: object, cm: list[float], _tm: object) -> None:
            if operator == b"Do":
                found.append(math.hypot(cm[0], cm[1]) * MM_PER_POINT)

        page.extract_text(visitor_operand_before=visit)
    return found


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
