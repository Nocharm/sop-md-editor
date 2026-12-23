"""검토 메일의 글 짓기(D39) — 요청 · 묶음 · 마감 전날. 순수 함수만(DB · 시계 · 설정을 읽지 않는다): 재료를 받아 제목과 본문을 돌려준다.

글은 한국어 먼저, "--" 줄 뒤에 영어. 앱 문구만 두 언어이고 작성자가 쓴 메일 글 · 의견 글은 그대로 한 번만 나간다.
"""

import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from app.review.models import NoticeKind, ThreadKind

QUOTE_CLIP = 80  # 고른 글 · 제안 · 의견 글을 한 줄에 싣는 길이 — 넘으면 자르고 …
DIGEST_MAX_LINES = 30  # 묶음 한 통에 싣는 줄 — 넘는 것은 문서마다 "외 n개"
SEPARATOR = "--"  # 한국어 다음 영어를 가르는 줄
UNTITLED = "(제목 없음)"

_DUE_SUFFIX_RE = re.compile(r" · \d{2}-\d{2}$")  # 요청 메일의 제목 끝에 붙는 마감 날짜
_LABEL_NUMBER_RE = re.compile(r" \((?!rev)([^()]+?)(?: rev[^()]*)?\)$", re.IGNORECASE)  # build_doc_label의 괄호 — "(SOP-QA-001 Rev. 4)"
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f-\x9f]")
_MESSAGE_CONTROL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")  # 줄바꿈(\n)과 탭만 남긴다
_WEEKDAYS_KO = "월화수목금토일"
_WEEKDAYS_EN = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_MONTHS_EN = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")

# 묶음 제목의 종류별 이름 — 받음 · 거절 · 닫음 · 다시 엶은 "처리" 하나로 센다
_STATUS_KINDS: frozenset[NoticeKind] = frozenset({"accepted", "rejected", "resolved", "reopened"})
UNDO_KEY = "undo"  # 되돌릴 일 — 따라 고칠 것과 따로 센다


@dataclass(frozen=True)
class MailText:
    subject: str
    body: str


@dataclass(frozen=True)
class PersonNames:
    login_id: str
    name: str = ""
    korean_name: str = ""

    def get_ko(self) -> str:
        return flatten(self.korean_name) or flatten(self.name) or flatten(self.login_id)

    def get_en(self) -> str:
        return flatten(self.name) or flatten(self.korean_name) or flatten(self.login_id)


@dataclass(frozen=True)
class DocInfo:
    title: str
    doc_no: str | None = None
    rev_label: str | None = None


@dataclass(frozen=True)
class DigestLine:
    """묶음의 한 줄 — thread_kind · is_document_wide · quote · suggestion_text는 그 의견(따라 고칠 것은 원래 의견)의 것."""

    notice_kind: NoticeKind
    actor: PersonNames
    thread_kind: ThreadKind
    is_document_wide: bool
    quote: str
    suggestion_text: str | None
    body: str | None  # 그 알림의 글(새 의견 · 답글의 글, 거절 · 닫음의 까닭) — 없으면 None
    is_applied: bool = False
    is_undone: bool = False  # 따라 고칠 것 가운데 "이미 수정했다면 되돌리세요"(원래 의견의 받기가 취소됨)


@dataclass(frozen=True)
class DigestDoc:
    doc: DocInfo
    link: str | None
    lines: Sequence[DigestLine]


def flatten(text: str) -> str:
    """제목 · 한 줄 글에 든 줄바꿈 · 제어 글자는 빈칸으로(연속 빈칸은 하나로)."""
    return " ".join(_CONTROL_RE.sub(" ", text).split())


def clip(text: str, limit: int = QUOTE_CLIP) -> str:
    flat = flatten(text)
    return flat if len(flat) <= limit else flat[:limit].rstrip() + "…"


def format_date_ko(day: date) -> str:
    return f"{day.isoformat()} ({_WEEKDAYS_KO[day.weekday()]})"


def format_date_en(day: date) -> str:
    return f"{_WEEKDAYS_EN[day.weekday()]} {day.day} {_MONTHS_EN[day.month - 1]} {day.year}"


