"""그림 판별 — 올린 바이트의 머리를 보고 종류를 정한다(올린 사람이 말한 형식은 믿지 않는다). SVG는 스크립트 · 바깥 자원이 없는 그림만 받는다."""

import asyncio
import base64
import logging
import re
import struct
from urllib.parse import unquote_to_bytes

from app.errors import raise_rule
from app.pdf.build import find_unprintable_image_error, typst_slots

logger = logging.getLogger(__name__)

MAX_ICON_BYTES = 512 * 1024  # 아이콘 한 장 — 글 사이에 끼는 크기라 작게. 올리면 화면 · PDF가 모두 이 크기를 읽는다
MAX_ASSET_BYTES = 10 * 1024 * 1024  # 문서 그림 한 장 — 사진 한 장 정도, 늘리면 PDF 쪽 메모리가 는다
# 그림 한 장(SVG 안에 든 그림 하나하나도)의 가로×세로 — Typst는 다 풀어 그리니 RGBA로 200 MB(1 MB PNG가 20000²를 적으면 1.2 GB, 2026-12-22 측정).
# 휴대폰 사진(12~24 MP)은 넉넉하다. 늘리면 조판 메모리가 는다(compose backend 1G, 동시 PDF_MAX_CONCURRENCY)
MAX_IMAGE_PIXELS = 50_000_000
MAX_SVG_NESTING = 2  # SVG 안 data: SVG를 몇 겹까지 따라가 보는지 — 더 깊으면 거절
ICON_TYPES = {"image/png", "image/svg+xml"}
ASSET_TYPES = ICON_TYPES | {"image/jpeg"}
# 그림은 이 머리와 함께 보낸다 — SVG 안의 스크립트 · 바깥 자원 읽기를 브라우저가 막는다
IMAGE_HEADERS = {
    "Content-Security-Policy": "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:",
    "X-Content-Type-Options": "nosniff",
}

_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_JPEG_MAGIC = b"\xff\xd8\xff"
_SVG_HEAD_CHARS = 1024  # <svg 를 찾는 앞부분 — 그 앞에 긴 글이 있으면 그림이 아니다
_SVG_BANNED_RE = re.compile(r"<!(?:doctype|entity)", re.IGNORECASE)  # 외부 · 확장 엔티티는 방언 밖(XXE · 폭탄)
_SVG_OPEN_RE = re.compile(r"<svg\b", re.IGNORECASE)
# 아래는 거절 목록이다(방언의 그림은 정적 그림뿐이라 허용 목록 파서보다 싸다). 화면은 SVG를 응답의 sandbox CSP 밖(data: · blob: 주소)에서도
# 그리므로 "새 탭에서 이미지 열기"로 문서가 되어도 스크립트가 돌거나 바깥을 읽을 거리가 없어야 한다. 글 내용에 우연히 걸리면 거절 쪽으로 기운다
_SVG_ACTIVE_ELEMENT_RE = re.compile(r"<\s*(?:[\w.-]+:)?(?:script|foreignobject|iframe|embed|object)\b", re.IGNORECASE)  # 접두사가 붙어도(h:script)
_SVG_ACTIVE_ATTR_RE = re.compile(r"\b(?:on[a-z]+|xml:base)\s*=", re.IGNORECASE)  # on* 사건 속성 · 같은 문서 고리(#…)를 바깥으로 돌리는 xml:base
_SVG_HREF_RE = re.compile(r"""\bhref\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.IGNORECASE)  # href · xlink:href · 처리 지시(xml-stylesheet)의 href
_SVG_CHAR_REF_RE = re.compile(r"&#(?:x([0-9a-f]+)|([0-9]+));", re.IGNORECASE)
_URL_IGNORED_RE = re.compile(r"[\x00-\x20]+")  # 브라우저는 주소의 제어 글자 · 공백(탭 · 줄바꿈)을 지우고 읽는다 — "java<탭>script:"가 javascript:가 된다
_SAFE_HREF_PREFIXES = ("#", "data:image/")  # 같은 문서 안 고리 · 그림 data: 주소만 — 나머지(http · 상대 경로 · //)는 바깥 파일을 읽는다
_REPLACEMENT_CHAR = chr(0xFFFD)
_SVG_ATTR_VALUE_RE = re.compile(r"""=\s*(?:"([^"]*)"|'([^']*)')""")  # 날 글의 따옴표가 진짜 경계 — 풀기 전에 칸부터 자른다
_DATA_IMAGE_RE = re.compile(r"\s*data:image/([\w.+-]+)([^,]*),(.*)", re.IGNORECASE | re.DOTALL)
_XML_ENTITIES = (("&lt;", "<"), ("&gt;", ">"), ("&quot;", '"'), ("&apos;", "'"), ("&amp;", "&"))  # &amp;는 끝에 — 한 번만 풀리게
_BASE64_IGNORED_RE = re.compile(r"[^A-Za-z0-9+/]")
_JPEG_SOF_MARKERS = frozenset({0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF})  # 크기를 적는 SOFn(DHT C4 · JPG C8 · DAC CC 빼고)
_JPEG_BARE_MARKERS = frozenset({0x01, *range(0xD0, 0xD8)})  # 길이 칸이 없는 표지(TEM · RSTn)


