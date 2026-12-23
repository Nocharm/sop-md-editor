"""바꾸기 — Word 하나를 방언 원문 초안으로. 격리 자식이 부르는 함수는 convert_word 하나다(5단계 W2 · W3).

차례: 나무 읽기 → 머리 칸 → 블록 → 언어 배치와 번역 짝 → 언어마다 원문 쓰기와 되읽기 → 누락 대조(두 원문을 합쳐 한 번) → 번호 대조 → 보고.
같은 입력이면 같은 초안이다 — 블록 표지를 뽑는 함수만 밖에서 넣는다. 번역 짝은 두 원문에서 같은 표지를 쓰므로, 안에서 자리를 말할 때는 "언어:표지"로 적는다.
"""

import itertools
from collections import Counter, defaultdict
from collections.abc import Callable, Container, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace

from app.dialect import new_block_id
from app.dialect.numbers import StepNumbers
from app.word.audit import build_report, count_shown_objects, find_lost, list_units, list_word_texts, merge_units, rewrite_split_lines
from app.word.bilingual import split_line
from app.word.blocks import WHY_ICON_KEY, Block, Body, Dropped, build_blocks, is_bare_text, mark_unnumbered, nest_between_items, nest_deep_clauses, open_whys
from app.word.clauses import format_parts, is_sentence
from app.word.draft import DraftField, DraftIcon, DraftImage, DraftSource, ImportDraft
from app.word.languages import COLUMNS, INTERLEAVED, SETS_KO_EN, Layout, split_languages
from app.word.links import index_bookmarks, link_blocks
from app.word.markdown import Written, write_source
from app.word.meta import MAX_TITLE_LINE_CHARS, TITLE_JOINER, cut_doc_no, list_head_texts, read_head
from app.word.pairing import Row, iter_lines, list_open_clauses, read_block_plain
from app.word.reader import read_word
from app.word.renumbered import list_number_notes, list_renumbered_clauses
from app.word.text import Finding, InlineReader, Piece, detect_lang, make_pieces, read_node_text, read_plain, squash_text
from app.word.types import TOO_DEEP, TOO_LARGE, Node, Paragraph, Run, Table, WordLimits, WordRejected, WordTree

EMU_PER_MM = 36_000
_TITLE_KINDS = ("heading", "para")


def convert_word(
    data: bytes,
    limits: WordLimits | None = None,
    *,
    file_name: str = "",
    layout: str | None = None,
    icons: Mapping[str, str] | None = None,
    steps: Mapping[str, StepNumbers] | None = None,
    make_id: Callable[[], str] = new_block_id,
) -> ImportDraft:
    """docx 바이트 → 초안. 받지 않는 파일은 WordRejected. layout은 사람이 고른 언어 배치(languages.LAYOUTS, 없으면 글로 정한다), icons는 아는 아이콘(sha256 → 사전 열쇠),
    steps는 문서 종류 → 번호 목록의 번호(templates.RuleSet.numbering_steps — 종류는 읽어 봐야 안다). Word와 달라질 번호를 알리는 데만 쓴다."""
    limits = limits or WordLimits()
    tree = read_word(data, limits)
    try:
        return build_draft(tree, limits, file_name=file_name, layout=layout, icons=icons or {}, steps=steps or {}, make_id=make_id)
    except RecursionError as error:
        raise WordRejected(TOO_DEEP, "recursion") from error


@dataclass(frozen=True)
class _Output:
    """쓴 원문들과 그 재료 — 자리(place)는 "언어:표지"다."""

    ids: list[str]  # 행마다의 블록 표지 — 번역 짝은 하나를 같이 쓴다
    rows: list[Row]
    blocks: dict[str, Block]  # 자리 → 그 원문에 쓴 블록
    written: dict[str, Written]  # 언어 → 원문
    places: dict[int, list[str]]  # Word의 블록(차례) → 그것을 넣은 자리들

    def iter_rows(self) -> Iterator[tuple[str, Row]]:
        return zip(self.ids, self.rows, strict=True)