def build_doc_label(doc: DocInfo) -> str:
    """'칭량 SOP (SOP-QA-001 Rev. 4)' — 문서 번호 · Rev.가 비면 괄호 안에서 뺀다."""
    parts = []
    if doc.doc_no and flatten(doc.doc_no):
        parts.append(flatten(doc.doc_no))
    if doc.rev_label and flatten(doc.rev_label):
        label = flatten(doc.rev_label)
        parts.append(label if label.lower().startswith("rev") else f"Rev. {label}")
    title = flatten(doc.title) or UNTITLED
    return f"{title} ({' '.join(parts)})" if parts else title


def read_subject_label(subject: str) -> str:
    """아래가 지은 제목에서 어느 문서인지만(build_doc_label의 글) — 메일 줄에는 문서가 따로 적혀 있지 않아 관리 화면이 제목에서 읽는다. 제목의 꼴을 바꾸면 함께."""
    _, separator, label = subject.partition(": ")
    return _DUE_SUFFIX_RE.sub("", label) if separator else subject


def read_label_number(label: str) -> str | None:
    """그 글의 괄호에 든 문서 번호 — 번호 없는 문서의 제목이 괄호로 끝나면 그 말이 온다. 있는 번호인지는 부르는 쪽이 본다."""
    found = _LABEL_NUMBER_RE.search(label)
    return found[1] if found else None


def build_request_mail(*, doc: DocInfo, asker: PersonNames, due_on: date, message: str, link: str | None) -> MailText:
    """검토 부탁 — 작성자가 쓴 글은 있을 때만, 그대로 한 번."""
    subject = f"[SOP] 검토 요청 · Review request: {build_doc_label(doc)} · {due_on:%m-%d}"
    note = _MESSAGE_CONTROL_RE.sub(" ", message.replace("\r\n", "\n").replace("\r", "\n")).strip()
    korean = [f"{asker.get_ko()} 님이 검토를 요청했습니다.", ""]
    if note:
        korean += [note, ""]
    korean.append(f"마감: {format_date_ko(due_on)}")
    english = [f"{asker.get_en()} asked you to review this document.", f"Due: {format_date_en(due_on)}"]
    if link:
        korean.append(f"열기: {link}")
        english.append(f"Open: {link}")
    return MailText(subject, _join_languages(korean, english))


def build_due_mail(*, doc: DocInfo, due_on: date, is_due_today: bool, link: str | None, is_changed: bool = False) -> MailText:
    """마감 전날 알림 — 서버가 꺼져 있다 마감일에 따라잡으면 '오늘'로 쓴다(내일이라고 하면 틀린다). is_changed는 마감을 당겨 알림 때가 이미 지난 차수."""
    when_ko, when_en = ("오늘", "today") if is_due_today else ("내일", "tomorrow")
    label = build_doc_label(doc)
    if is_changed:
        subject = f"[SOP] 마감 변경, {when_ko}까지 검토 · Due date changed, review due {when_en}: {label}"
        first_ko = f"검토 마감이 변경되었습니다. 새 마감은 {when_ko}이며, 아직 '검토 완료'를 누르지 않았습니다."
        first_en = f"The review due date has changed. It is now due {when_en}, and you have not marked it as done yet."
    else:
        subject = f"[SOP] {when_ko}까지 검토 · Review due {when_en}: {label}"
        first_ko = f"검토 마감이 {when_ko}입니다. 아직 '검토 완료'를 누르지 않았습니다."
        first_en = f"The review is due {when_en}. You have not marked it as done yet."
    korean = [first_ko, "", f"마감: {format_date_ko(due_on)}"]
    english = [first_en, f"Due: {format_date_en(due_on)}"]
    if link:
        korean.append(f"열기: {link}")
        english.append(f"Open: {link}")
    return MailText(subject, _join_languages(korean, english))


def build_digest_mail(docs: Sequence[DigestDoc]) -> MailText:
    """새 의견 · 답글 · 처리 결과를 문서마다 묶은 한 통. 줄은 모두 합해 DIGEST_MAX_LINES까지, 넘는 것은 그 문서 끝에 '외 n개'."""
    counts = Counter(_pick_count_key(line) for found in docs for line in found.lines)
    is_single = len(docs) == 1
    indent = "" if is_single else "  "
    budget = DIGEST_MAX_LINES
    korean: list[str] = []
    english_links: list[str] = []
    for found in docs:
        shown = found.lines[:budget]
        budget -= len(shown)
        if not is_single:
            korean += ["", build_doc_label(found.doc)]
        korean += [indent + describe_digest_line(line) for line in shown]
        if len(shown) < len(found.lines):
            korean.append(f"{indent}외 {len(found.lines) - len(shown)}개")
        if found.link:
            if is_single:
                korean.append("")
            korean.append(f"{indent}열기: {found.link}")
            english_links.append(found.link if is_single else f"{build_doc_label(found.doc)}: {found.link}")
    if korean and korean[0] == "":
        korean.pop(0)
    english = [_build_digest_summary_en(counts), *(f"Open: {link}" for link in english_links)]
    return MailText(_build_digest_subject(docs, counts), _join_languages(korean, english))


