// AI(번역 초안 · 번역 확인) API 호출과 응답 꼴 — docs/architecture/ai-api.md 그대로. 무엇이 남았고 내가 어느 언어를 쓸 수 있는지는 서버가 AiState로 보내고 화면은 그것만 그린다.
// 모델을 부르는 길(draft · check)은 묶음 하나에 수십 초가 걸린다 — signal로 끊으면 서버도 모델 연결을 끊는다. 초안의 확인 · 버리기는 모델을 부르지 않아 AI가 꺼져도 된다.
import { apiFetch } from "./api";
import type { DocLang } from "./api-documents";
import type { PairRow } from "./api-pairs";

/** 내가 쓸 수 있는 언어 하나 — 번역 안 한 블록의 수와 그 묶음(블록 표지). 한 요청에 한 묶음을 보낸다 */
export interface DraftWork {
  lang: DocLang;
  blocks: number;
  batches: string[][];
}

export interface AiState {
  is_on: boolean; // 거짓이면 만들기 · 번역 확인을 그리지 않는다(초안 확인 · 문제없음은 그대로)
  can_check: boolean; // 번역 확인 · 문제없음을 누를 수 있다
  drafts: DraftWork[]; // 내가 쓸 수 있는 언어만 — 초안의 확인 · 버리기도 이 언어에만
  check: AiCheckState;
}

/** 물을 수 없어 뺀 짝의 까닭 — 문구는 pairs.ai.skipped.<code>. 서버가 먼저 새 까닭을 더해도 화면은 코드 이름으로 */
export type CheckSkipReason = "missing" | "same_text" | "other_kind" | "other_shape" | "draft" | "too_long";

export interface AiCheckState {
  seen: number; // 본 짝 — 의심이 없는 것도
  suspects: number; // 닫지 않은 의심
  unseen: number; // 안 본 짝 — 권한과 상관없이 센 수(읽기만 하는 사람 · 얼린 판은 batches가 비어도 있다). "안 본 짝 n"은 이것만 쓴다
  skipped: Readonly<Record<string, number>>; // 물을 수 없어 뺀 짝 — 까닭마다 수
  batches: string[][]; // 아직 안 본 짝의 묶음 — 물을 수 있는 사람에게만
}

/** 못 만든 까닭 — 문구는 ai.reason.<code> */
export type DraftFailure = "no_reply" | "empty" | "same" | "language" | "long" | "marks" | "icons" | "links" | "shape" | "too_long" | "changed";

export interface BlockFailure {
  block_id: string;
  reason: DraftFailure;
}

/** 묶음 하나의 답 — rows는 바뀐 행만, state는 넣은 뒤에 남은 수와 묶음 */
export interface AiRunResult {
  rows: PairRow[];
  failed: BlockFailure[];
  state: AiState;
}

export interface DraftBatchInput {
  lang: DocLang;
  block_ids: string[];
  run: string; // 한 번 돌리기의 이름(임의 글, 40자까지) — 같은 이름의 첫 쓰기만 저장 기록을 남긴다
}

export type DraftAction = "confirm" | "discard";

export const SETTLE_LIMIT = 2000; // 블록 — 한 요청에 확인하거나 버릴 수 있는 수(계약). 넘으면 422라 나눠 보낸다

/** 화면에서 나란히 본 두 글의 해시 — 그사이 하나라도 바뀌었으면(또는 버리려는데 이미 확인됐으면) 서버가 건너뛴다. 둘 다 있어야 하고 하나라도 빠지면 422 */
export interface SeenBlock {
  block_id: string;
  hash: string; // 확인하거나 버릴 글
  partner_hash: string | null; // 다른 언어의 글 — 그 언어에 없는 블록이면 null
}

export interface SettleDraftsResult {
  rows: PairRow[]; // 보낸 블록 모두의 지금 행 — 건너뛴 것도, 지워진 블록은 빠진다
  changed: string[]; // 건너뛴 블록 — 까닭은 rows의 지금 글과 견줘 안다(pairs-model explainChanged)
  state: AiState;
}

/** 모델에게 답을 받지 못한 까닭 — 문구는 rule.ai_unavailable.<까닭> */
export type AiFailure = "timeout" | "refused" | "bad_reply";

