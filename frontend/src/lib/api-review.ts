// 검토(차수 · 의견 · 받기) API 호출과 응답 꼴 — docs/architecture/review-api.md 그대로. 누가 무엇을 할 수 있는지는 서버가 actions로 보내고 화면은 그것만 그린다.
// 글 위치는 UTF-16 · 줄은 0부터. 받기 · 받기 취소의 edits는 보낸 version의 저장된 글 기준이라 편집기가 서버 고침처럼 얹는다.
import { apiFetch } from "./api";
import type { DocLang, TextEdit } from "./api-documents";

export interface ReviewPerson {
  login_id: string;
  name: string; // 직원 행이 없으면 이름 · 부서 넷은 ""
  korean_name: string;
  department: string;
  korean_dept: string;
}

// ── 차수

export type RoundState = "draft" | "open" | "closed";
export type RoundAction = "edit" | "send" | "discard" | "close" | "done" | "undo_done";

export interface ReviewerView {
  person: ReviewPerson;
  requested_at: string | null; // 검토 요청 메일을 줄에 넣은 때(메일이 꺼졌으면 null)
  done_at: string | null; // "검토 끝"을 누른 때
}

export interface RoundView {
  id: number;
  no: number; // 판마다 1, 2, …
  state: RoundState;
  due_on: string | null; // YYYY-MM-DD(KST), 초안에서는 비어 있을 수 있다
  message: string;
  reviewers: ReviewerView[];
  created_by: ReviewPerson;
  created_at: string;
  sent_by: ReviewPerson | null;
  sent_at: string | null;
  closed_by: ReviewPerson | null;
  closed_at: string | null;
  closed_reason: "closed" | "frozen" | null;
  actions: RoundAction[];
}

/** comment · suggest = 지금 이 사람이 새 의견 · 고침 제안을 남길 수 있다 */
export type ReviewAction = "open_round" | "comment" | "suggest";
export type OpenCounts = Partial<Record<DocLang, number>>;

export interface ReviewOverview {
  rounds: RoundView[]; // 새 차수부터. 초안 차수는 여닫을 수 있는 사람에게만 온다
  actions: ReviewAction[];
  open_counts: OpenCounts;
  is_mail_on: boolean;
  review_url: string | null;
}

/** 지금 차수(초안 · 열림) — 차수 칩이 그린다 */
export interface ActiveRound {
  no: number;
  state: "draft" | "open";
  due_on: string | null;
}

/** RevisionOut.review — 판 목록 · 편집 화면 머리가 쓴다 */
export interface RevisionReviewSummary {
  round: ActiveRound | null;
  open_counts: OpenCounts;
}

// ── 의견

export type ThreadKind = "comment" | "suggestion" | "follow_up";
export type ThreadState = "open" | "accepted" | "rejected" | "resolved";
export type ThreadAction = "accept" | "unaccept" | "reject" | "resolve" | "reopen" | "reply";

export interface ThreadAnchor {
  state: "ok" | "stale" | "general"; // general = 문서 전체 의견
  reason: "block_missing" | "text_changed" | null; // stale일 때만
  block_id: string | null;
  block_line: number | null; // 지금 저장된 원문에서 그 블록의 첫 줄, 블록이 없으면 null
  text_start: number | null; // 블록 글 안(lib/block-text.ts). 블록 전체 · 낡음이면 null
  text_end: number | null;
  source_from: number | null; // 원문 안 — 편집 화면이 칠한다(블록 전체면 그 글 모두). 못 옮기면 null(블록 줄로 간다)
  source_to: number | null;
}

export interface ThreadMessage {
  id: number;
  author: ReviewPerson;
  body: string; // 고침 제안의 첫 글은 빈 글일 수 있다(까닭은 선택)
  created_at: string;
  edited_at: string | null;
  actions: ("edit" | "delete")[]; // 자기 글이고 뒤에 답글이 없을 때
}