def describe_digest_line(line: DigestLine) -> str:
    """'이서준 - 수정 제안: "±0.5%" → "±0.3%"' 꼴 한 줄 — 고른 글 · 제안 · 글은 80자에서 자른다."""
    who = line.actor.get_ko()
    body = clip(line.body) if line.body else ""
    target = _describe_target(line)
    kind = line.notice_kind
    if kind == "new":
        if line.thread_kind == "suggestion":
            return f"{who} - 수정 제안: {target}" + (f" ({body})" if body else "")
        return f"{who} - {target}: {body}" if body else f"{who} - {target}"
    if kind == "reply":
        return f"{who} - 답글: {body}" if body else f"{who} - 답글"
    if kind == "accepted":
        return f"{who} - 반영: {target}"
    if kind in ("rejected", "resolved"):
        label = "거절" if kind == "rejected" else ("직접 반영" if line.is_applied else "닫음")
        return f"{who} - {label}: {body or target}"
    if kind == "reopened":
        return f"{who} - 다시 열림: {target}"
    if line.is_undone:
        return f"{who} - 되돌릴 항목(이미 수정했다면 되돌리세요): {target}"
    return f"{who} - 함께 수정할 항목: {target}"


def _describe_target(line: DigestLine) -> str:
    quote = clip(line.quote)
    if line.thread_kind == "suggestion":
        replacement = clip(line.suggestion_text or "")
        after = f'"{replacement}"' if replacement else "(삭제)"
        return f'"{quote}" → {after}' if quote else f"→ {after}"
    if line.is_document_wide:
        return "문서 전체"
    return f'"{quote}"' if quote else "문단 전체"


def _pick_count_key(line: DigestLine) -> str:
    if line.notice_kind == "follow_up" and line.is_undone:
        return UNDO_KEY
    return "status" if line.notice_kind in _STATUS_KINDS else line.notice_kind


def _build_digest_subject(docs: Sequence[DigestDoc], counts: Counter[str]) -> str:
    labels = (("new", "새 의견"), ("reply", "답글"), ("status", "처리"), ("follow_up", "함께 수정할 항목"), (UNDO_KEY, "되돌릴 항목"))
    summary = " · ".join(f"{label} {counts[key]}" for key, label in labels if counts[key])
    short_en = ", ".join(
        phrase
        for phrase in (
            f"{counts['new']} new" if counts["new"] else "",
            _count_en(counts["reply"], "reply", "replies"),
            _count_en(counts["status"], "update", "updates"),
            _count_en(counts["follow_up"], "follow-up", "follow-ups"),
            f"{counts[UNDO_KEY]} to undo" if counts[UNDO_KEY] else "",
        )
        if phrase
    )
    if len(docs) == 1:
        return f"[SOP] {summary} ({short_en}): {build_doc_label(docs[0].doc)}"
    return f"[SOP] {summary} ({short_en}): 문서 {len(docs)}개 · {len(docs)} documents"


def _build_digest_summary_en(counts: Counter[str]) -> str:
    phrases = [
        _count_en(counts["new"], "new comment", "new comments"),
        _count_en(counts["reply"], "reply", "replies"),
        _count_en(counts["status"], "update", "updates"),
        _count_en(counts["follow_up"], "follow-up", "follow-ups"),
        f"{counts[UNDO_KEY]} to undo" if counts[UNDO_KEY] else "",
    ]
    found = [phrase for phrase in phrases if phrase]
    if len(found) <= 1:
        return "".join(found)
    return ", ".join(found[:-1]) + " and " + found[-1]


def _count_en(count: int, one: str, many: str) -> str:
    return f"{count} {one if count == 1 else many}" if count else ""


def _join_languages(korean: Sequence[str], english: Sequence[str]) -> str:
    return "\n".join([*korean, "", SEPARATOR, *english]) + "\n"
