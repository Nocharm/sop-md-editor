"""들여오기 서비스 — 읽어 두기 · 배치 바꿔 다시 읽기 · 아이콘과 그림 고르기 · 문서 만들기 · 대조 끝(확정) · 원래 Word 받기와 지우기(D61 · D62 · D65 · D66).

읽은 초안(원문 · 보고)은 행에 그대로 두고 고름만 따로 적는다 — 보일 때와 만들 때 compose가 같은 방법으로 얹는다. 만들기 전에는 올린 사람만 보고, 쓰기는 늘 행을 잠근 뒤
아직 만들지 않았는지 다시 본다(읽는 데 1분이 걸려 그 사이 만들어졌을 수 있다).
"""

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import asdict, dataclass, replace
from pathlib import PurePath
from typing import Any

from fastapi import UploadFile
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.clock import now
from app.dialect import ICON_KEY_PATTERN, ParsedDocument, apply_edits, build_doc_tree, ensure_block_ids, parse_document, set_front_matter_value
from app.dialect.numbers import StepNumbers
from app.documents.models import Document, Lang, Revision
from app.documents.service import add_document, load_document, load_new_document_refs, load_revision, lock_revision, record_event
from app.errors import raise_rule
from app.imports.access import list_import_actions
from app.imports.compose import Composed, Draft, Picture, compose_import
from app.imports.current import check_seen_versions, load_current_import, load_situation, lock_imports
from app.imports.models import FILES_GONE, WordImport, WordImportImage
from app.imports.reading import CheckedImage, check_images, read_word, take_turn
from app.imports.report import locate_report
from app.media.assets import add_asset, clean_filename, draw_asset_id
from app.media.icons import add_icon, load_icon, load_icon_files, set_icon_alias
from app.media.images import MAX_ASSET_BYTES, MAX_ICON_BYTES, ensure_printable_image, sniff_image
from app.media.models import Icon
from app.pdf.build import FILE_EXTENSIONS
from app.pdf.service import find_media
from app.sysadmin import is_sysadmin
from app.templates.models import TemplateRuleSet
from app.templates.rules import parse_rules
from app.templates.service import get_active_rule_set, get_rule_set, list_kinds
from app.text_input import MAX_SOURCE_CHARS
from app.word.audit import MUST
from app.word.blocks import WHY_ICON_KEY
from app.word.draft import ImportDraft
from app.word.types import MAX_FILE_BYTES

DEFAULT_FILE_NAME = "document.docx"
HEAD_NAMES = ("doc_no", "title", "type", "rev", "dept")
ICON_WIDTH_MM = 10.0  # 아이콘을 보통 그림으로 둘 때 찍을 폭 — 아이콘은 두 변이 1 cm 미만인 그림이고(D62) 초안은 아이콘의 폭을 넘겨주지 않는다
_COUNT_NAME_RE = re.compile(r"[a-z][a-z0-9_.]{0,63}")  # "수만 복사"에 실리는 이름 — 이 꼴 밖의 이름은 글일 수 있어 버린다


# --- 읽기 ---