def build_draft(
    tree: WordTree, limits: WordLimits, *, file_name: str, layout: str | None, icons: Mapping[str, str], steps: Mapping[str, StepNumbers], make_id: Callable[[], str]
) -> ImportDraft:
    reader = InlineReader(tree, icons)
    head = read_head(tree, file_name)
    body, found, rows = _read_rows(tree, reader, head, layout)
    head, rows = _take_second_title(head, body, found, rows)
    meta = _split_head(head, found.langs)
    kind = next(field.value for field in meta if field.name == "type")
    output = _write_sources(rows, _draw_ids(len(rows), make_id), meta, found.langs, limits, steps=steps.get(kind, "clause"), nodes=tree.body)
    objects, notes = reader.count_objects(tree.body)
    findings = [
        *_list_block_findings(output, found), *_find_lost_texts(tree, reader, body, output, notes), *_find_lost_objects(objects, body, output), *_list_pair_findings(output, found),
        *_list_renumbered(output), *(("", finding) for finding in [*body.findings, *_list_document_findings(tree, body), *_list_number_notes(output)]),
    ]
    # 문서 차례 — 문서 전체의 것은 맨 뒤, 틀리면 나머지가 모두 틀리는 배치는 맨 앞
    order = {block_id: index for index, block_id in enumerate(output.ids)}
    findings.sort(key=lambda item: -1 if item[1].code == "layout_guessed" else order.get(item[0].rpartition(":")[2], len(order)))
    images, unknown_icons = _collect_media(tree, reader, [(block_id, block) for block_id, row in output.iter_rows() for block in row.list_own_blocks()])
    return ImportDraft(
        layout=found.name, layout_origin="read" if layout is None else "pinned", sources=tuple(DraftSource(lang, item.source, _list_marks(output, lang)) for lang, item in output.written.items()),
        meta=meta, report=build_report(findings), images=images, icons=unknown_icons, counts=_build_counts(tree, body, found, output, findings, images, unknown_icons),
    )


def _read_rows(tree: WordTree, reader: InlineReader, head: Sequence[DraftField], layout: str | None) -> tuple[Body, Layout, list[Row]]:
    """본문을 읽어 배치를 정하고 번역 짝의 행으로 — 국문 | 영문 표가 본문이 아니라 표 하나(용어집)인 문서면 그 표를 풀지 않고 다시 읽는다."""
    values = {field.name: field.value for field in head}

    def read(opens_columns: bool | None) -> tuple[Body, Layout, list[Row]]:
        body = build_blocks(tree, reader, is_wi=values["type"] == "WI", head_texts=list_head_texts(head), opens_columns=opens_columns)
        _mark_titles(body.blocks, values["doc_no"])
        return body, *split_languages(body.blocks, pinned=layout, has_halves=tree.has_language_halves)

    body, found, rows = read(True if layout == COLUMNS else None)
    if body.table_kinds["columns"] and found.name not in (INTERLEAVED, COLUMNS):
        body, found, rows = read(False)
    return body, found, rows


def _mark_titles(blocks: Sequence[Block], doc_no: str) -> None:
    """제목 스타일이 없어도 이 문서의 번호로 시작하는 줄("SOP-QA-0101 Balance use")은 제목이다."""
    for block in blocks if doc_no else ():
        text = read_block_plain(block)
        is_line = block.kind in _TITLE_KINDS and not (block.parts or block.marker) and len(text) <= MAX_TITLE_LINE_CHARS and is_bare_text(block.pieces, block.inserted)
        if is_line and text.startswith(doc_no) and cut_doc_no(text) != text and not is_sentence(text):
            block.is_title = True


def _take_second_title(head: tuple[DraftField, ...], body: Body, found: Layout, rows: list[Row]) -> tuple[tuple[DraftField, ...], list[Row]]:
    """앞뒤로 두 세트인 문서에서 둘째 세트 앞의 제목 줄 — 첫 세트의 제목 줄은 이미 머리 칸으로 갔으니, 짝 없이 남은 이 줄도 제 언어의 제목으로 옮긴다.

    제목의 꼴이 확실한 줄만 옮긴다. 다른 줄을 제목으로 잘못 보면 본문의 값("-20 °C")이 두 원문에서 사라진다.
    """
    if not found.has_sets:
        return head, rows
    lang = "en" if found.name == SETS_KO_EN else "ko"
    index = next((index for index, row in enumerate(rows) if not row.is_shared and row.get(lang) is not None), 0)  # 둘째 세트의 첫 블록
    block = rows[index].get(lang) if rows else None
    if block is None or not block.is_title or not rows[index].is_open:
        return head, rows
    title = next(field for field in head if field.name == "title")
    text = read_block_plain(block)
    second = cut_doc_no(text)
    if second not in (title.value, *title.value.split(TITLE_JOINER)):
        if detect_lang(second) != lang or detect_lang(title.value) in (lang, "") or split_line(make_pieces(title.value)) is not None:
            return head, rows
        head = tuple(replace(field, value=f"{field.value}{TITLE_JOINER}{second}") if field is title else field for field in head)
    body.dropped.append(Dropped("head_line_dropped", text))
    return head, [*rows[:index], *rows[index + 1 :]]