def sniff_image(data: bytes) -> str | None:
    """PNG · JPEG · SVG면 그 종류, 아니면 None. 스크립트 · 바깥 고리가 든 SVG는 422 image_invalid(reason svg_unsafe)로 거절한다."""
    if data.startswith(_PNG_MAGIC):
        return "image/png"
    if data.startswith(_JPEG_MAGIC):
        return "image/jpeg"
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    if _SVG_BANNED_RE.search(text) or not _SVG_OPEN_RE.search(text[:_SVG_HEAD_CHARS]):
        return None
    if _has_active_svg_content(text):
        raise_rule(422, "image_invalid", reason="svg_unsafe")
    return "image/svg+xml"


def _has_active_svg_content(text: str) -> bool:
    if _SVG_ACTIVE_ELEMENT_RE.search(text) or _SVG_ACTIVE_ATTR_RE.search(text):
        return True
    # 글자 참조(&#x61;)와 끼운 공백을 풀어 본다 — 애니메이션(set to=…)처럼 href 칸이 아닌 곳에서도 javascript: 주소를 만들 수 있다
    if "javascript:" in _normalize_url_text(text):
        return True
    return any(not _normalize_url_text(quoted or single).startswith(_SAFE_HREF_PREFIXES) for quoted, single in _SVG_HREF_RE.findall(text))


def _normalize_url_text(value: str) -> str:
    return _URL_IGNORED_RE.sub("", _SVG_CHAR_REF_RE.sub(_decode_char_ref, value)).lower()


_CHAR_REF_MAX_DIGITS = 8  # 앞 0을 뺀 자릿수 — 0x10FFFF는 16진 6자리 · 10진 7자리라 넘으면 범위 밖. int()는 4,300자리를 넘는 글을 ValueError로 거절한다


def _decode_char_ref(match: re.Match[str]) -> str:
    hex_digits, decimal_digits = match.groups()
    digits = (hex_digits or decimal_digits).lstrip("0") or "0"  # 앞 0은 브라우저가 읽는다(&#000106; = j) — 자릿수로 거르기 전에 뺀다
    if len(digits) > _CHAR_REF_MAX_DIGITS:
        return _REPLACEMENT_CHAR
    code = int(digits, 16) if hex_digits else int(digits)
    return chr(code) if code <= 0x10FFFF else _REPLACEMENT_CHAR  # 범위 밖은 XML 파서가 거절하는 글 — 찾기에서는 빈 자리 하나로


def find_image_size_problem(media_type: str, data: bytes) -> str | None:
    """Typst에 넘기기 전에 머리에 적힌 크기만 읽는다 — 화소가 한도를 넘으면 "too_many_pixels", SVG 안에 PNG · JPEG · SVG 밖의 그림이 들었으면
    "svg_inner_image", 아니면 None. 크기를 못 읽는 그림은 Typst가 판정한다(풀 수 없으면 메모리도 쓰지 않는다)."""
    if media_type == "image/svg+xml":
        return _find_svg_inner_problem(data.decode("utf-8", errors="replace"), depth=0)
    return _check_pixel_count(data)


def _check_pixel_count(data: bytes) -> str | None:
    pixels = _read_pixel_count(data)
    return "too_many_pixels" if pixels is not None and pixels > MAX_IMAGE_PIXELS else None


