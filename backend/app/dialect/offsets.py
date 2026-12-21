"""글 위치 변환 — API는 UTF-16 code unit(브라우저 문자열 · CodeMirror), 안쪽은 Python 글자 위치."""

from app.dialect.types import TextEdit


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
