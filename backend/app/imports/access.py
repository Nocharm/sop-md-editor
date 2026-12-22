"""들여온 판의 판정 한 곳 — 화면은 RevisionOut.imported.actions만 보고 단추를 그리고, 쓰기는 이 목록에 있을 때만 한다(순수)."""

from collections.abc import Collection
from typing import Literal

ImportAction = Literal["confirm", "delete_file", "reimport"]


def list_import_actions(authors: Collection[str], *, login_id: str, sysadmin: bool, has_file: bool) -> list[ImportAction]:
    """그 판 원문의 작성자 중 하나나 관리자가 할 수 있는 것(D66 · D67). confirm · reimport는 그 길을 만드는 W8이 여기에 더한다."""
    if not sysadmin and login_id not in authors:
        return []
    return ["delete_file"] if has_file else []
