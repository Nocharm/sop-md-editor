"""다시 들여온 원문이 앞 원문의 블록 표지와 문서 머리를 물려받기(순수) — 글이 같은 블록은 같은 표지라야 판 비교 · 의견의 닻 · 두 언어의 짝이 이어진다(D66).

표지는 번역 짝마다 하나다. 언어마다 따로 찾은 앞 블록을 한 표(새 표지 → 앞 표지)로 모아 두 원문에 똑같이 적는다 — 언어마다 따로 바꾸면 새로 읽은 두 원문의 짝이
어긋난다. 글이 같다는 것은 화면에 보이는 글에서 조항 번호를 뺀 것이 같다는 뜻이다(PairBlock.plain) — 장이 하나 늘어 번호가 밀린 문서도 물려받는다. 글이 없는
블록(그림 · 아이콘뿐)은 같은 그림 파일일 때만.
"""

import bisect
import re
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass

from app.dialect import DRAFT_MARK, ParsedDocument, TextEdit, apply_edits, new_block_id
from app.pairs import PairSide

ASSET_NAME_RE = re.compile(r"\(asset:(a-[a-z0-9]{8})\)")

Key = tuple[str, ...]  # 블록이 같은 블록인지 견주는 것


@dataclass(frozen=True)
class Inherited:
    names: Mapping[str, str]  # 새 표지 → 적을 표지 — 물려받은 앞 표지, 또는 쓰지 않는 앞 표지와 겹쳐 새로 뽑은 것. 없으면 새 표지 그대로
    drafts: Mapping[str, AbstractSet[str]]  # 언어 → 그 원문에서 아직 확인하지 않은 AI 초안과 글이 같은 새 표지 — 같은 글이면 확인도 아직이다
    count: int  # 물려받은 짝(블록 하나나 두 언어의 블록 둘) 수


def inherit_ids(
    new: Mapping[str, PairSide], old: Mapping[str, PairSide], *,
    new_files: Mapping[str, str], old_files: Mapping[str, str], make_id: Callable[[], str] = new_block_id,
) -> Inherited:  # fmt: skip
    """언어 → 원문 둘에서 새 표지마다 물려받을 앞 표지. files는 원문의 그림 이름 → 그 파일의 sha256(모르는 그림은 견주지 않는다). 언어가 앞에도 새것에도 있어야 견준다 —
    그 밖의 언어의 블록은 짝인 언어를 따라간다."""
    votes: dict[str, list[str]] = defaultdict(list)
    drafts: dict[str, set[str]] = {lang: set() for lang in new}
    for lang in sorted(new, reverse=True):  # 두 언어가 다르게 말하면 국문을 먼저 따른다
        if lang not in old:
            continue
        for new_id, old_id in _match_blocks(_list_keys(new[lang], new_files), _list_keys(old[lang], old_files)).items():
            votes[new_id].append(old_id)
            if old[lang].blocks[old_id].ref.is_draft:
                drafts[lang].add(new_id)
    order = list(dict.fromkeys(block_id for side in new.values() for block_id in side.blocks))
    names: dict[str, str] = {}
    taken: set[str] = set()
    # 두 언어가 같은 앞 블록을 가리키는 것 → 한 언어만 찾은 것 → 서로 다른 것을 가리키는 것 차례로 — 앞 표지 하나는 한 번만
    for new_id in sorted(votes, key=lambda new_id: (len(set(votes[new_id])) > 1, len(votes[new_id]) < 2)):
        old_id = next((candidate for candidate in votes[new_id] if candidate not in taken), None)
        if old_id is not None:
            names[new_id] = old_id
            taken.add(old_id)
    count = len(names)
    old_ids = {block_id for side in old.values() for block_id in side.blocks}
    used = {*old_ids, *order}
    for new_id in order:
        if new_id not in names and new_id in old_ids:  # 우연히 앞 표지와 같다 — 두면 남의 블록이 바뀐 것으로 보이고 그 의견이 여기 붙는다
            fresh = make_id()
            while fresh in used:
                fresh = make_id()
            used.add(fresh)
            names[new_id] = fresh
    return Inherited(names, drafts, count)


