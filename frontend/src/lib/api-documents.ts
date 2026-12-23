// 문서 · 판 · 원문 · 저장 기록 · 종류 · 직원 · 부서 API 호출과 응답 꼴 — backend app/documents/schemas.py · directory · templates 그대로.
// 글 위치(TextEdit)는 UTF-16 code unit이라 브라우저 문자열 색인과 같다 — 변환하지 않는다.
import { apiFetch } from "./api";
import type { ReviewPerson, RevisionReviewSummary } from "./api-review";

/** 문서 언어 — 화면 언어(Lang)와 따로다 */
export type DocLang = "ko" | "en";
export type RevisionState = "draft" | "frozen" | "published";
/** 서버 판정(list_revision_actions) — 판 단추는 이 목록만 보고 그린다 */
export type RevisionAction = "freeze" | "unfreeze" | "publish" | "open_next";

export interface Author {
  lang: DocLang;
  login_id: string;
  name: string;
}

export interface RevisionSummary {
  id: number;
  seq: number;
  state: RevisionState;
  rev: string | null;
  authors: Author[];
  updated_at: string;
  is_imported_draft?: boolean; // Word에서 들여와 아직 원래 문서와 대조하지 않은 초안 — 이 칸이 없는 서버면 아닌 것으로 읽는다
}

/** 문서 번호로 읽은 EQUIS의 정보(docs/architecture/equis-api.md) — 버전 · 상태 글자는 EQUIS가 적은 그대로다 */
export interface EquisInfo {
  number: string;
  state: "found" | "not_found" | "unavailable" | "pending"; // pending = 아직 물은 적이 없다
  title: string; // 모르면 빈 글
  department: string;
  current: { version: string; status: string; approved_on: string | null; effective_on: string | null } | null;
  next: { version: string; status: string } | null; // 현행 위에서 승인 · 시행을 향해 가는 버전
  retired: { version: string; status: string; on: string | null } | null;
  url: string | null;
  checked_at: string | null;
}

/** 번호로 물은 답 — 처음 Rev.로 쓸 번호의 제안까지: 현행 다음 개정, EQUIS에 없는 번호면 1.0, 그 밖은 null */
export interface EquisLookup extends EquisInfo {
  next_rev: string | null;
}

/** 이 판의 Rev.가 EQUIS의 어느 버전인가 — 서버 판정 */
export interface EquisMatch {
  state: "current" | "in_progress";
  version: string; // EQUIS가 적은 그대로 — "5.0" · "Effective"
  status: string;
  approved_on: string | null;
  effective_on: string | null;
}

export interface DocumentRow {
  id: number;
  doc_no: string | null;
  title: string;
  kind: string;
  dept_code: string | null;
  revision: RevisionSummary;
  equis?: EquisInfo | null; // 조회가 꺼졌거나 문서 번호가 없으면 null
}

/** 홈의 내 할 일 하나(GET /api/me/todos) — 무엇이 할 일인지와 차례는 서버가 정한다 */
export interface Todo {
  kind: "review" | "publish" | "threads" | "import_check" | "register";
  document: { id: number; doc_no: string | null; title: string; kind: string };
  revision_id: number;
  rev: string | null;
  langs: DocLang[]; // review — 그 판에 있는 언어
  lang: DocLang | null; // threads — 의견이 달린 내 글의 언어
  thread_id: number | null; // threads — 가장 새 의견
  count: number; // threads — 열린 의견 · import_check — 필수 확인의 수
  suggestions: number; // threads — 그 가운데 수정 제안
  follow_ups: number; // threads — 그 가운데 함께 수정할 항목(다른 언어에서 반영한 것)
  person: ReviewPerson | null; // 함께 수정할 항목이면 없다
  due_on: string | null;
  at: string | null;
}

export interface SourceMeta {
  lang: DocLang;
  version: number;
  author_login: string;
  author_name: string;
  updated_at: string;
  updated_by: string;
}

/** 원본의 출력물(S14) — 작성자가 Word에서 PDF로 저장해 올린 파일 */
export interface PrintFile {
  name: string;
  size: number;
}

/** Word에서 들여온 판의 사정(docs/architecture/word-import-api.md) — 원래 Word 칸과 확정이 이것을 본다 */
export interface RevisionImport {
  import_id: number;
  is_confirmed: boolean;
  confirmed_by: ReviewPerson | null;
  confirmed_at: string | null;
  must_count: number; // 꼭 볼 것의 수
  has_file: boolean; // 이 글이 온 원래 Word가 남아 있다
  print: PrintFile | null; // 그 Word의 출력물 — 올리지 않았으면 null
  actions: ("confirm" | "delete_file" | "change_print")[]; // 서버 판정 — 지금 이 사람이 할 수 있는 것
}

