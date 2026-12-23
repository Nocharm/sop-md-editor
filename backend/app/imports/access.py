"""들여온 판의 판정 한 곳 — 화면은 RevisionOut.imported.actions와 RevisionOut.reimport만 보고 단추를 그리고, 쓰기는 이 판정을 지날 때만 한다(순수)."""

from dataclasses import dataclass
from typing import Literal

ImportAction = Literal["confirm", "delete_file", "change_print"]
ReimportMode = Literal["replace", "next"]  # 같은 판의 원문을 바꾼다 · 새 판 초안을 연다(D66)
ReimportRefusal = Literal["not_allowed", "import_not_allowed_now", "import_no_shared_lang"]


@dataclass(frozen=True)
class ImportSituation:
    """판정에 드는 것 — 그 판과, 거기 이어진 지금의(마지막으로 넣은) 들여오기."""

    revision_state: str
    is_latest: bool  # 문서의 마지막 판
    import_state: str | None  # created | confirmed — 들여온 판이 아니면 None
    is_from_word: bool  # 문서의 어느 판이든 Word에서 온 적이 있다
    has_file: bool  # 이 판에 넣은 원래 Word가 하나라도 남아 있다 — 갈음된 것까지
    has_current_file: bool  # 지금 들여오기의 원래 Word가 남아 있다 — 출력물은 그것과 함께만 있다
    has_open_round: bool  # 보낸 검토 차수가 열려 있다 — 원문이 통째로 바뀌면 의견의 닻이 한꺼번에 떨어진다
    authors: frozenset[str]


def list_import_actions(situation: ImportSituation, *, login_id: str, sysadmin: bool) -> list[ImportAction]:
    """확정 · 파일 지움 · 출력물 올리고 지우기는 그 판 원문의 작성자 중 하나나 관리자(D66 · D67 · S14). 만들기 전의 출력물은 올린 사람의 것이라 여기서 보지 않는다."""
    if not _is_manager(situation, login_id=login_id, sysadmin=sysadmin):
        return []
    actions: list[ImportAction] = []
    if situation.revision_state == "draft" and situation.import_state == "created":
        actions.append("confirm")
    if situation.has_file:
        actions.append("delete_file")
    if situation.has_current_file:
        actions.append("change_print")
    return actions


def find_reimport_mode(situation: ImportSituation) -> ReimportMode | None:
    """지금 다시 들여오면 무엇이 되나 — 확정 전의 들여온 초안이면 그 원문을 바꾸고(열린 검토가 있으면 안 된다), 마지막 판이 발행됐고 Word에서 온 적이 있는 문서면 새 판 초안. 그 사이
    앱에서 고쳐 발행한 판이 있어도 된다 — 그것은 적용하기 전에 알린다(ReimportTarget.edited_revs). 그 밖의 때는 없다."""
    if not situation.is_latest:
        return None
    if situation.revision_state == "draft":
        return "replace" if situation.import_state == "created" and not situation.has_open_round else None
    return "next" if situation.revision_state == "published" and situation.is_from_word else None


def find_reimport_refusal(situation: ImportSituation, *, login_id: str, sysadmin: bool) -> ReimportRefusal | None:
    """다시 들여올 수 없는 까닭 — 때가 아니거나, 때가 맞는데 이 사람이 할 수 없다. 할 수 있으면 None. 원문을 바꾸는 것은 작성자 중 하나나 관리자, 새 판을 여는 것은 다음 판
    열기와 같이 로그인한 누구나."""
    mode = find_reimport_mode(situation)
    if mode is None:
        return "import_not_allowed_now"
    return None if mode == "next" or _is_manager(situation, login_id=login_id, sysadmin=sysadmin) else "not_allowed"


def find_allowed_reimport(situation: ImportSituation, *, login_id: str, sysadmin: bool) -> ReimportMode | None:
    """이 사람이 지금 다시 들여올 수 있으면 그 갈래(RevisionOut.reimport)."""
    return find_reimport_mode(situation) if find_reimport_refusal(situation, login_id=login_id, sysadmin=sysadmin) is None else None


def _is_manager(situation: ImportSituation, *, login_id: str, sysadmin: bool) -> bool:
    return sysadmin or login_id in situation.authors
