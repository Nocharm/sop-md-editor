// Word 들여오기 API 호출과 응답 꼴 — docs/architecture/word-import-api.md 그대로(backend app/imports/router.py).
// 판정(배치 · 보고 · 검사 수 · 만들 수 있는지)은 모두 서버가 보낸 칸이고 화면은 그리기만 한다. 올리기는 multipart라 Content-Type을 브라우저가 정한다.
import { apiFetch, apiFetchBlob } from "./api";
import type { DocLang, PrintFile, ReimportMode, RevisionDetail, SourceMeta } from "./api-documents";
import type { PreviewOut } from "./api-preview";

export type ImportLayout = "ko_only" | "en_only" | "sets_ko_en" | "sets_en_ko" | "interleaved" | "columns";
export type ImportState = "read" | "created";
export type HeadName = "doc_no" | "title" | "type" | "rev" | "dept";
export type HeadOrigin = "header" | "cover" | "title" | "line" | "file_name" | "core" | "";
export type ImportImageKind = "png" | "jpeg" | "emf" | "wmf" | "gif" | "bmp";

export interface HeadValue {
  value: string;
  origin: HeadOrigin;
}

/** 만든 뒤에만 — 그 블록이 지금 저장된 원문에 그대로 · 고쳐짐 · 지워짐 */
export type BlockState = "same" | "edited" | "gone";

export interface ReportItem {
  code: string; // 문구는 import.<code> — 모르는 코드는 코드 글자 그대로
  level: "must" | "note";
  lang: DocLang | null;
  block_id: string | null;
  line: number | null; // 만든 뒤에는 지금 저장된 원문의 줄 — 지워졌으면 null
  text: string;
  count: number;
  block_state?: BlockState | null; // 자리가 없던 보고 · 만들기 전에는 null
}

export interface HeadChange {
  lang: DocLang;
  name: HeadName;
  current: string;
  word: string;
}

/** 다시 들여올 판의 지금 모습 — 적용은 여기 온 version · 갈래를 그대로 보낸다 */
export interface ReimportTarget {
  document_id: number;
  revision_id: number;
  doc_no: string | null;
  title: string;
  rev: string | null;
  mode: ReimportMode;
  refusal: "not_allowed" | "import_not_allowed_now" | "import_no_shared_lang" | null; // 지금 적용할 수 없는 까닭 — 문구 rule.<까닭>. 겹치는 언어가 없는 것은 배치를 잘못 읽은 것이면 바꿔 풀린다
  edited_revs: string[]; // 마지막으로 Word에서 온 판 뒤에 앱에서 고쳐 발행한 판들의 Rev. — 거기서 고친 것은 이번 Word에 없다
  sources: SourceMeta[];
  added_langs: DocLang[]; // 지금 판에 없는데 이번 Word에 있는 언어 — 더할지 넣지 않을지 적용 전에 묻고 new_lang으로 보낸다
  kept_langs: DocLang[]; // 이번 Word에 없어 그대로 두는 언어 — checks에는 이것도 온다
  broken_pairs: number; // 그대로 두는 언어에서 짝을 잃는 문단 수
  head: HeadChange[]; // Word의 값이 지금 판과 다른 머리 칸 — 지금 값을 지킨다
}

export type IconChoice = { action: "link"; key: string } | { action: "new"; key: string } | { action: "image" } | { action: "drop" };

export interface UnknownIcon {
  sha256: string;
  count: number;
  url: string;
  choice: IconChoice | null;
  from_alias: boolean; // choice가 전에 누가 이어 둔 것이고 이 사람은 아직 고르지 않았다 — "전에 이은 아이콘, 그림이 맞는지 보세요"로 보인다(만들기를 막지 않는다)
}

export interface ImportImage {
  asset_id: string;
  kind: ImportImageKind;
  needs_png: boolean;
  width_mm: number;
  url: string;
}

export interface SameFile {
  document_id: number;
  doc_no: string | null;
  title: string;
  created_at: string;
}

export interface ImportView {
  id: number;
  file_name: string;
  size: number;
  state: ImportState;
  layout: ImportLayout;
  is_layout_pinned: boolean;
  langs: DocLang[];
  head: Partial<Record<DocLang, Record<HeadName, HeadValue>>>;
  report: ReportItem[];
  icons: UnknownIcon[];
  images: ImportImage[];
  images_pending: number;
  checks: Partial<Record<DocLang, { block: number; warn: number }>>;
  same_file: SameFile[];
  document_id: number | null;
  revision_id: number | null;
  has_file: boolean;
  print: PrintFile | null; // 함께 올린 출력물 PDF
  counts: Record<string, number>;
  target?: ReimportTarget | null; // 다시 들여올 읽기면 — 만들기 대신 적용한다
}

/** 지금 판에 없는 언어를 — 함께 더한다(뺄 수 없다) · 넣지 않는다 */
export type NewLangChoice = "add" | "leave_out";

