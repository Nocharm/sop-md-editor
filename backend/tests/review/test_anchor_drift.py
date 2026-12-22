"""Where a comment ends up while the author keeps editing — simulated edits with a known right place, and ceilings on how often it is wrong or lost.
The ceilings sit a little above what the rules of app/review/anchors.py give today; the wrong places are the ones that matter: an old suggestion
accepted there changes text nobody commented on."""

import random
import re
from collections import Counter
from collections.abc import Callable
from typing import Literal

import pytest

from app.review import build_anchor, build_review_source, find_anchor

Token = tuple[str, str]  # (값의 종류, 글) — 종류가 비면 틀의 글이다
Line = list[Token]  # 표의 한 줄이나 문장 하나
Kind = Literal["table", "paragraph"]
Edit = Callable[[random.Random, list[Line], int, int], tuple[int, int] | None]  # 고친 뒤 고른 값의 (줄, 칸) — 그 값을 고쳐 없어졌으면 None

POOLS = {
    "name": ("세척", "헹굼", "소독", "건조", "멸균", "보관", "칭량", "혼합", "충전", "포장", "검사", "운반"),
    "object": ("탱크", "호스", "필터", "교반기", "저울", "배관"),
    "agent": ("정제수", "주사용수", "70% 에탄올", "압축 공기"),
    "count": ("1회", "2회", "3회", "5회"),
    "time": ("5분", "10분", "20분", "30분"),
    "verb": ("세척한다", "헹군다", "소독한다", "건조한다"),
    "who": ("작업자", "QA 담당자"),
}
COLUMNS = ("agent", "count", "time", "who")
SENTENCES = ("{object}: {agent}로 {count} {verb}.", "{object}: {agent}로 {time} 동안 {verb}.", "{who}, {object}의 {count} 결과를 기록한다.", "{object} 온도, {time}마다 {count} 기록한다.")
GAPS = {"table": "\n", "paragraph": " "}
OFTEN = 600  # 경우마다 흉내 내는 횟수 — 상한이 우연에 흔들리지 않게


def build_line(rng: random.Random, kind: Kind, name: str) -> Line:
    template = "\t".join(f"{{{column}}}" for column in ("name", *COLUMNS)) if kind == "table" else rng.choice(SENTENCES)
    parts = re.split(r"\{(\w+)\}", template)  # 홀수째가 값의 종류다
    return [(part, name if part == "name" else rng.choice(POOLS[part])) if at % 2 else ("", part) for at, part in enumerate(parts) if part]


def render(lines: list[Line], kind: Kind) -> str:
    texts = ["".join(text for _, text in line) for line in lines]
    if kind == "paragraph":
        return " ".join(texts) + " {#b-p001}\n"
    rows = "".join(f"| {text.replace(chr(9), ' | ')} |\n" for text in texts)
    return "{#b-p001}\n| 단계 | 용매 | 횟수 | 시간 | 담당 |\n|---|---|---|---|---|\n" + rows


def locate(lines: list[Line], kind: Kind, line: int, slot: int) -> int:
    """블록 글 안 그 값의 자리."""
    head = len("단계\t용매\t횟수\t시간\t담당\n") if kind == "table" else 0
    return head + sum(len(text) for row in lines[:line] for _, text in row) + line * len(GAPS[kind]) + sum(len(text) for _, text in lines[line][:slot])


def change(rng: random.Random, lines: list[Line], line: int, slot: int) -> None:
    pool, old = lines[line][slot]
    lines[line][slot] = (pool, rng.choice([value for value in POOLS[pool] if value != old]))


def copy_line(rng: random.Random, lines: list[Line], line: int, slot: int) -> Line:
    """그 줄을 베껴 이름(표의 첫 칸)이나 다른 값 하나를 바꾼 줄 — 고른 값은 그대로다."""
    copied = [list(lines[line])]
    others = [at for at, (pool, _) in enumerate(lines[line]) if pool and at != slot]
    change(rng, copied, 0, others[0] if lines[line][others[0]][0] in ("name", "object") else rng.choice(others))
    return copied[0]


