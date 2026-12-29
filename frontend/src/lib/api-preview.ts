// 미리보기 · 표 격자 · PDF · 그림 API 호출과 응답 꼴 — backend app/checks/router.py(PreviewOut · IssueOut · ParseTableOut) · app/pdf/router.py · app/media/router.py 그대로.
// 글 위치(TextEdit)와 줄(0부터)은 보낸 글(줄바꿈 \n) 기준 UTF-16 — CodeMirror 글과 같아 바꾸지 않는다.
import { apiFetch, apiFetchBlob } from "./api";
import type { DocLang, TextEdit } from "./api-documents";
import type { TableGrid } from "./table-grid-model";

export type IssueSeverity = "block" | "warn" | "suspect";

/** 검사 하나 — 막음(block)은 판을 얼리지 못하게 하고 경고(warn)는 알리기만 한다. 의심(suspect, AI 번역 확인)은 얼림도 경고 수도 건드리지 않는 셋째 무게다. fix는 그대로 얹으면 고쳐지는 서버 고침 */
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

/** 번호가 붙는 줄 — 번호는 원문에 없고 서버가 센다 */
export interface NumberedLine {
  line: number;
  label: string; // "5.3.1"
  depth: number;
  kind: "heading" | "step";
}

/** 문서 안 링크가 가리킬 수 있는 곳 — 문서 차례 */
export interface LinkTarget {
  id: string; // 블록 표지
  kind: "heading" | "step" | "table" | "figure" | "flowchart";
  label: string; // 조항 번호, 없으면 ""
  text: string; // 제목 · 단계의 글, 표의 제목, 그림의 캡션 — 80자까지
  line: number;
}

/** 아직 비어 있는 장의 제목 줄과 템플릿의 안내 글 — 편집기가 제목 아래에 흐리게 보인다(원문 · HTML에는 없다) */
export interface ChapterGuide {
  line: number;
  text: string;
}

/** 표 하나의 열 폭(설계 S28) — 서버가 구분 줄의 줄표에서 읽거나 내용에 맞춘 값이고, 미리보기의 <col>과 같다 */
export interface TableWidths {
  line: number; // 구분 줄
  shares: number[]; // 열마다 %, 합이 100
  is_auto: boolean; // 줄표가 모두 셋이라 내용에 맞춘 것
  min_share: number | null; // 열 하나를 좁힐 수 있는 끝(%) — null이면 열이 너무 많아 늘 고르게 나눈다(끌 수 없다)
}

/** 블록 하나의 보이는 글이 원문 어디에서 왔는지 — 자리를 모르는 블록(흐름도 등)은 답에 없다 */
export interface TextPlace {
  line: number; // 블록의 첫 줄 — 그린 요소의 data-line
  length: number; // 보이는 글(readBlockText)의 길이 — 다르면 쓰지 않는다
  spans: [at: number, size: number, from: number, to: number][]; // 글의 자리 · 길이 → 원문의 처음 · 끝. 두 길이가 같으면 글자마다, 다르면 양 끝만 맞는다
}

export interface PreviewOut {
  html: string;
  checks: Issue[];
  blocks: BlockInfo[];
  numbers: NumberedLine[];
  targets: LinkTarget[];
  guides: ChapterGuide[];
  tables: TableWidths[]; // 문서 차례
  texts: TextPlace[]; // 문서 차례
}

export interface ParseTableOut {
  grid: TableGrid;
  issues: Issue[]; // 병합 표시가 틀린 표 — 그 표는 병합 없이 온다
}

function buildSourceInit(lang: DocLang, source: string, signal?: AbortSignal): RequestInit {
  return { method: "POST", body: JSON.stringify({ lang, source }), signal };
}

/** 저장하지 않는다 — 지금 편집기의 글을 판의 규칙 묶음으로 그리고 검사한다 */
export function createPreview(revisionId: number, lang: DocLang, source: string, signal?: AbortSignal): Promise<PreviewOut> {
  return apiFetch<PreviewOut>(`/api/revisions/${revisionId}/preview`, buildSourceInit(lang, source, signal));
}

/** 맨 위 표 하나(앞의 표지 줄은 된다)를 격자로 — 목록 · 인용 · 상자 안 표 · 들여쓴 표 · 표 밖 글은 422 not_a_table(글로 고친다) */
export function parseTable(markdown: string): Promise<ParseTableOut> {
  return apiFetch<ParseTableOut>("/api/dialect/tables/parse", { method: "POST", body: JSON.stringify({ markdown }) });
}

/** 격자를 파이프 표로 — 서버가 이스케이프 · 병합 표시 · 열 너비를 쓴다. 꼴이 틀리면 422 grid_invalid */
export async function formatTables(grids: readonly TableGrid[]): Promise<string[]> {
  const { markdown } = await apiFetch<{ markdown: string[] }>("/api/dialect/tables/format", { method: "POST", body: JSON.stringify({ grids }) });
  return markdown;
}

/** 구분 줄 하나를 이 폭(%)이 나오는 줄표로 고쳐 쓴 줄 — shares가 null이면 다시 자동. 줄 머리 · 맞춤은 그대로다. 구분 줄이 아니거나 열 수가 다르면 422 not_a_table */
export async function writeDelimiter(line: string, shares: readonly number[] | null): Promise<string> {
  const written = await apiFetch<{ line: string }>("/api/dialect/tables/delimiter", { method: "POST", body: JSON.stringify({ line, shares }) });
  return written.line;
}

/** 판의 PDF 한 파일 — 두 언어면 영어 세트 → 한국어 세트(backend D28). 초안은 DRAFT 물자국으로 그때그때 조판, 얼린 · 발행 판은 보관본. 저장 이름은 서버가 짓는다 */
export function fetchRevisionPdf(revisionId: number): Promise<{ blob: Blob; fileName: string | null }> {
  return apiFetchBlob(`/api/revisions/${revisionId}/pdf`);
}

export function buildAssetImagePath(assetId: string): string {
  return `/api/assets/${encodeURIComponent(assetId)}`;
}

export function buildIconImagePath(key: string): string {
  return `/api/icons/${encodeURIComponent(key)}/image`;
}
