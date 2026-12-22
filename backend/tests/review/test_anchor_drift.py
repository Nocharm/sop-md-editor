"""Where a comment ends up while the author keeps editing — simulated edits with a known right place, and ceilings on how often it is wrong or lost.
The ceilings sit a little above what the rules of app/review/anchors.py give today; the wrong places are the ones that matter: an old suggestion
accepted there changes text nobody commented on. A flowchart has no ceiling to spare: its boxes are told apart by their ids."""

import random
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

import pytest

from app.review import build_anchor, build_review_source, find_anchor, resolve_anchor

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


# ── 흐름도 — "확인" · "예" 같은 똑같은 짧은 글이 많다. 문맥만 보면 고치거나 지운 글에 단 의견의 4~7%가 똑같은 다른 상자로 옮겨 붙고(줄 차례를 바꾸면 20%), 똑같은 상자를 곁에
# 더하면 54%를 잃는다(2026-12-22, 이 모의에서 상자 id를 빼고 잰 것). id로 찾으니 둘 다 하나도 없어야 한다 — 상자 번호를 다시 쓰지 않는 한. 그리기 창은 열 때 원문에 있는 번호까지만
# 알아, 가장 큰 번호의 상자를 지워 적용하고 다시 열어 똑같은 글의 상자를 더하면 옛 의견이 거기 붙는다(1,500번에 199번). 같은 글을 되살린 것이라 뜻은 틀리지 않아 받아들인다
# (test_anchors.py test_a_box_put_back_under_its_number_takes_its_comment_back)

BOX_TEXTS = ("확인", "확인", "기록", "승인", "검토", "원료 라벨을 대조한다", "저울을 닦고 영점을 맞춘다", "적합한가?")  # 어느 글도 다른 글에 들어 있지 않다
ARROW_TEXTS = ("예", "아니오", "")
FlowSpot = str | tuple[str, str]  # 상자 id나 화살표의 (나간 상자, 들어간 상자)


@dataclass
class Flow:
    boxes: dict[str, str]  # id → 글, 원문 차례
    arrows: dict[tuple[str, str], str]
    last: int  # 마지막에 쓴 번호 — 지운 번호도 다시 쓰지 않는다(그리기 창을 닫지 않은 동안과 같게)

    def add(self, text: str, at: int) -> None:
        self.last += 1
        items = list(self.boxes.items())
        self.boxes = dict([*items[:at], (f"n{self.last}", text), *items[at:]])

    def drop(self, box_id: str) -> None:
        del self.boxes[box_id]
        self.arrows = {ends: text for ends, text in self.arrows.items() if box_id not in ends}

    def set(self, spot: FlowSpot, text: str) -> None:
        if isinstance(spot, str):
            self.boxes[spot] = text
        else:
            self.arrows[spot] = text

    def list_texts(self) -> list[tuple[FlowSpot, str]]:
        """블록 글의 줄 — 상자 글 다음에 글 있는 화살표."""
        return [*self.boxes.items(), *((ends, text) for ends, text in self.arrows.items() if text)]

    def locate(self, spot: FlowSpot) -> int:
        texts = self.list_texts()
        return sum(len(text) + 1 for _, text in texts[: [name for name, _ in texts].index(spot)])

    def render(self) -> str:
        boxes = [f'    {box_id}["{text}"]' for box_id, text in self.boxes.items()]
        arrows = [f"    {source} -->" + (f'|"{text}"|' if text else "") + f" {target}" for (source, target), text in self.arrows.items()]
        return "\n".join(["{#b-p001}", "```mermaid", "flowchart TD", *boxes, *arrows, "```", ""])


FlowEdit = Callable[[random.Random, Flow, FlowSpot], FlowSpot | None]  # 고른 글이 이제 있는 자리 — 고쳤거나 지웠으면 None


