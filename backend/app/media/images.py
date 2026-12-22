"""그림 판별 — 올린 바이트의 머리를 보고 종류를 정한다(올린 사람이 말한 형식은 믿지 않는다). SVG는 스크립트 · 바깥 자원이 없는 그림만 받는다."""

import asyncio
import logging
import re

from app.errors import raise_rule
from app.pdf.build import find_unprintable_image_error

logger = logging.getLogger(__name__)

MAX_ICON_BYTES = 512 * 1024  # 아이콘 한 장 — 글 사이에 끼는 크기라 작게. 올리면 화면 · PDF가 모두 이 크기를 읽는다
MAX_ASSET_BYTES = 10 * 1024 * 1024  # 문서 그림 한 장 — 사진 한 장 정도, 늘리면 PDF 쪽 메모리가 는다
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


async def ensure_printable_image(media_type: str, data: bytes) -> None:
    """PDF가 그릴 수 있는 그림만 받는다 — sniff_image가 머리로 종류를 정한 뒤, Typst가 직접 그려 본다(몇 ms)."""
    error = await asyncio.to_thread(find_unprintable_image_error, media_type, data)
    if error is not None:
        logger.info("image refused: typst cannot draw it", extra={"media_type": media_type, "size": len(data), "error": error})
        raise_rule(422, "image_invalid", reason="unprintable")
