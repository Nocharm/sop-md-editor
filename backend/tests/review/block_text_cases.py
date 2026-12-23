"""블록 글 사례 파일(block_text_cases.json) — 서버가 낸 미리보기 HTML과 블록 글을 함께 굳혀, 화면이 같은 HTML에서 같은 글을 모으는지 frontend 시험도 이 파일로
본다. 그린 흐름도는 상자 · 화살표 글을 따로도 적는다(labels) — 닻은 그 하나를 넘지 않으니 가르는 곳도 두 쪽이 같아야 한다. 사례를 더하거나 HTML · 글 규칙을 바꾸면
json의 name · source만 고치고 다시 뽑는다(backend/에서): .venv/bin/python -m tests.review.block_text_cases"""

import json
import pathlib
from typing import Any

from app.dialect import IconView, build_doc_tree, render_html
from app.review import ReviewBlock, build_review_source

CASES_PATH = pathlib.Path(__file__).with_suffix(".json")
REGENERATE = "if the change is meant, run .venv/bin/python -m tests.review.block_text_cases in backend/ and check the frontend test that reads the same file"
ICONS = {"goggles": IconView("goggles", "goggles", "official", "보안경")}  # 이것만 사전에 있다 — 다른 키는 :icon[키] 글로 그려진다
ASSET_IDS = {"a-abcd1234"}  # 이것만 있다 — 다른 그림은 alt 글로 그려진다


def load_cases() -> list[dict[str, Any]]:
    return json.loads(CASES_PATH.read_text(encoding="utf-8"))


def build_case(name: str, source: str) -> dict[str, Any]:
    """블록은 원문 차례, 같은 표지가 둘이면 먼저 나온 것만."""
    review = build_review_source(source)
    html = render_html(build_doc_tree(review.parsed, steps="clause"), icons=ICONS, asset_ids=ASSET_IDS)
    ids = dict.fromkeys(block.id for block in review.parsed.blocks if block.id is not None)
    blocks = [review.get_block(block_id) for block_id in ids]
    return {"name": name, "source": source, "html": html, "blocks": [_build_block(block) for block in blocks if block is not None]}


def _build_block(block: ReviewBlock) -> dict[str, Any]:
    labels = {"labels": [label.text for label in block.labels]} if block.labels else {}
    return {"id": block.id, "text": block.text, **labels}


def main() -> None:
    cases = [build_case(case["name"], case["source"]) for case in load_cases()]
    CASES_PATH.write_text(json.dumps(cases, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
