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


class Utf16Index:
    """글 하나에서 많은 자리를 바꿀 때 — 둘로 세는 글자의 자리를 한 번만 찾아 두고 이분 탐색한다(검토 의견 수백 개 × 50만 자 원문)."""

    def __init__(self, text: str) -> None:
        self._length = len(text)
        self._astral = [found.start() for found in ASTRAL_RE.finditer(text)]

    def to_utf16(self, index: int) -> int:
        if not 0 <= index <= self._length:
            raise ValueError(f"index {index} is outside the text (length {self._length})")
        return index + bisect_left(self._astral, index)  # index 앞의 둘로 세는 글자 수만큼 더 센다

    def from_utf16(self, u16: int) -> int:
        total = self._length + len(self._astral)
        if not 0 <= u16 <= total:
            raise ValueError(f"utf-16 index {u16} is outside the text (length {total})")
        # k번째 둘로 세는 글자는 UTF-16에서 astral[k] + k에서 시작한다
        passed = bisect_left(range(len(self._astral)), u16, key=lambda k: self._astral[k] + k)
        if passed and self._astral[passed - 1] + passed == u16:
            raise ValueError(f"utf-16 index {u16} splits a surrogate pair")
        return u16 - passed


def to_utf16_edits(source: str, edits: Sequence[TextEdit]) -> list[TextEdit]:
    """to_utf16_edit의 묶음 — 고침이 많아도 글 길이에 비례한다."""
    index = Utf16Index(source)
    return [TextEdit(index.to_utf16(edit.start), index.to_utf16(edit.end), edit.text) for edit in edits]