/** follow_up만 — 다른 언어에서 받았거나 반영한 것 */
export interface ThreadOrigin {
  thread_id: number;
  lang: DocLang;
  quote: string;
  suggestion_text: string | null; // 받은 제안 글(is_undone이면 받았다가 취소한 글), null = 의견을 "반영함"으로 닫음
  is_undone: boolean; // 그 받기가 취소됐다 — "따라 고치세요"가 아니라 "이미 따라 고쳤으면 되돌리세요"
}

export interface ThreadView {
  id: number;
  revision_id: number;
  lang: DocLang;
  kind: ThreadKind;
  state: ThreadState;
  round_no: number | null;
  anchor: ThreadAnchor;
  quote: string; // "" = 블록 전체 또는 문서 전체
  suggestion_text: string | null; // suggestion만, "" = 지우기
  apply_blocked: "stale" | "markup" | "too_long" | null; // 열린 제안을 서버가 못 넣는 까닭 — 이때 actions에 accept가 없다. too_long = 원문이 글자 수 한도를 넘게 된다
  is_applied: boolean; // resolved 가운데 "반영함"으로 닫음
  origin: ThreadOrigin | null;
  created_by: ReviewPerson;
  created_at: string;
  closed_by: ReviewPerson | null;
  closed_at: string | null;
  messages: ThreadMessage[]; // 오래된 것부터. follow_up은 비어 있을 수 있다
  actions: ThreadAction[];
}

export interface ThreadsView {
  versions: Partial<Record<DocLang, number>>; // 닻을 푼 원문의 version
  threads: ThreadView[]; // 원문 차례, 문서 전체는 맨 앞 · 낡은 것은 맨 뒤
}

/** 받기 · 받기 취소의 답 — version은 새 원문의 것 */
export interface AppliedView {
  thread: ThreadView;
  version: number;
  edits: TextEdit[];
  saved_at: string;
}

/** 나에게 열린 차수 — 홈 "검토 요청" */
export interface AssignedView {
  revision_id: number;
  document: { id: number; doc_no: string | null; title: string; kind: string };
  seq: number;
  rev: string | null;
  langs: DocLang[];
  round: { id: number; no: number; due_on: string; sent_at: string };
  requested_by: ReviewPerson;
  done_at: string | null;
}

// ── 보내는 꼴

export interface CreateRoundInput {
  reviewers: string[];
  due_on: string | null;
  message: string;
  send: boolean; // 거짓이면 초안으로 둔다
}

/** reviewers는 바뀐 것만이 아니라 전체 목록 */
export type UpdateRoundInput = Partial<Pick<CreateRoundInput, "reviewers" | "due_on" | "message">>;

/** 고른 글의 자리 — 블록 표지 · 고른 글 · 앞뒤 문맥 · 블록 글 안 처음 자리(lib/block-text.ts가 만든다) */
export interface AnchorInput {
  block_id: string;
  quote: string;
  prefix: string;
  suffix: string;
  start: number;
}

export interface CreateThreadInput {
  lang: DocLang;
  kind: "comment" | "suggestion";
  anchor: AnchorInput | null; // null = 문서 전체 의견
  suggestion_text: string | null; // comment면 null
  body: string;
}

function buildInit(method: "POST" | "PATCH", body?: unknown): RequestInit {
  return body === undefined ? { method } : { method, body: JSON.stringify(body) };
}

export function getReviewOverview(revisionId: number): Promise<ReviewOverview> {
  return apiFetch<ReviewOverview>(`/api/revisions/${revisionId}/review`);
}

/** 409 review_round_active, 422 review_no_reviewers · review_due_required · review_due_past(보낼 때만) · review_reviewer_invalid {login_id, reason} */
export function createRound(revisionId: number, input: CreateRoundInput): Promise<RoundView> {
  return apiFetch<RoundView>(`/api/revisions/${revisionId}/review/rounds`, buildInit("POST", input));
}

export function updateRound(roundId: number, input: UpdateRoundInput): Promise<RoundView> {
  return apiFetch<RoundView>(`/api/review/rounds/${roundId}`, buildInit("PATCH", input));
}

export function sendRound(roundId: number): Promise<RoundView> {
  return apiFetch<RoundView>(`/api/review/rounds/${roundId}/send`, buildInit("POST"));
}

