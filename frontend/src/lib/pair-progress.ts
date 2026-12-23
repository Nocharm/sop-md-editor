// 나란히 보기의 대시보드가 세는 것(순수) — 행마다 볼 까닭 넷(번역 없음 · 확인할 번역 · 다시 볼 곳 · 서로 다름), 까닭마다의 행, 장마다의 막대, 칸에 달 칩.
// 무엇이 어긋났고 초안이고 의심인지는 서버가 정했다 — 여기는 온 것을 나누어 셀 뿐이다.
import type { IconName } from "@/components/ui/icons";
import type { TagTone } from "@/components/ui/tag";

import type { AiState } from "./api-ai";
import type { DocLang } from "./api-documents";
import type { PairIssue, PairRow } from "./api-pairs";
import { NO_VALUE } from "./check-model";
import { dropOtherName } from "./documents-model";
import { LANG_ORDER } from "./lang-switch-model";
import { hasDraft, hasOpenSuspect } from "./pairs-model";

export type LookKind = "untranslated" | "draft" | "suspect" | "differ";
export const LOOK_KINDS: readonly LookKind[] = ["untranslated", "draft", "suspect", "differ"];

const UNTRANSLATED_CODES: ReadonlySet<string> = new Set(["pair_missing", "pair_same_text"]);

/** 번역이 없는 행 — 한쪽이 비었거나 다른 언어의 사본 그대로다 */
function isUntranslated(row: PairRow): boolean {
  return LANG_ORDER.some((lang) => row[lang] === null || row[lang]?.can_draft) || row.issues.some(({ code }) => UNTRANSLATED_CODES.has(code));
}

/** 이 행을 볼 까닭 — 여럿일 수 있다(제안된 번역의 숫자가 다르다). 없으면 빈 목록 */
export function listLookKinds(row: PairRow): LookKind[] {
  const isFound: Record<LookKind, boolean> = {
    untranslated: isUntranslated(row),
    draft: hasDraft(row),
    suspect: hasOpenSuspect(row),
    differ: row.issues.some(({ code }) => !UNTRANSLATED_CODES.has(code)),
  };
  return LOOK_KINDS.filter((kind) => isFound[kind]);
}

export function countLooks(rows: readonly PairRow[]): Record<LookKind, number> {
  const counts: Record<LookKind, number> = { untranslated: 0, draft: 0, suspect: 0, differ: 0 };
  for (const row of rows) for (const kind of listLookKinds(row)) counts[kind] += 1;
  return counts;
}

/** 고른 행 다음의 그 까닭의 행 — 끝까지 갔으면 처음부터(칸을 거듭 누르며 돈다). 없으면 null */
export function findNextLook(rows: readonly PairRow[], current: number | null, kind: LookKind): string | null {
  const indexes = rows.flatMap((row, index) => (listLookKinds(row).includes(kind) ? [index] : []));
  const next = indexes.find((index) => current === null || index > current) ?? indexes.at(0);
  return next === undefined ? null : rows[next].block_id;
}

/** 고리로 보일 비율 — 점검이 켜졌으면 점검한 문단, 아니면(또는 점검할 짝이 없으면) 두 언어에 다 있는 문단 */
export function readShare(state: AiState | null, rows: readonly PairRow[], untranslated: number): { kind: "check" | "translated"; done: number; total: number } {
  const { seen = 0, unseen = 0 } = state?.check ?? {};
  if (state?.is_on && seen + unseen > 0) return { kind: "check", done: seen, total: seen + unseen };
  return { kind: "translated", done: rows.length - untranslated, total: rows.length };
}

// ── 장마다의 막대

export interface ChapterProgress {
  blockId: string; // 장 제목의 표지 — 누르면 이리로 간다
  number: string;
  name: string;
  total: number;
  drafts: number; // 확인만 하면 되는 행
  looks: number; // 고치거나 옮기거나 다시 볼 행
}

/** 제목 칸의 번호와 이름 — 좁은 칸이라 이름 끝의 괄호("목적 (Purpose)")는 뗀다. HTML은 읽기만 하고 화면에 넣지 않는다 */
function readHeading(row: PairRow, lang: DocLang): { number: string; name: string } {
  const html = row[lang]?.html ?? LANG_ORDER.map((each) => row[each]?.html).find(Boolean) ?? "";
  const body = new DOMParser().parseFromString(html, "text/html").body;
  const number = body.querySelector(".md-number");
  number?.remove();
  return { number: number?.textContent?.trim() ?? "", name: dropOtherName(body.textContent ?? "") };
}

