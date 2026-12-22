"""바꾸기 — Word 하나를 방언 원문 초안으로. 격리 자식이 부르는 함수는 convert_word 하나다(5단계 W2).

차례: 나무 읽기 → 머리 칸 → 블록 → (언어 가르기 — W3) → 원문 쓰기와 되읽기 → 누락 대조 → 보고.
같은 입력이면 같은 초안이다 — 블록 표지를 뽑는 함수만 밖에서 넣는다.
"""

from collections import Counter
from collections.abc import Callable, Iterator, Mapping, Sequence

from app.dialect import new_block_id
from app.word.audit import build_report, count_shown_objects, find_lost, list_units, list_word_texts
from app.word.blocks import Block, Body, build_blocks, nest_between_items
from app.word.draft import DraftIcon, DraftImage, DraftSource, ImportDraft
from app.word.markdown import write_source
from app.word.meta import list_head_texts, read_head
from app.word.reader import read_word
from app.word.text import Finding, InlineReader, Piece, read_node_text, squash_text
from app.word.types import TOO_DEEP, TOO_LARGE, Node, Paragraph, Run, WordLimits, WordRejected, WordTree

EMU_PER_MM = 36_000
MAX_SAMPLES = 5  # 번호 모양을 바꾼 곳의 보기로 싣는 수


def convert_word(
    data: bytes,
    limits: WordLimits | None = None,
    *,
    file_name: str = "",
    lang: str | None = None,
    icons: Mapping[str, str] | None = None,
    make_id: Callable[[], str] = new_block_id,
) -> ImportDraft:
    """docx 바이트 → 초안. 받지 않는 파일은 WordRejected. lang은 사람이 고른 언어(ko · en, 없으면 글로 정한다), icons는 아는 아이콘(sha256 → 사전 열쇠)."""
    limits = limits or WordLimits()
    tree = read_word(data, limits)
    try:
        return build_draft(tree, limits, file_name=file_name, lang=lang, icons=icons or {}, make_id=make_id)
    except RecursionError as error:
        raise WordRejected(TOO_DEEP, "recursion") from error


def build_draft(tree: WordTree, limits: WordLimits, *, file_name: str, lang: str | None, icons: Mapping[str, str], make_id: Callable[[], str]) -> ImportDraft:
    reader = InlineReader(tree, icons)
    head = read_head(tree, file_name)
    meta = {field.name: field.value for field in head}
    body = build_blocks(tree, reader, is_wi=meta["type"] == "WI", head_texts=list_head_texts(head))
    chosen = lang or _pick_lang(body.blocks)
    # W3은 여기서 body.blocks를 언어마다의 줄기로 가르고, 원문 쓰기를 줄기마다 돌린다(짝 블록은 같은 표지). 아래 대조의 재료는 문서에 한 벌이라 두 원문을 합쳐 견준다
    nest_between_items(body.blocks)
    items = list(zip(_draw_ids(len(body.blocks), make_id), body.blocks, strict=True))
    written = write_source(meta, items, chosen)
    if len(written.source) > limits.max_source_chars:
        raise WordRejected(TOO_LARGE, "source", limits.max_source_chars)
    objects, notes = reader.count_objects(tree.body)
    texts = [*list_word_texts(tree, reader), *(item.number for item in body.dropped if item.number)]
    lost = find_lost(
        texts, list_units(written.tree), dropped=(item.text for item in body.dropped), inserted=notes,
        auto_numbered={block_id for block_id, block in items if block.is_auto_numbered},
    )
    lost_objects = (objects - count_shown_objects(written.tree)).total()
    findings = [
        *((block_id, finding) for block_id, block in items for finding in block.findings), *written.findings,
        *((block_id, Finding("text_lost", text, len(squash_text(text)))) for text, block_id in lost), *(("", finding) for finding in body.findings),
        *([("", Finding("image_lost", "", lost_objects))] if lost_objects else []), *(("", finding) for finding in _list_document_findings(tree, body)),
    ]
    images, unknown_icons = _collect_media(tree, reader, items)
    layout = f"{chosen}_only"
    return ImportDraft(
        layout=layout, sources=(DraftSource(chosen, written.source),), meta=head, report=build_report(findings), images=images, icons=unknown_icons,
        counts=_build_counts(tree, body, written.source, findings, images, unknown_icons),
    )


def _pick_lang(blocks: Sequence[Block]) -> str:
    langs = Counter(block.lang for block in blocks if block.lang)
    return "en" if langs["en"] > langs["ko"] else "ko"


def _draw_ids(count: int, make_id: Callable[[], str]) -> list[str]:
    ids: dict[str, None] = {}
    while len(ids) < count:
        ids.setdefault(make_id())
    return list(ids)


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
    tree: WordTree, body: Body, source: str, findings: Sequence[tuple[str, Finding]], images: Sequence[DraftImage], icons: Sequence[DraftIcon]
) -> tuple[tuple[str, int], ...]:
    """글 없는 수 — 실문서가 밖으로 나가지 못하니 규칙을 맞출 재료가 이것뿐이다(D64 "수만 복사")."""
    counts: Counter[str] = Counter()
    for block in body.blocks:
        counts[f"block.{'item' if block.marker else block.kind}"] += 1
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
    counts["chars.source"] = len(source)
    counts["chars.lost"] = sum(finding.count for _, finding in findings if finding.code == "text_lost")
    return tuple(sorted(counts.items()))