def _split_head(head: Sequence[DraftField], langs: Sequence[str]) -> tuple[DraftField, ...]:
    """머리 칸을 언어마다 — 번호 · 종류 · 판은 두 언어가 같고, 두 언어로 적은 제목 · 부서("저울 사용 / Balance use")는 그 언어의 글만."""
    out: list[DraftField] = []
    for lang in langs:
        for field in head:
            parts = split_line(make_pieces(field.value)) if len(langs) > 1 and field.name in ("title", "dept") else None
            value = read_plain(parts.ko if lang == "ko" else parts.en) if parts is not None and parts.is_sure else field.value
            out.append(replace(field, value=value, lang=lang))
    return tuple(out)


def _draw_ids(count: int, make_id: Callable[[], str]) -> list[str]:
    ids: dict[str, None] = {}
    while len(ids) < count:
        ids.setdefault(make_id())
    return list(ids)


def _write_sources(
    rows: list[Row], ids: list[str], meta: Sequence[DraftField], langs: Sequence[str], limits: WordLimits, *, steps: StepNumbers, nodes: Sequence[Node]
) -> _Output:
    blocks: dict[str, Block] = {}
    written: dict[str, Written] = {}
    sides = {lang: [(block_id, block) for block_id, row in zip(ids, rows, strict=True) if (block := row.get(lang)) is not None] for lang in langs}
    bookmarks = index_bookmarks(nodes, [(block_id, block) for block_id, row in zip(ids, rows, strict=True) for lang in langs if (block := row.get(lang)) is not None])
    for items in sides.values():
        for arrange in (nest_between_items, nest_deep_clauses, open_whys, mark_unnumbered):
            arrange([block for _, block in items])
    _match_unnumbered(rows)
    for lang, items in sides.items():
        head = {field.name: field.value for field in meta if field.lang == lang}
        link_blocks(items, bookmarks, doc_no=head["doc_no"])
        written[lang] = write_source(head, items, lang, steps=steps)
        if len(written[lang].source) > limits.max_source_chars:
            raise WordRejected(TOO_LARGE, "source", limits.max_source_chars)
        blocks.update((f"{lang}:{block_id}", block) for block_id, block in items)
    places: dict[int, list[str]] = defaultdict(list)
    for place, block in blocks.items():
        places[block.order].append(place)
    return _Output(ids, rows, blocks, written, places)


def _match_unnumbered(rows: Sequence[Row]) -> None:
    """번역 짝인 두 제목은 번호가 함께 있거나 함께 없게, 단계도 같게 — 한 언어의 세트가 덜 들어 있으면 줄기만 보고 정한 것이 언어마다 다를 수 있다."""
    for en, ko in ((row.en, row.ko) for row in rows if row.en is not None and row.ko is not None):
        if en.kind == ko.kind == "heading" and (en.is_unnumbered or ko.is_unnumbered):
            en.is_unnumbered = ko.is_unnumbered = True
            en.level = ko.level = max(en.level, ko.level)


def _list_marks(output: _Output, lang: str) -> tuple[tuple[str, int], ...]:
    """그 원문의 블록 표지마다 온 문단 — 함께 쓰는 블록 · 한 줄을 가른 두 블록은 두 원문에서 같은 문단이다."""
    places = ((place.partition(":"), block.paragraph) for place, block in output.blocks.items())
    return tuple((block_id, paragraph) for (own, _, block_id), paragraph in places if own == lang and paragraph)


# --- 보고 ---


def _list_block_findings(output: _Output, found: Layout) -> Iterator[tuple[str, Finding]]:
    """블록에 붙은 까닭과 쓰며 생긴 까닭 — 두 언어가 함께 쓰는 블록에서 똑같이 생긴 것은 한 번만. 두 열 문서가 확실하면 표를 풀었다는 말은 하지 않는다(배치가 그 말이다)."""
    said_by_layout = "lang_columns_opened" if found.name == COLUMNS and found.is_sure else ""
    yield from ((place, finding) for place, block in output.blocks.items() for finding in block.findings if finding.code != said_by_layout)
    shared = {block_id for block_id, row in output.iter_rows() if row.is_shared}
    seen: set[tuple[str, Finding]] = set()
    for lang, item in output.written.items():
        for block_id, finding in item.findings:
            if block_id not in shared or (block_id, finding) not in seen:
                yield f"{lang}:{block_id}" if block_id else "", finding
            seen.add((block_id, finding))


