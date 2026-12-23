"""이번 Word의 한 언어를 넣지 않기(순수, D66) — 지금 판에 없는 언어가 Word에 있을 때 사람이 "지금 있는 언어만 바꾸기"를 고르면, 그 언어가 처음부터 없던 초안으로 만든다.

배치를 "한 언어"로 바꾸는 것과 다르다 — 그것은 Word를 통째로 그 언어로 읽는 것이라, 영문 세트까지 국문 원문에 들어간다.
"""

from collections.abc import Mapping
from typing import Literal

from app.imports.compose import Draft, ReportLine
from app.word.audit import NOTE
from app.word.text import detect_lang

NewLangChoice = Literal["add", "leave_out"]  # 지금 판에 없는 언어를 — 함께 더한다 · 넣지 않는다
PAIR_CODES = frozenset({"pair_check", "copied_to_both"})  # 두 언어가 함께 있을 때만 뜻이 있는 보고


def leave_out_language(draft: Draft, lang: str, marks: Mapping[str, Mapping[str, int]]) -> Draft:
    """그 언어의 원문과, 거기에만 걸린 보고 · 아이콘을 뺀 초안 — 없는 글을 원래 Word와 견주라고 하지 않게. marks는 언어마다 블록 표지 → 온 Word 문단.
    그림은 만들 때 원문이 쓰는 것만 담기니 그대로 둔다."""
    kept, source = next((name, text) for name, text in draft.sources.items() if name != lang)
    own, others = marks.get(lang, {}), marks.get(kept, {})
    report: list[ReportLine] = []
    for item in draft.report:
        block_id = item["block_id"]
        line = item if item["lang"] != lang else _move_line(item, kept, is_shared=block_id in own and own[block_id] == others.get(block_id))
        if line is None or item["code"] in PAIR_CODES or (line["block_id"] and line in report):  # 옮긴 것이 남는 언어에 이미 적힌 것이면 한 번만
            continue
        report.append(line)
    icons = [{**icon, "count": count} for icon in draft.icons if (count := source.count(f":icon[{icon['key']}]"))]
    return Draft(sources={kept: source}, report=report, pictures=draft.pictures, icons=icons, choices=draft.choices)


def _move_line(item: ReportLine, kept: str, *, is_shared: bool) -> ReportLine | None:
    """빼는 언어의 보고 가운데 남는 언어에도 걸린 것 — 그 언어의 것뿐이면 None.

    두 언어가 같은 Word 문단에서 온 블록(하나뿐인 표 · 그림 — 칸마다 두 언어라 글을 갈라 넣었어도)의 까닭은 한쪽에 한 번만 적혀 있다. 알림은 코드마다 한 줄이라 두 언어의 것이 섞여
    있어 자리만 뗀다. 잃은 글은 옆 블록의 언어로 적히기도 해, 글이 분명히 빼는 언어의 것이 아니면 남긴다."""
    if is_shared:
        return {**item, "lang": kept}
    if item["level"] == NOTE or (item["code"] == "text_lost" and detect_lang(item["text"]) != item["lang"]):
        return {**item, "lang": "", "block_id": ""}
    return None
