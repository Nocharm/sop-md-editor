// AI 초안 확인 화면의 순수 계산(설계 S17) — 이 화면에서 볼 초안의 목록(확인한 것도 남아 어디까지 왔는지 보인다), 장으로 묶기, 다음 · 이전, 목록에 적을 글. 무엇이 초안이고 내가 확인할 수 있는지는 서버가 정했다(pairs-model listRowDrafts).
import type { DocLang } from "./api-documents";
import type { PairRow } from "./api-pairs";
import type { PairFact } from "./api-report";
import { LANG_ORDER } from "./lang-switch-model";
import { listRowDrafts, type DraftTarget } from "./pairs-model";

/** draft: 확인할 것 · confirmed: 확인했다 · making: AI가 다시 쓰는 중 · empty: 버리고 다시 만들지 못했다 */
export type DraftStatus = "draft" | "confirmed" | "making" | "empty";

export interface DraftItem {
  key: string;
  lang: DocLang;
  row: PairRow;
  target: DraftTarget | null; // 확인할 초안이면 그 두 글의 해시까지
  status: DraftStatus;
}

export interface DraftChapter {
  id: string | null; // 장 제목의 표지 — 첫 장 앞이면 null
  heading: PairRow | null;
  items: DraftItem[];
}

export interface ItemContext {
  known: ReadonlySet<string>; // 이 화면이 본 초안의 열쇠 — 확인한 것도 남는다
  writable: readonly DocLang[];
  settling: ReadonlySet<string>; // 확인의 답을 기다리는 블록 — 확인한 것으로 보인다
  making: ReadonlySet<string>;
  emptied: ReadonlySet<string>; // 다시 만들려고 버린 초안의 열쇠
}

export function buildItemKey(lang: DocLang, blockId: string): string {
  return `${lang}:${blockId}`;
}

export function listDraftKeys(rows: readonly PairRow[], writable: readonly DocLang[]): string[] {
  return rows.flatMap((row) => listRowDrafts(row, writable).map(({ lang }) => buildItemKey(lang, row.block_id)));
}

/** 본 초안을 문서의 차례로 — 그사이 지워진 문단은 빠진다 */
export function listItems(rows: readonly PairRow[], { known, writable, settling, making, emptied }: ItemContext): DraftItem[] {
  return rows.flatMap((row) =>
    LANG_ORDER.flatMap((lang): DraftItem[] => {
      const key = buildItemKey(lang, row.block_id);
      if (!known.has(key)) return [];
      const target = settling.has(row.block_id) ? null : (listRowDrafts(row, writable).find((draft) => draft.lang === lang) ?? null);
      const status = target ? "draft" : making.has(row.block_id) ? "making" : emptied.has(key) ? "empty" : "confirmed";
      return [{ key, lang, row, target, status }];
    }),
  );
}

export function groupByChapter(items: readonly DraftItem[], rows: readonly PairRow[]): DraftChapter[] {
  const headings = new Set(rows.map((row) => row.chapter));
  const chapters: DraftChapter[] = [];
  for (const item of items) {
    const id = headings.has(item.row.block_id) ? item.row.block_id : item.row.chapter; // 장 제목은 제 장의 것이다
    const last = chapters.at(-1);
    if (last && last.id === id) last.items.push(item);
    else chapters.push({ id, heading: rows.find((row) => row.block_id === id) ?? null, items: [item] });
  }
  return chapters;
}

/** 아래의 다음 확인할 것 — 끝까지 없으면 위에 남은 것 */
export function findNextItem(items: readonly DraftItem[], key: string): DraftItem | null {
  const at = items.findIndex((item) => item.key === key);
  const left = items.filter((item) => item.status === "draft" && item.key !== key);
  return left.find((item) => items.indexOf(item) > at) ?? left.at(0) ?? null;
}

/** 바로 위의 것 — 확인한 것도 다시 볼 수 있다 */
export function findPreviousItem(items: readonly DraftItem[], key: string): DraftItem | null {
  const at = items.findIndex((item) => item.key === key);
  return at > 0 ? items[at - 1] : null;
}

export interface RowLabel {
  number: string; // 조항 번호, 없으면 상자의 이름(Why)
  kind: "table" | "flowchart" | null; // 글만 이어서는 무엇인지 모르는 것
  text: string;
}

/** 목록에 적을 번호와 글 — 서버가 그린 행에서 읽는다. 표와 흐름도는 칸과 상자의 글을 잇는다 */
export function readRowLabel(html: string): RowLabel {
  const page = new DOMParser().parseFromString(html, "text/html");
  const marks = [...page.querySelectorAll(".md-number, .md-box-label")];
  const number = marks.map((node) => (node.textContent ?? "").trim()).find((text) => text !== "") ?? "";
  marks.forEach((node) => node.remove());
  page.querySelectorAll("td, th, text, p, li").forEach((node) => node.append(" "));
  const kind = page.querySelector(".md-flow") ? "flowchart" : page.querySelector("table") ? "table" : null;
  return { number, kind, text: (page.body.textContent ?? "").replace(/\s+/g, " ").trim() };
}

/** 어긋난 것 먼저 — 읽기 전에 눈에 띄게 */
export function sortFacts(facts: readonly PairFact[]): PairFact[] {
  return [...facts.filter((fact) => !fact.is_same), ...facts.filter((fact) => fact.is_same)];
}