export function closeRound(roundId: number): Promise<RoundView> {
  return apiFetch<RoundView>(`/api/review/rounds/${roundId}/close`, buildInit("POST"));
}

/** 초안만 버린다 */
export function discardRound(roundId: number): Promise<void> {
  return apiFetch<void>(`/api/review/rounds/${roundId}`, { method: "DELETE" });
}

/** "검토 끝" · "검토 끝 취소" — 그 차수의 검토자만 */
export function setRoundDone(roundId: number, done: boolean): Promise<RoundView> {
  return apiFetch<RoundView>(`/api/review/rounds/${roundId}/done`, buildInit("POST", { done }));
}

/** lang이 없으면 모든 언어 */
export function listThreads(revisionId: number, lang?: DocLang): Promise<ThreadsView> {
  return apiFetch<ThreadsView>(`/api/revisions/${revisionId}/review/threads${lang ? `?lang=${lang}` : ""}`);
}

/** 422 review_anchor_not_found — 그 사이 원문이 바뀌어 고른 글이 없다 */
export function createThread(revisionId: number, input: CreateThreadInput): Promise<ThreadView> {
  return apiFetch<ThreadView>(`/api/revisions/${revisionId}/review/threads`, buildInit("POST", input));
}

/** 거절 · 닫힌 의견에 답글을 달면 서버가 다시 연다 */
export function addMessage(threadId: number, body: string): Promise<ThreadView> {
  return apiFetch<ThreadView>(`/api/review/threads/${threadId}/messages`, buildInit("POST", { body }));
}

/** suggestion_text는 고침 제안의 첫 글을 고칠 때만 */
export function updateMessage(messageId: number, input: { body: string; suggestion_text?: string }): Promise<ThreadView> {
  return apiFetch<ThreadView>(`/api/review/messages/${messageId}`, buildInit("PATCH", input));
}

/** 첫 글을 지우면 의견째 사라져 thread가 null */
export function deleteMessage(messageId: number): Promise<{ thread: ThreadView | null }> {
  return apiFetch<{ thread: ThreadView | null }>(`/api/review/messages/${messageId}`, { method: "DELETE" });
}

/** 제안 글을 원문에 넣는다 — version은 화면이 가진 저장된 원문의 것(다르면 409 version_conflict). suggestionText는 작성자가 카드에서 본 제안 글 그대로(다듬지 않는다) — 검토자가 그 사이 고쳤으면 409 review_suggestion_changed */
export function acceptThread(threadId: number, version: number, suggestionText: string): Promise<AppliedView> {
  return apiFetch<AppliedView>(`/api/review/threads/${threadId}/accept`, buildInit("POST", { version, suggestion_text: suggestionText }));
}

export function unacceptThread(threadId: number, version: number): Promise<AppliedView> {
  return apiFetch<AppliedView>(`/api/review/threads/${threadId}/unaccept`, buildInit("POST", { version }));
}

/** body는 까닭 — 답글로 남는다 */
export function rejectThread(threadId: number, body?: string): Promise<ThreadView> {
  return apiFetch<ThreadView>(`/api/review/threads/${threadId}/reject`, buildInit("POST", body ? { body } : {}));
}

/** applied가 참이면 "반영함" — 두 언어 판이면 다른 언어에 따라 고칠 것이 생긴다 */
export function resolveThread(threadId: number, input: { applied: boolean; body?: string }): Promise<ThreadView> {
  const { applied, body } = input;
  return apiFetch<ThreadView>(`/api/review/threads/${threadId}/resolve`, buildInit("POST", body ? { applied, body } : { applied }));
}

export function reopenThread(threadId: number): Promise<ThreadView> {
  return apiFetch<ThreadView>(`/api/review/threads/${threadId}/reopen`, buildInit("POST"));
}

/** 안 끝낸 것 먼저, 마감이 가까운 차례 */
export function listAssigned(): Promise<AssignedView[]> {
  return apiFetch<AssignedView[]>("/api/review/assigned");
}
