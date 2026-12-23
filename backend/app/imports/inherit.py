"""다시 들여온 원문이 앞 원문의 블록 표지와 문서 머리를 물려받기(순수) — 글이 같은 블록은 같은 표지라야 판 비교 · 의견의 닻 · 두 언어의 짝이 이어진다(D66).

**글이 그대로인 짝은 표지도 짝도 의견도 그대로다.** 표지는 번역 짝마다 하나라, 두 글이 모두 그대로인 짝을 먼저 정한다 — "확인한다."처럼 되풀이되는 글은 한 언어만 보면 어느
것인지 모르지만 다른 언어의 글이 가른다. 그다음 언어마다 글이 같은 블록을 찾는다. 글이 같다는 것은 화면에 보이는 글에서 조항 번호를 뺀 것이 같다는 뜻이다(PairBlock.plain) —
장이 하나 늘어 번호가 밀린 문서도 물려받는다. 문서 안 링크의 이름표는 번호 대신 가리킨 블록의 글로 견준다: 번호는 밀리고 표지는 새로 뽑혔어도 같은 곳을 가리킨 문단은 같은 문단이다. 글이
없는 블록(그림 · 아이콘뿐)은 같은 그림 파일일 때만, 빈 표는 모양이 같을 때만.
"""

import bisect
import re
from collections import defaultdict
from collections.abc import Callable, Iterator, Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass

from app.dialect import ParsedDocument, TextEdit, apply_edits, format_marker, new_block_id
from app.dialect.links import retarget_links
from app.dialect.types import BLOCK_ID_PATTERN
from app.pairs import PairBlock, PairSide

ASSET_NAME_RE = re.compile(r"\(asset:(a-[a-z0-9]{8})\)")
_TARGET_RE = re.compile(rf"#({BLOCK_ID_PATTERN})")  # PairBlock.addressed에서 이름표의 번호가 있던 자리
LANG_ORDER = ("ko", "en")  # 두 언어가 서로 다른 앞 블록을 가리키면 국문을 따른다
MAX_ORDER_CELLS = 250_000  # 되풀이되는 글의 차례를 맞출 표의 칸 수 — 넘으면(같은 글이 수백 번 이어짐) 앞에서부터 짝짓는다. 늘리면 그런 문서에서 이벤트 루프 밖의 스레드가 오래 돈다

Key = tuple[object, ...]  # 블록이 같은 블록인지 견주는 것
Rows = Sequence[tuple[str, Key | None]]  # 표지와 견줄 것, 원문 차례 — 견줄 수 없으면 None


@dataclass(frozen=True)
class Inherited:
    names: Mapping[str, Mapping[str, str]]  # 언어 → 새 표지 → 적을 표지 — 물려받은 앞 표지, 또는 쓰지 않는 앞 표지와 겹쳐 새로 뽑은 것. 없으면 새 표지 그대로
    drafts: Mapping[str, AbstractSet[str]]  # 언어 → 그 원문에서 아직 확인하지 않은 AI 초안과 글이 같은 새 표지 — 같은 글이면 확인도 아직이다

    def get_name(self, lang: str, block_id: str) -> str:
        return self.names.get(lang, {}).get(block_id, block_id)


@dataclass(frozen=True)
class _Match:
    ids: Mapping[str, str]  # 새 표지 → 앞 표지
    sure: AbstractSet[str]  # 그 가운데 자리로 짐작한 것이 아닌 것 — 두 쪽에 한 번씩만 나오는 글