def build_flow(rng: random.Random) -> Flow:
    count = rng.randint(4, 14)
    boxes = {f"n{number}": rng.choice(BOX_TEXTS) for number in range(1, count + 1)}
    ends = {(f"n{number}", f"n{number + 1}") for number in range(1, count)} | {(f"n{rng.randint(1, count)}", f"n{rng.randint(1, count)}") for _ in range(count // 2)}
    return Flow(boxes, {pair: rng.choice(ARROW_TEXTS) for pair in sorted(ends)}, count)


def pick_other_text(rng: random.Random, text: str) -> str:
    return rng.choice([other for other in BOX_TEXTS if other != text])


def pick_other_box(rng: random.Random, flow: Flow, spot: FlowSpot) -> str:
    """고른 상자(화살표면 그 두 끝)가 아닌 상자."""
    return rng.choice([box_id for box_id in flow.boxes if box_id != spot and box_id not in spot])


def fix_and_reuse_text(rng: random.Random, flow: Flow, spot: FlowSpot) -> FlowSpot | None:
    old = dict(flow.list_texts())[spot]
    flow.set(pick_other_box(rng, flow, spot), old)
    flow.set(spot, pick_other_text(rng, old))
    return None


def fix_and_add_old_box(rng: random.Random, flow: Flow, spot: FlowSpot) -> FlowSpot | None:
    old = dict(flow.list_texts())[spot]
    flow.set(spot, pick_other_text(rng, old))
    add_same_box(rng, flow, spot, old)
    return None


def delete_text(rng: random.Random, flow: Flow, spot: FlowSpot) -> FlowSpot | None:
    if isinstance(spot, str):
        flow.drop(spot)
    else:
        del flow.arrows[spot]
    return None


def delete_with_neighbours(rng: random.Random, flow: Flow, spot: FlowSpot) -> FlowSpot | None:
    """고른 상자와 앞뒤 상자 몇을 함께 — 남은 똑같은 상자가 고른 상자의 이웃과 맞닿는다."""
    ids = list(flow.boxes)
    at = ids.index(spot if isinstance(spot, str) else spot[0])
    for box_id in ids[max(0, at - rng.randint(0, 3)) : at + 1 + rng.randint(0, 3)]:
        flow.drop(box_id)
    return None


def swap_texts(rng: random.Random, flow: Flow, spot: FlowSpot) -> FlowSpot | None:
    texts = dict(flow.list_texts())
    other = pick_other_box(rng, flow, spot)
    flow.set(spot, texts[other])
    flow.set(other, texts[spot])
    return spot if texts[spot] == texts[other] else None


def add_same_box(rng: random.Random, flow: Flow, spot: FlowSpot, text: str | None = None) -> FlowSpot | None:
    ids = list(flow.boxes)
    flow.add(text if text is not None else dict(flow.list_texts())[spot], ids.index(spot if isinstance(spot, str) else spot[0]) + rng.choice((0, 1)))
    return spot


def edit_other_box(rng: random.Random, flow: Flow, spot: FlowSpot) -> FlowSpot | None:
    other = pick_other_box(rng, flow, spot)
    flow.set(other, pick_other_text(rng, flow.boxes[other]))
    return spot


def delete_other_boxes(rng: random.Random, flow: Flow, spot: FlowSpot) -> FlowSpot | None:
    for _ in range(rng.randint(1, len(flow.boxes) - 3)):
        flow.drop(pick_other_box(rng, flow, spot))
    return spot


def reorder_lines(rng: random.Random, flow: Flow, spot: FlowSpot) -> FlowSpot | None:
    boxes, arrows = list(flow.boxes.items()), list(flow.arrows.items())
    rng.shuffle(boxes)
    rng.shuffle(arrows)
    flow.boxes, flow.arrows = dict(boxes), dict(arrows)
    return spot


def put_box_in_arrow(rng: random.Random, flow: Flow, spot: FlowSpot) -> FlowSpot | None:
    """화살표 사이에 상자를 끼운다 — 그리기 창처럼 글은 앞 토막에. 고른 것이 화살표면 그 화살표에."""
    ends = rng.choice(list(flow.arrows)) if isinstance(spot, str) else spot
    flow.add(rng.choice(BOX_TEXTS), list(flow.boxes).index(ends[0]) + 1)
    added = f"n{flow.last}"
    moved = move_arrow_end(flow, ends, added)
    flow.arrows[(added, ends[1])] = ""
    return moved if ends == spot else spot


def turn_arrow(rng: random.Random, flow: Flow, spot: FlowSpot) -> FlowSpot | None:
    """화살표의 끝을 다른 상자로 옮긴다."""
    ends = rng.choice(list(flow.arrows)) if isinstance(spot, str) else spot
    free = [box_id for box_id in flow.boxes if (ends[0], box_id) not in flow.arrows]
    moved = move_arrow_end(flow, ends, rng.choice(free)) if free else spot
    return moved if ends == spot else spot


def move_arrow_end(flow: Flow, ends: tuple[str, str], target: str) -> FlowSpot | None:
    """옮긴 화살표 — 같은 상자에서 똑같은 글이 또 나가면 어느 것이었는지 알 수 없으니 None."""
    source, text = ends[0], flow.arrows[ends]
    is_alone = sum(other[0] == source and flow.arrows[other] == text for other in flow.arrows) == 1
    flow.arrows = {((source, target) if other == ends else other): label for other, label in flow.arrows.items()}
    return (source, target) if is_alone else None


FLOW_EDITS = [
    fix_and_reuse_text, fix_and_add_old_box, delete_text, delete_with_neighbours, swap_texts, add_same_box, edit_other_box, delete_other_boxes, reorder_lines,
    put_box_in_arrow, turn_arrow,
]


@pytest.mark.parametrize("edit", FLOW_EDITS, ids=lambda edit: edit.__name__.replace("_", " "))
def test_a_comment_never_leaves_its_box(edit: FlowEdit) -> None:
    rng = random.Random(1)
    seen: Counter[str] = Counter()
    for _ in range(OFTEN // 2):
        flow = build_flow(rng)
        spot, text = rng.choice(flow.list_texts())
        block = build_review_source(flow.render()).get_block("b-p001")
        assert block is not None and block.text.startswith(text, flow.locate(spot))
        low, high = rng.choice([(0, len(text)), next(found.span() for found in re.finditer(r"\S+", text))])  # 상자 글 전체나 첫 낱말
        anchor = build_anchor(block, flow.locate(spot) + low, flow.locate(spot) + high)

        place = edit(rng, flow, spot)
        found = resolve_anchor(build_review_source(flow.render()), anchor).text_range

        expected = (flow.locate(place) + low, flow.locate(place) + high) if place is not None else None
        seen["right" if found == expected else "lost" if found is None else "wrong"] += 1

    assert seen == {"right": OFTEN // 2}
