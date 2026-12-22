"""원래 Word를 원문 옆에서 보기(5단계 W7, D67) — 보기용 사본과, 블록이 그 사본의 어느 문단에서 왔는지.

사본은 저장하지 않고 물을 때마다 만든다 — 대외비 문서가 DB에 한 벌 더 남지 않고, 만드는 법을 고치면 전에 들여온 문서도 고친 대로 보인다. 표지 표(word_imports.marks)는
읽을 때 한 번 적은 것이다 — 그 뒤에 쓴 블록은 거기 없고, 어디쯤인지는 화면이 앞 블록으로 정한다.
"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.errors import raise_rule
from app.imports.models import WordImport
from app.imports.reading import make_view, take_turn
from app.imports.service import load_import


async def make_original_view(session: AsyncSession, *, import_id: int, login_id: str, is_plain: bool) -> bytes:
    """원래 Word의 보기용 사본 — is_plain은 화면이 그리다 멈췄을 때 받는 덜 꾸민 것."""
    await load_import(session, import_id, login_id)
    await session.commit()  # 줄 서고 만드는 동안(1분 넘게까지) DB 연결을 쥐지 않는다
    async with take_turn():
        found = (await session.execute(select(WordImport.data).where(WordImport.id == import_id))).one_or_none()
        await session.commit()
        if found is None:  # 줄 서 있는 동안 버렸다
            raise_rule(404, "import_not_found")
        if found[0] is None:
            raise_rule(404, "import_file_gone")
        return await make_view(found[0], is_plain=is_plain)


async def read_marks(session: AsyncSession, *, import_id: int, login_id: str, lang: str) -> dict[str, int]:
    """블록 표지 → 사본의 문단 번호 — Word에 없던 언어면 비어 있다."""
    row = await load_import(session, import_id, login_id)
    return (row.marks or {}).get(lang, {})