def inherit_ids(
    new: Mapping[str, PairSide], old: Mapping[str, PairSide], *,
    new_files: Mapping[str, str], old_files: Mapping[str, str], make_id: Callable[[], str] = new_block_id,
) -> Inherited:  # fmt: skip
    """언어 → 원문 둘에서 새 표지마다 물려받을 앞 표지. files는 원문의 그림 이름 → 그 파일의 sha256(모르는 그림은 견주지 않는다). 언어가 앞에도 새것에도 있어야 견준다 —
    그 밖의 언어의 블록은 짝인 언어를 따라간다."""
    shared = [lang for lang in LANG_ORDER if lang in new and lang in old]
    rows = {lang: _list_keys(new[lang], old[lang], new_files, old_files) for lang in shared}
    whole: Mapping[str, str] = {}
    copies: AbstractSet[str] = frozenset()  # 두 글이 모두 앞에 있던 짝인데 앞의 것이 모자란다 — 하나 더 는 것이라 물려받을 것이 없다. 한 언어의 글만 같은 남의 표지를 주지 않는다
    if len(shared) == 2:
        (new_first, old_first), (new_second, old_second) = rows.values()
        new_pairs, old_pairs = _join_keys(new_first, new_second), _join_keys(old_first, old_second)
        whole = _match_same_pairs(new_pairs, old_pairs)
        known_keys = {key for _, key in old_pairs}
        copies = {block_id for block_id, key in new_pairs if key is not None and key in known_keys and block_id not in whole}
    found = {lang: _match_blocks([(block_id, None if block_id in copies else key) for block_id, key in mine], theirs, known=whole) for lang, (mine, theirs) in rows.items()}
    names: dict[str, dict[str, str]] = {lang: {} for lang in new}
    taken: dict[str, set[str]] = {lang: set() for lang in new}  # 언어마다 쓴 앞 표지 — 한 원문에 같은 표지가 둘이면 안 된다

    def give(langs: Sequence[str], block_id: str, old_id: str) -> None:
        for lang in langs:
            names[lang][block_id] = old_id
            taken[lang].add(old_id)

    for old_id, blocks in _keep_old_pairs(new, found).items():
        for lang, block_id in zip(LANG_ORDER, blocks, strict=True):
            give([lang], block_id, old_id)
    for block_id, langs, candidates in _list_candidates(new, found, names):
        old_id = next((candidate for candidate in candidates if all(candidate not in taken[lang] for lang in langs)), None)
        if old_id is not None:
            give(langs, block_id, old_id)
    _redraw_clashes(new, old, names, make_id)
    drafts = {lang: {new_id for new_id, old_id in found[lang].ids.items() if old[lang].blocks[old_id].ref.is_draft} if lang in found else set() for lang in new}
    return Inherited(names, drafts)


def _keep_old_pairs(new: Mapping[str, PairSide], found: Mapping[str, _Match]) -> dict[str, tuple[str, str]]:
    """앞에서 한 짝이던 두 글이 모두 그대로 있는데 새로 읽은 것에서는 한 짝이 아닌 것 가운데 지킬 것 — 앞 표지 → (국문, 영문의 새 표지). 사람이 앞 판에서 이어 두었거나 바로잡은 짝이다.

    앞의 짝과 새로 읽은 짝은 블록을 번갈아 잇는다(한 글은 저마다 하나씩에만 든다). 이어진 무리마다 앞의 짝을 지켜 짝 없는 블록이 늘면 새로 읽은 것을 따르고, 줄면 지킨다. 같은
    수면 두 글이 문서에 한 번씩만 나올 때만 지킨다 — 되풀이되는 글은 자리로 짐작한 것이라, 새로 읽은 짝을 깨뜨릴 만큼 믿지 못한다."""
    if len(found) != 2:
        return {}
    first, second = (found[lang] for lang in LANG_ORDER)
    second_at = {old_id: new_id for new_id, old_id in second.ids.items()}
    split = {old_id: (new_id, second_at[old_id]) for new_id, old_id in first.ids.items() if second_at.get(old_id, new_id) != new_id}
    paired = new["ko"].blocks.keys() & new["en"].blocks.keys()
    users: dict[str, list[str]] = defaultdict(list)  # 새로 읽은 짝 → 그 두 글을 쓰던 앞의 짝
    for old_id, blocks in split.items():
        for block_id in blocks:
            if block_id in paired:
                users[block_id].append(old_id)
    kept: dict[str, tuple[str, str]] = {}
    seen: set[str] = set()
    for start in split:
        group: list[str] = []
        touched: set[str] = set()
        queue = [start]
        while queue:
            old_id = queue.pop()
            if old_id in seen:
                continue
            seen.add(old_id)
            group.append(old_id)
            for block_id in split[old_id]:
                if block_id in paired and block_id not in touched:
                    touched.add(block_id)
                    queue.extend(users[block_id])
        is_sure = all(split[old_id][0] in first.sure and split[old_id][1] in second.sure for old_id in group)
        if len(group) > len(touched) or (len(group) == len(touched) and is_sure):
            kept.update((old_id, split[old_id]) for old_id in group)
    return kept


