"""UTF-16 offset tests — API positions follow browser strings and CodeMirror."""

import pytest

from app.dialect import TextEdit, from_utf16_index, to_utf16_edit, to_utf16_index


def test_utf16() -> None:
    assert to_utf16_index("😀가", 1) == 2 and from_utf16_index("😀가", 3) == 2
    assert to_utf16_edit("😀 a", TextEdit(3, 3, "x")) == TextEdit(4, 4, "x")


def test_utf16_round_trips_every_boundary() -> None:
    text = "a😀b가𝄞\n"

    for index in range(len(text) + 1):
        assert from_utf16_index(text, to_utf16_index(text, index)) == index


def test_utf16_rejects_bad_positions() -> None:
    with pytest.raises(ValueError):
        from_utf16_index("😀", 1)          # 서로게이트 짝 가운데
    with pytest.raises(ValueError):
        from_utf16_index("가", 2)
    with pytest.raises(ValueError):
        to_utf16_index("가", 2)
