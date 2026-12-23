"""점검 보고서(설계 §15 S16) — 이 개정을 확정하려면 무엇이 남았나. 확정이 보는 것(documents/freeze_checks.py)에 닫지 않은 AI 의심을 더해, 장마다의 수와 종류마다의 묶음으로 늘어놓는다.
**판정은 하지 않는다** — 무엇이 막는지 · 어느 장인지 · 무엇이 의심인지는 그 한 곳들에서 온다. 두 언어가 같은 짝에 함께 받은 것은 항목 하나로 친다(한 번 고치면 둘 다 사라진다)."""

import bisect
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from fastapi.concurrency import run_in_threadpool
from sqlalchemy.ext.asyncio import AsyncSession

from app.checks.report_schemas import (
    ReportChapterOut,
    ReportCountsOut,
    ReportGroupOut,
    ReportItemOut,
    ReportPairsOut,
    ReportSuspectOut,
    ReportTextOut,
    RevisionReportOut,
)
from app.clock import now
from app.dialect import Issue, Severity, Utf16Index
from app.documents.freeze_checks import gather_freeze_issues
from app.documents.service import load_document, load_revision
from app.pairs import PRIMARY_LANG, PairSide
from app.pairs.excerpts import Excerpt, read_excerpts
from app.pairs.partner import load_sides
from app.pairs.rows import SECONDARY_LANG, RowPlace, name_heading, read_places
from app.pairs.schemas import PlaceOut
from app.pairs.verdict_store import load_verdicts
from app.pairs.verdicts import HashKey, PairVerdict, list_open_suspects
from app.templates.service import load_rules

MAX_REPORT_ITEMS = 500  # 응답 하나에 싣는 항목 수 — 두 언어를 갓 나눈 긴 문서는 문단마다 하나씩 나온다. 넘으면 묶음마다 앞의 것만 싣고 수(count)는 그대로다
SEVERITY_ORDER: tuple[Severity, ...] = ("block", "warn", "suspect")
PAIR_CODE_HEAD = "pair_"  # check_pairs가 내는 코드는 모두 이렇게 시작한다


@dataclass
class _Item:
    """항목 하나 — 글은 실을 것만 나중에 붙인다."""

    code: str
    severity: Severity
    lang: str | None
    line: int
    args: Mapping[str, str | int]
    block_id: str | None = None
    near: str | None = None  # 자리를 읽는 문단 — 줄이 어느 문단에도 들지 않으면 바로 앞 문단
    suspect: PairVerdict | None = None


@dataclass(frozen=True)
class _Outline:
    """항목이 문서의 어디인지 — 문단마다 한 번만 읽어 둔다."""

    sides: Mapping[str, PairSide]
    created_lang: str
    places: Mapping[str, RowPlace]  # 행의 차례
    order: Mapping[str | None, int]  # 문단 → 몇째 행인지, 문서 머리(None)는 맨 앞

    def find_block(self, lang: str, line: int) -> tuple[str | None, str | None]:
        """(그 줄이 든 문단, 그 줄이나 바로 앞의 문단) — 검사가 줄만 말한 것(표의 병합 · 찍지 못하는 글자 · 템플릿에 없는 장)의 자리."""
        refs = self.sides[lang].parsed.blocks
        at = bisect.bisect_right(refs, line, key=lambda ref: ref.line_start) - 1
        if at < 0:
            return None, None
        near = refs[at].id if refs[at].id in self.places else None
        return (near if line < refs[at].line_end else None), near

    def get_chapter(self, item: _Item) -> str | None:
        return self.places[item.near].chapter if item.near is not None else None

    def build_place(self, item: _Item) -> PlaceOut:
        heading = self.places[item.near].heading if item.near is not None else None
        name = name_heading(self.sides, heading, created_lang=self.created_lang)
        return PlaceOut(number=name.number, names=dict(name.names))


async def load_report(session: AsyncSession, revision_id: int) -> RevisionReportOut:
    """저장된 글로 낸다 — 판의 상태와 상관없이, 한 언어뿐이어도. 해석은 짝 보기와 나눠 쓰는 캐시에서, 셈은 스레드에서."""
    revision = await load_revision(session, revision_id)
    rules = await load_rules(session, revision.rule_set_id)
    document = await load_document(session, revision.document_id)
    stored = await load_sides(session, revision.id, steps=rules.numbering_steps)
    sides = {lang: one.side for lang, one in stored.items()}
    issues = await gather_freeze_issues(session, revision, list(sides.values()))
    verdicts = await load_verdicts(session, document.id, only_open=True) if len(sides) > 1 else {}
    versions = {lang: one.version for lang, one in stored.items()}
    return await run_in_threadpool(build_report, sides, issues, verdicts, created_lang=document.created_lang, versions=versions)


def build_report(
    sides: Mapping[str, PairSide], issues: Mapping[str, Sequence[Issue]], verdicts: Mapping[HashKey, PairVerdict], *, created_lang: str, versions: Mapping[str, int]
) -> RevisionReportOut:
    places = read_places(sides)
    outline = _Outline(sides, created_lang, places, {None: -1, **{block_id: at for at, block_id in enumerate(places)}})
    items = [*_list_issue_items(issues, outline), *_list_suspect_items(sides, verdicts)]
    counts = Counter(item.severity for item in items)
    blocks = [side.blocks.keys() for side in sides.values()]
    return RevisionReportOut(
        made_at=now(),
        versions=dict(versions),
        counts=ReportCountsOut(**counts),
        pairs=ReportPairsOut(total=len(blocks[0] | blocks[1]), both=len(blocks[0] & blocks[1])) if len(blocks) == 2 else None,
        chapters=_build_chapters(items, outline),
        groups=_build_groups(items, outline),
    )


