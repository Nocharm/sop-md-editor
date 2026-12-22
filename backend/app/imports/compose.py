"""초안에 고름 얹기 — 읽은 초안 · 그림의 지금 모습 · 사람이 고른 것에서 만들어질 원문과 보고를 셈한다(순수, DB 없음).

미리보기 · 검사 수 · 만들기가 모두 이것 하나를 쓴다 — 사람이 본 것과 만들어지는 것이 갈리지 않게.
"""

import re
from collections import Counter
from collections.abc import Container, Iterator, Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Literal

from app.dialect.markers import MARKER_RE
from app.imports.swaps import Swap, Swapped, swap_media
from app.media.images import MAX_ICON_BYTES
from app.word.audit import MAX_REPORT_CHARS, MUST, NOTE, REPORT_LEVELS

IconAction = Literal["link", "new", "image", "drop"]
ReportLine = dict[str, Any]  # {code, level, lang, block_id, text, count} — 자리가 없으면 lang · block_id가 ""

# 고름이 만드는 보고 코드 → 무게(읽기가 내는 것은 app.word.audit.REPORT_LEVELS). 화면 문구는 import.<code>
CHOICE_REPORT_LEVELS: Mapping[str, str] = {
    "image_unusable": MUST,  # 브라우저가 바꾸지 못했거나 PDF가 그리지 못하는 그림 — 자리만 두었다
    "image_redrawn": MUST,  # 브라우저가 PNG로 다시 그린 그림 — 원래와 다르게 그려졌을 수 있고, 그것은 사람만 안다(count = 쓰인 수)
    "icon_dropped": NOTE,  # 빼기로 고른 아이콘(count = 쓰인 수)
}
ASSET_REF_RE = re.compile(r"\(asset:(a-[a-z0-9]{8})\)")
REDRAWN_KINDS = frozenset({"emf", "wmf", "gif", "bmp"})  # 브라우저가 PNG로 바꿔 올리는 그림(D61)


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
    redrawn: frozenset[str]  # 문서에 쓰인, 브라우저가 다시 그린 그림 — 보고 image_redrawn의 그림들
    pending: frozenset[str]  # 문서에 쓰이는데 아직 PNG로 바꾸지 않은 그림 — 남아 있으면 만들 수 없다
    unconverted: frozenset[str]  # 화면이 PNG로 바꿔 올릴 그림 — pending과, 쓰이지 않아도(잇기 · 빼기) 사람이 보고 견줄 목록의 아이콘