def _list_candidates(new: Mapping[str, PairSide], found: Mapping[str, _Match], names: Mapping[str, Mapping[str, str]]) -> Iterator[tuple[str, list[str], list[str]]]:
    """아직 이름이 없는 블록마다 (새 표지, 그 표지로 남은 언어, 물려받을 앞 표지의 후보) — 두 언어가 같은 앞 블록을 가리키는 것 → 한 언어만 찾은 것 → 서로 다른 것을 가리키는 것 차례로."""
    listed: list[tuple[str, list[str], list[str]]] = []
    for block_id in dict.fromkeys(block_id for lang in LANG_ORDER if lang in new for block_id in new[lang].blocks):
        langs = [lang for lang in LANG_ORDER if lang in new and block_id in new[lang].blocks and block_id not in names[lang]]
        votes = [found[lang].ids[block_id] for lang in langs if lang in found and block_id in found[lang].ids]
        if votes:
            listed.append((block_id, langs, votes))
    yield from sorted(listed, key=lambda item: (len(set(item[2])) > 1, len(item[2]) < 2))


def _redraw_clashes(new: Mapping[str, PairSide], old: Mapping[str, PairSide], names: Mapping[str, dict[str, str]], make_id: Callable[[], str]) -> None:
    """물려받지 않은 새 표지가 우연히 앞 표지와 같으면 다시 뽑는다 — 두면 남의 블록이 바뀐 것으로 보이고 그 의견이 여기 붙는다. 두 언어에 남은 것은 같은 표지로."""
    old_ids = {block_id for side in old.values() for block_id in side.blocks}
    used = old_ids | {block_id for side in new.values() for block_id in side.blocks}
    for block_id in sorted(used & old_ids):
        langs = [lang for lang, side in new.items() if block_id in side.blocks and block_id not in names[lang]]
        if not langs:
            continue
        fresh = make_id()
        while fresh in used:
            fresh = make_id()
        used.add(fresh)
        for lang in langs:
            names[lang][block_id] = fresh


def rename_blocks(parsed: ParsedDocument, lang: str, inherited: Inherited) -> str:
    """원문의 표지를 표대로 바꾼다 — 그 표지로 가는 문서 안 링크도 함께, 확인하지 않은 AI 초안과 같은 글이면 표시까지(표시는 얼림을 막는다). 번호 없음 표시는 새로 읽은 Word의 것을
    지킨다: 앞 원문의 것을 물려받으면 읽을 때 견준 번호(clause_renumbered)와 달라진다. 블록의 글 · 줄 수는 그대로다."""
    drafts = inherited.drafts.get(lang, frozenset())
    edits: list[TextEdit] = retarget_links(parsed, inherited.names.get(lang, {}))
    for block in parsed.blocks:
        if block.id is None or block.marker is None:
            continue
        name = inherited.get_name(lang, block.id)
        if name == block.id and block.id not in drafts:
            continue
        at = parsed.source.index("{#" + block.id, *block.marker)
        edits.append(TextEdit(at, parsed.source.index("}", at) + 1, format_marker(name, is_draft=block.id in drafts, is_unnumbered=block.is_unnumbered)))
    return apply_edits(parsed.source, edits)


def rename_marks(marks: Mapping[str, Mapping[str, int]] | None, inherited: Inherited) -> dict[str, dict[str, int]] | None:
    """원래 Word의 문단 번호표({언어: {표지: 문단 번호}})를 새 표지로 — 블록의 표지를 바꾸면 이 표도 함께 바꾼다."""
    if marks is None:
        return None
    return {lang: {inherited.get_name(lang, block_id): number for block_id, number in places.items()} for lang, places in marks.items()}


