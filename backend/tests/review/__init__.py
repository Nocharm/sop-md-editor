"""검토 시험 도우미 — 표지를 단 원문 하나와, 그 블록에서 글을 골라 만든 닻."""

from app.review import Anchor, ReviewSource, build_anchor


def pick(review: ReviewSource, quote: str, block_id: str = "b-p001", *, nth: int = 0) -> Anchor:
    """블록 글에서 nth번째로 나오는 quote를 고른 닻 — 화면에서 고른 것과 같다."""
    block = review.get_block(block_id)
    assert block is not None, f"no block {block_id}"
    start = -1
    for _ in range(nth + 1):
        start = block.text.index(quote, start + 1)
    return build_anchor(block, start, start + len(quote))
