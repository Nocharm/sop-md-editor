// 검토 시험 견본 — 사람 · 차수 · 의견을 계약(docs/architecture/review-api.md) 꼴로 짓는다. 시험 파일에서만 부른다.
import type { ReviewPerson, RoundView, ThreadAnchor, ThreadMessage, ThreadView } from "@/lib/api-review";

export function makePerson(loginId: string, names: Partial<ReviewPerson> = {}): ReviewPerson {
  return { login_id: loginId, name: "", korean_name: "", department: "", korean_dept: "", ...names };
}

export const REVIEWER = makePerson("qc.lee", { name: "Seojun Lee", korean_name: "이서준", department: "QC", korean_dept: "QC팀" });
export const WRITER = makePerson("qa.jung", { name: "Minseo Jung", korean_name: "정민서", department: "Quality Assurance", korean_dept: "품질보증팀" });

export function makeMessage(id: number, body: string, extra: Partial<ThreadMessage> = {}): ThreadMessage {
  return { id, author: REVIEWER, body, created_at: "2026-12-22T14:20:00+09:00", edited_at: null, actions: [], ...extra };
}

/** 글 자리를 아는 닻 — 블록 b-aaaa의 start부터 */
export function makeAnchor(start: number, length: number, extra: Partial<ThreadAnchor> = {}): ThreadAnchor {
  return { state: "ok", reason: null, block_id: "b-aaaa", block_line: 4, text_start: start, text_end: start + length, source_from: null, source_to: null, ...extra };
}

export const GENERAL_ANCHOR: ThreadAnchor = { state: "general", reason: null, block_id: null, block_line: null, text_start: null, text_end: null, source_from: null, source_to: null };

/** 낡은 닻 — 문단은 남았는데 고른 글이 바뀌었다 */
export const STALE_ANCHOR: ThreadAnchor = { ...GENERAL_ANCHOR, state: "stale", reason: "text_changed", block_id: "b-aaaa", block_line: 4 };

export function makeThread(id: number, extra: Partial<ThreadView> = {}): ThreadView {
  return {
    id,
    revision_id: 5,
    lang: "ko",
    kind: "comment",
    state: "open",
    round_no: 1,
    anchor: makeAnchor(4, 4),
    quote: "0.5%",
    suggestion_text: null,
    apply_blocked: null,
    is_applied: false,
    origin: null,
    created_by: REVIEWER,
    created_at: "2026-12-22T14:20:00+09:00",
    closed_by: null,
    closed_at: null,
    messages: [makeMessage(id * 10, "무엇으로 재는지 적어 주세요.")],
    actions: ["reply"],
    ...extra,
  };
}

export function makeRound(extra: Partial<RoundView> = {}): RoundView {
  return {
    id: 31,
    no: 1,
    state: "open",
    due_on: "2026-12-30",
    message: "6.2절 위주로 봐 주세요.",
    reviewers: [{ person: REVIEWER, requested_at: null, done_at: null }],
    created_by: WRITER,
    created_at: "2026-12-22T09:00:00+09:00",
    sent_by: WRITER,
    sent_at: "2026-12-22T09:05:00+09:00",
    closed_by: null,
    closed_at: null,
    closed_reason: null,
    actions: [],
    ...extra,
  };
}
