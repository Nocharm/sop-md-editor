"""AI 판정 한 곳(D84) — 이 사람이 무엇을 할 수 있는지. 초안 만들기 · 확인 · 버리기는 그 언어 원문의 작성자(저장과 같은 can_write_source), 번역 확인 · 문제없음은 그 판 원문의
작성자 중 하나나 관리자, 모두 초안 판에서만. 읽기는 로그인한 누구나(D10). 순수 — 부르는 쪽이 읽은 것만 본다."""

from collections.abc import Mapping
from dataclasses import dataclass

from app.documents.models import Revision
from app.documents.service import HasAuthor, can_write_source


@dataclass(frozen=True)
class AiAccess:
    draft_langs: frozenset[str]  # 초안을 만들고 확인 · 버릴 수 있는 언어
    can_check: bool  # 번역 확인 · 문제없음


def build_access(revision: Revision, sources: Mapping[str, HasAuthor], *, login_id: str, sysadmin: bool) -> AiAccess:
    """sources — 판에 있는 언어마다 그 원문(작성자를 본다)."""
    is_author = any(source.author_login == login_id for source in sources.values())
    return AiAccess(
        draft_langs=frozenset(lang for lang, source in sources.items() if can_write_source(revision, source, login_id)),
        can_check=revision.state == "draft" and (is_author or sysadmin),
    )