def _list_issue_items(issues: Mapping[str, Sequence[Issue]], outline: _Outline) -> list[_Item]:
    """이슈마다 항목 하나 — 짝 검사가 두 언어에 함께 낸 것(같은 코드 · 같은 문단이나 머리 칸)은 하나로 합친다. 줄과 값은 먼저 보는 영어 쪽의 것이다."""
    items: list[_Item] = []
    merged: dict[tuple[str, str | None, object], _Item] = {}
    for lang, found in issues.items():
        for issue in found:
            key = (issue.code, issue.block_id, issue.args.get("field"))
            if issue.code.startswith(PAIR_CODE_HEAD) and key in merged and merged[key].lang != lang:
                merged[key].lang = None
                continue
            block_id, near = (issue.block_id, issue.block_id) if issue.block_id in outline.places else (None, None)
            if near is None and issue.line > 0:  # 줄 0은 문서 머리다 — 어느 문단의 것도 아니다
                block_id, near = outline.find_block(lang, issue.line)
            item = _Item(issue.code, issue.severity, lang, issue.line, issue.args, block_id, near)
            merged[key] = item
            items.append(item)
    return items


def _list_suspect_items(sides: Mapping[str, PairSide], verdicts: Mapping[HashKey, PairVerdict]) -> list[_Item]:
    """닫지 않은 AI 의심 — 두 언어의 짝 하나에 하나, 줄과 값은 영어 쪽의 것."""
    if not verdicts:
        return []
    found = list_open_suspects(sides[PRIMARY_LANG], sides[SECONDARY_LANG], verdicts)
    return [_Item(issue.code, issue.severity, None, issue.line, issue.args, issue.block_id, issue.block_id, verdict) for issue, verdict in found]


def _build_chapters(items: Sequence[_Item], outline: _Outline) -> list[ReportChapterOut]:
    """1단계 제목 모두(0인 것까지) — 문서 머리나 첫 장 앞에 선 것이 있으면 그 줄이 맨 앞에."""
    counts: dict[str | None, Counter[Severity]] = defaultdict(Counter)
    for item in items:
        counts[outline.get_chapter(item)][item.severity] += 1
    chapters = [block_id for block_id, place in outline.places.items() if place.chapter == block_id]
    rows: list[ReportChapterOut] = []
    for block_id in [None, *chapters] if None in counts else chapters:
        name = name_heading(outline.sides, block_id, created_lang=outline.created_lang)
        rows.append(ReportChapterOut(id=block_id, number=name.number, names=dict(name.names), **counts[block_id]))
    return rows


def _build_groups(items: Sequence[_Item], outline: _Outline) -> list[ReportGroupOut]:
    """코드마다 한 묶음 — 막음, 경고, 의심의 차례이고 그 안에서는 많은 것부터. 묶음 안은 문서의 차례."""
    grouped: dict[tuple[Severity, str], list[_Item]] = defaultdict(list)
    for item in items:
        grouped[(item.severity, item.code)].append(item)
    ordered = sorted(grouped.items(), key=lambda group: (SEVERITY_ORDER.index(group[0][0]), -len(group[1]), group[0][1]))
    shares = _share_items([len(found) for _, found in ordered])
    groups: list[ReportGroupOut] = []
    for ((severity, code), found), share in zip(ordered, shares, strict=True):
        found.sort(key=lambda item: (outline.order[item.near], item.lang == "ko", item.line))
        groups.append(ReportGroupOut(code=code, severity=severity, count=len(found), items=[_build_item(item, outline) for item in found[:share]]))
    return groups


def _share_items(sizes: Sequence[int]) -> list[int]:
    """묶음마다 실을 수 — 큰 묶음 하나가 상한을 다 써서 뒤의 묶음이 비지 않게, 고르게 나눈 몫을 먼저 주고 남은 것을 앞에서부터 준다."""
    if not sizes:
        return []
    even = MAX_REPORT_ITEMS // len(sizes)
    shares = [min(size, even) for size in sizes]
    left = MAX_REPORT_ITEMS - sum(shares)
    for at, size in enumerate(sizes):
        more = min(size - shares[at], left)
        shares[at] += more
        left -= more
    return shares


def _build_item(item: _Item, outline: _Outline) -> ReportItemOut:
    words = {"en": item.suspect.en, "ko": item.suspect.ko} if item.suspect is not None else None
    texts = read_excerpts(outline.sides, item.block_id, item.code, lang=item.lang, words=words) if item.block_id is not None else {}
    return ReportItemOut(
        lang=item.lang,
        line=item.line,
        args=dict(item.args),
        block_id=item.block_id,
        chapter=outline.get_chapter(item),
        place=outline.build_place(item),
        en=_build_text(texts.get("en")),
        ko=_build_text(texts.get("ko")),
        suspect=ReportSuspectOut(id=item.suspect.id, note_en=item.suspect.note_en, note_ko=item.suspect.note_ko) if item.suspect is not None else None,
    )


def _build_text(excerpt: Excerpt | None) -> ReportTextOut | None:
    if excerpt is None:
        return None
    index = Utf16Index(excerpt.text)
    return ReportTextOut(line=excerpt.line, text=excerpt.text, marks=[(index.to_utf16(start), index.to_utf16(end)) for start, end in excerpt.marks])