/** 다시 들여오면 — 확정 전 초안의 원문을 바꾼다(replace) · 발행된 판 다음의 새 판 초안을 연다(next) */
export type ReimportMode = "replace" | "next";

/** 작성 → 검토 → 확정 → EQUIS 등록 · 승인 → 발행(backend documents/steps.py) — 늘 다섯이고 차례도 같다. now는 많아야 하나, skipped는 검토를 열지 않고 지나온 것 */
export type StepKey = "write" | "review" | "confirm" | "register" | "publish";
export interface RevisionStep {
  key: StepKey;
  state: "done" | "skipped" | "now" | "todo";
}

/** 바로 앞 판 — "이전 개정과 비교"가 갈 곳. 비교는 두 판에 다 있는 언어로만 된다 */
export interface PreviousRevision {
  id: number;
  rev: string | null;
  langs: DocLang[];
}

export interface RevisionDetail {
  id: number;
  document: { id: number; doc_no: string | null; title: string; kind: string };
  seq: number;
  state: RevisionState;
  rev: string | null;
  rule_set: { id: number; version: number };
  frozen_at: string | null;
  published_at: string | null;
  approved_on: string | null;
  effective_on: string | null;
  sources: SourceMeta[];
  actions: RevisionAction[];
  steps: RevisionStep[];
  addable_langs: DocLang[]; // 서버 판정(list_addable_langs) — 화면은 이것만 보고 "+ 언어"를 그린다(영어 → 한국어 차례)
  review: RevisionReviewSummary; // 지금 검토 차수(초안은 여닫을 수 있는 사람에게만)와 언어마다 열린 의견 수
  imported: RevisionImport | null; // 들여온 판이 아니면 null — 다음 판은 앞 판의 글을 베낀 것이라 null이다(원래 Word는 발행 때 지운다)
  previous: PreviousRevision | null; // 첫 판이면 null
  next_rev: string | null; // 다음 판을 열 수 있을 때만 — 서버가 제안하는 번호(제안할 수 없으면 빈 글)
  reimport: ReimportMode | null; // 서버 판정 — 이 사람이 지금 Word를 다시 들여올 수 있으면 무엇이 되나. 앱에서 고쳐 발행한 판(imported가 null)에도 있다
  equis?: EquisInfo | null;
  equis_match?: EquisMatch | null; // 발행 창의 날짜와 "EQUIS에서 승인됨"이 이것을 본다
}

export interface DocumentDetail {
  id: number;
  doc_no: string | null;
  title: string;
  kind: string;
  dept_code: string | null;
  created_by: string;
  created_at: string;
  equis?: EquisInfo | null;
  revisions: RevisionDetail[];
}

export interface SourceView {
  lang: DocLang;
  source: string;
  version: number;
  author_login: string;
  author_name: string;
  updated_at: string;
  can_write: boolean;
}

export interface TextEdit {
  start: number;
  end: number;
  text: string;
}

export interface SaveSourceResult {
  version: number;
  id_edits: TextEdit[];
  saved_at: string;
}

export interface Snapshot {
  id: number;
  version: number;
  reason: string;
  saved_by: string;
  saved_by_name: string; // 직원 표에 없으면 빈 글
  saved_at: string;
}

export interface SnapshotDetail extends Snapshot {
  source: string;
}

export interface CreateDocumentInput {
  kind: string;
  lang: DocLang;
  title: string;
  dept_code: string | null;
  doc_no?: string; // 비우면 번호 없이 시작한다
  rev?: string;
}

/** 종류 하나의 활성 규칙(GET /api/templates/{kind}) — 화면이 읽는 칸만. 규칙의 뜻(검사)은 서버가 본다 */
export interface TemplateView {
  kind: string;
  version: number;
  rules: { sections?: { items?: { key: string; names: Record<DocLang, string>; required: boolean; guide?: Partial<Record<DocLang, string>> }[] } };
  skeleton: Record<DocLang, string>;
  default_guide?: Record<DocLang, string>; // 안내를 비운 장에 보이는 글
}

export interface CreatedDocument {
  document_id: number;
  revision_id: number;
}

export interface DocKind {
  kind: string;
  version: number;
}

export interface Department {
  dept_code: string;
  name: string;
  name_ko: string;
}

export interface Employee {
  login_id: string;
  name: string;
  korean_name: string;
  department: string;
  korean_dept: string;
}

function jsonInit(method: string, body: unknown, signal?: AbortSignal): RequestInit {
  return { method, body: JSON.stringify(body), signal };
}

function sourcePath(revisionId: number, lang: DocLang): string {
  return `/api/revisions/${revisionId}/sources/${lang}`;
}

