"""들여오기 표 — word_imports(올린 Word와 읽은 초안) · word_import_images(초안이 쓰는 그림).

원문 · 그림 · 고름은 만들기 전까지만 있다 — 만들면 문서와 자산이 참이라 비운다. 남는 것은 파일 이름 · 해시 · 머리 칸 · 보고 · 수, 그리고 원래 Word와 그 출력물(PDF)이다. 한 판에 여럿이면
(다시 들여오기) 마지막에 넣은 하나가 지금 것이고(IS_CURRENT), 나머지는 갈음된 것이라 보고와 이름만 남는다.
"""

from datetime import datetime
from typing import Any, Literal

from sqlalchemy import JSON, Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, LargeBinary, String, and_
from sqlalchemy.orm import Mapped, mapped_column

from app.clock import now
from app.documents.models import Revision, build_in_check
from app.models import Base

# read = 미리보기(아직 문서가 없다) → created = 문서와 판이 생김 → confirmed = 작성자가 대조를 끝냄(D66, W8)
ImportRowState = Literal["read", "created", "confirmed"]


class WordImport(Base):
    """올린 Word 하나 — 만들기 전에는 올린 사람만 본다. 만들지 않은 것은 7일 뒤 지운다(cleanup.py)."""

    __tablename__ = "word_imports"
    __table_args__ = (CheckConstraint(build_in_check("state", ImportRowState), name="state"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    file_name: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(String(64), index=True)  # 같은 파일을 전에 들여왔는지
    size: Mapped[int] = mapped_column(Integer)
    # 원래 Word(대외비, 25 MiB까지) — 지우면 NULL. 물을 때만 읽는다: 미리보기마다 싣지 않게
    data: Mapped[bytes | None] = mapped_column(LargeBinary, default=None, deferred=True)
    # 출력물(S14) — 작성자가 Word에서 저장한 PDF. 원래 Word와 함께만 있다: Word를 지우는 길은 이 셋도 비운다(FILES_GONE). 이름이 있으면 PDF가 있다 — 바이트를 읽지 않고 안다
    print_data: Mapped[bytes | None] = mapped_column(LargeBinary, default=None, deferred=True)
    print_name: Mapped[str | None] = mapped_column(String(255), default=None)
    print_size: Mapped[int | None] = mapped_column(Integer, default=None)
    state: Mapped[str] = mapped_column(String(20), default="read")
    layout: Mapped[str] = mapped_column(String(20))
    is_layout_pinned: Mapped[bool] = mapped_column(Boolean, default=False)
    meta: Mapped[list[dict[str, Any]]] = mapped_column(JSON)  # 머리 칸 — DraftField마다 {name, value, origin, lang}
    sources: Mapped[dict[str, str] | None] = mapped_column(JSON(none_as_null=True))  # 언어 → 읽은 그대로의 원문(고름을 얹기 전), 만든 뒤 NULL
    report: Mapped[list[dict[str, Any]]] = mapped_column(JSON)  # 읽은 보고, 만들 때 고름까지 얹은 보고로 바꾼다
    images: Mapped[list[dict[str, Any]]] = mapped_column(JSON)  # 지금 배치의 원문이 쓰는 그림 — {asset_id, sha256, kind, width_mm}
    icons: Mapped[list[dict[str, Any]]] = mapped_column(JSON)  # 사전에 없는 그림의 아이콘 — {sha256, key, count, alias_key}
    choices: Mapped[dict[str, dict[str, str]]] = mapped_column(JSON, default=dict)  # 아이콘 파일 sha256 → 사람이 고른 것(IconChoice)
    counts: Mapped[dict[str, int]] = mapped_column(JSON)  # 이름 → 수(글 없음)
    must_count: Mapped[int] = mapped_column(Integer, default=0)  # 만들 때의 "꼭 볼 것" 수 — 판 목록이 보고를 통째로 읽지 않게
    # 언어 → 블록 표지 → 보기용 사본의 문단 번호(D67) — 만든 뒤에도 남는다. 원문의 표지를 바꿔 넣는 길은 이 열쇠도 함께 바꾼다
    marks: Mapped[dict[str, dict[str, int]] | None] = mapped_column(JSON(none_as_null=True), default=None)
    revision_id: Mapped[int | None] = mapped_column(ForeignKey(Revision.id, ondelete="CASCADE"), index=True, default=None)
    created_by: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)  # 그 판에 넣은 때(만들기 · 적용) — 읽기 여럿을 올린 차례와 다르게 넣을 수 있다
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)  # 그 뒤 다른 읽기로 그 판의 글을 바꾼 때
    confirmed_by: Mapped[str | None] = mapped_column(String(100), default=None)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)


# 원래 Word를 지울 때 비우는 칸 — 발행 · "원본 Word 삭제"가 함께 쓴다. 바이트가 든 칸을 더하면 여기에도: 빠뜨리면 대외비 파일이 발행 뒤에도 남는다
FILES_GONE: dict[str, None] = {"data": None, "print_data": None, "print_name": None, "print_size": None}

# 판의 지금 들여오기 — 그 판의 글이 온 Word. 넣은 차례로 정한다: id는 올린 차례라, 먼저 올린 것을 나중에 넣으면 남의 보고 · 파일로 확정하게 된다
IS_CURRENT = and_(WordImport.applied_at.is_not(None), WordImport.superseded_at.is_(None))
Index("ix_word_imports_current", WordImport.revision_id, unique=True, sqlite_where=IS_CURRENT, postgresql_where=IS_CURRENT)  # 판마다 하나 — 둘이면 어느 쪽을 대조한 것인지 모른다


class WordImportImage(Base):
    """들여온 그림 하나의 바이트 — 브라우저가 PNG로 바꿔 올리면 그것으로 갈린다. 배치를 바꿔 다시 읽어도 남는다(파일이 같으니 그림도 같다)."""

    __tablename__ = "word_import_images"

    import_id: Mapped[int] = mapped_column(ForeignKey("word_imports.id", ondelete="CASCADE"), primary_key=True)
    asset_id: Mapped[str] = mapped_column(String(64), primary_key=True)  # 초안 안의 이름 — 만들 때 새 자산 id로 바꾼다
    media_type: Mapped[str | None] = mapped_column(String(30), default=None)  # 그대로 쓸 수 있는 종류(PNG · JPEG), 바꿔야 하는 그림(emf …)이면 NULL
    data: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    size: Mapped[int] = mapped_column(Integer)
    is_given_up: Mapped[bool] = mapped_column(Boolean, default=False)  # 쓰지 못한다 — 그 자리는 "그림을 넣으세요"가 된다
