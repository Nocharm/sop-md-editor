"""Word 읽기 시험 도우미 — 합성 docx 읽기 · 노드 훑기 · zip 항목 바꾸기와 머리 바이트 고치기."""

import struct
import warnings
import zipfile
from collections.abc import Iterator, Mapping
from io import BytesIO

from app.word.reader import read_word
from app.word.types import Inline, Node, Paragraph, Run, Table, WordLimits, WordTree
from tests.word import docx_factory as f


def read_body(body: str, **kwargs: object) -> WordTree:
    """body XML로 만든 docx를 읽는다(kwargs는 build_docx로)."""
    return read_word(f.build_docx(body, **kwargs))  # type: ignore[arg-type]


def iter_paragraphs(nodes: tuple[Node, ...]) -> Iterator[Paragraph]:
    """표 안까지 문서 순서로 모든 문단."""
    for node in nodes:
        if isinstance(node, Paragraph):
            yield node
        else:
            for row in node.rows:
                for cell in row.cells:
                    yield from iter_paragraphs(cell.nodes)


def iter_tables(nodes: tuple[Node, ...]) -> Iterator[Table]:
    for node in nodes:
        if isinstance(node, Table):
            yield node
            for row in node.rows:
                for cell in row.cells:
                    yield from iter_tables(cell.nodes)


def text_of(paragraph: Paragraph) -> str:
    return "".join(run.text for run in paragraph.runs if isinstance(run, Run))


def runs_of(paragraph: Paragraph) -> list[Inline]:
    return list(paragraph.runs)


def rewrite_zip(data: bytes, changes: Mapping[str, bytes | None]) -> bytes:
    """zip 항목을 바꾸거나(바이트) 더하거나 지운다(None) — 나머지는 그대로."""
    out = BytesIO()
    with zipfile.ZipFile(BytesIO(data)) as source, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for info in source.infolist():
            if info.filename in changes:
                continue
            target.writestr(info.filename, source.read(info.filename))
        for name, content in changes.items():
            if content is not None:
                target.writestr(name, content)
    return out.getvalue()


def make_zip(entries: Mapping[str, bytes], *, compression: int = zipfile.ZIP_DEFLATED) -> bytes:
    out = BytesIO()
    with zipfile.ZipFile(out, "w", compression) as target:
        for name, content in entries.items():
            target.writestr(name, content)
    return out.getvalue()


def make_zip_with_duplicates(names: list[str]) -> bytes:
    out = BytesIO()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # zipfile이 겹친 이름을 경고한다 — 시험이 일부러 만든 것
        with zipfile.ZipFile(out, "w") as target:
            for name in names:
                target.writestr(name, b"x")
    return out.getvalue()


def patch_zip_headers(data: bytes, *, flag_bits: int | None = None, file_size: int | None = None) -> bytes:
    """모든 항목의 머리(로컬 · 중앙 디렉터리)에 일반 목적 비트나 풀린 크기를 덮어쓴다 — 암호 표시 · 크기 속임 시험용."""
    buffer = bytearray(data)
    for signature, flag_at, size_at in ((b"PK\x03\x04", 6, 22), (b"PK\x01\x02", 8, 24)):
        start = 0
        while (index := buffer.find(signature, start)) != -1:
            if flag_bits is not None:
                struct.pack_into("<H", buffer, index + flag_at, flag_bits)
            if file_size is not None:
                struct.pack_into("<I", buffer, index + size_at, file_size)
            start = index + 4
    return bytes(buffer)


SMALL = WordLimits()  # 기본 한도 — 시험이 dataclasses.replace로 줄여 쓴다


def build_plain(*texts: str) -> bytes:
    return f.build_docx("".join(f.p(text) for text in texts))
