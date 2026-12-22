"""docx 꾸러미 읽기 — 안전 zip · 단 하나의 XML 읽기 함수 `parse_xml` · 관계(rels). 보기용 사본을 묶는 쓰기 둘(`format_xml` · `write_package`)도 여기 있다.

남이 올린 파일이라 여기서 막는다: 항목 수 · 압축 비율 · 풀린 합 · 경로 탈출 · 크기 속임 · 겹친 이름 · 암호 항목, XML의 DTD(엔티티 폭탄 ·
바깥 엔티티) · 깊이 · 요소 수. 관계의 바깥 주소는 열지 않는다. XML을 읽는 표준 파서 호출은 `parse_xml` 안에만 있다(tests/word가 소스를 훑어 막는다).
출처: sop-archivist backend/app/sop/extract/docx_reader.py의 open_safe_zip · _read_entry · _load_part · 관계 읽기 (2026-12-22 복사 후 수정).
"""

import posixpath
import re
import zipfile
import zlib
from collections.abc import Iterable
from dataclasses import dataclass
from io import BytesIO
from urllib.parse import unquote
from xml.etree.ElementTree import Element, ParseError, fromstring, register_namespace, tostring
from xml.parsers import expat

from app.word import ooxml
from app.word.types import (
    DRM_MARKED,
    ENCRYPTED,
    INVALID_FORMAT,
    INVALID_XML,
    MAX_HREF_CHARS,
    NOT_ZIP,
    OLE_CONTAINER,
    PDF,
    RATIO_CHECK_MIN_BYTES,
    TOO_DEEP,
    TOO_LARGE,
    UNSAFE_ZIP,
    WordLimits,
    WordRejected,
)

