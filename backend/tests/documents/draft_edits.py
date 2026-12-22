"""초안을 고치는 사례 파일(draft_edits.json) — 편집기가 보내는 글(typed)과 저장이 돌려주는 고침 · 저장된 글을 저장마다 굳혀, 편집기의 글쇠가 정말 그 글을 만드는지
frontend 시험(src/lib/cm-markers-draft.test.ts)도 이 파일로 본다. 두 쪽이 따로 맞고 사이가 어긋나면 확인 안 한 AI 글이 표시를 잃는다.
사례를 더하거나 표지 규칙을 바꾸면 json의 name · start · typed만 고치고 다시 뽑는다(backend/에서): .venv/bin/python -m tests.documents.draft_edits"""

import json
import pathlib
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from itertools import count
from typing import Any

from app.dialect import to_utf16_edits
from app.dialect.markers import ensure_block_ids
from app.documents.service import _mark_blocks

CASES_PATH = pathlib.Path(__file__).with_suffix(".json")
REGENERATE = "if the change is meant, run .venv/bin/python -m tests.documents.draft_edits in backend/ and check the frontend test that reads the same file"


def load_cases() -> list[dict[str, Any]]:
    return json.loads(CASES_PATH.read_text(encoding="utf-8"))


def build_case(name: str, start: str, typed_texts: list[str]) -> dict[str, Any]:
    """저장을 차례로 — 앞 저장의 글이 다음 저장의 앞 글이다."""
    saves: list[dict[str, Any]] = []
    previous = start
    with number_new_ids():
        for typed in typed_texts:
            _, edits, saved = _mark_blocks(typed, previous)
            saves.append({"typed": typed, "id_edits": [asdict(edit) for edit in to_utf16_edits(typed, edits)], "saved": saved})
            previous = saved
    return {"name": name, "start": start, "saves": saves}


@contextmanager
def number_new_ids() -> Iterator[None]:
    """새 표지를 b-new1부터 차례로 뽑는다 — 임의 id면 견줄 수 없다."""
    defaults = ensure_block_ids.__kwdefaults__
    drawn, real = count(1), defaults["make_id"]
    defaults["make_id"] = lambda: f"b-new{next(drawn)}"
    try:
        yield
    finally:
        defaults["make_id"] = real


def main() -> None:
    cases = [build_case(case["name"], case["start"], [save["typed"] for save in case["saves"]]) for case in load_cases()]
    CASES_PATH.write_text(json.dumps(cases, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
