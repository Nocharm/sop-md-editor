"""원본의 출력물(S14) — 작성자가 Word에서 PDF로 저장해 함께 올린 파일. 종이 그대로 보며 대조하려는 것이라, 여기서는 담고 내주기만 하고 열어 보지 않는다(그리는 것은 브라우저다).

원래 Word와 같은 대외비다: Word가 있을 때만 받고, 지우는 길은 모두 Word와 같다(models.FILES_GONE · 버리기 · 7일 규칙). 다시 들여온 Word는 새 줄이라 앞 출력물을 물려받지 않는다 —
다른 글의 종이를 대조하게 된다. 파일 이름도 로그에 남기지 않는다.
"""

from dataclasses import replace

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.documents.service import lock_revision
from app.errors import raise_rule
from app.imports.access import list_import_actions
from app.imports.current import load_current_import, load_situation
from app.imports.models import WordImport
from app.imports.service import load_import, lock_import
from app.media.assets import clean_filename
from app.sysadmin import is_sysadmin
from app.word.types import MAX_FILE_BYTES

MAX_PRINT_BYTES = MAX_FILE_BYTES  # Word와 같은 한도 — 늘리면 nginx /api/imports와 db-backup의 메모리도(tests/test_deploy_config.py가 본다)
DEFAULT_PRINT_NAME = "original.pdf"
_HEAD, _END = b"%PDF-", b"%%EOF"
_END_WINDOW = 2048  # 끝 표시를 찾는 뒤쪽 바이트 — 서명 · 고쳐 저장한 PDF는 그 뒤에 몇 줄이 더 붙는다


async def put_print(session: AsyncSession, *, import_id: int, login_id: str, name: str, data: bytes) -> WordImport:
    """출력물을 올린다 — 앞의 것은 갈음한다. 문서를 만드는 중에 와도 된다(그때는 그 판의 판정을 따른다)."""
    _check_pdf(data)
    row = await _lock_changeable(session, import_id, login_id, needs_word=True)
    row.print_data, row.print_name, row.print_size = data, clean_filename(name, DEFAULT_PRINT_NAME), len(data)
    await session.commit()
    return row


async def delete_print(session: AsyncSession, *, import_id: int, login_id: str) -> None:
    """출력물만 지운다 — 원래 Word는 남는다. 이미 없으면 할 일이 없다."""
    row = await _lock_changeable(session, import_id, login_id, needs_word=False)
    row.print_data, row.print_name, row.print_size = None, None, None
    await session.commit()


async def read_print(session: AsyncSession, *, import_id: int, login_id: str) -> tuple[str, bytes]:
    """원래 Word를 볼 수 있는 사람이면 — 만들기 전에는 올린 사람만, 만든 뒤에는 그 판처럼 누구나."""
    await load_import(session, import_id, login_id)
    query = select(WordImport.print_name, WordImport.print_data).where(WordImport.id == import_id)
    found = (await session.execute(query)).tuples().one_or_none()
    if found is None or found[1] is None:
        raise_rule(404, "print_not_found")
    return found[0] or DEFAULT_PRINT_NAME, found[1]


def _check_pdf(data: bytes) -> None:
    """PDF인지는 처음과 끝만 — 회사 문서 보안이 감싼 파일은 앞머리가 다르고, 올리다 잘린 파일은 끝 표시가 없다."""
    if len(data) > MAX_PRINT_BYTES:
        raise_rule(413, "print_too_large", max=MAX_PRINT_BYTES // (1024 * 1024))
    if not data.startswith(_HEAD) or _END not in data[-_END_WINDOW:]:
        raise_rule(422, "print_not_pdf")


async def _lock_changeable(session: AsyncSession, import_id: int, login_id: str, *, needs_word: bool) -> WordImport:
    """출력물을 바꿀 수 있으면 그 줄을 잠가 준다 — 만들기 전에는 올린 사람(남이면 404), 만든 뒤에는 원래 Word를 지울 수 있는 사람(access)이고 그 판의 지금 들여오기일 때만.
    만들기와 엇갈려 그 사이 문서가 됐으면 잠근 것을 놓고 판부터 다시 잠근다(잠그는 차례는 늘 판 → 들여오기다)."""
    row = await load_import(session, import_id, login_id)
    if row.state == "read":
        row = await lock_import(session, import_id, login_id)
        if row.state == "read":
            return row
        await session.rollback()
        row = await load_import(session, import_id, login_id)
    assert row.revision_id is not None  # noqa: S101 -- 만든 것은 판이 있다(판이 지워지면 줄도 지워진다)
    revision = await lock_revision(session, row.revision_id)
    row = await lock_import(session, import_id, login_id)
    situation = await load_situation(session, revision, row)
    if "change_print" not in list_import_actions(replace(situation, has_current_file=True), login_id=login_id, sysadmin=is_sysadmin(login_id)):
        raise_rule(403, "not_allowed")
    current = await load_current_import(session, revision.id)
    if current is None or current.id != row.id:  # 그 사이 다시 들여왔다 — 지금 글의 종이가 아니다
        raise_rule(409, "import_changed")
    if needs_word and not situation.has_current_file:
        raise_rule(404, "import_file_gone")
    return row
