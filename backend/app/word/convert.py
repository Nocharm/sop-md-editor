"""바꾸기 — Word 하나를 방언 원문 초안으로. 격리 자식이 부르는 함수는 convert_word 하나다(5단계 W2 · W3).

차례: 나무 읽기 → 머리 칸 → 블록 → 언어 배치와 번역 짝 → 언어마다 원문 쓰기와 되읽기 → 누락 대조(두 원문을 합쳐 한 번) → 보고.
같은 입력이면 같은 초안이다 — 블록 표지를 뽑는 함수만 밖에서 넣는다. 번역 짝은 두 원문에서 같은 표지를 쓰므로, 안에서 자리를 말할 때는 "언어:표지"로 적는다.
"""

from collections import Counter, defaultdict
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace

from app.dialect import new_block_id
from app.word.audit import build_report, count_shown_objects, find_lost, list_units, list_word_texts, merge_units, rewrite_split_lines
from app.word.bilingual import split_line
from app.word.blocks import WHY_ICON_KEY, Block, Body, Dropped, build_blocks, nest_between_items
from app.word.clauses import format_parts, is_sentence
from app.word.draft import DraftField, DraftIcon, DraftImage, DraftSource, ImportDraft
from app.word.languages import COLUMNS, INTERLEAVED, SETS_EN_KO, SETS_KO_EN, Layout, split_languages
from app.word.markdown import Written, write_source
from app.word.meta import MAX_TITLE_LINE_CHARS, TITLE_JOINER, list_head_texts, read_head
from app.word.pairing import Row, iter_lines, list_open_clauses, read_block_plain
from app.word.reader import read_word
from app.word.text import Finding, InlineReader, Piece, detect_lang, make_pieces, read_node_text, read_plain, squash_text
from app.word.types import TOO_DEEP, TOO_LARGE, Node, Paragraph, Run, WordLimits, WordRejected, WordTree

EMU_PER_MM = 36_000
MAX_SAMPLES = 5  # 번호 모양을 바꾼 곳의 보기로 싣는 수
_TITLE_KINDS = ("heading", "para")


def convert_word(
    data: bytes,
    limits: WordLimits | None = None,
    *,
    file_name: str = "",
    layout: str | None = None,
    icons: Mapping[str, str] | None = None,
    make_id: Callable[[], str] = new_block_id,
) -> ImportDraft:
    """docx 바이트 → 초안. 받지 않는 파일은 WordRejected. layout은 사람이 고른 언어 배치(languages.LAYOUTS, 없으면 글로 정한다), icons는 아는 아이콘(sha256 → 사전 열쇠)."""
    limits = limits or WordLimits()
    tree = read_word(data, limits)
    try:
        return build_draft(tree, limits, file_name=file_name, layout=layout, icons=icons or {}, make_id=make_id)
    except RecursionError as error:
        raise WordRejected(TOO_DEEP, "recursion") from error


@dataclass(frozen=True)
class _Output:
    """쓴 원문들과 그 재료 — 자리(place)는 "언어:표지"다."""

    ids: list[str]  # 행마다의 블록 표지 — 번역 짝은 하나를 같이 쓴다
    rows: list[Row]
    blocks: dict[str, Block]  # 자리 → 그 원문에 쓴 블록
    written: dict[str, Written]  # 언어 → 원문

    def iter_rows(self) -> Iterator[tuple[str, Row]]:
        return zip(self.ids, self.rows, strict=True)


def build_draft(
    tree: WordTree, limits: WordLimits, *, file_name: str, layout: str | None, icons: Mapping[str, str], make_id: Callable[[], str]
) -> ImportDraft:
    reader = InlineReader(tree, icons)
    head = read_head(tree, file_name)
    body, found, rows = _read_rows(tree, reader, head, layout)
    head, rows = _take_second_title(head, body, found, rows)
    meta = _split_head(head, found.langs)
    output = _write_sources(rows, _draw_ids(len(rows), make_id), meta, found.langs, limits)
    objects, notes = reader.count_objects(tree.body)
    findings = [
        *_list_block_findings(output, found), *_find_lost_texts(tree, reader, body, output, notes), *_find_lost_objects(objects, body, output), *_list_pair_findings(output, found),
        *(("", finding) for finding in [*body.findings, *_list_document_findings(tree, body)]),
    ]
    # 문서 차례 — 문서 전체의 것은 맨 뒤, 틀리면 나머지가 모두 틀리는 배치는 맨 앞
    order = {block_id: index for index, block_id in enumerate(output.ids)}
    findings.sort(key=lambda item: -1 if item[1].code == "layout_guessed" else order.get(item[0].rpartition(":")[2], len(order)))
    images, unknown_icons = _collect_media(tree, reader, [(block_id, block) for block_id, row in output.iter_rows() for block in row.list_own_blocks()])
    return ImportDraft(
        layout=found.name, layout_origin="read" if layout is None else "pinned", sources=tuple(DraftSource(lang, item.source) for lang, item in output.written.items()),
        meta=meta, report=build_report(findings), images=images, icons=unknown_icons, counts=_build_counts(tree, body, found, output, findings, images, unknown_icons),
    )


