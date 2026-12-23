// 판 흐름(얼림 · 얼림 풀기 · 발행 · 다음 판) · 블록 비교 · 사건 API 호출과 응답 꼴 — backend app/documents/router.py · schemas.py 그대로.
import { ApiError, apiFetch } from "./api";
import type { DocLang, RevisionDetail } from "./api-documents";

/** 얼림이 409 checks_blocking으로 막힐 때 서버가 주는 한 줄 — 언어 · 코드 · 줄(0부터) · 문구 변수 */
export interface FreezeBlocker {
  lang: DocLang;
  code: string;
  line: number;
  args: Record<string, string | number>;
}

export type BlockStatus = "same" | "changed" | "added" | "removed" | "moved";
export type WordOp = "same" | "add" | "del";
export type Word = [WordOp, string];

export type FlowNoteKind = "added" | "removed" | "changed";

/** backend FlowNoteOut — 비교 그림에 표시한 상자 · 화살표 하나를 말로(스크린 리더용). 화살표 글은 "나간 상자 → 들어간 상자: 글" */
export interface FlowNote {
  kind: FlowNoteKind;
  part: "box" | "arrow";
  text: string;
  /** 상자만 — 종류만 바뀐 상자는 글이 두 쪽에서 같아 말에 종류가 든다 */
  box_kind: "process" | "decision" | "terminal" | null;
}

/** backend BlockDiffOut — words는 changed만, 이어 붙이면 양쪽 원문. 한도를 넘은 블록은 del 하나 + add 하나로 온다 */
export interface BlockDiff {
  status: BlockStatus;
  block_id: string | null;
  old_source: string | null;
  new_source: string | null;
  old_html: string | null;
  new_html: string | null;
  words: Word[] | null;
  /** 흐름도 짝에서 상자 · 화살표 · 글은 같고 자리(칸) · 방향만 바뀜 */
  layout_only: boolean;
  /** 둘 다 그릴 수 있는 흐름도가 바뀐 짝만 — 각 그림(미리보기 HTML)에 표시한 것. 없으면 null */
  old_marks: FlowNote[] | null;
  new_marks: FlowNote[] | null;
}

export interface CompareSide {
  label: string; // 화면 언어와 상관없는 이름표("Rev. 5.0")
  revision_id: number;
  snapshot: { version: number; reason: string; saved_at: string } | null; // 저장 기록의 글이면
}

export interface CompareResult {
  document: { id: number; doc_no: string | null; title: string; kind: string };
  old: CompareSide;
  new: CompareSide;
  blocks: BlockDiff[];
}

export interface RevisionEvent {
  kind: string;
  actor: string;
  actor_name: string; // 직원 표에 없으면 빈 글
  at: string;
  payload: Record<string, unknown>;
}

export interface PublishDates {
  approved_on: string; // YYYY-MM-DD
  effective_on: string;
}

function postJson(body?: unknown): RequestInit {
  return body === undefined ? { method: "POST" } : { method: "POST", body: JSON.stringify(body) };
}

export function freezeRevision(revisionId: number): Promise<RevisionDetail> {
  return apiFetch<RevisionDetail>(`/api/revisions/${revisionId}/freeze`, postJson());
}

export function unfreezeRevision(revisionId: number, reason: string): Promise<RevisionDetail> {
  return apiFetch<RevisionDetail>(`/api/revisions/${revisionId}/unfreeze`, postJson({ reason }));
}

export function publishRevision(revisionId: number, dates: PublishDates): Promise<RevisionDetail> {
  return apiFetch<RevisionDetail>(`/api/revisions/${revisionId}/publish`, postJson(dates));
}

export function openNextRevision(documentId: number, rev: string): Promise<RevisionDetail> {
  return apiFetch<RevisionDetail>(`/api/documents/${documentId}/revisions`, postJson({ rev }));
}

/** oldRef · newRef는 `rev-<판 id>`(그 판의 지금 원문) 또는 `snap-<기록 id>` */
export function compareSources(lang: DocLang, oldRef: string, newRef: string): Promise<CompareResult> {
  const query = new URLSearchParams({ lang, old: oldRef, new: newRef });
  return apiFetch<CompareResult>(`/api/compare?${query.toString()}`);
}

export function listEvents(revisionId: number): Promise<RevisionEvent[]> {
  return apiFetch<RevisionEvent[]>(`/api/revisions/${revisionId}/events`);
}

/** 얼림 거절이 막는 검사 때문이면 그 목록(쓸 수 없는 목록은 빈 목록), 다른 거절이면 null */
export function readFreezeBlockers(error: unknown): FreezeBlocker[] | null {
  if (!(error instanceof ApiError) || error.code !== "checks_blocking") return null;
  const { issues } = error.context;
  return Array.isArray(issues) ? (issues as FreezeBlocker[]) : [];
}
