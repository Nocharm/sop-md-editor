"""read_head — the head of a source without parsing the text, bounded in length."""

import pytest

from app.dialect import read_head
from app.dialect.front_matter import MAX_HEAD_CHARS

HEAD = '---\ndoc_no: "SOP-QA-001"\nrev: 1.0\n---\n'


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (HEAD + "\n# Purpose\n", {"doc_no": "SOP-QA-001", "rev": "1.0"}),
        (HEAD.rstrip("\n"), {"doc_no": "SOP-QA-001", "rev": "1.0"}),
        ("# Purpose\n\n" + HEAD, {}),  # a rule in the text is no head
        ("---\ndoc_no: x\n", {}),  # never closed
        ("---\n- a list\n---\n", {}),
        ("", {}),
    ],
)
def test_only_the_head_at_the_very_top_is_read(source: str, expected: dict[str, str]) -> None:
    assert read_head(source) == expected


def test_a_head_that_is_far_too_long_is_not_parsed() -> None:
    assert read_head("---\n" + "k: v\n" * MAX_HEAD_CHARS + "---\n") == {}