def _read_rows(tree: WordTree, reader: InlineReader, head: Sequence[DraftField], layout: str | None) -> tuple[Body, Layout, list[Row]]:
    """본문을 읽어 배치를 정하고 번역 짝의 행으로 — 국문 | 영문 표가 본문이 아니라 표 하나(용어집)인 문서면 그 표를 풀지 않고 다시 읽는다."""
    is_wi = any(field.name == "type" and field.value == "WI" for field in head)
    head_texts = list_head_texts(head)
    body = build_blocks(tree, reader, is_wi=is_wi, head_texts=head_texts, opens_columns=True if layout == COLUMNS else None)
    found, rows = split_languages(body.blocks, pinned=layout, has_halves=tree.has_language_halves)
    if body.table_kinds["columns"] and found.name not in (INTERLEAVED, COLUMNS):
        body = build_blocks(tree, reader, is_wi=is_wi, head_texts=head_texts, opens_columns=False)
        found, rows = split_languages(body.blocks, pinned=layout, has_halves=tree.has_language_halves)
    return body, found, rows


def _take_second_title(head: tuple[DraftField, ...], body: Body, found: Layout, rows: list[Row]) -> tuple[tuple[DraftField, ...], list[Row]]:
    """앞뒤로 두 세트인 문서에서 둘째 세트 앞의 제목 줄 — 첫 세트의 제목 줄은 이미 머리 칸으로 갔으니, 짝 없이 남은 이 줄도 제 언어의 제목으로 옮긴다."""
    if found.name not in (SETS_KO_EN, SETS_EN_KO):
        return head, rows
    lang = "en" if found.name == SETS_KO_EN else "ko"
    index = next((index for index, row in enumerate(rows) if not row.is_shared and row.get(lang) is not None), 0)  # 둘째 세트의 첫 블록
    block = rows[index].get(lang) if rows else None
    if block is None or not rows[index].is_open or block.kind not in _TITLE_KINDS or block.parts or block.marker:
        return head, rows
    fields = {field.name: field for field in head}
    title, doc_no, text = fields["title"], fields["doc_no"].value, read_block_plain(block)
    second = text.removeprefix(doc_no).strip(" -:·–—")
    if second not in (title.value, *title.value.split(TITLE_JOINER)):
        has_title_line = title.origin in ("title", "line") or bool(doc_no) and text.startswith(doc_no)  # 표지 표 · 파일 이름에서 읽은 제목이면 이 줄이 제목인지 모른다
        is_title = detect_lang(second) == lang and len(text) <= MAX_TITLE_LINE_CHARS and not is_sentence(text)
        if not (has_title_line and is_title and detect_lang(title.value) not in (lang, "") and split_line(make_pieces(title.value)) is None):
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


def _write_sources(rows: list[Row], ids: list[str], meta: Sequence[DraftField], langs: Sequence[str], limits: WordLimits) -> _Output:
    blocks: dict[str, Block] = {}
    written: dict[str, Written] = {}
    for lang in langs:
        items = [(block_id, block) for block_id, row in zip(ids, rows, strict=True) if (block := row.get(lang)) is not None]
        nest_between_items([block for _, block in items])
        written[lang] = write_source({field.name: field.value for field in meta if field.lang == lang}, items, lang)
        if len(written[lang].source) > limits.max_source_chars:
            raise WordRejected(TOO_LARGE, "source", limits.max_source_chars)
        blocks.update((f"{lang}:{block_id}", block) for block_id, block in items)
    return _Output(ids, rows, blocks, written)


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
    """누락 대조 — 두 원문을 합친 글에 Word의 글이 모두 있는지. notes는 본문의 각주 글."""
    shared = {block_id for block_id, row in output.iter_rows() if row.is_shared}
    units = merge_units({lang: list_units(item.tree) for lang, item in output.written.items()}, {place: block.order for place, block in output.blocks.items()}, shared)
    texts = [*list_word_texts(tree, reader), *(item.number for item in body.dropped if item.number)]
    rewrites = rewrite_split_lines(texts, dict(_iter_split_lines(body, output.rows))) if len(output.written) > 1 else {}
    lost = find_lost(
        texts, units, dropped=(rewrites.get(squash_text(item.text), item.text) for item in body.dropped), inserted=notes, rewrites=rewrites,
        auto_numbered={place for place, block in output.blocks.items() if block.is_auto_numbered},
    )
    for text, place in lost:
        own = f"{detect_lang(text)}:{place.rpartition(':')[2]}"  # 앞줄이 다른 언어일 수 있다 — 같은 짝의 제 언어 쪽을 가리킨다
        yield own if own in output.blocks else place, Finding("text_lost", text, len(squash_text(text)))