def _find_lost_texts(tree: WordTree, reader: InlineReader, body: Body, output: _Output, notes: Sequence[str]) -> Iterator[tuple[str, Finding]]:
    """누락 대조 — 두 원문을 합친 글에 Word의 글이 모두 있는지. 한 번 더 넣은 사본의 글은 한 벌을 더 찾는다 — 한 원문에서만 사라져도 알게. notes는 본문의 각주 글."""
    units = merge_units({lang: list_units(item.tree, item.numbers) for lang, item in output.written.items()}, {place: block.order for place, block in output.blocks.items()})
    copies = dict(_iter_copied_lines(output))
    texts = [*list_word_texts(tree, reader), *(item.number for item in body.dropped if item.number), *itertools.chain.from_iterable(copies.values())]
    rewrites = rewrite_split_lines(texts, dict(_iter_split_lines(body, output.rows))) if len(output.written) > 1 else {}
    lost = find_lost(
        texts, units, dropped=(rewrites.get(squash_text(item.text), item.text) for item in body.dropped), inserted=notes, rewrites=rewrites,
        auto_numbered={place for place, block in output.blocks.items() if block.is_auto_numbered or block.is_copy},
    )
    twins = {squash_text(line): _list_twin_places(output, copy) for copy, lines in copies.items() for line in lines} if lost else {}
    for text, place in lost:
        key = squash_text(text)
        counts = {spot: sum(key in squash_text(unit.text) for unit in units if unit.block_id == spot) for spot in twins.get(key, ())}
        own = min(counts, key=lambda spot: counts[spot]) if counts else f"{detect_lang(text)}:{place.rpartition(':')[2]}"  # 앞줄이 다른 언어일 수 있다 — 같은 짝의 제 언어 쪽을 가리킨다
        yield own if own in output.blocks else place, Finding("text_lost", text, len(key))


def _iter_copied_lines(output: _Output) -> Iterator[tuple[str, list[str]]]:
    """사본(is_copy)의 자리 → 원래 블록과 똑같은 글줄들. 한 칸에 든 두 언어를 갈라 넣은 줄은 원문마다 다르므로 여기 없다."""
    for place, block in output.blocks.items():
        if block.is_copy:
            twin = next(output.blocks[spot] for spot in _list_twin_places(output, place) if spot != place)
            lines, others = (Counter(filter(None, map(str.strip, [*map(read_plain, iter_lines(item)), *item.texts]))) for item in (block, twin))
            yield place, list((lines & others).elements())


def _list_twin_places(output: _Output, place: str) -> list[str]:
    """Word의 같은 블록을 넣은 자리들."""
    return output.places[output.blocks[place].order]


def _find_lost_objects(objects: Counter[str], body: Body, output: _Output) -> Iterator[tuple[str, Finding]]:
    """그림 · 아이콘이 원문에 모두 있는지 — objects는 Word에 놓인 수. 두 원문에 함께 넣거나 짝에서 물려받은 것은 늘린 만큼 더 있어야 한다."""
    copies: Counter[str] = Counter()
    for order, places in output.places.items():
        made = sum((_count_objects(output.blocks[place]) for place in places), Counter())
        copies.update(made - _count_objects(body.blocks[order]))  # 블록마다 본다 — 한 블록에서 잃은 것을 다른 블록의 사본이 가리지 않게
    shown = sum((count_shown_objects(item.tree) for item in output.written.values()), Counter())
    lost = (objects + copies - shown).total()
    if lost:
        yield "", Finding("image_lost", "", lost)


def _count_objects(block: Block) -> Counter[str]:
    """블록이 원문에 적는 그림 · 아이콘(count_shown_objects와 같은 셈)."""
    counts = Counter(piece.key for piece in _iter_pieces(block) if piece.kind in ("icon", "image"))
    counts[WHY_ICON_KEY] += block.is_why
    counts[""] += block.kind == "place" and block.flow is None and not block.texts
    return counts


