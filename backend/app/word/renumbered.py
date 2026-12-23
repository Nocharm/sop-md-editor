"""번호 대조 — Word가 보이던 번호와 앱이 센 번호가 다른 곳을 찾는다(S9). 순수 — 블록과 화면에 붙는 번호(markdown.Written.shown)만 본다.

번호를 원문에 적지 않으니 Word에서 건너뛰거나 겹친 번호, 1) 2)로 세던 목록은 들여오면 다른 번호로 보인다. 글은 그대로라 누락 대조(audit.py)에는 걸리지 않는데, 그 번호를 인용한 글은 틀린
곳을 가리키게 된다 — 조항은 꼭 볼 것(clause_renumbered)으로, 목록과 새로 붙은 번호는 알림으로 낸다.
"""

import re
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass

from app.word.blocks import Block
from app.word.clauses import format_parts
from app.word.pairing import read_block_plain
from app.word.text import Finding

MAX_SAMPLES = 5  # 꼴이 바뀐 번호의 보기로 싣는 수
NO_NUMBER = "—"  # 번호 없음 제목 아래라 번호를 잃은 조항 — "5.1.1 → —"
_LOOK_RE = re.compile(r"\d+|[①-⑳]|[A-Z](?![a-z])")


@dataclass
class _Run:
    """같은 조항 아래에서 잇달아 번호가 달라진 조항들 — 위 조항을 따라 달라진 그 아래 조항까지."""

    block_id: str  # 첫 조항
    text: str
    count: int = 0


def list_renumbered_clauses(items: Iterable[tuple[str, Block]], shown: Mapping[str, str]) -> list[tuple[str, Finding]]:
    """번호가 달라지거나 없어진 조항 — (뭉치의 첫 조항, 까닭). 한 곳에서 밀린 것은 한 줄이다: 앞 조항이 달라져 잇달아 밀린 조항도, 위 조항의 번호만 바뀌어 따라 달라진 조항도 그 줄에
    센다."""
    runs: list[_Run] = []
    owners: dict[tuple[int, ...], tuple[str, _Run | None]] = {}  # Word의 번호 → (앱이 센 번호, 그 조항이 든 뭉치)
    before: dict[tuple[int, ...], _Run | None] = {}  # 위 조항의 Word 번호 → 그 아래에서 바로 앞 조항이 연 뭉치
    for block_id, block in items:
        if not block.parts:
            continue
        parent, own = block.parts[:-1], shown.get(block_id, "").removesuffix(".")
        parent_shown, parent_run = owners.get(parent, ("", None))
        run = None
        if own != format_parts(block.parts):
            follows = parent_run is not None and own == (f"{parent_shown}.{block.parts[-1]}" if parent_shown else "")
            run = parent_run if follows else before.get(parent)
            if run is None:
                run = _Run(block_id, f"{format_parts(block.parts)} → {own or NO_NUMBER}")
                runs.append(run)
            run.count += 1
        owners[block.parts] = (own, run)
        before[parent] = run if run is not parent_run else None
    return [(run.block_id, Finding("clause_renumbered", run.text, run.count)) for run in runs]


def list_number_notes(items: Iterable[tuple[Block, str]]) -> Iterator[Finding]:
    """꼴이 바뀐 번호와 새로 붙은 번호 — 문서에 한 줄씩. items는 두 원문의 (블록, 화면에 붙는 번호)로, Word에 하나뿐인 번호는 두 원문에 있어도 한 번만 센다."""
    samples: dict[str, str] = {}  # 번호의 꼴("#)") → 첫 보기
    restyled = 0
    added: list[Block] = []
    for block, shown in items:
        own = shown.removesuffix(".")
        if not own or block.is_auto_numbered or block.is_copy:
            continue
        label = block.label.strip()
        if not label:
            added.append(block)
        elif label.removesuffix(".") != own and (not block.parts or own == format_parts(block.parts)):  # 값까지 다른 조항은 위의 것이 알린다
            restyled += 1
            samples.setdefault(_LOOK_RE.sub("#", label), f"{label} → {own}")
    if restyled:
        yield Finding("number_restyled", " · ".join(list(samples.values())[:MAX_SAMPLES]), restyled)
    if added:
        yield Finding("number_added", read_block_plain(added[0]), len(added))
