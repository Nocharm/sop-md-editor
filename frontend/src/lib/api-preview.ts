// 미리보기 · 번호 다시 매기기 · PDF · 그림 API 호출과 응답 꼴 — backend app/checks/router.py(PreviewOut · IssueOut · RenumberOut) · app/pdf/router.py · app/media/router.py 그대로.
// 글 위치(TextEdit)와 줄(0부터)은 보낸 글(줄바꿈 \n) 기준 UTF-16 — CodeMirror 글과 같아 바꾸지 않는다.
import { apiFetch, apiFetchBlob } from "./api";
import type { DocLang, TextEdit } from "./api-documents";

export type IssueSeverity = "block" | "warn";

/** 검사 하나 — 막음(block)은 판을 얼리지 못하게 하고 경고(warn)는 알리기만 한다. fix는 그대로 얹으면 고쳐지는 서버 고침 */
export interface Issue {
  code: string;
  severity: IssueSeverity;
  line: number;
  args: Record<string, string | number>;
  block_id: string | null;
  fix: TextEdit[];
}

export interface BlockInfo {
  id: string | null;
  kind: "heading" | "paragraph" | "table" | "fence";
  line_start: number;
  line_end: number; // 제외(markdown-it map)
}

export interface PreviewOut {
  html: string;
  checks: Issue[];
  blocks: BlockInfo[];
}

export interface RenumberOut {
  edits: TextEdit[];
}

function buildSourceInit(lang: DocLang, source: string, signal?: AbortSignal): RequestInit {
  return { method: "POST", body: JSON.stringify({ lang, source }), signal };
}

/** 저장하지 않는다 — 지금 편집기의 글을 판의 규칙 묶음으로 그리고 검사한다 */
export function createPreview(revisionId: number, lang: DocLang, source: string, signal?: AbortSignal): Promise<PreviewOut> {
  return apiFetch<PreviewOut>(`/api/revisions/${revisionId}/preview`, buildSourceInit(lang, source, signal));
}

export function createRenumberEdits(revisionId: number, lang: DocLang, source: string): Promise<RenumberOut> {
  return apiFetch<RenumberOut>(`/api/revisions/${revisionId}/renumber`, buildSourceInit(lang, source));
}

/** 초안은 DRAFT 물자국으로 그때그때 조판, 얼린 · 발행 판은 보관본. 저장 이름은 서버가 짓는다 */
export function fetchRevisionPdf(revisionId: number, lang: DocLang): Promise<{ blob: Blob; fileName: string | null }> {
  return apiFetchBlob(`/api/revisions/${revisionId}/pdf?lang=${lang}`);
}

export function buildAssetImagePath(assetId: string): string {
  return `/api/assets/${encodeURIComponent(assetId)}`;
}

export function buildIconImagePath(key: string): string {
  return `/api/icons/${encodeURIComponent(key)}/image`;
}
