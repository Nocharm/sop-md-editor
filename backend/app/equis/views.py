"""받아 둔 EQUIS 결과 → 응답. 문서 API(목록 · 문서 · 판)와 조회 API가 같은 함수로 만든다 — 여기서는 묻지 않는다."""

from collections.abc import Mapping
from urllib.parse import quote

from app.clock import as_kst
from app.equis.models import EquisLookup
from app.equis.rules import DocFacts, load_facts, match_rev, read_number
from app.equis.schemas import EquisInfoOut, EquisMatchOut, EquisNextOut, EquisRetiredOut, EquisVersionOut
from app.settings import settings


def build_equis_info(doc_no: str | None, lookups: Mapping[str, EquisLookup]) -> EquisInfoOut | None:
    """문서 번호 하나의 EQUIS 정보 — 조회가 꺼졌거나 물을 번호가 없으면 None. lookups는 service.load_lookups가 읽은 것."""
    number = read_number(doc_no)
    if number is None or not settings.is_equis_configured():
        return None
    lookup = lookups.get(number)
    if lookup is None:
        return EquisInfoOut(number=number, state="pending")
    checked_at = None if lookup.fetched_at is None else as_kst(lookup.fetched_at)
    facts = load_facts(lookup.facts)
    if facts is None:
        return EquisInfoOut(number=number, state=lookup.state, checked_at=checked_at)
    current, coming, retired = facts.current, facts.next_version, facts.retired
    return EquisInfoOut(
        number=number,
        state=lookup.state,
        title=facts.title,
        department=facts.department,
        current=EquisVersionOut(version=current.version, status=current.status, approved_on=current.approved_on, effective_on=current.effective_on) if current else None,
        next=EquisNextOut(version=coming.version, status=coming.status) if coming else None,
        retired=EquisRetiredOut(version=retired.version, status=retired.status, on=retired.retired_on) if retired else None,
        url=_build_document_url(facts),
        checked_at=checked_at,
    )


def build_equis_match(doc_no: str | None, rev: str | None, lookups: Mapping[str, EquisLookup]) -> EquisMatchOut | None:
    """이 판의 Rev.가 EQUIS의 어느 버전인가(판정은 rules.match_rev) — 현행도 진행 중도 아니면 None."""
    lookup = lookups.get(read_number(doc_no) or "")
    facts = load_facts(lookup.facts) if lookup is not None else None
    found = match_rev(facts, rev) if facts is not None else None
    if found is None:
        return None
    fact = found.fact
    return EquisMatchOut(state=found.state, version=fact.version, status=fact.status, approved_on=fact.approved_on, effective_on=fact.effective_on)


def build_home_url() -> str | None:
    """EQUIS의 첫 화면 — 아직 등록하지 않은 문서는 문서 링크가 없어 여기서 연다. 링크 앞부분이 없으면 None."""
    base = settings.read_equis_doc_url_base()
    return f"{base}/ui/" if base else None


def _build_document_url(facts: DocFacts) -> str | None:
    base = settings.read_equis_doc_url_base()
    return f"{base}/ui/#doc_info/{quote(facts.doc_id, safe='')}" if base else None
