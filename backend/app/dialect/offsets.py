"""글 위치 변환 — API는 UTF-16 code unit(브라우저 문자열 · CodeMirror), 안쪽은 Python 글자 위치."""

import re
from bisect import bisect_left
from collections.abc import Sequence

from app.dialect.types import TextEdit

ASTRAL_RE = re.compile("[\U00010000-\U0010ffff]")  # UTF-16에서 글자 하나가 둘이 되는 글자


def to_utf16_index(text: str, index: int) -> int:
    if not 0 <= index <= len(text):
        raise ValueError(f"index {index} is outside the text (length {len(text)})")
    return len(text[:index].encode("utf-16-le", "surrogatepass")) // 2


def from_utf16_index(text: str, u16: int) -> int:
    data = text.encode("utf-16-le", "surrogatepass")
    if not 0 <= u16 * 2 <= len(data):
        raise ValueError(f"utf-16 index {u16} is outside the text (length {len(data) // 2})")
    prefix = data[: u16 * 2]
    if prefix and 0xD800 <= int.from_bytes(prefix[-2:], "little") <= 0xDBFF:
        raise ValueError(f"utf-16 index {u16} splits a surrogate pair")
    return len(prefix.decode("utf-16-le", "surrogatepass"))


def to_utf16_edit(source: str, edit: TextEdit) -> TextEdit:
    return TextEdit(to_utf16_index(source, edit.start), to_utf16_index(source, edit.end), edit.text)


def to_utf16_edits(source: str, edits: Sequence[TextEdit]) -> list[TextEdit]:
    """to_utf16_edit의 묶음 — 둘로 세는 글자의 자리를 한 번만 찾아 두고 이분 탐색하므로 고침이 많아도 글 길이에 비례한다."""
    astral = [found.start() for found in ASTRAL_RE.finditer(source)]

    def convert(index: int) -> int:
        if not 0 <= index <= len(source):
            raise ValueError(f"index {index} is outside the text (length {len(source)})")
        return index + bisect_left(astral, index)  # index 앞의 둘로 세는 글자 수만큼 더 센다

    return [TextEdit(convert(edit.start), convert(edit.end), edit.text) for edit in edits]