export interface ApplyImportInput {
  versions: Partial<Record<DocLang, number>>; // 화면이 본 지금 원문들의 version — 판의 모든 언어
  layout: ImportLayout;
  mode: ReimportMode;
  new_lang?: NewLangChoice; // added_langs가 있을 때만 — 없이 보내면 서버가 거절한다(import_new_lang)
}

export interface CreateImportDocumentInput {
  kind: string;
  dept_code: string | null;
  created_lang: DocLang;
  layout: ImportLayout; // 화면이 본 배치 — 다르면 서버가 409 import_changed
  head: Partial<Record<DocLang, { doc_no: string; title: string; rev: string; dept: string }>>;
}

/** 미리보기 답 — 미리보기와 같은 꼴이고 화면은 html만 쓴다 */
export type ImportPreviewOut = Pick<PreviewOut, "html"> & Partial<PreviewOut>;

function importPath(id: number, rest = ""): string {
  return `/api/imports/${id}${rest}`;
}

function jsonInit(method: string, body: unknown): RequestInit {
  return { method, body: JSON.stringify(body) };
}

/** 올린 파일을 격리 자식이 읽는다(60초까지) — signal로 기다리기를 멈출 수 있다(서버는 이미 읽고 있을 수 있다) */
export function uploadImport(file: File, signal?: AbortSignal): Promise<ImportView> {
  const form = new FormData();
  form.append("file", file);
  return apiFetch<ImportView>("/api/imports", { method: "POST", body: form, signal });
}

/** 이미 있는 판에 다시 들여올 읽기 — 할 수 없는 때면 서버가 파일을 읽기 전에 거절한다. 미리보기에서 만들기 대신 적용한다 */
export function uploadReimport(revisionId: number, file: File, signal?: AbortSignal): Promise<ImportView> {
  const form = new FormData();
  form.append("file", file);
  return apiFetch<ImportView>(`/api/imports/for-revision/${revisionId}`, { method: "POST", body: form, signal });
}

export function getImport(id: number): Promise<ImportView> {
  return apiFetch<ImportView>(importPath(id));
}

export function deleteImport(id: number): Promise<void> {
  return apiFetch<void>(importPath(id), { method: "DELETE" });
}

export function changeImportLayout(id: number, layout: ImportLayout): Promise<ImportView> {
  return apiFetch<ImportView>(importPath(id, "/layout"), jsonInit("PUT", { layout }));
}

export function getImportPreview(id: number, lang: DocLang, signal?: AbortSignal): Promise<ImportPreviewOut> {
  return apiFetch<ImportPreviewOut>(importPath(id, `/preview?lang=${lang}`), { signal });
}

export function buildImportImagePath(id: number, assetId: string): string {
  return importPath(id, `/images/${encodeURIComponent(assetId)}`);
}

/** 바꾸기 전 그림 바이트(서버가 바꾼 PNG를 올려 받았으면 그것) */
export function fetchImportImage(id: number, assetId: string): Promise<{ blob: Blob; fileName: string | null }> {
  return apiFetchBlob(buildImportImagePath(id, assetId));
}

export function putImportImage(id: number, assetId: string, png: Blob): Promise<ImportView> {
  return apiFetch<ImportView>(buildImportImagePath(id, assetId), { method: "PUT", body: png, headers: { "Content-Type": "image/png" } });
}

/** 브라우저가 바꾸지 못한 그림을 포기한다 — 그 자리는 "그림을 넣으세요" 문단이 된다(계약에 W6가 더한 줄) */
export function skipImportImage(id: number, assetId: string): Promise<ImportView> {
  return apiFetch<ImportView>(buildImportImagePath(id, assetId), { method: "DELETE" });
}

/** 보낸 것만 바꾼다 */
export function putImportIcons(id: number, choices: Record<string, IconChoice>): Promise<ImportView> {
  return apiFetch<ImportView>(importPath(id, "/icons"), jsonInit("PUT", { choices }));
}

export function applyImport(id: number, input: ApplyImportInput): Promise<{ document_id: number; revision_id: number }> {
  return apiFetch<{ document_id: number; revision_id: number }>(importPath(id, "/apply"), jsonInit("POST", input));
}

/** 원래 Word와 대조를 끝냈다 — versions는 이 사람이 편집 화면에서 본 원문들의 version(판의 모든 언어, 열어 보지 않은 언어는 0). 원문은 바뀌지 않는다 */
export function confirmImport(id: number, versions: Partial<Record<DocLang, number>>): Promise<RevisionDetail> {
  return apiFetch<RevisionDetail>(importPath(id, "/confirm"), jsonInit("POST", { versions }));
}

export function createImportDocument(id: number, input: CreateImportDocumentInput): Promise<{ document_id: number; revision_id: number }> {
  return apiFetch<{ document_id: number; revision_id: number }>(importPath(id, "/document"), jsonInit("POST", input));
}
