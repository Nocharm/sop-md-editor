"""그래프 쪽 검사 — 글 없는 상자 · 이어지지 않은 상자 · 판단 갈래 · 한도(순수). 글꼴 · 인쇄 크기 검사는 여기가 아니다(글꼴은 app/pdf).

이슈의 줄은 울타리 안 줄(0부터) — 문서 줄로 옮기는 것은 부르는 쪽이다. args의 id는 그 상자(여럿이면 첫 상자) — 그리기 창이 거기로 데려간다.
"""

from app.dialect.flowchart.mermaid import BOX_WRAPS
from app.dialect.flowchart.types import MAX_ARROWS, MAX_BOXES, MAX_FLOWCHART_CHARS, Box, Flowchart
from app.dialect.types import Issue

NAME_CHARS = 30  # 문구에 싣는 상자 · 화살표 글의 길이 — 넘으면 줄임표


def check_flowchart(chart: Flowchart, chars: int = 0) -> list[Issue]:
    """그래프 → 이슈. chars는 울타리 원문 글자 수(0이면 글자 한도는 안 본다). 한도를 넘으면 flowchart_too_big(막음) — 부르는 쪽이 그리지 않는다."""
    issues: list[Issue] = []
    if len(chart.boxes) > MAX_BOXES or len(chart.arrows) > MAX_ARROWS or chars > MAX_FLOWCHART_CHARS:
        issues.append(Issue("flowchart_too_big", "block", 0, {"boxes": len(chart.boxes), "arrows": len(chart.arrows)}))
    empty = [box for box in chart.boxes if not box.text.strip()]
    if empty:
        issues.append(Issue("flowchart_box_empty", "warn", empty[0].line, {"count": len(empty), "id": empty[0].id}))
    issues.extend(_check_unlinked(chart))
    issues.extend(_check_branches(chart))
    return issues


def _check_unlinked(chart: Flowchart) -> list[Issue]:
    if len(chart.boxes) < 2:
        return []
    linked = {end for arrow in chart.arrows if arrow.source != arrow.target for end in (arrow.source, arrow.target)}  # 자기 자신으로 가는 화살표는 이어짐이 아니다
    return [Issue("flowchart_unlinked", "warn", box.line, {"box": name_box(box), "id": box.id}) for box in chart.boxes if box.id not in linked]


def _check_branches(chart: Flowchart) -> list[Issue]:
    out_texts: dict[str, list[str]] = {}
    for arrow in chart.arrows:
        out_texts.setdefault(arrow.source, []).append(arrow.text.strip())
    issues: list[Issue] = []
    for box in chart.boxes:
        if box.kind != "decision":
            continue
        texts = out_texts.get(box.id, [])
        if len(texts) < 2 or not all(texts):
            issues.append(Issue("flowchart_branch", "warn", box.line, {"box": name_box(box), "id": box.id}))
    return issues


def name_box(box: Box) -> str:
    """문구에 쓸 상자 이름 — 글(길면 줄임표), 글이 없으면 id."""
    return shorten_label(box.text) or box.id


def sketch_box(box: Box, *, with_id: bool = False) -> str:
    """종류까지 보이는 상자 이름 — 원문과 같은 괄호로 [처리] · {판단} · ([시작/끝]). 글이 없는 상자와 with_id는 id도 — n4 [격리]."""
    opener, closer = BOX_WRAPS[box.kind]
    text = shorten_label(box.text)
    return f"{box.id + ' ' if with_id or not text else ''}{opener}{text or ' '}{closer}"


def shorten_label(text: str) -> str:
    """문구에 싣는 글 — 줄은 빈칸으로 잇고, 길면 줄임표(고침이 지울 글도 이것으로 보이니 뺀 것이 있으면 티가 나야 한다). 글이 없으면 빈 글."""
    joined = " ".join(text.split())
    return joined if len(joined) <= NAME_CHARS else joined[: NAME_CHARS - 1].rstrip() + "…"