def _read_pixel_count(data: bytes) -> int | None:
    if data.startswith(_PNG_MAGIC):
        if len(data) < 24:
            return None
        width, height = struct.unpack(">II", data[16:24])  # 첫 덩이는 늘 IHDR
        return width * height
    if data.startswith(_JPEG_MAGIC):
        return _read_jpeg_pixel_count(data)
    return None


def _read_jpeg_pixel_count(data: bytes) -> int | None:
    at = 2  # SOI 뒤
    while at + 4 <= len(data):
        if data[at] != 0xFF:
            return None
        marker = data[at + 1]
        if marker == 0xFF:  # 표지 앞 채움 바이트
            at += 1
        elif marker in _JPEG_BARE_MARKERS:
            at += 2
        elif marker in _JPEG_SOF_MARKERS:
            if at + 9 > len(data):
                return None
            height, width = struct.unpack(">HH", data[at + 5 : at + 9])
            return width * height
        elif marker in (0xD9, 0xDA):  # 끝 · 스캔 시작 — 크기 없이 그림이 시작되면 풀개도 크기를 모른다
            return None
        else:
            at += 2 + struct.unpack(">H", data[at + 2 : at + 4])[0]
    return None


def _find_svg_inner_problem(text: str, depth: int) -> str | None:
    for quoted, single in _SVG_ATTR_VALUE_RE.findall(text):
        found = _DATA_IMAGE_RE.fullmatch(_decode_xml_value(quoted or single))
        if found is None:
            continue
        kind, params, payload = found.groups()
        data = _decode_data_payload(params, payload)
        if data.startswith((_PNG_MAGIC, _JPEG_MAGIC)):
            problem = _check_pixel_count(data)
        elif kind.lower() == "svg+xml" and depth < MAX_SVG_NESTING:
            problem = _find_svg_inner_problem(data.decode("utf-8", errors="replace"), depth + 1)
        else:
            problem = "svg_inner_image"  # GIF · WebP 같은 그림은 크기를 따로 읽지 않는다 — 올릴 수 있는 종류(PNG · JPEG)만 SVG 안에도
        if problem is not None:
            return problem
    return None


def _decode_xml_value(value: str) -> str:
    decoded = _SVG_CHAR_REF_RE.sub(_decode_char_ref, value)
    for entity, char in _XML_ENTITIES:
        decoded = decoded.replace(entity, char)
    return decoded


def _decode_data_payload(params: str, payload: str) -> bytes:
    if ";base64" not in params.lower():
        return unquote_to_bytes(payload)
    # 너그럽게 푼다(알파벳 밖 글자 · 덧붙임 빠짐) — 풀개가 받아 그리는 것을 놓치지 않게. 풀개가 거절할 것까지 읽으면 거절 쪽으로 기울 뿐이다
    cleaned = _BASE64_IGNORED_RE.sub("", payload)
    if len(cleaned) % 4 == 1:
        cleaned = cleaned[:-1]
    return base64.b64decode(cleaned + "=" * (-len(cleaned) % 4))


async def ensure_printable_image(media_type: str, data: bytes) -> None:
    """PDF가 그릴 수 있는 그림만 받는다 — sniff_image가 종류를 정한 뒤, 머리의 크기를 보고(화소 한도) Typst가 직접 그려 본다.
    Typst는 조판과 같은 자리(typst_slots)에서 — 동시에 올려도 풀어 놓는 그림이 PDF_MAX_CONCURRENCY를 넘지 않는다."""
    problem = await asyncio.to_thread(find_image_size_problem, media_type, data)  # 10 MiB SVG를 훑는 동안 이벤트 루프를 막지 않게
    if problem == "too_many_pixels":
        raise_rule(422, "image_invalid", reason=problem, max_megapixels=MAX_IMAGE_PIXELS // 1_000_000)
    if problem is not None:
        raise_rule(422, "image_invalid", reason=problem)
    async with typst_slots:
        error = await asyncio.to_thread(find_unprintable_image_error, media_type, data)
    if error is not None:
        logger.info("image refused: typst cannot draw it", extra={"media_type": media_type, "size": len(data), "error": error})
        raise_rule(422, "image_invalid", reason="unprintable")