async def read_upload(session: AsyncSession, *, actor: str, file: UploadFile, revision_id: int | None = None) -> WordImport:
    """올린 Word를 읽어 둔다 — 차례가 오기 전에는 파일을 메모리에 올리지 않는다. revision_id가 있으면 그 판에 다시 들여올 읽기다(app/imports/reimport.py)."""
    if file.size is not None and file.size > MAX_FILE_BYTES:
        raise_rule(422, "import_too_large", reason="file", max=MAX_FILE_BYTES // (1024 * 1024))
    async with take_turn():
        data = await file.read(MAX_FILE_BYTES + 1)
        file_name = clean_filename(file.filename or "", DEFAULT_FILE_NAME)
        icons, steps = await load_icon_files(session), await _load_step_numbers(session, revision_id)
        await session.commit()  # 읽는 동안(1분까지) DB 연결을 쥐지 않는다
        columns, images = await _check_draft(
            await read_word(data, file_name=file_name, layout=None, icons=icons.keys, steps=steps), aliases=icons.aliases, stored=frozenset()
        )
        row = WordImport(
            file_name=file_name, sha256=hashlib.sha256(data).hexdigest(), size=len(data), data=data, state="read", choices={}, created_by=actor,
            revision_id=revision_id, **columns,
        )  # fmt: skip
        session.add(row)
        await session.flush()
        await _store_images(session, row.id, images)
        await session.commit()
    return row


async def change_layout(session: AsyncSession, *, import_id: int, actor: str, layout: str) -> WordImport:
    """사람이 고른 배치로 다시 읽는다 — 고른 아이콘 · 올린 PNG · 포기한 그림은 파일이 같으니 그대로 남는다."""
    await _load_draft_row(session, import_id, actor)
    await session.commit()  # 줄 서고 읽는 동안 DB 연결을 쥐지 않는다
    async with take_turn():
        query = select(WordImport.data, WordImport.file_name, WordImport.choices, WordImport.revision_id).where(WordImport.id == import_id)
        found = (await session.execute(query)).tuples().one_or_none()
        if found is None or found[0] is None:  # 줄 서 있는 동안 버렸다
            raise_rule(404, "import_not_found")
        icons = await load_icon_files(session)
        # 사람이 이미 고른 아이콘은 그 사이 사전에 들어왔어도 아는 것으로 주지 않는다 — 고른 것(빼기 등)이 묻히지 않게
        known = {sha256: key for sha256, key in icons.keys.items() if sha256 not in found[2]}
        stored = frozenset(await session.scalars(select(WordImportImage.asset_id).where(WordImportImage.import_id == import_id)))
        steps = await _load_step_numbers(session, found[3])
        await session.commit()
        columns, images = await _check_draft(
            await read_word(found[0], file_name=found[1], layout=layout, icons=known, steps=steps), aliases=icons.aliases, stored=stored
        )
        row = await lock_draft_row(session, import_id, actor)
        for name, value in columns.items():
            setattr(row, name, value)
        await _store_images(session, import_id, images)
        await session.commit()
    return row


async def _load_step_numbers(session: AsyncSession, revision_id: int | None) -> dict[str, StepNumbers]:
    """문서 종류 → 번호 목록의 번호 — 읽는 쪽이 Word와 달라질 번호를 알리는 데 쓴다. 새 문서의 종류는 읽어 봐야 알아 모두 주고, 다시 들여올 읽기는 무엇으로 읽히든 그 문서가 쓸
    규칙이다."""
    kinds = [kind for kind, _ in await list_kinds(session)]
    if revision_id is None:
        rule_sets = {kind: await get_active_rule_set(session, kind) for kind in kinds}
    else:
        revision = await load_revision(session, revision_id)
        rule_sets = dict.fromkeys(kinds, await load_target_rule_set(session, revision, (await load_document(session, revision.document_id)).kind))
    return {kind: parse_rules(row.rules).numbering_steps for kind, row in rule_sets.items() if row is not None}


async def load_target_rule_set(session: AsyncSession, revision: Revision, kind: str) -> TemplateRuleSet:
    """그 판에 다시 들여온 글이 쓸 규칙 — 발행된 판이면 새 판이 생기니 지금 활성 묶음이다."""
    rule_set = await get_active_rule_set(session, kind) if revision.state == "published" else await get_rule_set(session, revision.rule_set_id)
    if rule_set is None:
        raise_rule(422, "kind_unknown", kind=kind)
    return rule_set


async def _check_draft(draft: ImportDraft, *, aliases: Mapping[str, str], stored: AbstractSet[str]) -> tuple[dict[str, Any], list[CheckedImage]]:
    """초안 → (행의 칸, 아직 담지 않은 그림). aliases는 사람이 전에 이어 둔 파일, stored는 이미 담은 그림.

    그림 검사는 행을 잠그기 전에 한다 — 수십 장이면 몇 초가 걸린다. 초안은 여기서 놓아야 그림을 담는 대로 메모리가 빈다.
    """
    columns = {
        "layout": draft.layout,
        "is_layout_pinned": draft.layout_origin == "pinned",
        "meta": [asdict(field) for field in draft.meta],
        "sources": {source.lang: source.text for source in draft.sources},
        "report": [asdict(item) for item in draft.report],
        "images": [{"asset_id": image.asset_id, "sha256": image.sha256, "kind": image.kind, "width_mm": image.width_mm} for image in draft.images],
        # 이어 둔 것은 읽을 때의 것을 적어 둔다 — 화면을 연 뒤에 남이 이은 것이 본 적 없이 문서에 들어가지 않게
        "icons": [{**asdict(icon), "alias_key": aliases.get(icon.sha256)} for icon in draft.icons],
        "counts": {name: number for name, number in draft.counts if _COUNT_NAME_RE.fullmatch(name)},
        "marks": {source.lang: dict(source.marks) for source in draft.sources},
    }
    return columns, await check_images(image for image in draft.images if image.asset_id not in stored)


async def _store_images(session: AsyncSession, import_id: int, images: list[CheckedImage]) -> None:
    """그림을 하나씩 넣고 놓는다(images는 비운다) — 모두 200 MiB까지라 한꺼번에 드라이버에 넘기면 메모리에 몇 벌이 생긴다."""
    while images:
        image = images.pop()
        row = WordImportImage(
            import_id=import_id, asset_id=image.asset_id, media_type=image.media_type, data=image.data, size=len(image.data), is_given_up=image.is_given_up
        )
        session.add(row)
        await session.flush()
        session.expunge(row)


# --- 행 읽기 · 잠그기 ---


async def load_import(session: AsyncSession, import_id: int, login_id: str) -> WordImport:
    """만들기 전에는 올린 사람만 — 남이면 있는지도 알 수 없게 404. 만든 뒤에는 그 판처럼 누구나(D10)."""
    return _require_visible(await session.get(WordImport, import_id), login_id)


async def _load_draft_row(session: AsyncSession, import_id: int, login_id: str) -> WordImport:
    return _require_unused(await load_import(session, import_id, login_id))


async def lock_draft_row(session: AsyncSession, import_id: int, login_id: str) -> WordImport:
    """만들기 전의 쓰기는 모두 이것부터 — 잠근 채 다시 읽는다(PG FOR UPDATE, sqlite는 만들기의 조건부 UPDATE가 지킨다)."""
    return _require_unused(await lock_import(session, import_id, login_id))


async def lock_import(session: AsyncSession, import_id: int, login_id: str) -> WordImport:
    """줄을 잠근 채 다시 읽는다 — 이미 만든 것이면 판을 먼저 잠그고 부른다(잠그는 차례는 판 → 들여오기)."""
    return _require_visible(await session.get(WordImport, import_id, with_for_update=True, populate_existing=True), login_id)


def _require_visible(row: WordImport | None, login_id: str) -> WordImport:
    if row is None or (row.state == "read" and row.created_by != login_id):
        raise_rule(404, "import_not_found")
    return row


def _require_unused(row: WordImport) -> WordImport:
    if row.state != "read":
        raise_rule(409, "import_used")
    return row


class DraftGone(Exception):
    """행을 읽은 뒤에 그 들여오기가 문서가 됐거나 버려져 그림이 없다 — 행을 잠그지 않고 보는 쪽에서만 난다."""


async def load_open_draft(session: AsyncSession, row: WordImport) -> Draft | None:
    """잠그지 않고 볼 때 — 이미 문서가 됐으면 None. 행을 읽은 바로 뒤에 그렇게 됐으면 row도 지금 것으로 바꿔, 화면이 오류 대신 지금 상태를 받게 한다."""
    if row.state != "read":
        return None
    try:
        return await load_draft(session, row)
    except DraftGone:
        if await session.get(WordImport, row.id, populate_existing=True) is None:
            raise_rule(404, "import_not_found")
        if row.state == "read":  # 만들지도 버리지도 않았는데 그림이 없다 — 우리 잘못이라 그대로 올린다
            raise
        return None


async def load_draft(session: AsyncSession, row: WordImport) -> Draft:
    """원문을 만드는 데 드는 것 — 그림은 바이트 없이. 다른 배치에서만 쓰던 그림의 행은 남아 있어도 뺀다."""
    query = select(WordImportImage.asset_id, WordImportImage.media_type, WordImportImage.size, WordImportImage.is_given_up)
    states = {asset_id: rest for asset_id, *rest in (await session.execute(query.where(WordImportImage.import_id == row.id))).tuples()}
    if any(image["asset_id"] not in states for image in row.images):
        raise DraftGone
    pictures = {
        image["asset_id"]: Picture(image["asset_id"], image["sha256"], image["kind"], image["width_mm"], *states[image["asset_id"]]) for image in row.images
    }
    return Draft(sources=row.sources or {}, report=row.report, pictures=pictures, icons=row.icons, choices=row.choices)


async def compose_draft(session: AsyncSession, draft: Draft, **names: Mapping[str, str]) -> Composed:
    """names는 만들 때의 새 자산 id(compose_import의 asset_names · icon_asset_names). 긴 원문의 해석이 다른 요청을 막지 않게 스레드에서."""
    files = await load_icon_files(session)
    return await run_in_threadpool(compose_import, draft, known=files.keys, ends=files.ends, **names)


# --- 고르기 ---


async def set_icon_choices(session: AsyncSession, *, import_id: int, actor: str, choices: Mapping[str, Mapping[str, str]]) -> WordImport:
    """보낸 것만 바꾼다 — 원문은 고치지 않고 고름만 적는다. 새 열쇠는 사전에도, 이 들여오기의 다른 아이콘에도 없어야 한다."""
    row = await lock_draft_row(session, import_id, actor)
    icons = {icon["sha256"]: icon for icon in row.icons}
    merged = {**row.choices, **choices}
    for sha256, choice in choices.items():
        if sha256 not in icons:
            raise_rule(404, "icon_not_found")
        if choice["action"] == "link":
            await load_icon(session, choice["key"])
        elif choice["action"] == "new":
            others = [icon["key"] for icon in row.icons if icon["sha256"] != sha256]
            others += [other["key"] for file, other in merged.items() if file != sha256 and other["action"] == "new"]
            await _check_new_key(session, choice["key"], others)
            await _check_icon_size(session, row, sha256)
    row.choices = {file: dict(choice) for file, choice in merged.items()}
    await session.commit()
    return row


async def _check_new_key(session: AsyncSession, key: str, others: Sequence[str]) -> None:
    if re.fullmatch(ICON_KEY_PATTERN, key) is None:
        raise_rule(422, "icon_key_invalid")
    if key in others or await session.get(Icon, key) is not None:
        raise_rule(409, "icon_exists")


async def _check_icon_size(session: AsyncSession, row: WordImport, sha256: str) -> None:
    picture = next(picture for picture in (await load_draft(session, row)).pictures.values() if picture.file_sha256 == sha256)
    if picture.media_type is not None and picture.size > MAX_ICON_BYTES:
        raise_rule(413, "file_too_large", max_bytes=MAX_ICON_BYTES)


async def put_image(session: AsyncSession, *, import_id: int, actor: str, asset_id: str, data: bytes) -> WordImport:
    """브라우저가 바꾼 PNG — 올린 그림과 같은 검사를 지나야 한다."""
    await _load_picture_row(session, await _load_draft_row(session, import_id, actor), asset_id)
    if len(data) > MAX_ASSET_BYTES:
        raise_rule(413, "file_too_large", max_bytes=MAX_ASSET_BYTES)
    if sniff_image(data) != "image/png":
        raise_rule(422, "image_invalid")
    await ensure_printable_image("image/png", data)
    row = await lock_draft_row(session, import_id, actor)
    picture = await _load_picture_row(session, row, asset_id)
    picture.media_type, picture.data, picture.size, picture.is_given_up = "image/png", data, len(data), False
    await session.commit()
    return row


async def give_up_image(session: AsyncSession, *, import_id: int, actor: str, asset_id: str) -> WordImport:
    """브라우저가 바꾸지 못한 그림 — 그 자리는 "그림을 넣으세요"가 된다. 그 사이 다른 화면이 PNG를 올렸으면 그 그림을 지킨다."""
    row = await lock_draft_row(session, import_id, actor)
    picture = await _load_picture_row(session, row, asset_id)
    if picture.media_type is None:
        picture.is_given_up = True
    await session.commit()
    return row


async def read_image(session: AsyncSession, *, import_id: int, login_id: str, asset_id: str) -> tuple[str | None, bytes]:
    """그림 바이트와 종류 — 바꾼 PNG가 있으면 그것, 아직 바꾸지 않은 원래 바이트면 종류가 None."""
    picture = await _load_picture_row(session, await load_import(session, import_id, login_id), asset_id)
    data = await session.scalar(select(WordImportImage.data).where(WordImportImage.import_id == import_id, WordImportImage.asset_id == asset_id))
    if data is None:  # 두 번 묻는 사이 문서가 됐거나 버렸다
        raise_rule(404, "asset_not_found")
    return picture.media_type, data


async def _load_picture_row(session: AsyncSession, row: WordImport, asset_id: str) -> WordImportImage:
    picture = await session.get(WordImportImage, (row.id, asset_id)) if any(image["asset_id"] == asset_id for image in row.images) else None
    if picture is None:
        raise_rule(404, "asset_not_found")
    return picture


# --- 만들기 ---


@dataclass(frozen=True)
class FinalSource:
    """넣을 원문 하나 — 머리 칸과 표지까지 끝난 글과 그 해석."""

    text: str
    parsed: ParsedDocument
    icon_keys: AbstractSet[str]
    asset_ids: AbstractSet[str]


async def create_document(
    session: AsyncSession, *, import_id: int, actor: str, kind: str, dept_code: str | None, created_lang: Lang, layout: str,
    head: Mapping[str, Mapping[str, str]],
) -> tuple[Document, Revision]:  # fmt: skip
    """문서 · 판 1 · 원문 · 아이콘 · 그림 · 사건을 한 트랜잭션으로 — 어디서 틀리든 아무것도 남지 않고 들여오기는 읽은 채로 있다. layout은 화면이 본 배치."""
    row = await lock_draft_row(session, import_id, actor)
    if row.revision_id is not None:  # 그 판에 다시 들여올 읽기다 — 적용(apply)만 한다
        raise_rule(409, "import_not_allowed_now")
    if row.layout != layout:
        raise_rule(409, "import_changed")
    claimed = await session.execute(update(WordImport).where(WordImport.id == import_id, WordImport.state == "read").values(state="created"))
    if claimed.rowcount == 0:  # type: ignore[attr-defined]  # FOR UPDATE가 없는 sqlite에서 둘이 함께 누른 것
        raise_rule(409, "import_used")
    rule_set, _ = await load_new_document_refs(session, kind=kind, dept_code=dept_code)
    draft = await load_draft(session, row)
    if created_lang not in draft.sources:
        raise_rule(404, "source_not_found")
    # 초안의 그림 이름은 파일 내용에서 나와 같은 그림을 쓴 다른 문서와 겹친다 — 문서마다 새 id로. 보통 그림으로 둔 아이콘은 찍을 폭이 달라 따로 받는다
    names = {asset_id: await draw_asset_id(session) for asset_id in draft.pictures}
    icon_names = {asset_id: await draw_asset_id(session) for asset_id in draft.pictures}
    composed = await compose_draft(session, draft, asset_names=names, icon_asset_names=icon_names)
    if composed.pending:
        raise_rule(409, "import_images_pending", count=len(composed.pending))
    heads = {lang: {**read_head(row, lang), **head.get(lang, {}), "type": rule_set.kind} for lang in composed.sources}
    finals = await run_in_threadpool(lambda: {lang: finish_source(source, heads[lang]) for lang, source in composed.sources.items()})
    if any(len(final.text) > MAX_SOURCE_CHARS for final in finals.values()):  # 고른 이름이 길어 넘칠 수 있다 — 넘친 원문은 만들어도 저장하지 못한다
        raise_rule(422, "import_too_large", reason="source", max=MAX_SOURCE_CHARS)
    front_matter = finals[created_lang].parsed.front_matter
    document, revision = await add_document(
        session, actor=actor, rule_set=rule_set, dept_code=dept_code, title=(front_matter.get("title") or PurePath(row.file_name).stem)[:300],
        created_lang=created_lang, sources={lang: final.text for lang, final in finals.items()}, front_matter=front_matter,
        event="import", payload={"import_id": row.id, "layout": row.layout, "langs": list(finals)},
    )  # fmt: skip
    # 아이콘과 별칭은 다른 사람의 만들기와 같은 행을 두고 다툰다 — 오래 걸리는 그림을 먼저 넣어 잠근 시간을 줄인다
    await add_assets(session, row, draft, names, icon_names, {asset_id for final in finals.values() for asset_id in final.asset_ids}, document.id, actor)
    await add_icons(session, row, composed, {key for final in finals.values() for key in final.icon_keys}, actor)
    row.report = locate_report(composed.report, {lang: final.parsed for lang, final in finals.items()})
    row.must_count = sum(item["level"] == MUST for item in row.report)
    row.revision_id, row.applied_at, row.sources, row.images, row.icons, row.choices = revision.id, now(), None, [], [], {}
    await session.execute(delete(WordImportImage).where(WordImportImage.import_id == row.id))
    await session.commit()
    return document, revision


def read_head(row: WordImport, lang: str) -> dict[str, str]:
    """읽은 머리 칸 — 이름 → 값."""
    return {field["name"]: field["value"] for field in row.meta if field["lang"] == lang and field["name"] in HEAD_NAMES}


def finish_source(source: str, head: Mapping[str, str]) -> FinalSource:
    """머리 칸을 사람이 고친 값으로 바꾸고 표지를 확인한다 — 첫 저장이 고칠 것이 없게."""
    for name, value in head.items():
        source = set_front_matter_value(source, name, value if name == "type" else json.dumps(value, ensure_ascii=False))
    parsed = parse_document(source)
    if edits := ensure_block_ids(parsed):
        parsed = parse_document(apply_edits(parsed.source, edits))
    icon_keys, asset_ids = find_media(build_doc_tree(parsed, steps=None))
    return FinalSource(parsed.source, parsed, icon_keys, asset_ids)


async def add_icons(session: AsyncSession, row: WordImport, composed: Composed, used: AbstractSet[str], actor: str) -> None:
    """새 임시 아이콘과 별칭 — 별칭은 Word 속 파일의 해시라, PNG로 바꿔 등록한 아이콘도 다음 문서의 원래 그림과 맞는다.

    사람이 고른 것은 앞의 별칭을 갈음한다. 고르지 않아 생긴 아이콘은 그 사이 남이 고른 별칭을 덮지 않고, 미리 골라진 것을 그대로 둔 것은 고른 것이 아니라 두고 간다.
    같은 아이콘이 든 문서 둘을 동시에 만들 때 서로를 기다리지 않게(교착) 늘 파일 해시 차례로 쓴다.
    """
    aliases = (await load_icon_files(session)).aliases
    for plan in sorted(composed.icons, key=lambda plan: plan.sha256):
        key, media_type = plan.swap.value, plan.picture.media_type
        needs_alias = plan.swap.kind == "icon" and plan.sha256 in row.choices
        if plan.new_key is not None:
            if media_type is None or key not in used and key != WHY_ICON_KEY:  # Why는 상자가 되어 원문에 표시가 남지 않는다
                continue
            if await session.get(Icon, key) is not None:
                raise_rule(409, "icon_exists")
            _, data = await read_image(session, import_id=row.id, login_id=actor, asset_id=plan.picture.asset_id)
            icon = add_icon(session, actor=actor, key=key, name_ko=key, name_en=key, media_type=media_type, data=data)
            try:
                await session.flush()
            except IntegrityError:  # 같은 그림이 든 Word 둘을 동시에 만든 쪽 — 다시 누르면 먼저 생긴 아이콘에 이어지거나(바이트가 같음) 다음 열쇠로 만든다
                await session.rollback()
                raise_rule(409, "icon_exists")
            needs_alias = needs_alias or (icon.sha256 != plan.sha256 and plan.sha256 not in aliases)
        if needs_alias:
            await set_icon_alias(session, actor=actor, sha256=plan.sha256, key=key)


async def add_assets(
    session: AsyncSession, row: WordImport, draft: Draft, names: Mapping[str, str], icon_names: Mapping[str, str], used: AbstractSet[str], document_id: int, actor: str,
    existing: AbstractSet[str] = frozenset(),
) -> None:  # fmt: skip
    """원문에 남은 그림만 문서의 자산으로 — 하나씩 읽고 넣어 바이트가 메모리에 쌓이지 않게. 큰 그림으로도 아이콘으로도 쓰인 파일은 폭이 다른 자산 둘이 된다.
    existing은 이 문서에 이미 있는 자산 — 다시 들여온 그림이 그것과 같으면 이름만 쓴다."""
    for number, (asset_id, picture) in enumerate(draft.pictures.items(), start=1):
        for new_id, prefix, width_mm in ((names[asset_id], "image", picture.width_mm or None), (icon_names[asset_id], "icon", ICON_WIDTH_MM)):
            if new_id not in used or new_id in existing or picture.media_type is None:
                continue
            _, data = await read_image(session, import_id=row.id, login_id=actor, asset_id=asset_id)
            add_asset(
                session, asset_id=new_id, actor=actor, document_id=document_id, filename=f"{prefix}-{number}.{FILE_EXTENSIONS[picture.media_type]}",
                media_type=picture.media_type, data=data, width_mm=width_mm,
            )  # fmt: skip
            await session.flush()


# --- 확정 ---


async def confirm_import(session: AsyncSession, *, import_id: int, actor: str, versions: Mapping[str, int]) -> Revision:
    """원래 Word와 대조를 끝냈다(D66) — 원문은 그대로고 얼림의 막음(import_not_confirmed)만 풀린다. versions는 화면이 본 원문들의 version — 판의 모든 언어의
    것이어야 한다(그 사이 언어가 더해졌으면 본 적이 없다). 남이 먼저 끝냈으면 할 일이 없다."""
    row = await load_import(session, import_id, actor)
    if row.state == "read" or row.revision_id is None:  # 적용하지 않은 읽기 — 확정할 판이 없다
        raise_rule(403, "not_allowed")
    revision = await lock_revision(session, row.revision_id)
    row = await lock_import(session, import_id, actor)
    current = await load_current_import(session, revision.id)
    if revision.state != "draft":
        raise_rule(409, "revision_not_draft")
    if current is None or current.id != row.id:  # 그 사이 다시 들여왔다 — 본 것과 다른 Word다
        raise_rule(409, "import_changed")
    if row.state == "confirmed":
        return revision
    situation = await load_situation(session, revision, row)
    if "confirm" not in list_import_actions(situation, login_id=actor, sysadmin=is_sysadmin(actor)):
        raise_rule(403, "not_allowed")
    await check_seen_versions(session, revision.id, versions)
    row.state, row.confirmed_by, row.confirmed_at = "confirmed", actor, now()
    await record_event(session, revision.id, "import_confirm", actor, {"import_id": row.id})
    await session.commit()
    return revision


# --- 원래 Word · 버리기 ---


async def delete_import(session: AsyncSession, *, import_id: int, actor: str) -> None:
    """만들기 전에 버린다 — 그림까지(FK CASCADE)."""
    row = await lock_draft_row(session, import_id, actor)
    await session.execute(delete(WordImport).where(WordImport.id == row.id))
    await session.commit()


async def read_file(session: AsyncSession, *, import_id: int, login_id: str) -> tuple[str, bytes]:
    row = await load_import(session, import_id, login_id)
    data = await session.scalar(select(WordImport.data).where(WordImport.id == import_id))
    if data is None:
        raise_rule(404, "import_file_gone")
    return row.file_name, data


async def delete_file(session: AsyncSession, *, import_id: int, login_id: str) -> None:
    """그 판에 넣은 원래 Word와 출력물을 발행 전에 지운다 — 다시 들여와 갈음된 것까지 모두(하나라도 남으면 되돌렸을 때 다시 보인다). 해시 · Word 이름 · 보고는 남아 대조는 끝낼 수
    있다. 이미 지웠으면 할 일이 없다. 만들기 전의 것은 통째로 버린다(delete_import)."""
    row = await load_import(session, import_id, login_id)
    if row.state == "read" or row.revision_id is None:
        raise_rule(403, "not_allowed")
    revision = await lock_revision(session, row.revision_id)
    situation = replace(await load_situation(session, revision, row), has_file=True)
    if "delete_file" not in list_import_actions(situation, login_id=login_id, sysadmin=is_sysadmin(login_id)):
        raise_rule(403, "not_allowed")
    await lock_imports(session, revision.id)
    await session.execute(update(WordImport).where(WordImport.revision_id == revision.id, WordImport.applied_at.is_not(None)).values(**FILES_GONE))
    await session.commit()
