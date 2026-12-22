"""두 언어를 함께 보는 한 사람의 눈 — 짝 보기(GET …/pairs) · AI 상태 · 초안의 답이 같은 재료(저장된 두 원문의 해석 · 규칙 · 판정)와 같은 함수로 행과 남은 수를 만든다.
화면은 세지 않는다 — 남은 수와 묶음은 늘 여기서 나온다."""

from collections.abc import Iterable, Mapping
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, replace
from functools import cached_property

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import llm
from app.ai.access import AiAccess, build_access
from app.ai.schemas import AiStateOut, CheckStateOut, DraftStateOut
from app.ai.targets import DraftTarget, build_batches, list_targets
from app.dialect import IconView
from app.documents.models import Revision
from app.documents.service import PRINT_LANGS, load_document
from app.media.icons import load_icon_views
from app.pairs.check import PairSide
from app.pairs.partner import StoredSide, load_both_sides
from app.pairs.rows import build_pair_rows
from app.pairs.schemas import PairRowOut, build_row_outs
from app.sysadmin import is_sysadmin
from app.templates.rules import RuleSet, parse_rules
from app.templates.service import get_rule_set

Icons = Mapping[str, Mapping[str, IconView]]  # 언어 → 아이콘 사전


@dataclass(frozen=True)
class PairView:
    """판 하나의 두 언어(저장된 글)와 이 사람이 할 수 있는 것."""

    revision: Revision
    doc_type: str
    created_lang: str
    rules: RuleSet
    stored: Mapping[str, StoredSide]
    access: AiAccess

    @cached_property
    def targets(self) -> dict[str, dict[str, DraftTarget]]:
        """이 사람이 쓸 수 있는 언어마다 초안을 받을 블록 — 긴 문서에서 수십 ms라 스레드에서 처음 묻는다."""
        return {
            lang: list_targets(self.get_side(lang), self.get_other(lang), created_lang=self.created_lang, rules=self.rules)
            for lang in PRINT_LANGS
            if lang in self.access.draft_langs
        }

    @property
    def versions(self) -> dict[str, tuple[int, int]]:
        return {lang: (stored.source_id, stored.version) for lang, stored in self.stored.items()}

    def get_targets(self, lang: str) -> dict[str, DraftTarget]:
        return self.targets[lang]

    def get_side(self, lang: str) -> PairSide:
        return self.stored[lang].side

    def get_other(self, lang: str) -> PairSide:
        return next(stored.side for other, stored in self.stored.items() if other != lang)

    def replace_side(self, lang: str, *, version: int, side: PairSide) -> "PairView":
        """그 언어의 원문을 저장한 뒤."""
        return replace(self, stored={**self.stored, lang: replace(self.stored[lang], version=version, side=side)})


async def load_pair_view(session: AsyncSession, revision: Revision, login_id: str) -> PairView | None:
    """판의 두 언어 — 한 언어뿐이면 None. 원문을 쓰는 쪽은 판을 잠근 뒤에 부른다(저장된 글과 version을 그때 다시 읽는다)."""
    stored = await load_both_sides(session, revision.id)
    if not stored:
        return None
    document = await load_document(session, revision.document_id)
    rule_set = await get_rule_set(session, revision.rule_set_id)
    access = build_access(revision, stored, login_id=login_id, sysadmin=is_sysadmin(login_id))
    return PairView(revision, document.kind, document.created_lang, parse_rules(rule_set.rules), stored, access)


async def load_icons(session: AsyncSession) -> Icons:
    return {lang: await load_icon_views(session, lang) for lang in PRINT_LANGS}


def build_view_rows(view: PairView, icons: Icons, only: AbstractSet[str] | None = None) -> list[PairRowOut]:
    """짝 보기의 행 — only가 있으면 바뀐 행만."""
    draftable = {lang: targets.keys() for lang, targets in view.targets.items()}
    return build_row_outs(build_pair_rows(view.get_side("en"), view.get_side("ko"), icons=icons, draftable=draftable, only=only))


def build_state(view: PairView | None) -> AiStateOut:
    """남은 수와 묶음 — 한 언어뿐인 판과 초안이 아닌 판은 할 일이 없다."""
    if view is None:
        return AiStateOut(is_on=llm.is_ai_on(), can_check=False, drafts=[], check=CheckStateOut())
    return AiStateOut(
        is_on=llm.is_ai_on(),
        can_check=view.access.can_check,
        drafts=[_build_draft_state(lang, targets.values()) for lang, targets in view.targets.items()],
        check=CheckStateOut(),
    )


def _build_draft_state(lang: str, targets: Iterable[DraftTarget]) -> DraftStateOut:
    batches = build_batches(targets)
    return DraftStateOut(lang=lang, blocks=sum(map(len, batches)), batches=batches)
