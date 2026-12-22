"""무작위 흐름도 만들기(고정 씨앗) — 시제품 tools/check_geometry.py의 만들개를 옮겼다. 합성 글만."""

import random
from dataclasses import replace

from app.dialect.flowchart.cells import place_boxes
from app.dialect.flowchart.types import Arrow, Box, Flowchart

KO_WORDS = "원료 칭량 확인 후 기록지에 서명하고 품질부서 승인을 받는다 온도 습도 기준 이내 부적합 라벨 부착 격리 보관 배출 혼합 검체 채취".split()
EN_WORDS = "Check the balance and record each measured weight within limits then sign off by QA before release material quarantine label".split()


def make_text(rng: random.Random, low: int, high: int) -> str:
    words = rng.choice((KO_WORDS, EN_WORDS))
    return " ".join(rng.choice(words) for _ in range(rng.randint(low, high)))


def make_structured(rng: random.Random, count: int) -> Flowchart:
    """본줄 + 판단 갈래 + 합류 + 되돌아감 — SOP 흐름도의 짜임."""
    boxes, arrows = [Box("n0", "terminal", "시작")], []
    main = ["n0"]
    loose: list[str] = []  # 답이 셋 이상인 판단의 곁가지 — 다음 본줄 상자에서 합류한다
    while len(boxes) < count:
        box_id = f"n{len(boxes)}"
        kind = "decision" if rng.random() < 0.3 and len(main) > 1 else "process"
        boxes.append(Box(box_id, kind, make_text(rng, 1, 9)))
        prev = main[-1]
        prev_kind = next(b.kind for b in boxes if b.id == prev)
        arrows.append(Arrow(prev, box_id, "예" if prev_kind == "decision" else ""))
        arrows.extend(Arrow(branch, box_id) for branch in loose)
        loose = []
        main.append(box_id)
        if kind == "decision" and len(boxes) < count:
            side = [f"n{len(boxes)}"]
            boxes.append(Box(side[0], "process", make_text(rng, 1, 7)))
            arrows.append(Arrow(box_id, side[0], rng.choice(("아니오", "No", make_text(rng, 1, 3)))))
            while rng.random() < 0.4 and len(boxes) < count:
                more = f"n{len(boxes)}"
                boxes.append(Box(more, "process", make_text(rng, 1, 7)))
                arrows.append(Arrow(side[-1], more))
                side.append(more)
            if rng.random() < 0.35:  # 답 셋 · 넷 · 다섯 — 한 변을 둘이 나눠 쓰는 갈림도 나온다
                for answer in rng.choice(("다", "다 라", "다 라 마")).split():
                    if len(boxes) >= count:
                        break
                    extra = f"n{len(boxes)}"
                    boxes.append(Box(extra, "process", make_text(rng, 1, 7)))
                    arrows.append(Arrow(box_id, extra, f"{answer}형"))
                    loose.append(extra)
            roll = rng.random()
            if roll < 0.4:
                arrows.append(Arrow(side[-1], rng.choice(main[:-1])))
            elif roll < 0.8 and len(boxes) < count:
                join = f"n{len(boxes)}"
                boxes.append(Box(join, "process", make_text(rng, 1, 7)))
                arrows.append(Arrow(box_id, join, "예"))
                arrows.append(Arrow(side[-1], join))
                main.append(join)
    arrows.extend(Arrow(branch, main[-1]) for branch in loose if branch != main[-1])
    return Flowchart(rng.choice(("TD", "TD", "LR")), tuple(boxes), tuple(arrows))


def make_random(rng: random.Random, count: int) -> Flowchart:
    """아무렇게나 이은 것 — 되돌아가기 · 자기 자신 · 같은 둘 사이 둘이 섞인다."""
    boxes = [Box(f"n{k}", rng.choice(("process", "process", "decision", "terminal")), make_text(rng, 1, 9)) for k in range(count)]
    arrows = []
    for _ in range(rng.randint(count - 1, int(count * 1.6) + 1)):
        a, b = rng.randrange(count), rng.randrange(count)
        if a > b and rng.random() < 0.7:
            a, b = b, a
        arrows.append(Arrow(f"n{a}", f"n{b}", make_text(rng, 1, 3) if rng.random() < 0.3 else ""))
    return Flowchart(rng.choice(("TD", "TD", "LR")), tuple(boxes), tuple(arrows))


def scatter_cells(rng: random.Random, chart: Flowchart) -> Flowchart:
    """사람이 흩어 놓은 것 — 상자 가운데 몇 개만 겹치지 않게 아무 칸에."""
    count = len(chart.boxes)
    spots = [(row, column) for row in range(1, count + 1) for column in range(1, 5)]
    chosen = rng.sample(chart.boxes, rng.randint(1, count))
    return replace(chart, cells=dict(zip((box.id for box in chosen), rng.sample(spots[: max(8, count * 2)], len(chosen)), strict=True)))


def fix_cells(chart: Flowchart) -> Flowchart:
    """자동 배치가 정한 칸을 모두 적은 것 — 다시 열면 이렇게 읽힌다."""
    return replace(chart, cells=place_boxes(chart))
