// 점검 보고서의 모양(설계 S16) — 무엇이 남았는지 · 수 · 차례는 서버(app/checks/report.py)가 정하고, 여기는 한 장만 거르기 · 글을 칠할 조각으로 나누기 · 어느 이름과 자리를 보일지만.
import type { DocLang } from "./api-documents";
import type { ReportChapter, ReportGroup, ReportItem, ReportText, RevisionReport } from "./api-report";
import { readCheckArg } from "./check-model";
import type { Lang, Translate } from "./i18n-messages";
import { buildImportCheckHref, buildPairsHref, buildSourceHref } from "./lang-switch-model";

export const SHOWN_ITEMS = 5; // 묶음마다 먼저 보이는 수 — 나머지는 눌러서, 인쇄에는 모두

/** 고른 장. null은 문서 머리의 것을 모은 줄이라 "모두"는 undefined다 */
export type ChapterPick = string | null | undefined;

/** 두 언어를 나란히 보일 묶음인가 — 짝을 견준 검사 · 의심 · AI 초안. 문서 정보의 언어는 견줄 짝 없이 그 칸만 본다 */
export function isPairGroup({ code }: Pick<ReportGroup, "code">): boolean {
  return (code.startsWith("pair_") && code !== "pair_header_lang") || code === "ai_suspect" || code === "ai_draft";
}

/** 한 장의 것만 — 수도 그 장의 것으로 */
export function pickChapter(groups: readonly ReportGroup[], chapter: ChapterPick): ReportGroup[] {
  if (chapter === undefined) return [...groups];
  return groups.flatMap((group) => {
    const items = group.items.filter((item) => item.chapter === chapter);
    return items.length > 0 ? [{ ...group, items, count: items.length }] : [];
  });
}

/** 그 장에서 볼 것 모두 */
export function countChapter({ block, warn, suspect }: Pick<ReportChapter, "block" | "warn" | "suspect">): number {
  return block + warn + suspect;
}

// 글만 보면 무엇이 문제인지 아는 것 — 까닭을 되풀이하지 않는다. 나머지는 글 아래에 까닭을 적는다
const PLAIN_CODES: ReadonlySet<string> = new Set(["section_extra", "section_order", "heading_skip_level", "typed_numbers", "icon_provisional", "pair_header_lang"]);

export function needsReason(code: string): boolean {
  return !PLAIN_CODES.has(code);
}

/** 한 언어의 것 한 줄 — 두 언어의 같은 문단이 같은 까닭으로 걸렸으면 한 줄에 나란히. byLang이 null이면 어느 언어의 것도 아니다(문서 번호 · 원본 대조) */
export interface SingleRow {
  key: string;
  first: ReportItem;
  byLang: Partial<Record<DocLang, ReportItem>> | null;
}

export function joinSingles(items: readonly ReportItem[]): SingleRow[] {
  const rows: SingleRow[] = [];
  items.forEach((item, index) => {
    const { lang, block_id: blockId } = item;
    const same = lang === null || blockId === null ? undefined : rows.find((row) => row.byLang !== null && row.first.block_id === blockId && row.byLang[lang] === undefined);
    if (same?.byLang && lang !== null) same.byLang[lang] = item;
    else rows.push({ key: String(index), first: item, byLang: lang === null ? null : { [lang]: item } });
  });
  return rows;
}

export interface TextPart {
  text: string;
  isMarked: boolean;
}

/** 글을 칠할 곳에서 나눈다 */
export function splitMarks({ text, marks }: Pick<ReportText, "text" | "marks">): TextPart[] {
  const parts: TextPart[] = [];
  let at = 0;
  for (const [from, to] of marks) {
    parts.push({ text: text.slice(at, from), isMarked: false }, { text: text.slice(from, to), isMarked: true });
    at = to;
  }
  parts.push({ text: text.slice(at), isMarked: false });
  return parts.filter((part) => part.text !== "");
}