export function listDocuments(params: { q?: string; kind?: string } = {}): Promise<DocumentRow[]> {
  const query = new URLSearchParams();
  if (params.q) query.set("q", params.q);
  if (params.kind) query.set("kind", params.kind);
  const queryText = query.toString(); // URLSearchParams.size는 새 API라 오래된 브라우저에서 질의를 조용히 버린다
  const suffix = queryText ? `?${queryText}` : "";
  return apiFetch<DocumentRow[]>(`/api/documents${suffix}`);
}

/** 이 번호를 쓰는 문서 — 앞뒤 빈칸 · 대소문자는 서버가 접어 본다. 없으면 null */
export function getDocumentByNumber(docNo: string): Promise<DocumentRow | null> {
  return apiFetch<DocumentRow | null>(`/api/documents/by-number?${new URLSearchParams({ doc_no: docNo }).toString()}`);
}

export function listTodos(): Promise<Todo[]> {
  return apiFetch<Todo[]>("/api/me/todos");
}

/** 문서 번호 하나를 지금 조회한다(10분 안의 결과가 있으면 그것) — 503 equis_not_configured(꺼짐) · 422 equis_number_invalid */
export function lookUpEquis(number: string, options: { fresh?: boolean; signal?: AbortSignal } = {}): Promise<EquisLookup> {
  const query = new URLSearchParams({ number });
  if (options.fresh) query.set("fresh", "true");
  return apiFetch<EquisLookup>(`/api/equis/lookup?${query.toString()}`, { signal: options.signal });
}

export function getTemplate(kind: string): Promise<TemplateView> {
  return apiFetch<TemplateView>(`/api/templates/${encodeURIComponent(kind)}`);
}

export function createDocument(input: CreateDocumentInput): Promise<CreatedDocument> {
  return apiFetch<CreatedDocument>("/api/documents", jsonInit("POST", input));
}

export function getDocument(id: number): Promise<DocumentDetail> {
  return apiFetch<DocumentDetail>(`/api/documents/${id}`);
}

export function getRevision(revisionId: number): Promise<RevisionDetail> {
  return apiFetch<RevisionDetail>(`/api/revisions/${revisionId}`);
}

/** 둘째 언어 더하기(D23) — 서버가 지금 원문을 표지째 복사해 머리 lang만 바꾼다(작성자 = 더한 사람). 409 lang_exists · revision_not_draft, 403 not_allowed */
export function addSource(revisionId: number, lang: DocLang): Promise<SourceMeta> {
  return apiFetch<SourceMeta>(`/api/revisions/${revisionId}/sources`, jsonInit("POST", { lang }));
}

export function getSource(revisionId: number, lang: DocLang): Promise<SourceView> {
  return apiFetch<SourceView>(sourcePath(revisionId, lang));
}

export function saveSource(
  revisionId: number,
  lang: DocLang,
  body: { source: string; base_version: number },
  signal?: AbortSignal,
): Promise<SaveSourceResult> {
  return apiFetch<SaveSourceResult>(sourcePath(revisionId, lang), jsonInit("PUT", body, signal));
}

export function changeAuthor(revisionId: number, lang: DocLang, loginId: string): Promise<SourceMeta> {
  return apiFetch<SourceMeta>(`${sourcePath(revisionId, lang)}/author`, jsonInit("PUT", { login_id: loginId }));
}

export function listSnapshots(revisionId: number, lang: DocLang): Promise<Snapshot[]> {
  return apiFetch<Snapshot[]>(`${sourcePath(revisionId, lang)}/snapshots`);
}

export function getSnapshot(snapshotId: number): Promise<SnapshotDetail> {
  return apiFetch<SnapshotDetail>(`/api/snapshots/${snapshotId}`);
}

export function restoreSnapshot(
  revisionId: number,
  lang: DocLang,
  body: { snapshot_id: number; base_version: number },
): Promise<SaveSourceResult> {
  return apiFetch<SaveSourceResult>(`${sourcePath(revisionId, lang)}/restore`, jsonInit("POST", body));
}

export function listDocKinds(): Promise<DocKind[]> {
  return apiFetch<DocKind[]>("/api/doc-kinds");
}

export function listDepartments(): Promise<Department[]> {
  return apiFetch<Department[]>("/api/directory/departments");
}

/** deptCode는 그 부서와 아래 부서 사람만 — 차수 창의 "부서에서 고르기"는 q를 비우고 부른다. limit은 200까지(없으면 20) — 넘으면 422 */
export function searchEmployees(q: string, options: { deptCode?: string; limit?: number } = {}): Promise<Employee[]> {
  const query = new URLSearchParams({ q });
  if (options.deptCode) query.set("dept_code", options.deptCode);
  if (options.limit !== undefined) query.set("limit", String(options.limit));
  return apiFetch<Employee[]>(`/api/directory/employees?${query.toString()}`);
}