def rename_blocks(parsed: ParsedDocument, lang: str, inherited: Inherited) -> str:
    """원문의 표지를 표대로 바꾼다 — 확인하지 않은 AI 초안과 같은 글이면 표시까지(표시는 얼림을 막는다). 블록의 글 · 줄 수는 그대로다."""
    drafts = inherited.drafts.get(lang, frozenset())
    edits: list[TextEdit] = []
    for block in parsed.blocks:
        if block.id is None or block.marker is None:
            continue
        name = inherited.names.get(block.id, block.id)
        if name == block.id and block.id not in drafts:
            continue
        at = parsed.source.index("{#" + block.id, *block.marker)
        edits.append(TextEdit(at, parsed.source.index("}", at) + 1, "{#" + name + (DRAFT_MARK if block.id in drafts else "") + "}"))
    return apply_edits(parsed.source, edits)


def rename_marks(marks: Mapping[str, Mapping[str, int]] | None, inherited: Inherited) -> dict[str, dict[str, int]] | None:
    """원래 Word의 문단 번호표({언어: {표지: 문단 번호}})를 새 표지로 — 블록의 표지를 바꾸면 이 표도 함께 바꾼다."""
    if marks is None:
        return None
    return {lang: {inherited.names.get(block_id, block_id): number for block_id, number in places.items()} for lang, places in marks.items()}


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


def _list_keys(side: PairSide, files: Mapping[str, str]) -> list[tuple[str, Key | None]]:
    """표지가 있는 블록마다 견줄 것 — 견줄 수 없으면(글도 아는 그림도 없음) None."""
    return [(block_id, _read_key(side.parsed, block.plain, block.icons, block.ref.line_start, block.ref.line_end, files)) for block_id, block in side.blocks.items()]


def _read_key(parsed: ParsedDocument, plain: str, icons: Sequence[str], start: int, end: int, files: Mapping[str, str]) -> Key | None:
    if plain:
        return ("text", plain)
    names = ASSET_NAME_RE.findall("\n".join(parsed.lines[start:end]))
    if not icons and not names or any(name not in files for name in names):
        return None
    return ("media", *icons, *(files[name] for name in names))


def _match_blocks(new: Sequence[tuple[str, Key | None]], old: Sequence[tuple[str, Key | None]]) -> dict[str, str]:
    """한 언어에서 새 표지 → 앞 표지. 두 쪽에 한 번씩만 나오는 글은 자리를 옮겼어도 같은 블록이고, 되풀이되는 글("확인한다.")은 그런 블록들 사이의 같은 구간에서
    차례대로만 짝짓는다 — 어느 것이 어느 것인지 글로는 모르니 자리로 정한다. 블록 수에 비례해 끝난다."""
    new_at, old_at = _index_keys(new), _index_keys(old)
    matched = {places[0]: old_at[key][0] for key, places in new_at.items() if len(places) == 1 and len(old_at.get(key, ())) == 1}
    anchors = _keep_rising(sorted(matched.items()))
    spans = [*zip([(-1, -1), *anchors], [*anchors, (len(new), len(old))], strict=True)]
    for (new_start, old_start), (new_end, old_end) in spans:
        cursor = old_start
        for index in range(new_start + 1, new_end):
            key = new[index][1]
            if index in matched or key is None:
                continue
            places = old_at.get(key, [])
            found = bisect.bisect_right(places, cursor)
            if found < len(places) and places[found] < old_end:
                cursor = matched[index] = places[found]
    return {new[index][0]: old[place][0] for index, place in matched.items()}


def _index_keys(blocks: Sequence[tuple[str, Key | None]]) -> dict[Key, list[int]]:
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
