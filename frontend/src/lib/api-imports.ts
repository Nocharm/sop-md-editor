// Word 들여오기 API 호출과 응답 꼴 — docs/architecture/word-import-api.md 그대로(backend app/imports/router.py).
// 판정(배치 · 보고 · 검사 수 · 만들 수 있는지)은 모두 서버가 보낸 칸이고 화면은 그리기만 한다. 올리기는 multipart라 Content-Type을 브라우저가 정한다.
import { apiFetch, apiFetchBlob } from "./api";
import type { DocLang, RevisionDetail } from "./api-documents";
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
  counts: Record<string, number>;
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

/** 원래 Word와 대조를 끝냈다 — versions는 화면이 본 원문들의 version(판의 모든 언어). 원문은 바뀌지 않는다 */
export function confirmImport(id: number, versions: Partial<Record<DocLang, number>>): Promise<RevisionDetail> {
  return apiFetch<RevisionDetail>(importPath(id, "/confirm"), jsonInit("POST", { versions }));
}

export function createImportDocument(id: number, input: CreateImportDocumentInput): Promise<{ document_id: number; revision_id: number }> {
  return apiFetch<{ document_id: number; revision_id: number }>(importPath(id, "/document"), jsonInit("POST", input));
}
