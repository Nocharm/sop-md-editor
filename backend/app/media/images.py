"""그림 판별 — 올린 바이트의 머리를 보고 종류를 정한다(올린 사람이 말한 형식은 믿지 않는다)."""

import re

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


def sniff_image(data: bytes) -> str | None:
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
    return "image/svg+xml"