def compose_import(
    draft: Draft,
    *,
    known: Mapping[str, str],
    ends: Mapping[str, str],
    asset_names: Mapping[str, str] = MappingProxyType({}),
    icon_asset_names: Mapping[str, str] = MappingProxyType({}),
) -> Composed:
    """known은 그림 파일 sha256 → 사전 열쇠(지금의 사전 — 읽은 뒤에 등록됐을 수 있다), ends는 합쳐진 열쇠 → 끝 열쇠. asset_names는 만들 때의 새 자산 id,
    icon_asset_names는 보통 그림으로 둔 아이콘의 것 — 같은 파일이 큰 그림으로도 쓰이면 찍을 폭이 달라 자산이 둘이다."""
    by_file = {picture.file_sha256: picture for picture in draft.pictures.values()}
    icons = tuple(_plan_icon(icon, draft.choices.get(icon["sha256"]), by_file[icon["sha256"]], known, ends, icon_asset_names) for icon in draft.icons)
    plans = {f"icon:{icon['key']}": plan.swap for icon, plan in zip(draft.icons, icons, strict=True)}
    plans.update((f"asset:{asset_id}", _plan_picture(picture, asset_names)) for asset_id, picture in draft.pictures.items())
    swaps = {token: swap for token, swap in plans.items() if swap is not None}
    swapped = {lang: swap_media(source, lang, swaps) for lang, source in draft.sources.items()}
    ranks = rank_blocks(list(draft.sources.values()))
    redrawn = _find_redrawn(draft, icons, swapped, ranks)
    added = [*_list_swap_lines(swapped, swaps), *(_make_line("image_redrawn", *place) for place in redrawn.values())]
    if dropped := sum(plan.count for plan in icons if plan.swap.kind == "drop"):
        added.append(_make_line("icon_dropped", "", "", dropped))
    pending = _find_pending(draft, icons)
    return Composed(
        sources={lang: item.source for lang, item in swapped.items()},
        report=sort_report([*draft.report, *added], ranks),
        icons=icons,
        redrawn=frozenset(redrawn),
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


def _plan_picture(picture: Picture, asset_names: Mapping[str, str]) -> Swap | None:
    """글 사이나 제 줄의 그림 하나를 어떻게 할지 — 할 것이 없으면 None. 다시 그린 그림은 바뀔 것이 없어도 어디에 쓰였는지 알려고 넣는다."""
    if picture.is_given_up:
        return Swap("missing")
    is_named = picture.asset_id in asset_names or _is_redrawn(picture)
    return Swap("image", asset_names.get(picture.asset_id, picture.asset_id)) if is_named else None


def _find_redrawn(
    draft: Draft, icons: Sequence[IconPlan], swapped: Mapping[str, Swapped], ranks: Mapping[str, tuple[int, int]]
) -> dict[str, tuple[str, str, int]]:
    """문서에 쓰인, 브라우저가 다시 그린 그림 → (언어, 처음 놓인 블록, 그 언어에 쓰인 수). 두 언어가 함께 쓰는 그림도 한 번만 견주면 되니 국문에서 먼저 찾는다."""
    tokens = {asset_id: [f"asset:{asset_id}"] for asset_id, picture in draft.pictures.items() if _is_redrawn(picture)}
    for icon, plan in zip(draft.icons, icons, strict=True):
        if plan.picture.asset_id in tokens and (plan.new_key is not None or plan.swap.kind == "image"):  # 이은 아이콘은 사전의 그림이 찍힌다
            tokens[plan.picture.asset_id].append(f"icon:{icon['key']}")
    found: dict[str, tuple[str, str, int]] = {}
    for asset_id, names in tokens.items():
        for lang in sorted(swapped, reverse=True):
            places = sum((Counter(swapped[lang].uses.get(name, {})) for name in names), Counter())
            if places and asset_id not in found:
                found[asset_id] = (lang, min(places, key=lambda block_id: ranks[block_id]), places.total())
    return found


def _list_swap_lines(swapped: Mapping[str, Swapped], swaps: Mapping[str, Swap]) -> Iterator[ReportLine]:
    """표시를 바꾸며 생긴 꼭 볼 것 — 그림이 빠진 자리와, 끝내 달리 읽히는 블록."""
    for lang, item in swapped.items():
        missing = sum((Counter(places) for token, places in item.uses.items() if token in swaps and swaps[token].kind == "missing"), Counter())
        yield from (_make_line("image_unusable", lang, block_id, count) for block_id, count in missing.items())
        yield from (_make_line("text_lost", lang, block_id, len("".join(text.split())), text[:MAX_REPORT_CHARS]) for block_id, text in item.broken.items())


def _make_line(code: str, lang: str, block_id: str, count: int, text: str = "") -> ReportLine:
    level = CHOICE_REPORT_LEVELS.get(code) or REPORT_LEVELS[code]
    return {"code": code, "level": level, "lang": lang, "block_id": block_id, "text": text, "count": count}


def _find_pending(draft: Draft, icons: Sequence[IconPlan]) -> frozenset[str]:
    """바꿔야 하는데 아직 안 바꾼 그림 — 있는 아이콘에 잇거나 뺀 아이콘의 그림은 쓰이지 않으니 기다리지 않는다."""
    used = {plan.picture.asset_id for plan in icons if plan.new_key is not None or plan.swap.kind == "image"}
    used.update(asset_id for source in draft.sources.values() for asset_id in ASSET_REF_RE.findall(source))
    return frozenset(name for name, picture in draft.pictures.items() if name in used and _is_raw(picture))


def _is_raw(picture: Picture) -> bool:
    return picture.media_type is None and not picture.is_given_up


def _is_redrawn(picture: Picture) -> bool:
    return picture.kind in REDRAWN_KINDS and picture.media_type is not None


def sort_report(report: Sequence[ReportLine], ranks: Mapping[str, tuple[int, int]]) -> list[ReportLine]:
    """꼭 볼 것 먼저, 그 안은 문서 차례(rank_blocks) — 틀리면 나머지가 모두 틀리는 배치는 맨 앞, 자리가 없는 것은 맨 뒤. 읽은 차례(convert.build_draft)와 같다."""
    last = (len(ranks) + 1, 0)
    return sorted(report, key=lambda item: (item["level"] != MUST, item["code"] != "layout_guessed", ranks.get(item["block_id"], last)))


def rank_blocks(sources: Sequence[str]) -> dict[str, tuple[int, int]]:
    """두 원문의 블록을 한 차례로 — 번역 짝은 같은 표지라 겹치고, 한쪽에만 있는 블록은 제 원문의 앞 블록 바로 뒤다."""
    orders = [[found[1] for found in MARKER_RE.finditer(source)] for source in sources]
    ranks = {block_id: (index, 0) for index, block_id in enumerate(orders[0])} if orders else {}
    for order in orders[1:]:
        at = (-1, 0)
        for block_id in order:
            at = ranks.setdefault(block_id, (at[0], at[1] + 1))
    return ranks
