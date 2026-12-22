"""초안에 고름 얹기 — 읽은 초안 · 그림의 지금 모습 · 사람이 고른 것에서 만들어질 원문과 보고를 셈한다(순수, DB 없음).

미리보기 · 검사 수 · 만들기가 모두 이것 하나를 쓴다 — 사람이 본 것과 만들어지는 것이 갈리지 않게.
"""

import re
from collections.abc import Container, Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Literal

from app.dialect.markers import BLOCK_ID_PATTERN
from app.imports.swaps import Swap, swap_media
from app.media.images import MAX_ICON_BYTES
from app.word.audit import MUST, NOTE

IconAction = Literal["link", "new", "image", "drop"]
ReportLine = dict[str, Any]  # {code, level, lang, block_id, text, count} — 자리가 없으면 lang · block_id가 ""

# 고름이 만드는 보고 코드 → 무게(읽기가 내는 것은 app.word.audit.REPORT_LEVELS). 화면 문구는 import.<code>
CHOICE_REPORT_LEVELS: Mapping[str, str] = {
    "image_unusable": MUST,  # 브라우저가 바꾸지 못했거나 PDF가 그리지 못하는 그림 — 자리만 두었다
    "icon_dropped": NOTE,  # 빼기로 고른 아이콘(count = 쓰인 수)
}
ASSET_REF_RE = re.compile(r"\(asset:(a-[a-z0-9]{8})\)")
_MARKER_RE = re.compile(r"\{#(" + BLOCK_ID_PATTERN + r")\}")


@dataclass(frozen=True)
class Picture:
    """초안이 쓰는 그림 파일 하나의 지금 모습 — 바이트 없이."""

    asset_id: str  # 초안 안의 이름
    file_sha256: str  # Word 속 파일의 해시 — 바꾼 PNG의 것이 아니다
    kind: str
    width_mm: float
    media_type: str | None  # 그대로 쓸 수 있는 종류, 아직 바꾸지 않은 그림이면 None
    size: int
    is_given_up: bool


@dataclass(frozen=True)
class Draft:
    """word_imports 한 행에서 원문을 만드는 데 드는 것."""

    sources: Mapping[str, str]
    report: Sequence[ReportLine]
    pictures: Mapping[str, Picture]  # 초안 안의 이름 → 그림
    icons: Sequence[Mapping[str, Any]]  # 사전에 없는 그림의 아이콘 {sha256, key, count, alias_key} — alias_key는 읽을 때 사람이 전에 이어 둔 열쇠, 없으면 None
    choices: Mapping[str, Mapping[str, str]]  # 아이콘 파일 sha256 → 고른 것


@dataclass(frozen=True)
class IconPlan:
    """사전에 없는 그림의 아이콘 하나를 어떻게 할지."""

    sha256: str
    count: int
    picture: Picture
    choice: Mapping[str, str] | None  # 화면에 보일 고름 — 고르지 않았으면 None(임시 아이콘으로 만든다)
    from_alias: bool  # choice가 전에 이어 둔 것에서 왔고 이 사람은 아직 고르지 않았다 — 화면이 그림을 보라고 알린다
    swap: Swap
    new_key: str | None  # 새 임시 아이콘으로 만들 열쇠


@dataclass(frozen=True)
class Composed:
    sources: dict[str, str]
    report: list[ReportLine]
    icons: tuple[IconPlan, ...]
    pending: frozenset[str]  # 문서에 쓰이는데 아직 PNG로 바꾸지 않은 그림 — 남아 있으면 만들 수 없다
    unconverted: frozenset[str]  # 화면이 PNG로 바꿔 올릴 그림 — pending과, 쓰이지 않아도(잇기 · 빼기) 사람이 보고 견줄 목록의 아이콘


def compose_import(
    draft: Draft, *, known: Mapping[str, str], ends: Mapping[str, str], asset_names: Mapping[str, str] = MappingProxyType({})
) -> Composed:
    """known은 그림 파일 sha256 → 사전 열쇠(지금의 사전 — 읽은 뒤에 등록됐을 수 있다), ends는 합쳐진 열쇠 → 끝 열쇠, asset_names는 만들 때의 새 자산 id."""
    by_file = {picture.file_sha256: picture for picture in draft.pictures.values()}
    icons = tuple(_plan_icon(icon, draft.choices.get(icon["sha256"]), by_file[icon["sha256"]], known, ends, asset_names) for icon in draft.icons)
    swaps = {f"icon:{icon['key']}": plan.swap for icon, plan in zip(draft.icons, icons, strict=True)}
    swaps.update((f"asset:{old}", Swap("image", new)) for old, new in asset_names.items())
    swaps.update((f"asset:{asset_id}", Swap("missing")) for asset_id, picture in draft.pictures.items() if picture.is_given_up)
    swapped = {lang: swap_media(source, lang, swaps) for lang, source in draft.sources.items()}
    added = [
        {"code": "image_unusable", "level": MUST, "lang": lang, "block_id": block_id, "text": "", "count": count}
        for lang, item in swapped.items()
        for block_id, count in item.missing.items()
    ]
    if dropped := sum(plan.count for plan in icons if plan.swap.kind == "drop"):
        added.append({"code": "icon_dropped", "level": NOTE, "lang": "", "block_id": "", "text": "", "count": dropped})
    pending = _find_pending(draft, icons)
    return Composed(
        sources={lang: item.source for lang, item in swapped.items()},
        report=sort_report([*draft.report, *added], list(draft.sources.values())),
        icons=icons,
        pending=pending,
        unconverted=pending | {plan.picture.asset_id for plan in icons if _is_raw(plan.picture)},
    )