def _iter_split_lines(body: Body, rows: Sequence[Row]) -> Iterator[tuple[str, str]]:
    """한 줄에 든 두 언어를 가른 줄 — (원래 줄, 두 글을 빈칸으로 이은 것). 가르며 빠진 글자(빗금 · 괄호)가 있는 것만."""
    for row in rows:
        if row.en is None or row.ko is None or row.en.order != row.ko.order:
            continue
        ko_lines, en_lines = ({read_plain(line).strip() for line in iter_lines(block)} for block in (row.ko, row.en))
        for line in iter_lines(body.blocks[row.ko.order]):
            parts = split_line(line)
            ko, en = ("", "") if parts is None else (read_plain(parts.ko).strip(), read_plain(parts.en).strip())  # 줄 앞의 Why 아이콘은 상자가 되며 빈칸째 빠졌다
            if parts is None or ko not in ko_lines or en not in en_lines:
                continue
            text, joined = read_plain(line).strip(), f"{ko} {en}"
            if squash_text(joined) != squash_text(text):
                yield text, joined


def _list_pair_findings(output: _Output, found: Layout) -> Iterator[tuple[str, Finding]]:
    """배치와 짝에서 사람이 볼 것 — 확신하지 못한 배치, 짝 없는 블록이나 확실하지 않은 짝이 있는 조항(D59), 두 원문에 함께 넣은 블록."""
    if not found.is_sure:
        yield "", Finding("layout_guessed", "", max(found.counts["layout.others"], min(found.counts["layout.ko_blocks"], found.counts["layout.en_blocks"])))
    if len(found.langs) == 1:
        return
    for index, count in list_open_clauses(output.rows, may_shift=found.has_sets):
        place, block = next((place, output.blocks[place]) for lang in ("ko", "en") if (place := f"{lang}:{output.ids[index]}") in output.blocks)
        yield place, Finding("pair_check", f"{format_parts(block.parts)} {read_block_plain(block)}".strip(), count)
    copied = [row.ko for row in output.rows if row.is_shared and row.ko is not None]
    if copied:
        yield "", Finding("copied_to_both", next(filter(None, map(read_block_plain, copied)), ""), len(copied))


def _list_renumbered(output: _Output) -> Iterator[tuple[str, Finding]]:
    """앱이 센 번호가 Word와 달라진 조항 — 두 언어가 같게 달라졌어도 원문마다 알린다. 하나로 합치면 그 언어를 넣지 않을 때(imports.leave_out) 남는 언어의 것까지 사라진다."""
    for lang, item in output.written.items():
        for block_id, finding in list_renumbered_clauses(_iter_side(output, lang, item.numbers), item.shown):
            yield f"{lang}:{block_id}", finding


def _list_number_notes(output: _Output) -> Iterator[Finding]:
    sides = ((lang, output.written[lang].shown) for lang in sorted(output.written, reverse=True))
    return list_number_notes((block, shown[block_id]) for lang, shown in sides for block_id, block in _iter_side(output, lang, shown))


def _iter_side(output: _Output, lang: str, picked: Container[str]) -> Iterator[tuple[str, Block]]:
    """그 원문의 블록 가운데 picked에 든 것 — (표지, 블록), 원문 차례."""
    return ((block_id, block) for block_id, row in output.iter_rows() if block_id in picked and (block := row.get(lang)) is not None)


def _list_document_findings(tree: WordTree, body: Body) -> Iterator[Finding]:
    """블록에 붙지 않는 알림 — 앱이 다시 만들거나 방언에 없는 것(D68)."""
    counts = tree.counts
    toc, heads = ([item.text for item in body.dropped if item.code == code] for code in ("toc_dropped", "head_line_dropped"))
    margins = [text for part in (*tree.headers, *tree.footers) for node in part if (text := read_node_text(node))]
    formats = {"underline": counts.underline_runs, "color": counts.color_runs, "page break": counts.page_breaks}
    for code, text, count in (
        ("head_line_dropped", " · ".join(heads), len(heads)),
        ("toc_dropped", next(iter(toc), ""), len(toc)),
        ("header_footer_dropped", next(iter(margins), ""), len(margins)),
        ("comments_dropped", "", counts.comments),
        ("hidden_dropped", next(_iter_hidden([*tree.body, Table((), tree.hidden_rows, "")]), ""), counts.hidden_chars),
        ("hidden_object_dropped", "", counts.hidden_objects),
        ("format_dropped", " · ".join(f"{name} {number}" for name, number in formats.items() if number), sum(formats.values())),
        ("tracked_accepted", "", tree.revisions.get_total()),
    ):
        if count:
            yield Finding(code, text, count)


