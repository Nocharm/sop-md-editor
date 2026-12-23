// 언어 탭 · 같은 자리 전환(D26)의 순수 규칙 — 탭 차례(영어 먼저, U13), 오갈 다른 언어, URL ?top 읽기 · 커서 줄 높이 맞추기, Alt+L 판별, 편집기 주소.
// 어느 언어가 있고 더할 수 있는지 · 짝 줄은 서버가 정한다(sources · addable_langs · pair-line) — 여기는 그 값을 놓는 차례와 자리만.
import type { DocLang } from "./api-documents";

export const LANG_ORDER: readonly DocLang[] = ["en", "ko"]; // 탭 · 인쇄 · 짝 행 차례(U13) — backend PRINT_LANGS와 같은 차례
const MAX_TOP = 10000; // px — URL ?top의 위 한계(창 높이보다 넉넉히), 넘으면 버리고 가운데에 세운다

/** 영어 먼저 — 서버가 보낸 원문 차례와 상관없이 */
export function orderLangs(langs: readonly DocLang[]): DocLang[] {
  return LANG_ORDER.filter((lang) => langs.includes(lang));
}

/** Alt+L로 갈 다른 언어 — 언어가 하나면 null */
export function pickOtherLang(langs: readonly DocLang[], current: DocLang): DocLang | null {
  return orderLangs(langs).find((lang) => lang !== current) ?? null;
}

/** URL ?top — 0~10000 정수만(편집기 위에서 커서 줄까지 px), 그 밖은 undefined(편집기가 그 줄을 가운데에 세운다) */
export function parseTop(value: string | null): number | undefined {
  if (value === null || !/^\d{1,5}$/.test(value)) return undefined;
  const top = Number(value);
  return top <= MAX_TOP ? top : undefined;
}

/** 잰 줄 높이를 보이는 편집기 안으로 — 위로 지나간 줄은 맨 위, 아래로 벗어난 줄은 맨 아래 줄 자리(새 편집기에서도 보이게), 정수 px */
export function fitTop(top: number, viewHeight: number, lineHeight: number): number {
  const lowest = Math.max(0, viewHeight - lineHeight);
  return Math.round(Math.min(Math.max(top, 0), lowest));
}

export type LangShortcutKey = Pick<KeyboardEvent, "code" | "altKey" | "ctrlKey" | "metaKey" | "shiftKey">;

/** Alt+L(D26) — Alt만(Ctrl · Meta · Shift 없이), 글쇠는 자리(code)로: macOS Option+L은 ¬, 한국어 자판은 ㅣ를 key로 준다 */
export function isLangShortcut(event: LangShortcutKey): boolean {
  return event.code === "KeyL" && event.altKey && !event.ctrlKey && !event.metaKey && !event.shiftKey;
}

/** 짝 보기 — blockId가 있으면 그 문단의 행을 고른 채로 */
export function buildPairsHref(documentId: string, revisionId: number, blockId?: string): string {
  const path = `/documents/${documentId}/revisions/${revisionId}/pairs`;
  return blockId === undefined ? path : `${path}?${new URLSearchParams({ block: blockId }).toString()}`;
}

/** 판을 보는 다른 화면 — 편집 화면은 저장한 뒤 이리로 보낸다 */
export type RevisionView = "pairs" | "report" | "drafts";

export function buildViewHref(view: RevisionView, documentId: string, revisionId: number, blockId?: string): string {
  if (view === "report") return buildReportHref(documentId, revisionId);
  return view === "pairs" ? buildPairsHref(documentId, revisionId, blockId) : buildDraftsHref(documentId, revisionId, blockId);
}

/** AI 초안 확인 — blockId가 있으면 그 문단부터 */
export function buildDraftsHref(documentId: number | string, revisionId: number, blockId?: string): string {
  const path = `/documents/${documentId}/revisions/${revisionId}/drafts`;
  return blockId === undefined ? path : `${path}?${new URLSearchParams({ block: blockId }).toString()}`;
}

/** 점검 보고서 — 이 개정을 확정하려면 남은 것 */
export function buildReportHref(documentId: number | string, revisionId: number): string {
  return `/documents/${documentId}/revisions/${revisionId}/report`;
}

/** 판 편집 화면의 그 언어 · 그 의견 — 의견 칸을 열고 그 카드를 고른 채로 */
export function buildThreadHref(documentId: number | string, revisionId: number, lang: DocLang, threadId: number): string {
  return `/documents/${documentId}/revisions/${revisionId}?${new URLSearchParams({ lang, thread: String(threadId) }).toString()}`;
}

/** 판 편집 화면을 들여온 초안의 확인 목록을 펼친 채로 — 얼리기가 대조 전이라 막힌 자리에서 간다(D66) */
export function buildImportCheckHref(documentId: number | string, revisionId: number): string {
  return `/documents/${documentId}/revisions/${revisionId}?import=check`;
}

/** 판 편집 화면의 그 언어 · 그 줄 — top이 있으면 그 줄을 편집기 위에서 그만큼 아래에 세운다 */
export function buildSourceHref(documentId: string, revisionId: number, lang: DocLang, line: number, top?: number): string {
  const query = new URLSearchParams({ lang, line: String(line) });
  if (top !== undefined) query.set("top", String(top));
  return `/documents/${documentId}/revisions/${revisionId}?${query.toString()}`;
}