def _find_lost_objects(objects: Counter[str], body: Body, output: _Output) -> Iterator[tuple[str, Finding]]:
    """그림 · 아이콘이 원문에 모두 있는지 — objects는 Word에 놓인 수. 두 원문에 함께 넣거나 짝에서 물려받은 것은 늘린 만큼 더 있어야 한다."""
    made: dict[int, Counter[str]] = defaultdict(Counter)  # Word의 블록(차례) → 두 원문에 적으려던 수
    for block in output.blocks.values():
        made[block.order].update(_count_objects(block))
    copies: Counter[str] = Counter()
    for order, counts in made.items():
        copies.update(counts - _count_objects(body.blocks[order]))  # 블록마다 본다 — 한 블록에서 잃은 것을 다른 블록의 사본이 가리지 않게
    shown = sum((count_shown_objects(item.tree) for item in output.written.values()), Counter())
    lost = (objects + copies - shown).total()
    if lost:
        yield "", Finding("image_lost", "", lost)


def _count_objects(block: Block) -> Counter[str]:
    """블록이 원문에 적는 그림 · 아이콘(count_shown_objects와 같은 셈)."""
    counts = Counter(piece.key for piece in _iter_pieces(block) if piece.kind in ("icon", "image"))
    counts[WHY_ICON_KEY] += block.is_why
    counts[""] += block.kind == "place" and not block.texts
    return counts


def _iter_split_lines(body: Body, rows: Sequence[Row]) -> Iterator[tuple[str, str]]:
    """한 줄에 든 두 언어를 가른 줄 — (원래 줄, 두 글을 빈칸으로 이은 것). 가르며 빠진 글자(빗금 · 괄호)가 있는 것만."""
    for row in rows:
        if row.en is None or row.ko is None or row.en.order != row.ko.order:
            continue
        ko_lines, en_lines = (set(map(read_plain, iter_lines(block))) for block in (row.ko, row.en))
        for line in iter_lines(body.blocks[row.ko.order]):
            parts = split_line(line)
            if parts is None or read_plain(parts.ko) not in ko_lines or read_plain(parts.en) not in en_lines:
                continue
            text, joined = read_plain(line).strip(), f"{read_plain(parts.ko)} {read_plain(parts.en)}"
            if squash_text(joined) != squash_text(text):
                yield text, joined


def _list_pair_findings(output: _Output, found: Layout) -> Iterator[tuple[str, Finding]]:
    """배치와 짝에서 사람이 볼 것 — 확신하지 못한 배치, 짝 없는 블록이나 확실하지 않은 짝이 있는 조항(D59), 두 원문에 함께 넣은 블록."""
    if not found.is_sure:
        yield "", Finding("layout_guessed", "", max(found.counts["layout.others"], min(found.counts["layout.ko_blocks"], found.counts["layout.en_blocks"])))
    if len(found.langs) == 1:
        return
    for index, count in list_open_clauses(output.rows):
        place, block = next((place, output.blocks[place]) for lang in ("ko", "en") if (place := f"{lang}:{output.ids[index]}") in output.blocks)
        yield place, Finding("pair_check", f"{format_parts(block.parts)} {read_block_plain(block)}".strip(), count)
    copied = [row.ko for row in output.rows if row.is_shared and row.ko is not None]
    if copied:
        yield "", Finding("copied_to_both", next(filter(None, map(read_block_plain, copied)), ""), len(copied))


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
        ("hidden_dropped", next(_iter_hidden(tree.body), ""), counts.hidden_chars),
        ("format_dropped", " · ".join(f"{name} {number}" for name, number in formats.items() if number), sum(formats.values())),
        ("tracked_accepted", "", tree.revisions.get_total()),
        ("number_restyled", " · ".join(list(dict.fromkeys(body.restyled))[:MAX_SAMPLES]), len(body.restyled)),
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
                uses[piece.key] += piece.kind == "icon"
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
    for block in body.blocks:
        counts[f"block.{'item' if block.marker else block.kind}"] += 1
        counts[f"lang.{block.lang or 'none'}"] += 1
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