def keep_head(source: str, parsed: ParsedDocument, old: ParsedDocument) -> str:
    """앞 원문의 문서 머리를 글자 그대로 둔다 — 번호 · Rev. · 제목 · 부서와 사람이 더한 칸까지. Word의 Rev.는 이번 개정의 것이 아니다. 앞 원문에 머리가 없으면 Word의 머리를
    그대로 쓴다. source는 parsed에서 표지만 바꾼 글(줄 수가 같다)."""
    old_end, new_end = _find_head_end(old), _find_head_end(parsed)
    if old_end is None:
        return source
    return "\n".join([*old.lines[:old_end], *source.split("\n")[new_end or 0 :]])


def _find_head_end(parsed: ParsedDocument) -> int | None:
    """문서 머리가 끝나는 줄(닫는 `---` 다음), 머리가 없으면 None."""
    token = parsed.tokens[0] if parsed.tokens else None
    return token.map[1] if token is not None and token.type == "front_matter" and token.map else None


def _list_keys(new: PairSide, old: PairSide, new_files: Mapping[str, str], old_files: Mapping[str, str]) -> tuple[Rows, Rows]:
    """두 원문의 표지가 있는 블록마다 견줄 것 — 견줄 수 없으면(글도 아는 그림도 없음) None. 링크가 든 글은 가리킨 블록의 글로 견주되, 다른 쪽에 그런 글이 없으면 보이는 글 그대로다:
    앞 원문에서는 그 번호가 링크가 아니었을 수 있다."""
    mine, theirs = _list_linked_keys(new), _list_linked_keys(old)
    known = set(mine.values()) & set(theirs.values())

    def read(side: PairSide, linked: Mapping[str, Key], files: Mapping[str, str]) -> Rows:
        return [(block_id, linked[block_id] if linked.get(block_id) in known else _read_key(side.parsed, block, files)) for block_id, block in side.blocks.items()]

    return read(new, mine, new_files), read(old, theirs, old_files)


def _list_linked_keys(side: PairSide) -> dict[str, Key]:
    """링크가 든 블록마다 — 이름표의 번호 자리에 가리킨 블록의 글을 둔 글."""

    def write(found: re.Match[str]) -> str:
        target = side.blocks.get(found[1])
        return f"#{target.plain if target is not None else ''}"

    return {block_id: ("linked", _TARGET_RE.sub(write, block.addressed)) for block_id, block in side.blocks.items() if block.addressed is not None}


def _read_key(parsed: ParsedDocument, block: PairBlock, files: Mapping[str, str]) -> Key | None:
    if block.plain:
        return ("text", block.plain)
    names = ASSET_NAME_RE.findall("\n".join(parsed.lines[block.ref.line_start : block.ref.line_end]))
    if any(name not in files for name in names):
        return None
    if not block.icons and not names:
        return ("empty", block.table) if block.table is not None else None  # 빈 표는 모양이 같으면 같은 표다
    return ("media", *block.icons, *(files[name] for name in names))


def _join_keys(first: Rows, second: Rows) -> list[tuple[str, Key | None]]:
    """두 언어에 다 있는 블록만, 첫 언어의 차례로 — 두 글을 함께 견준다."""
    others = dict(second)
    return [(block_id, (key, others[block_id]) if key is not None and others[block_id] is not None else None) for block_id, key in first if block_id in others]


def _match_same_pairs(new: Rows, old: Rows) -> dict[str, str]:
    """두 글이 모두 같은 짝 — 새 표지 → 앞 표지. 똑같은 짝이 여럿이면 자리로 가르고, 자리로도 모르는 것(함께 옮겨 간 이웃이 없다)은 남은 것끼리 차례대로: 어느 것이든 글이 같다."""
    ids = dict(_match_blocks(new, old).ids)
    used = set(ids.values())
    left: dict[Key, list[str]] = defaultdict(list)
    for block_id, key in reversed(old):
        if key is not None and block_id not in used:
            left[key].append(block_id)
    for block_id, key in new:
        if key is not None and block_id not in ids and left.get(key):
            ids[block_id] = left[key].pop()
    return ids