def fix_and_reuse(rng: random.Random, lines: list[Line], line: int, slot: int) -> None:
    """고른 값을 고치고, 다른 줄의 같은 칸에 옛 값을 적는다."""
    pool, old = lines[line][slot]
    places = [(i, j) for i, row in enumerate(lines) for j, token in enumerate(row) if token[0] == pool and token[1] != old and i != line]
    change(rng, lines, line, slot)
    if places:
        i, j = rng.choice(places)
        lines[i][j] = (pool, old)


def fix_and_copy(rng: random.Random, lines: list[Line], line: int, slot: int) -> None:
    """고른 값을 고치고, 고치기 전 줄을 베껴 바로 아래에 더한다."""
    copied = copy_line(rng, lines, line, slot)
    change(rng, lines, line, slot)
    lines.insert(line + 1, copied)


def copy_below(rng: random.Random, lines: list[Line], line: int, slot: int) -> tuple[int, int]:
    lines.insert(line + 1, copy_line(rng, lines, line, slot))
    return line, slot


def copy_above(rng: random.Random, lines: list[Line], line: int, slot: int) -> tuple[int, int]:
    lines.insert(line, copy_line(rng, lines, line, slot))
    return line + 1, slot


def change_beside(rng: random.Random, lines: list[Line], line: int, slot: int) -> tuple[int, int]:
    """같은 줄의 가장 가까운 다른 값을 고친다."""
    change(rng, lines, line, min((at for at, (pool, _) in enumerate(lines[line]) if pool and at != slot), key=lambda at: abs(at - slot)))
    return line, slot


def change_elsewhere(rng: random.Random, lines: list[Line], line: int, slot: int) -> tuple[int, int]:
    other = rng.choice([at for at in range(len(lines)) if at != line])
    change(rng, lines, other, rng.choice([at for at, (pool, _) in enumerate(lines[other]) if pool]))
    return line, slot


CEILINGS = [  # (블록, 고침, 잘못 붙음 %, 잃음 %)
    pytest.param("table", fix_and_reuse, 0, 100, id="table: fixed and the old value used in another row"),
    pytest.param("table", fix_and_copy, 0, 100, id="table: fixed and the old row copied below"),
    pytest.param("table", copy_below, 0, 1, id="table: a row with the same value added below"),
    pytest.param("table", copy_above, 0, 1, id="table: and above"),
    pytest.param("table", change_beside, 0, 15, id="table: the next cell edited"),
    pytest.param("table", change_elsewhere, 0, 1, id="table: another row edited"),
    pytest.param("paragraph", fix_and_reuse, 0, 100, id="paragraph: fixed and the old value used in another sentence"),
    pytest.param("paragraph", fix_and_copy, 0, 100, id="paragraph: fixed and the old sentence copied after"),
    pytest.param("paragraph", copy_below, 0, 8, id="paragraph: a similar sentence added after"),
    pytest.param("paragraph", copy_above, 0, 8, id="paragraph: and before"),
    pytest.param("paragraph", change_beside, 0, 12, id="paragraph: the next word edited"),
    pytest.param("paragraph", change_elsewhere, 0, 2, id="paragraph: another sentence edited"),
]


@pytest.mark.parametrize(("kind", "edit", "most_wrong", "most_lost"), CEILINGS)
def test_a_comment_rarely_moves_or_goes_stale(kind: Kind, edit: Edit, most_wrong: int, most_lost: int) -> None:
    rng = random.Random(1)
    seen: Counter[str] = Counter()
    for _ in range(OFTEN):
        lines = [build_line(rng, kind, name) for name in rng.sample(POOLS["name"], rng.randint(2, 7))]
        line = rng.randrange(len(lines))
        slot = rng.choice([at for at, (pool, _) in enumerate(lines[line]) if pool not in ("", "name")])
        quote, start = lines[line][slot][1], locate(lines, kind, line, slot)
        block = build_review_source(render(lines, kind)).get_block("b-p001")
        assert block is not None and block.text.startswith(quote, start)
        anchor = build_anchor(block, start, start + len(quote))

        place = edit(rng, lines, line, slot)
        edited = build_review_source(render(lines, kind)).get_block("b-p001")
        assert edited is not None
        found = find_anchor(edited.text, anchor)

        if found is None:
            seen["lost"] += 1
        elif place is None or found[0] != locate(lines, kind, *place):
            seen["wrong"] += 1

    assert (seen["wrong"] * 100 <= most_wrong * OFTEN, seen["lost"] * 100 <= most_lost * OFTEN) == (True, True), dict(seen)