def _plan_icon(
    icon: Mapping[str, Any], choice: Mapping[str, str] | None, picture: Picture, known: Mapping[str, str], ends: Mapping[str, str], asset_names: Mapping[str, str]
) -> IconPlan:
    sha256, alias_key, from_alias = icon["sha256"], icon["alias_key"], False
    if sha256 in known and (choice is None or choice == {"action": "new", "key": known[sha256]}):  # 읽은 뒤에 같은 그림이 사전에 들어왔다
        choice = {"action": "link", "key": known[sha256]}
    elif choice is None and alias_key is not None and ends.get(alias_key) == alias_key:  # 그 사이 합쳐졌으면 모르는 아이콘으로 되돌린다
        choice, from_alias = {"action": "link", "key": alias_key}, True
    is_icon = choice is None or choice["action"] == "new"
    if is_icon and picture.media_type is not None and picture.size > MAX_ICON_BYTES:
        choice = {"action": "image"}  # 사전에 담기에는 큰 그림(D19) — 화면에도 그렇게 고른 것으로 보인다
    action = choice["action"] if choice is not None else "new"
    new_key = None
    if action == "link":
        swap = Swap("icon", ends.get(choice["key"], choice["key"]))  # type: ignore[index]
    elif action == "drop":
        swap = Swap("drop")
    elif picture.is_given_up:
        swap = Swap("missing")
    elif action == "image":
        swap = Swap("image", asset_names.get(picture.asset_id, picture.asset_id))
    else:
        new_key = choice["key"] if choice is not None else _pick_key(icon["key"], sha256, ends)
        swap = Swap("icon", new_key)
    return IconPlan(sha256, icon["count"], picture, choice, from_alias, swap, new_key)


def _pick_key(key: str, sha256: str, taken: Container[str]) -> str:
    """고르지 않은 아이콘의 새 열쇠 — 읽기가 붙인 임시 열쇠. 파일에서 나와 늘 같으니, 전에 그 열쇠로 만든 아이콘이 있으면(합쳐진 뒤 등) 해시의 뒤쪽 글자를 쓴다."""
    turns = (f"w-{(sha256[start:] + sha256[:start])[:12]}" for start in range(1, len(sha256)))
    return next((name for name in (key, *turns) if name not in taken), key)


def _find_pending(draft: Draft, icons: Sequence[IconPlan]) -> frozenset[str]:
    """바꿔야 하는데 아직 안 바꾼 그림 — 있는 아이콘에 잇거나 뺀 아이콘의 그림은 쓰이지 않으니 기다리지 않는다."""
    used = {plan.picture.asset_id for plan in icons if plan.new_key is not None or plan.swap.kind == "image"}
    used.update(asset_id for source in draft.sources.values() for asset_id in ASSET_REF_RE.findall(source))
    return frozenset(name for name, picture in draft.pictures.items() if name in used and _is_raw(picture))


def _is_raw(picture: Picture) -> bool:
    return picture.media_type is None and not picture.is_given_up


def sort_report(report: Sequence[ReportLine], sources: Sequence[str]) -> list[ReportLine]:
    """꼭 볼 것 먼저, 그 안은 문서 차례 — 틀리면 나머지가 모두 틀리는 배치는 맨 앞, 자리가 없는 것은 맨 뒤. 읽은 차례(convert.build_draft)와 같다."""
    ranks = _rank_blocks([_MARKER_RE.findall(source) for source in sources])
    last = (len(ranks) + 1, 0)
    return sorted(report, key=lambda item: (item["level"] != MUST, item["code"] != "layout_guessed", ranks.get(item["block_id"], last)))


def _rank_blocks(orders: Sequence[Sequence[str]]) -> dict[str, tuple[int, int]]:
    """두 원문의 블록을 한 차례로 — 번역 짝은 같은 표지라 겹치고, 한쪽에만 있는 블록은 제 원문의 앞 블록 바로 뒤다."""
    ranks = {block_id: (index, 0) for index, block_id in enumerate(orders[0])} if orders else {}
    for order in orders[1:]:
        at = (-1, 0)
        for block_id in order:
            at = ranks.setdefault(block_id, (at[0], at[1] + 1))
    return ranks
