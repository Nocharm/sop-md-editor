"""한쪽 언어에만 있는 링크(설계 S24) — 빠진 쪽에만 알리고, 그 글에 같은 조항 번호나 같은 표 · 그림 이름이 꼭 한 번 적혀 있으면 거기에 링크를 거는 고침을 낸다. 이쪽에만 있는 링크는 이쪽에 알리지
않는다: 고침이 방금 단 링크를 지우게 된다(흐름도의 pair_flowchart_links와 같은 규칙). 순수 — DB 없음."""

import re
from collections import Counter
from collections.abc import Iterator, Mapping, Sequence

from app.dialect import TextEdit
from app.dialect.link_labels import find_label_number, read_link_target

SHOWN_LINKS = 3  # 문구에 보이는 이름표 — 넘으면 "+2"
MIN_NAME_CHARS = 4  # 이보다 짧은 이름표("2")는 글의 아무 데서나 걸린다
_TITLE_WORDS = (("표", "Table"), ("그림", "Figure", "Fig."), ("흐름도", "Flowchart", "Flow chart"))  # 번호를 앱이 세지 않는 것들의 이름 — 언어가 달라도 뒤의 수는 같다
_TITLE_RE = re.compile(rf"({'|'.join(re.escape(word) for words in _TITLE_WORDS for word in words)})\s*(\d{{1,3}})\.?", re.IGNORECASE)
# 링크를 걸 수 없는 자리 — 이미 링크 · 그림인 것, 코드, 아이콘, 블록 표지
_COVERED_RE = re.compile(r"!?\[(?:\\.|[^\]\\])*\]\([^)\n]*\)|`+[^`]*`+|:icon\[[^\]]*\]|\{#[^}]*\}")

Link = tuple[str, str]  # (주소, 이름표)
Span = tuple[int, int]


def find_missing_links(ours: Sequence[str | None], theirs: Sequence[str | None], names: Sequence[str]) -> list[Link]:
    """theirs에는 있는데 ours에 없는 링크 — 가는 곳으로만 견준다. 이름표는 언어마다 다르고 차례는 말의 차례를 따른다. names는 theirs와 같은 차례의 이름표."""
    left = Counter(ours)
    missing: list[Link] = []
    for address, name in zip(theirs, names, strict=True):
        if address is None:
            continue
        if left[address] > 0:
            left[address] -= 1
        else:
            missing.append((address, name))
    return missing


def format_link_names(missing: Sequence[Link]) -> str:
    shown = ", ".join(name for _, name in missing[:SHOWN_LINKS])
    return f"{shown} +{len(missing) - SHOWN_LINKS}" if len(missing) > SHOWN_LINKS else shown


def build_link_fix(text: str, base: int, missing: Sequence[Link], numbers: Mapping[str, str]) -> tuple[TextEdit, ...]:
    """text는 그 블록의 원문, base는 원문에서 그것이 시작하는 자리, numbers는 이쪽 원문의 표지 → 조항 번호. 걸 곳이 둘이면 어느 것인지 사람만 안다 — 고치지 않는다."""
    covered = [found.span() for found in _COVERED_RE.finditer(text)]
    edits: list[TextEdit] = []
    for address, name in missing:
        spots = [spot for spot in _iter_spots(text, address, name, numbers) if not any(start < spot[1] and spot[0] < end for start, end in covered)]
        if len(spots) == 1:
            [(start, end)] = spots
            covered.append((start, end))
            edits.append(TextEdit(base + start, base + end, f"[{text[start:end]}]({address})"))
    return tuple(sorted(edits, key=lambda edit: edit.start))


def _iter_spots(text: str, address: str, name: str, numbers: Mapping[str, str]) -> Iterator[Span]:
    number = numbers.get(read_link_target(address) or "")
    if number:
        for found in re.finditer(rf"(?<![0-9A-Za-z.#-]){re.escape(number)}(?![0-9A-Za-z-]|\.\d)", text):
            if find_label_number(text[found.start() :], number) is not None:  # "5.1 mL"의 5.1은 조항이 아니다
                yield found.span()
        return
    titled = _TITLE_RE.fullmatch(name.strip())
    if titled is not None:
        words = next(words for words in _TITLE_WORDS if titled[1].casefold() in (word.casefold() for word in words))
        pattern = rf"(?:{'|'.join(re.escape(word) for word in words)})\s*{titled[2]}(?!\d|\.\d)"
        yield from (found.span() for found in re.finditer(pattern, text, re.IGNORECASE))
    elif len(name) >= MIN_NAME_CHARS:  # 두 언어에 똑같이 적는 이름 — 문서 번호 같은 것
        yield from (found.span() for found in re.finditer(re.escape(name), text))