def _match_blocks(new: Rows, old: Rows, known: Mapping[str, str] | None = None) -> _Match:
    """새 표지 → 앞 표지. known은 이미 정한 것. 두 쪽에 한 번씩만 나오는 글은 자리를 옮겼어도 같은 블록이고, 거기 붙어 있는 같은 글은 함께 옮겨 간 것이다. 남은 되풀이되는
    글은 그런 블록들 사이의 같은 구간에서 차례대로만 짝짓는다 — 어느 것이 어느 것인지 글로는 모르니 자리로 정한다."""
    new_at, old_at = _index_keys(new), _index_keys(old)
    place_of = {block_id: place for place, (block_id, _) in enumerate(old)}
    matched = {index: place_of[known[block_id]] for index, (block_id, _) in enumerate(new) if known and block_id in known}
    used = set(matched.values())
    for key, places in new_at.items():
        olds = old_at.get(key, [])
        if len(places) == len(olds) == 1 and places[0] not in matched and olds[0] not in used:
            matched[places[0]] = olds[0]
            used.add(olds[0])
    sure = frozenset(new[index][0] for index in matched)
    for step in (1, -1):
        for index, place in sorted(matched.items(), reverse=step < 0):
            index, place = index + step, place + step
            while 0 <= index < len(new) and 0 <= place < len(old) and index not in matched and place not in used and new[index][1] is not None and new[index][1] == old[place][1]:
                matched[index] = place
                used.add(place)
                index, place = index + step, place + step
    anchors = _keep_rising(sorted(matched.items()))
    for (new_start, old_start), (new_end, old_end) in zip([(-1, -1), *anchors], [*anchors, (len(new), len(old))], strict=True):
        news = [index for index in range(new_start + 1, new_end) if index not in matched and new[index][1] in old_at]
        olds = [place for place in range(old_start + 1, old_end) if place not in used and old[place][1] in new_at]
        for index, place in _pair_in_order([new[index][1] for index in news], [old[place][1] for place in olds]):
            matched[news[index]] = olds[place]
    return _Match({new[index][0]: old[place][0] for index, place in matched.items()}, sure)


def _pair_in_order(new: Sequence[Key | None], old: Sequence[Key | None]) -> Iterator[tuple[int, int]]:
    """차례를 지키며 가장 많이 짝짓는다(가장 긴 공통 부분열) — 사이에 같은 글이 하나 더 끼어도 원래 있던 것들이 밀려나지 않게. 표가 너무 크면 앞에서부터 하나씩."""
    if len(new) * len(old) > MAX_ORDER_CELLS:
        places: dict[Key | None, list[int]] = defaultdict(list)
        for place, key in enumerate(old):
            places[key].append(place)
        cursor = -1
        for index, key in enumerate(new):
            found = bisect.bisect_right(places[key], cursor)
            if found < len(places[key]):
                cursor = places[key][found]
                yield index, cursor
        return
    longest = [[0] * (len(old) + 1) for _ in range(len(new) + 1)]
    for index in range(len(new) - 1, -1, -1):
        row, below = longest[index], longest[index + 1]
        for place in range(len(old) - 1, -1, -1):
            row[place] = below[place + 1] + 1 if new[index] == old[place] else max(below[place], row[place + 1])
    index = place = 0
    while index < len(new) and place < len(old):
        if new[index] == old[place]:
            yield index, place
            index, place = index + 1, place + 1
        elif longest[index + 1][place] >= longest[index][place + 1]:
            index += 1
        else:
            place += 1


def _index_keys(blocks: Rows) -> dict[Key, list[int]]:
    places: dict[Key, list[int]] = defaultdict(list)
    for index, (_, key) in enumerate(blocks):
        if key is not None:
            places[key].append(index)
    return places


def _keep_rising(pairs: Sequence[tuple[int, int]]) -> list[tuple[int, int]]:
    """(새 자리, 앞 자리) 가운데 두 쪽 차례가 함께 느는 가장 긴 줄기 — 옮겨진 블록은 구간의 경계로 쓰지 않는다. O(n log n)."""
    tails: list[int] = []
    ends: list[int] = []
    before: list[int] = []
    for index, (_, place) in enumerate(pairs):
        length = bisect.bisect_left(tails, place)
        before.append(ends[length - 1] if length else -1)
        if length == len(tails):
            tails.append(place)
            ends.append(index)
        else:
            tails[length], ends[length] = place, index
    rising: list[tuple[int, int]] = []
    index = ends[-1] if ends else -1
    while index != -1:
        rising.append(pairs[index])
        index = before[index]
    return rising[::-1]
