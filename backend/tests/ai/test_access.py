"""Who may do what with AI (D84) — by person, by language and by the state of the revision."""

import pytest

from app.ai.access import build_access
from app.documents.models import Revision, RevisionSource


def build_sources(**authors: str) -> dict[str, RevisionSource]:
    return {lang: RevisionSource(lang=lang, author_login=author) for lang, author in authors.items()}


@pytest.mark.parametrize(
    ("login_id", "sysadmin", "draft_langs", "can_check"),
    [("ko.author", False, {"ko"}, True), ("en.author", False, {"en"}, True), ("admin", True, set(), True), ("reader", False, set(), False), ("en.author", True, {"en"}, True)],
)
def test_drafts_belong_to_the_author_and_checks_to_any_author_or_an_admin(login_id: str, sysadmin: bool, draft_langs: set[str], can_check: bool) -> None:
    sources = build_sources(ko="ko.author", en="en.author")

    access = build_access(Revision(state="draft"), sources, login_id=login_id, sysadmin=sysadmin)

    assert (access.draft_langs, access.can_check) == (draft_langs, can_check)
    for state in ("frozen", "published"):
        closed = build_access(Revision(state=state), sources, login_id=login_id, sysadmin=sysadmin)
        assert (closed.draft_langs, closed.can_check) == (set(), False)


def test_the_author_of_both_may_draft_both() -> None:
    assert build_access(Revision(state="draft"), build_sources(ko="a", en="a"), login_id="a", sysadmin=False).draft_langs == {"ko", "en"}