/** 점검 보고서의 도움 — 제안만 한다. 하나를 못 받았으면 failed에 그 까닭이 있고 나머지는 들어 있다 */
export interface ReportHelp {
  summary: { ko: string; en: string } | null; // 어디에 어떤 할 일이 몰려 있는지 한두 문장 — 글로만 그린다
  fixes: ReportFix[]; // 열둘까지, 문단마다 하나 — 앱이 얹어 보고 알린 문제가 사라진 것만
  terms: ReportTerm[]; // 여섯까지
  failed: AiFailure | null;
}

/** 한 문단의 수정안 — hash · partner_hash · texts를 그대로 savePieces(api-report.ts)에 보낸다 */
export interface ReportFix {
  block_id: string;
  lang: DocLang; // 고칠 쪽
  hash: string;
  partner_hash: string;
  note: { ko: string; en: string }; // 까닭 한 문장 — 모델이 그 언어로 쓰지 않았으면 ""
  before: string[]; // 그 쪽 문단의 글 조각 모두(지금 글)
  texts: string[]; // 고친 뒤의 조각 모두 — 바뀐 것은 before와 다른 자리다
}

/** 한 문서에서 두 가지 넘게 옮긴 용어 */
export interface ReportTerm {
  ko: string;
  en: string[]; // 많이 쓴 것부터
  places: { block_id: string; en: string; number: string }[]; // 그 용어가 선 문단과 거기서 쓴 이름, 조항 번호 — 스물까지
}

function buildInit(method: "POST" | "PATCH", body: unknown, signal?: AbortSignal): RequestInit {
  return { method, body: JSON.stringify(body), signal };
}

export function getAiState(revisionId: number): Promise<AiState> {
  return apiFetch<AiState>(`/api/ai/revisions/${revisionId}`);
}

/** 503 ai_busy(자리가 없다 — 잠시 뒤 다시) · ai_unavailable {reason}(모델이 답하지 않는다), 409 ai_off · revision_not_draft, 403 not_author */
export function draftBatch(revisionId: number, input: DraftBatchInput, signal: AbortSignal): Promise<AiRunResult> {
  return apiFetch<AiRunResult>(`/api/ai/revisions/${revisionId}/draft`, buildInit("POST", input, signal));
}

/** 거절은 draftBatch와 같고 403 not_allowed(그 판의 작성자도 관리자도 아님) */
export function checkBatch(revisionId: number, blockIds: string[], signal: AbortSignal): Promise<AiRunResult> {
  return apiFetch<AiRunResult>(`/api/ai/revisions/${revisionId}/check`, buildInit("POST", { block_ids: blockIds }, signal));
}

/** 점검 보고서의 도움을 묻는다 — 모델에 두 번 물어 1~2분 걸린다. 거절은 checkBatch와 같고, ai_unavailable은 물은 것이 모두 안 됐을 때만 */
export function askReportHelp(revisionId: number, signal: AbortSignal): Promise<ReportHelp> {
  return apiFetch<ReportHelp>(`/api/ai/revisions/${revisionId}/report`, { method: "POST", signal });
}

/** "문제없음"과 그 취소 — 404 pair_check_not_found(그사이 글이 바뀌어 결과가 없다 — 다시 읽는다), 403 not_allowed. AI가 꺼져도 된다 */
export function setPairCheckDismissed(checkId: number, dismissed: boolean): Promise<{ rows: PairRow[]; state: AiState }> {
  return apiFetch<{ rows: PairRow[]; state: AiState }>(`/api/ai/pair-checks/${checkId}`, buildInit("PATCH", { dismissed }));
}

/** 초안을 확인하거나(표시를 지움) 버린다(다른 언어의 사본으로 — 버리기 전 글은 저장 기록에 남는다) — 409 revision_not_draft, 403 not_author */
export function settleDrafts(revisionId: number, lang: DocLang, action: DraftAction, blocks: SeenBlock[]): Promise<SettleDraftsResult> {
  return apiFetch<SettleDraftsResult>(`/api/revisions/${revisionId}/sources/${lang}/drafts`, buildInit("POST", { action, blocks }));
}
