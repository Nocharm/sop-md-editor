"""들여온 판의 판정 한 곳 — 화면은 RevisionOut.imported.actions만 보고 단추를 그리고, 쓰기는 이 목록에 있을 때만 한다(순수)."""

from dataclasses import dataclass
from typing import Literal

ImportAction = Literal["confirm", "delete_file", "reimport"]
ReimportMode = Literal["replace", "next"]  # 같은 판의 원문을 바꾼다 · 새 판 초안을 연다(D66)
ReimportRefusal = Literal["not_allowed", "import_not_allowed_now"]


@dataclass(frozen=True)
class ImportSituation:
    """판정에 드는 것 — 그 판과, 거기 이어진 지금의(마지막) 들여오기."""

    revision_state: str
    is_latest: bool  # 문서의 마지막 판
    import_state: str | None  # created | confirmed — 들여온 판이 아니면 None
    has_file: bool
    has_open_round: bool  # 보낸 검토 차수가 열려 있다 — 원문이 통째로 바뀌면 의견의 닻이 한꺼번에 떨어진다
    authors: frozenset[str]


def list_import_actions(situation: ImportSituation, *, login_id: str, sysadmin: bool) -> list[ImportAction]:
    """확정 · 다시 들여오기(같은 판) · 파일 지움은 그 판 원문의 작성자 중 하나나 관리자(D66 · D67). 발행된 마지막 판에서 새 판으로
    다시 들여오는 것은 다음 판 열기와 같이 로그인한 누구나."""
    is_manager = sysadmin or login_id in situation.authors
    actions: list[ImportAction] = []
    if is_manager and situation.revision_state == "draft" and situation.import_state == "created":
        actions.append("confirm")
    if find_reimport_mode(situation) is not None and (is_manager or situation.revision_state == "published"):
        actions.append("reimport")
    if is_manager and situation.has_file:
        actions.append("delete_file")
    return actions


def find_reimport_mode(situation: ImportSituation) -> ReimportMode | None:
    """지금 다시 들여오면 무엇이 되나 — 확정 전 초안이면 그 원문을 바꾸고(열린 검토가 있으면 안 된다), 발행된 마지막 판이면 새 판 초안. 그 밖의 때는 없다."""
    if situation.import_state is None or not situation.is_latest:
        return None
    if situation.revision_state == "draft" and situation.import_state == "created" and not situation.has_open_round:
        return "replace"
    return "next" if situation.revision_state == "published" else None


def find_reimport_refusal(situation: ImportSituation, *, login_id: str, sysadmin: bool) -> ReimportRefusal | None:
    """다시 들여올 수 없는 까닭 — 때가 맞는데 이 사람이 할 수 없으면 권한, 아니면 때. 할 수 있으면 None."""
    if "reimport" in list_import_actions(situation, login_id=login_id, sysadmin=sysadmin):
        return None
    return "not_allowed" if find_reimport_mode(situation) is not None else "import_not_allowed_now"