/** 문서의 차례대로 — 장에 들지 않는 행(문서 정보)은 뺀다 */
export function buildChapterProgress(rows: readonly PairRow[], lang: DocLang): ChapterProgress[] {
  const headings = new Set(rows.map((row) => row.chapter));
  const chapters = new Map<string, ChapterProgress>();
  for (const row of rows) {
    const blockId = headings.has(row.block_id) ? row.block_id : row.chapter; // 장 제목은 저마다 제 장의 것이다
    if (blockId === null) continue;
    if (row.block_id === blockId) chapters.set(blockId, { blockId, ...readHeading(row, lang), total: 0, drafts: 0, looks: 0 });
    const chapter = chapters.get(blockId);
    if (!chapter) continue;
    const kinds = listLookKinds(row);
    chapter.total += 1;
    if (kinds.some((kind) => kind !== "draft")) chapter.looks += 1;
    else if (kinds.length > 0) chapter.drafts += 1;
  }
  return [...chapters.values()];
}

// ── 칸에 다는 칩

type IssueTopic = "number" | "unit" | "link" | "table" | "icon" | "flowchart" | "heading" | "shape" | "order" | "head" | "lang" | "same";

const TOPICS: Record<string, IssueTopic> = {
  pair_numbers: "number",
  pair_units: "unit",
  pair_links: "link",
  pair_flowchart_links: "link",
  pair_table_size: "table",
  pair_table_merge: "table",
  pair_icons: "icon",
  pair_flowchart_boxes: "flowchart",
  pair_flowchart_arrows: "flowchart",
  pair_flowchart_layout: "flowchart",
  pair_flowchart_text: "flowchart",
  pair_heading: "heading",
  pair_heading_number: "heading",
  pair_kind: "shape",
  pair_box: "shape",
  pair_order: "order",
  pair_front_matter: "head",
  pair_header_lang: "head",
  pair_wrong_lang: "lang",
  pair_same_text: "same",
};
const TOPIC_ICONS: Record<IssueTopic, IconName> = {
  number: "warning",
  unit: "warning",
  link: "link",
  table: "table",
  icon: "symbol",
  flowchart: "flowchart",
  heading: "heading",
  shape: "warning",
  order: "list-numbered",
  head: "document",
  lang: "translate",
  same: "translate",
};

export interface IssueChip {
  topic: IssueTopic;
  icon: IconName;
  tone: TagTone;
  lang: DocLang; // 이 칸에 단다 — 그 검사를 낸 쪽, 두 쪽 다 냈으면 앞의 칸
  values: string | null; // 숫자 · 단위가 다르면 "30 ≠ 20"(영어 ≠ 한국어)
  issue: PairIssue; // 툴팁에 온전한 말로
}

function readValues({ code, lang, args }: PairIssue): string | null {
  if (code !== "pair_numbers" && code !== "pair_units") return null;
  const [mine, other] = [String(args.mine ?? ""), String(args.other ?? "")];
  return (lang === "en" ? [mine, other] : [other, mine]).map((value) => (value && value !== NO_VALUE ? value : "-")).join(" ≠ ");
}

/** 무엇이 다른지 갈래마다 칩 하나 — 빈 칸은 칸의 글이 말하고, 모르는 검사(서버가 먼저 올라간 때)는 고른 행의 목록에만 선다 */
export function listIssueChips(row: PairRow): IssueChip[] {
  const chips = new Map<IssueTopic, IssueChip>();
  for (const lang of LANG_ORDER) {
    for (const issue of row.issues) {
      const topic = TOPICS[issue.code];
      if (issue.lang !== lang || topic === undefined || chips.has(topic)) continue;
      chips.set(topic, { topic, icon: TOPIC_ICONS[topic], tone: issue.severity === "block" ? "bad" : "warn", lang, values: readValues(issue), issue });
    }
  }
  return [...chips.values()];
}

/** "서로 다름"이 무엇인지 — 많은 갈래부터 둘까지 */
export function listTopTopics(rows: readonly PairRow[], limit = 2): IssueTopic[] {
  const counts = new Map<IssueTopic, number>();
  for (const row of rows) for (const { topic } of listIssueChips(row)) if (topic !== "same") counts.set(topic, (counts.get(topic) ?? 0) + 1);
  return [...counts].sort((a, b) => b[1] - a[1]).slice(0, limit).map(([topic]) => topic);
}
