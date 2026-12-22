"""UTF-16 offset tests — API positions follow browser strings and CodeMirror."""

import pytest

import time

from app.dialect import TextEdit, Utf16Index, from_utf16_index, to_utf16_edit, to_utf16_edits, to_utf16_index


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


def test_utf16_batch_equals_per_edit() -> None:
    text = "😀 가나 𝄞 :icon[a] 😀😀 끝\n"
    edits = [TextEdit(i, min(i + 2, len(text)), "x") for i in range(len(text) + 1)] + [TextEdit(len(text), len(text), "z")]

    assert to_utf16_edits(text, edits) == [to_utf16_edit(text, edit) for edit in edits]
    assert to_utf16_edits(text, []) == []


def test_utf16_batch_rejects_bad_positions() -> None:
    with pytest.raises(ValueError):
        to_utf16_edits("가", [TextEdit(0, 2, "")])


def test_utf16_batch_is_linear_on_a_long_text() -> None:
    text = "😀 :icon[a] 가나다\n" * 30_000
    edits = [TextEdit(i, i + 1, "b") for i in range(0, len(text) - 1, 40)]
    started = time.perf_counter()

    converted = to_utf16_edits(text, edits)

    assert len(converted) == len(edits) > 5_000 and time.perf_counter() - started < 0.5
    assert converted[-1] == to_utf16_edit(text, edits[-1])


def test_utf16_index_equals_the_single_conversions() -> None:
    text = "😀 가나 𝄞 a😀😀끝\n"
    index = Utf16Index(text)

    assert [index.to_utf16(at) for at in range(len(text) + 1)] == [to_utf16_index(text, at) for at in range(len(text) + 1)]
    for u16 in range(-1, len(text) + 8):
        try:
            expected = from_utf16_index(text, u16)
        except ValueError:  # 글 밖이거나 서로게이트 짝 가운데
            with pytest.raises(ValueError):
                index.from_utf16(u16)
        else:
            assert index.from_utf16(u16) == expected
    with pytest.raises(ValueError):
        index.to_utf16(len(text) + 1)