/** 화면 언어의 이름 먼저, 그 언어에 제목이 없으면 있는 것 */
export function pickName(names: Partial<Record<DocLang, string>>, lang: Lang): string {
  return names[lang] ?? names.en ?? names.ko ?? "";
}

/** 항목이 든 조항 — 제목 앞에 선 것은 문서 정보(그 칸의 이름까지)이거나 첫 장 앞의 글이다 */
export function describePlace(code: string, item: ReportItem, lang: Lang, t: Translate): { number: string; name: string } {
  const name = pickName(item.place.names, lang);
  if (name || item.place.number) return { number: item.place.number, name };
  if (item.block_id !== null) return { number: "", name: t("report.place.front") };
  const field = readCheckArg({ code, args: item.args }, "field", t);
  return { number: "", name: field ? `${t("report.place.head")} - ${field}` : t("report.place.head") };
}

// 두 글만 보아서는 무엇이 다른지 모르는 것 — 언어마다의 값을 따로 적는다. 숫자 · 단위는 글 안에 칠한다
const VALUE_CODES: ReadonlySet<string> = new Set(["pair_box", "pair_kind", "pair_heading", "pair_heading_number", "pair_table_size", "pair_icons", "pair_front_matter", "pair_flowchart_boxes", "pair_flowchart_arrows"]);

/** 언어마다의 값(표의 크기 · 문단 종류 …) — 서버는 보는 쪽을 mine으로 보낸다: lang이 없으면 영어 쪽이다 */
export function readValues(code: string, item: ReportItem, t: Translate): Record<DocLang, string> | null {
  if (!VALUE_CODES.has(code)) return null;
  const mine = readCheckArg({ code, args: item.args }, "mine", t);
  const other = readCheckArg({ code, args: item.args }, "other", t);
  return item.lang === "ko" ? { en: other, ko: mine } : { en: mine, ko: other };
}

/** 고치러 갈 곳 — 글이 있으면 그 언어 편집 화면의 그 줄, 그 언어에 없으면 나란히 보기의 그 문단 */
export function buildItemHref(documentId: string, revisionId: number, item: ReportItem, lang: DocLang): string {
  const text = item[lang];
  if (text) return buildSourceHref(documentId, revisionId, lang, text.line);
  if (item.block_id !== null) return buildPairsHref(documentId, revisionId, item.block_id);
  return buildSourceHref(documentId, revisionId, lang, item.line);
}

/** 한 언어의 것 — 원본 대조만 편집 화면의 확인 목록으로 간다 */
export function buildSingleHref(documentId: string, revisionId: number, code: string, item: ReportItem): string {
  if (code === "import_not_confirmed") return buildImportCheckHref(documentId, revisionId);
  return buildSourceHref(documentId, revisionId, item.lang ?? "en", item.line);
}

/** 머리의 한 줄 — 확정할 수 있는지는 막음의 수로 갈린다 */
export function pickHeadline({ counts }: Pick<RevisionReport, "counts">, isDraft: boolean): "blocked" | "ready" | "closed" {
  if (!isDraft) return "closed";
  return counts.block > 0 ? "blocked" : "ready";
}

const FIXABLE: ReadonlySet<string> = new Set(["pair_numbers", "pair_units", "ai_suspect"]); // AI에게 수정안을 묻는 것(backend help_payloads.list_fix_asks)

/** 수정안이 풀려던 문제가 아직 남았는가 — 다른 길로 이미 고쳤으면 거짓 */
export function isFixPending({ groups }: Pick<RevisionReport, "groups">, blockId: string): boolean {
  return groups.some(({ code, items }) => FIXABLE.has(code) && items.some((item) => item.block_id === blockId));
}

/** 그 문단이 든 조항 — 이미 고쳐 보고서에 없으면 null */
export function findPlace({ groups }: Pick<RevisionReport, "groups">, blockId: string): ReportItem | null {
  for (const { items } of groups) {
    const found = items.find((item) => item.block_id === blockId);
    if (found) return found;
  }
  return null;
}