def _iter_hidden(nodes: Sequence[Node]) -> Iterator[str]:
    for node in nodes:
        if isinstance(node, Paragraph):
            yield from (run.text for run in node.runs if isinstance(run, Run) and run.hidden and run.text.strip())
        else:
            for row in node.rows:
                for cell in row.cells:
                    yield from _iter_hidden(cell.nodes)


# --- 그림 · 수 ---


def _iter_pieces(block: Block) -> Iterator[Piece]:
    yield from block.pieces
    if block.image is not None:
        yield block.image
    for caption in block.captions:
        yield from caption
    if block.table is not None:
        for row in block.table.rows:
            for cell in row:
                for line in cell.lines:
                    yield from line


def _collect_media(tree: WordTree, reader: InlineReader, items: Sequence[tuple[str, Block]]) -> tuple[tuple[DraftImage, ...], tuple[DraftIcon, ...]]:
    """쓰인 그림과 모르는 아이콘 — 아이콘의 그림 바이트도 그림 목록에 있다(사람이 보고 고른다)."""
    places: dict[str, dict[str, None]] = {}
    widths: dict[str, int] = {}
    uses: Counter[str] = Counter()
    for block_id, block in items:
        for piece in _iter_pieces(block):
            if piece.key and piece.kind in ("image", "icon"):
                places.setdefault(piece.key, {}).setdefault(block_id)
                widths[piece.key] = max(widths.get(piece.key, 0), piece.width)
                uses[piece.key] += piece.kind == "icon" and not block.is_copy
    images: list[DraftImage] = []
    icons: list[DraftIcon] = []
    for sha256, asset_id in reader.asset_ids.items():
        icon_key = reader.icon_keys[sha256]
        block_ids = tuple({**places.get(asset_id, {}), **places.get(icon_key, {})})
        if not block_ids:
            continue
        image = next(image for image in tree.images if image.sha256 == sha256)
        images.append(DraftImage(asset_id, sha256, image.kind, round(widths.get(asset_id, 0) / EMU_PER_MM, 1), block_ids, image.data))
        if uses[icon_key]:
            icons.append(DraftIcon(sha256, icon_key, uses[icon_key]))
    return tuple(images), tuple(icons)


def _build_counts(
    tree: WordTree, body: Body, found: Layout, output: _Output, findings: Sequence[tuple[str, Finding]], images: Sequence[DraftImage], icons: Sequence[DraftIcon]
) -> tuple[tuple[str, int], ...]:
    """글 없는 수 — 실문서가 밖으로 나가지 못하니 규칙을 맞출 재료가 이것뿐이다(D64 "수만 복사")."""
    counts: Counter[str] = Counter(found.counts)
    if len(output.written) > 1:
        for row in output.rows:
            counts["pair.shared" if row.is_shared else "pair.only_ko" if row.en is None else "pair.only_en" if row.ko is None else "pair.matched"] += 1
            counts["pair.weak"] += row.is_weak
            counts["pair.both_sets"] += any(block is not None and block.is_copy for block in (row.en, row.ko)) and not row.is_shared
    for block in body.blocks:
        counts[f"block.{'item' if block.marker and not block.parts else block.kind}"] += 1  # 단계로 쓴 깊은 조항도 조항이다
        counts[f"lang.{block.lang or 'none'}"] += 1
        if block.flow is not None:  # 도형 흐름도 초안 — 짐작 · 못 이음 수는 글 없이 규칙을 맞출 재료다
            for name, number in zip(("box", "arrow", "guessed", "loose"), block.flow_stats, strict=True):
                counts[f"flow.{name}"] += number
    for kind, number in body.table_kinds.items():
        counts[f"table.{kind}"] += number
    for _, finding in findings:
        counts[f"report.{finding.code}"] += 1
    for image in images:
        counts[f"image.{image.kind}"] += 1
    counts["icon.unknown"] = len(icons)
    counts["chars.word"] = sum(len(squash_text(text)) for text in tree.raw_texts)
    counts["chars.source"] = sum(len(item.source) for item in output.written.values())
    counts["chars.lost"] = sum(finding.count for _, finding in findings if finding.code == "text_lost")
    return tuple(sorted(counts.items()))