OLE_SIGNATURE = b"\xd0\xcf\x11\xe0"  # 암호 · DRM이 걸린 Office 파일과 옛 .doc는 zip이 아니라 OLE 복합 문서다
PDF_SIGNATURE = b"%PDF-"
DRM_MARK = b"DRM"
DRM_HEAD_BYTES = 64  # DRM 글자를 찾는 앞머리 길이 — 본문 어딘가의 우연한 "DRM"을 집지 않게 짧게 둔다
_DRIVE_RE = re.compile(r"^[A-Za-z]:")
_ENCRYPTED_FLAG = 0x1  # zip 일반 목적 비트 0 — 항목 암호화
# STORED · DEFLATED만 받는다 — bz2 · LZMA는 풀 때 쓰는 메모리 · 시간이 선언 크기와 따로 놀아(압축 폭탄) 한도로 막기 어렵고 Word는 쓰지 않는다
_ALLOWED_COMPRESSION = (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
_FIXED_TIME = (1980, 1, 1, 0, 0, 0)  # 우리가 쓰는 zip 항목의 시각 — 같은 입력이면 같은 바이트가 되게(1980은 zip이 적을 수 있는 가장 이른 해)
_MEDIA_LEVEL, _TEXT_LEVEL = 1, 6  # 압축 세기 — 사진은 이미 눌려 있어 세게 해도 시간만 든다


@dataclass(frozen=True)
class Relationship:
    rel_id: str
    kind: str  # 관계 종류 URI의 마지막 조각(header · footer · image …) — Transitional · Strict 둘 다 같다
    target: str | None  # zip 안 경로, 바깥 대상이면 None
    external: str | None  # 바깥 주소 글(열지 않는다), 안쪽 대상이면 None


@dataclass(frozen=True)
class Part:
    name: str  # zip 안 경로
    root: Element
    relationships: tuple[Relationship, ...]

    @property
    def label(self) -> str:
        """xml 경로 머리 — 확장자 없는 파일 이름(document · header1 · footnotes …)."""
        return posixpath.splitext(posixpath.basename(self.name))[0]

    def get_rel_targets(self) -> dict[str, str]:
        return {rel.rel_id: rel.target for rel in self.relationships if rel.target is not None}

    def get_rel_externals(self) -> dict[str, str]:
        return {rel.rel_id: rel.external for rel in self.relationships if rel.external is not None}


def open_package(data: bytes, limits: WordLimits) -> zipfile.ZipFile:
    """zip 열기와 안전 검사 — 받지 않으면 WordRejected. 이 안전 검사 밖에서 zip을 열지 않는다."""
    if len(data) > limits.max_file_bytes:
        raise WordRejected(TOO_LARGE, "file", limits.max_file_bytes)
    if data[:4] == OLE_SIGNATURE:
        raise WordRejected(OLE_CONTAINER)
    if data[:5] == PDF_SIGNATURE:
        raise WordRejected(PDF)
    try:
        archive = zipfile.ZipFile(BytesIO(data))
    except NotImplementedError as error:
        raise WordRejected(INVALID_FORMAT, "zip_version") from error  # 이 zipfile이 모르는 zip 버전
    except (zipfile.BadZipFile, ValueError, EOFError, OverflowError) as error:
        # 보호를 푼 사본을 올리라고 알릴 수 있게 손상과 DRM을 가른다
        raise WordRejected(DRM_MARKED if DRM_MARK in data[:DRM_HEAD_BYTES] else NOT_ZIP) from error
    try:
        _check_entries(archive, limits)
    except WordRejected:
        archive.close()
        raise
    return archive


def _check_entries(archive: zipfile.ZipFile, limits: WordLimits) -> None:
    entries = archive.infolist()
    if len(entries) > limits.max_zip_entries:
        raise WordRejected(UNSAFE_ZIP, "entries", limits.max_zip_entries)
    if sum(entry.file_size for entry in entries) > limits.max_unzipped_bytes:
        raise WordRejected(UNSAFE_ZIP, "unzipped", limits.max_unzipped_bytes)
    seen: set[str] = set()
    for entry in entries:
        if entry.flag_bits & _ENCRYPTED_FLAG:
            raise WordRejected(ENCRYPTED)
        if entry.compress_type not in _ALLOWED_COMPRESSION:
            raise WordRejected(UNSAFE_ZIP, "compression")
        if _is_unsafe_entry(entry, limits):
            raise WordRejected(UNSAFE_ZIP, "entry")
        # 같은(대소문자만 다른) 이름이 둘이면 어느 쪽을 읽느냐에 따라 보이는 글이 갈린다 — 가려 읽는 속임수라 받지 않는다
        key = entry.filename.casefold()
        if key in seen:
            raise WordRejected(UNSAFE_ZIP, "duplicate")
        seen.add(key)


def _is_unsafe_entry(entry: zipfile.ZipInfo, limits: WordLimits) -> bool:
    name = entry.filename
    if name.startswith(("/", "\\")) or _DRIVE_RE.match(name) or ".." in re.split(r"[/\\]", name):
        return True
    return entry.file_size >= RATIO_CHECK_MIN_BYTES and entry.file_size > limits.max_compression_ratio * entry.compress_size


def read_entry(archive: zipfile.ZipFile, name: str, max_bytes: int) -> bytes | None:
    """항목을 푼다 — 없으면 None. 선언된 풀린 크기가 max_bytes를 넘으면 거절.

    archive.read는 압축 흐름 전체를 한 번에 풀어 크기를 속인 항목이 메모리를 다 쓴다. 선언 크기까지만 읽고, 거기서 zipfile이
    CRC를 대조하므로(선언이 실제보다 작으면 잘린 글의 CRC가 맞지 않아 BadZipFile) 크기를 속인 항목은 거절된다.
    """
    try:
        info = archive.getinfo(name)
    except KeyError:
        return None
    if info.file_size > max_bytes:
        raise WordRejected(TOO_LARGE, "part", max_bytes)
    try:
        with archive.open(info) as entry:
            body = entry.read(info.file_size)
    # 선언 크기 · CRC · 머리가 실제 흐름과 다르다 — 크기를 속인 압축 폭탄과 같은 모양이다
    except zipfile.BadZipFile as error:
        raise WordRejected(UNSAFE_ZIP, "size_lie") from error
    # 항목 안쪽이 깨졌거나(압축 손상 · 잘림) 읽을 수 없는 방식(암호화 · 지원 안 하는 압축)
    except (zlib.error, RuntimeError, EOFError, NotImplementedError, OverflowError) as error:
        raise WordRejected(INVALID_FORMAT, "entry") from error
    return body


def parse_xml(content: bytes, limits: WordLimits) -> Element:
    """XML → 요소 나무 — 이 함수가 표준 파서를 부르는 유일한 자리다.

    먼저 expat으로 훑어 DTD(엔티티 폭탄 · 바깥 엔티티)와 지나친 깊이 · 요소 수를 거절하고(나무를 짓기 전이라 메모리를 안 쓴다),
    통과한 것만 표준 ElementTree로 읽는다. 훑기가 DTD를 이미 거절하므로 표준 파서에는 엔티티가 닿지 않는다.
    """
    _scan_xml(content, limits)
    try:
        return fromstring(content)  # 앞 훑기가 DTD를 거절한 뒤라 엔티티가 닿지 않는다
    except ParseError as error:
        raise WordRejected(INVALID_XML) from error
    except (LookupError, ValueError, UnicodeError) as error:
        # 선언한 인코딩을 모르거나(euc-kr · utf-7 선언) 그 인코딩으로 풀 수 없다 — 날 예외 대신 까닭 코드로
        raise WordRejected(INVALID_XML, "encoding") from error


def _scan_xml(content: bytes, limits: WordLimits) -> None:
    parser = expat.ParserCreate()
    depth = 0
    count = 0

    def reject_dtd(*_args: object) -> None:
        raise WordRejected(INVALID_XML, "dtd")

    def start_element(_name: str, _attrs: dict[str, str]) -> None:
        nonlocal depth, count
        depth += 1
        count += 1
        if depth > limits.max_xml_depth:
            raise WordRejected(TOO_DEEP, "depth", limits.max_xml_depth)
        if count > limits.max_xml_elements:
            raise WordRejected(TOO_LARGE, "elements", limits.max_xml_elements)

    def end_element(_name: str) -> None:
        nonlocal depth
        depth -= 1

    # 선언 · 엔티티 · 표기법 어느 꼴이든 DOCTYPE이 시작되면 거절한다(UTF-16 · 바깥 엔티티 꼴도 같은 핸들러를 지난다)
    parser.StartDoctypeDeclHandler = reject_dtd
    parser.EntityDeclHandler = reject_dtd
    parser.StartElementHandler = start_element
    parser.EndElementHandler = end_element
    try:
        parser.Parse(content, True)
    except expat.ExpatError as error:
        raise WordRejected(INVALID_XML) from error
    except (LookupError, ValueError, UnicodeError) as error:
        raise WordRejected(INVALID_XML, "encoding") from error


for _prefix, _uri in (("w", ooxml.W_NS), ("r", ooxml.R_NS), ("wp", ooxml.WP_NS), ("a", ooxml.A_NS), ("m", ooxml.M_NS), ("pic", ooxml.PIC_NS)):
    register_namespace(_prefix, _uri)  # 쓸 때의 접두 — 없으면 ns0 · ns1로 나온다(뜻은 같다)


def format_xml(root: Element) -> bytes:
    """요소 나무 → XML 바이트 — 글과 속성은 표준 쓰개가 이스케이프한다."""
    return tostring(root, encoding="utf-8", xml_declaration=True)


def write_package(entries: Iterable[tuple[str, bytes]]) -> bytes:
    """(이름, 내용)들 → zip 바이트 — zip을 쓰는 유일한 자리다."""
    out = BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for name, content in entries:
            info = zipfile.ZipInfo(name, _FIXED_TIME)
            archive.writestr(info, content, zipfile.ZIP_DEFLATED, _TEXT_LEVEL if name.endswith((".xml", ".rels")) else _MEDIA_LEVEL)
    return out.getvalue()


def find_main_part(archive: zipfile.ZipFile, limits: WordLimits) -> str:
    """본문 부품 이름 — _rels/.rels의 officeDocument 관계를 따른다(Word for the web · SharePoint는 document2.xml로 저장한다).
    관계가 없거나 그 파일이 없으면 word/document.xml."""
    content = read_entry(archive, ooxml.ROOT_RELS_PART, limits.max_xml_part_bytes)
    if content is not None:
        for element in parse_xml(content, limits).findall(ooxml.PKG_RELATIONSHIP):
            kind = element.get("Type", "").rsplit("/", 1)[-1]
            if kind == "officeDocument" and element.get("TargetMode") != "External":
                target = resolve_target("", element.get("Target", ""))
                if target is not None and target in archive.NameToInfo:
                    return target
    return ooxml.DOCUMENT_PART


def load_part(archive: zipfile.ZipFile, name: str, limits: WordLimits, *, max_bytes: int | None = None) -> Part:
    """관계로 이어진 부분 — 없거나 못 읽으면 글이 조용히 빠지지 않도록 거절한다."""
    max_bytes = limits.max_xml_part_bytes if max_bytes is None else max_bytes
    content = read_entry(archive, name, max_bytes)
    if content is None:
        raise WordRejected(INVALID_FORMAT, "part_missing")
    return Part(name, parse_xml(content, limits), load_relationships(archive, name, limits))


def load_relationships(archive: zipfile.ZipFile, part_name: str, limits: WordLimits) -> tuple[Relationship, ...]:
    rels_name = posixpath.join(posixpath.dirname(part_name), "_rels", posixpath.basename(part_name) + ".rels")
    content = read_entry(archive, rels_name, limits.max_xml_part_bytes)
    if content is None:
        return ()
    relationships = []
    for element in parse_xml(content, limits).findall(ooxml.PKG_RELATIONSHIP):
        target = element.get("Target", "")
        is_external = element.get("TargetMode") == "External" or ooxml.is_external_target(target)
        resolved = None if is_external else resolve_target(part_name, target)
        relationships.append(
            Relationship(
                rel_id=element.get("Id", ""),
                kind=element.get("Type", "").rsplit("/", 1)[-1],
                target=resolved,
                # 바깥 주소는 글로만 가진다 — 어떤 경우에도 열거나 따라가지 않는다
                external=target[:MAX_HREF_CHARS] if is_external else None,
            )
        )
    return tuple(relationships)


def resolve_target(part_name: str, target: str) -> str | None:
    """관계 대상 → zip 안 경로. "/"로 시작하면 패키지 루트 기준, 아니면 원본 부분의 폴더 기준 — 꾸러미 밖으로 나가는 경로는 None."""
    path = unquote(target.split("#", 1)[0])  # 한글 파일 이름은 관계에 %EA%B7%B8…로 적히고 zip 항목 이름은 풀린 글이다
    if path.startswith("/"):
        resolved = posixpath.normpath(path.lstrip("/"))
    else:
        resolved = posixpath.normpath(posixpath.join(posixpath.dirname(part_name), path))
    if resolved in ("", ".") or resolved.startswith("..") or resolved.startswith("/"):
        return None
    return resolved


def find_targets(relationships: Iterable[Relationship], kind: str) -> list[str]:
    """관계 순서대로 대상 경로 — 두 관계가 같은 부분을 가리켜도 한 번만 읽는다."""
    targets: list[str] = []
    for rel in relationships:
        if rel.kind == kind and rel.target is not None and rel.target not in targets:
            targets.append(rel.target)
    return targets
