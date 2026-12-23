"""규칙으로 못 잡는 틀린 짝 — 같은 조항에서 언어마다 다른 줄이 빠졌거나, 이웃한 두 줄이 한 언어에서만 뒤바뀐 문서(설계 §13.2).

이런 문서는 줄 수도 번호도 맞다. 어긋났다는 것을 알 거리가 글의 길이 · 수 · 이름 · 정해진 낱말(glossary.py)뿐이라, 짧은 문장이 이어진 조항에서는 틀린 짝이 알림 없이
지나갈 수 있다. 없앨 수 없는 한계라 숨기지 않고 재어 못 박는다 — 알림 없는 틀린 짝이나 멀쩡한 문서의 헛알림이 늘면 여기서 걸린다. 값을 고치면 설계 §13.2의 표도 같은 커밋에서.
"""

import random
from collections import Counter
from collections.abc import Sequence

import pytest

from app.word import pairing
from app.word.draft import ImportDraft
from tests.word import docx_factory as f
from tests.word.converting import convert_body, read_pairs
from tests.word.sentence_pairs import PLAIN, SENTENCES, TITLES, Pair, draw_clauses, write_heading, write_sets

DOCS = 100  # 자리마다 만드는 문서 수 — 아래 수는 그 가운데 몇이라 곧 백분율이다
SLACK = 2  # 다른 까닭으로 무게를 조금 고친 것까지 걸리지는 않게
POOLS = {"mixed": SENTENCES, "plain": PLAIN}
# (바꾼 것, 배치, 문장) → 알림 없는 틀린 짝이 있는 문서 — 표의 낱말이 거의 모든 줄에 있을 때, 하나도 없을 때. 실제 문서는 그 사이다
LIMITS = {
    ("drop", "sets", "mixed"): (18, 37), ("drop", "sets", "plain"): (33, 81), ("drop", "by_line", "mixed"): (16, 13), ("drop", "by_line", "plain"): (24, 24),
    ("swap", "sets", "mixed"): (2, 33), ("swap", "sets", "plain"): (3, 61),
}


def write_by_line(titles: Sequence[Pair], ko: Sequence[Sequence[str]], en: Sequence[Sequence[str]], truth: dict[str, str]) -> str:
    """국문 줄마다 바로 뒤에 그 번역 — 국문이 빠진 영문 줄은 제자리에 그대로 있다."""
    body: list[str] = []
    for title, ko_lines, en_lines in zip(titles, ko, en, strict=True):
        body.extend(map(write_heading, title))
        waiting = list(en_lines)
        for line in ko_lines:
            body.append(f.p(line))
            at = waiting.index(truth[line]) + 1 if truth[line] in waiting else 0
            body.extend(map(f.p, waiting[:at]))
            del waiting[:at]
        body.extend(map(f.p, waiting))
    return "".join(body)


def count_silent(draft: ImportDraft, truth: dict[str, str]) -> int:
    """알리지 않은 조항에 있는 틀린 짝의 수."""
    flagged = {item.block_id for item in draft.report if item.code == "pair_check"}
    names = {name for title in TITLES for name in title}
    count, is_flagged = 0, False
    for number, (ko, en) in enumerate(read_pairs(draft), start=1):
        if (ko or en).partition(" ")[2] in names:
            is_flagged = f"b-{number:04d}" in flagged
        elif ko and en and truth[ko] != en and not is_flagged:
            count += 1
    return count


def measure(change: str, layout: str, pool: str) -> Counter[str]:
    """조항 넷에 세 ~ 여섯 줄씩인 문서마다 한 군데를 바꾼다 — silent(알림 없는 틀린 짝이 있는 문서) · flagged(어디든 확인하라고 한 문서)."""
    counts: Counter[str] = Counter()
    for seed in range(DOCS):
        rng = random.Random(seed)
        clauses = draw_clauses(rng, 4, (3, 6), POOLS[pool])
        titles = [(f"{number} {ko}", f"{number} {en}") for number, ((ko, en), _) in enumerate(clauses, start=1)]
        ko, en = ([[pair[side] for pair in lines] for _, lines in clauses] for side in (0, 1))
        spot = rng.randrange(len(clauses))
        if change == "drop":  # 두 언어에서 서로 다른 줄이 하나씩 빠졌다
            for side, index in zip((ko, en), rng.sample(range(len(ko[spot])), 2), strict=True):
                del side[spot][index]
        elif change == "swap":  # 영문에서만 이웃한 두 줄이 뒤바뀌었다
            index = rng.randrange(len(en[spot]) - 1)
            en[spot][index : index + 2] = en[spot][index : index + 2][::-1]
        truth = {pair[0]: pair[1] for _, lines in clauses for pair in lines}
        sides = [[(title[side], lines) for title, lines in zip(titles, texts, strict=True)] for side, texts in enumerate((ko, en))]
        draft = convert_body(write_sets(*sides) if layout == "sets" else write_by_line(titles, ko, en, truth))
        assert len(draft.sources) == 2, seed
        counts["silent"] += count_silent(draft, truth) > 0
        counts["flagged"] += any(item.code == "pair_check" for item in draft.report)
    return counts


@pytest.fixture(params=[True, False], ids=["known_words", "unknown_words"])
def knows_words(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> bool:
    """False면 낱말 표를 끈다 — 표의 낱말이 하나도 없는 문서와 같다."""
    if not request.param:
        monkeypatch.setattr(pairing, "WORD_SCORES", dict.fromkeys(pairing.WORD_SCORES, 0.0))
    return bool(request.param)


@pytest.mark.parametrize(("change", "layout", "pool"), LIMITS)
def test_how_often_a_wrong_pair_goes_unnoticed_does_not_grow(change: str, layout: str, pool: str, knows_words: bool) -> None:
    counts = measure(change, layout, pool)

    assert counts["silent"] <= LIMITS[change, layout, pool][not knows_words] + SLACK, dict(counts)


@pytest.mark.parametrize("pool", POOLS)
@pytest.mark.parametrize("layout", ["sets", "by_line"])
def test_a_document_translated_line_by_line_is_left_alone(layout: str, pool: str, knows_words: bool) -> None:
    """틀린 짝을 더 잡으려고 신호를 예민하게 하면 멀쩡한 문서에서 헛알림이 는다."""
    counts = measure("none", layout, pool)

    assert counts["silent"] == 0
    assert counts["flagged"] <= SLACK, dict(counts)
