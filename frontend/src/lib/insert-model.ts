// 넣기 도우미 — 넣기 막대 · / 메뉴 · 고르기 창이 원문에 넣을 글과 커서 자리를 정한다(순수). 방언 꼴이 맞는지는 서버 검사가 본다.
import type { ChangeSpec, Text } from "@codemirror/state";

import type { IconName } from "@/components/ui/icons";

import type { IconEntry } from "./api-media";
import { interpolateMessage } from "./i18n";
import { MESSAGES, type Lang, type Translate } from "./i18n-messages";

export type InsertKind = "heading" | "numbered" | "bullet" | "why" | "note" | "warning" | "table" | "flowchart" | "image" | "icon" | "link" | "hr";

export interface InsertContext {
  lineText: string; // 고른 범위의 앞 끝이 있는 줄
  lineFrom: number;
  selection: { from: number; to: number };
  prevLineText?: string; // 그 줄 위 줄 — 없으면 문서 첫 줄
  nextLineText?: string; // 그 줄 아래 줄 — 없으면 문서 끝 줄
  level?: number; // heading 1–6
  payload?: string; // table · flowchart · image · icon · link — 넣을 글 그대로(서버가 쓴 표 · 흐름도, formatImageMarkdown · formatIconMarkdown, link-model.ts formatLinkMarkdown)
}

export interface Insertion {
  changes: ChangeSpec;
  selection: { anchor: number };
}

/** 막대 단추 · / 메뉴 줄 하나 — id는 / 뒤에 치는 말(h1–h6 · table …) */
export interface InsertItem {
  id: string;
  kind: InsertKind;
  level?: number;
  labelKey: string;
  icon: IconName; // 막대 · / 메뉴가 이름 앞에 그린다
}

export interface IconChoice {
  icon: IconEntry;
  via: string | null; // 합쳐진 옛 키로 찾았을 때 그 키
}

const BOX_KINDS: ReadonlySet<InsertKind> = new Set(["why", "note", "warning"]); // 방언 상자(:::) — backend CONTAINER_LABELS(app/dialect/labels.py)
const IN_ITEM_KINDS: ReadonlySet<InsertKind> = new Set(["why", "note", "warning", "flowchart", "image"]); // 목록 항목 안이면 그 단계에 딸리게 들여 쓴다
const PAYLOAD_KINDS: ReadonlySet<InsertKind> = new Set(["table", "flowchart", "image"]);
const INLINE_KINDS: ReadonlySet<InsertKind> = new Set(["icon", "link"]); // 글줄 안에 — 고른 글 대신, 없으면 커서 자리에
const LIST_ITEM_RE = /^( *)(\d{1,9}[.)]|[-+*])( +|$)/; // CommonMark 목록 표시 — 표시 뒤에 띄움이나 줄 끝
const MAX_MARKER_GAP = 4; // 표시 뒤 띄움이 이보다 길면 내용은 표시 + 1칸에서 시작한다(CommonMark — 넘는 띄움은 들여쓴 코드)
const HEADING_LEVELS = [1, 2, 3, 4, 5, 6];
const LABEL_LANGS: readonly Lang[] = ["en", "ko"];

export const INSERT_ITEMS: readonly InsertItem[] = [
  { id: "numbered", kind: "numbered", labelKey: "insert.numbered", icon: "list-numbered" },
  { id: "bullet", kind: "bullet", labelKey: "insert.bullet", icon: "list-bullet" },
  { id: "why", kind: "why", labelKey: "insert.why", icon: "why" },
  { id: "table", kind: "table", labelKey: "insert.table", icon: "table" },
  { id: "icon", kind: "icon", labelKey: "insert.icon", icon: "symbol" },
  { id: "flowchart", kind: "flowchart", labelKey: "insert.flowchart", icon: "flowchart" },
  { id: "image", kind: "image", labelKey: "insert.image", icon: "image" },
  { id: "link", kind: "link", labelKey: "insert.link", icon: "link" },
  { id: "note", kind: "note", labelKey: "insert.note", icon: "note" },
  { id: "warning", kind: "warning", labelKey: "insert.warning", icon: "warning" },
  ...HEADING_LEVELS.map((level): InsertItem => ({ id: `h${level}`, kind: "heading", level, labelKey: "insert.heading-level", icon: "heading" })), // 여섯이라 뒤에 — 앞에 두면 / 메뉴에서 표 · 흐름도가 굴려야 보인다
  { id: "hr", kind: "hr", labelKey: "insert.hr", icon: "minus" },
];

/** 목록 항목 줄이면 내용이 시작하는 칸("1. " → 3, "10. " → 4, "- " → 2), 아니면 null */
export function readListContentIndent(lineText: string): number | null {
  const found = LIST_ITEM_RE.exec(lineText);
  if (!found) return null;
  const [, lead, marker, gap] = found;
  const gapWidth = gap.length === 0 || gap.length > MAX_MARKER_GAP ? 1 : gap.length;
  return lead.length + marker.length + gapWidth;
}

function readLeadingSpaces(lineText: string): number {
  return /^ */.exec(lineText)?.[0].length ?? 0;
}

function requirePayload(kind: InsertKind, payload: string | undefined): string {
  if (payload === undefined) throw new Error(`inserting ${kind} needs a payload`);
  return payload;
}

/** 넣을 블록의 줄들과 커서를 둘 줄(그 줄 끝) */
function buildBlockLines(kind: InsertKind, { level, payload }: InsertContext): { lines: string[]; cursorLine: number } {
  if (BOX_KINDS.has(kind)) return { lines: [`::: ${kind}`, "", ":::"], cursorLine: 1 };
  if (PAYLOAD_KINDS.has(kind)) {
    const lines = requirePayload(kind, payload).split("\n");
    return { lines, cursorLine: lines.length - 1 };
  }
  const head = kind === "heading" ? "#".repeat(Math.min(Math.max(level ?? 1, 1), 6)) + " " : kind === "numbered" ? "1. " : kind === "bullet" ? "- " : "---";
  return { lines: [head], cursorLine: 0 };
}

// 고른 글을 상자로 감싼다 — 여는 줄은 고른 글 앞(줄 가운데면 줄을 나눠), 닫는 줄은 뒤에 두고 다음 글과 줄을 가른다
function wrapInBox(kind: InsertKind, { lineText, lineFrom, selection }: InsertContext, indent: string): Insertion {
  const textBefore = lineText.slice(0, selection.from - lineFrom);
  const isAtContentStart = textBefore.trim() === "";
  const openAt = isAtContentStart ? Math.min(Math.max(selection.from, lineFrom + readLeadingSpaces(lineText)), selection.to) : selection.from;
  const opener = (isAtContentStart ? "" : `\n\n${indent}`) + `::: ${kind}\n${indent}`;
  const closer = `\n${indent}:::\n`;
  return {
    changes: [
      { from: openAt, insert: opener },
      { from: selection.to, insert: closer },
    ],
    selection: { anchor: selection.to + opener.length + closer.length - 1 },
  };
}

function isFilledLine(text: string | undefined): boolean {
  return text !== undefined && text.trim() !== "";
}

/** 고른 범위 앞 끝의 줄과 그 위아래 줄 — 넣을 블록이 앞뒤 글에 붙지 않게 본다 */
export function readInsertContext(doc: Text, selection: { from: number; to: number }): Omit<InsertContext, "level" | "payload"> {
  const line = doc.lineAt(selection.from);
  return {
    lineText: line.text,
    lineFrom: line.from,
    selection,
    prevLineText: line.number > 1 ? doc.line(line.number - 1).text : undefined,
    nextLineText: line.number < doc.lines ? doc.line(line.number + 1).text : undefined,
  };
}

/**
 * 블록은 빈 줄이면 그 자리에, 아니면 빈 줄 하나 띄고 다음 줄에. 위아래 글과는 늘 빈 줄로 가른다 — 붙으면 아래 문단이 표의 행이 되거나 그림 · 목록에 이어지고
 * 위 문단은 가로줄과 setext 제목이 되거나 그림을 품어 표지(언어 짝 열쇠)가 칸 · 문단 가운데로 간다. why · note · warning · 흐름도 · 그림은 목록 항목 안이면
 * 내용 들여쓰기만큼 들여 그 단계에 딸린다. 상자는 커서를 가운데 줄에, 고른 글이 있으면 감싼다. 아이콘 · 링크는 커서 자리(고른 글 대신)에.
 */
export function buildInsertion(kind: InsertKind, ctx: InsertContext): Insertion {
  const { lineText, lineFrom, selection } = ctx;
  if (INLINE_KINDS.has(kind)) {
    const text = requirePayload(kind, ctx.payload);
    return { changes: { from: selection.from, to: selection.to, insert: text }, selection: { anchor: selection.from + text.length } };
  }
  const indent = " ".repeat(IN_ITEM_KINDS.has(kind) ? (readListContentIndent(lineText) ?? readLeadingSpaces(lineText)) : 0);
  if (BOX_KINDS.has(kind) && selection.from !== selection.to) return wrapInBox(kind, ctx, indent);
  const { lines, cursorLine } = buildBlockLines(kind, ctx);
  const indented = lines.map((line) => indent + line);
  const cursorInBlock = indented.slice(0, cursorLine + 1).join("\n").length;
  const lineEnd = lineFrom + lineText.length;
  const isBlankLine = lineText.trim() === "";
  const from = isBlankLine ? lineFrom : lineEnd;
  const lead = !isBlankLine ? "\n\n" : isFilledLine(ctx.prevLineText) ? "\n" : "";
  const trail = isFilledLine(ctx.nextLineText) ? "\n" : ""; // 줄 끝 뒤 줄바꿈과 함께 빈 줄 하나
  return { changes: { from, to: lineEnd, insert: lead + indented.join("\n") + trail }, selection: { anchor: from + lead.length + cursorInBlock } };
}

export function formatIconMarkdown(key: string): string {
  return `:icon[${key}]`;
}

/** 캡션은 한 줄로, 대괄호 · 역빗금은 이스케이프 — 그림 글이 캡션에서 끝나지 않게 */
export function formatImageMarkdown(caption: string, assetId: string): string {
  const label = caption
    .replace(/\s+/g, " ")
    .trim()
    .replace(/[\\[\]]/g, (char) => `\\${char}`);
  return `![${label}](asset:${assetId})`;
}

export function describeInsertItem(item: InsertItem, t: Translate): string {
  return t(item.labelKey, item.level === undefined ? undefined : { level: item.level });
}

/** / 뒤에 친 글로 거른다 — id와 두 언어 이름 어디에 들어 있어도(화면 언어와 상관없이 "표"도 "table"도) */
export function filterInsertItems(items: readonly InsertItem[], query: string): InsertItem[] {
  const needle = query.trim().toLowerCase();
  if (needle === "") return [...items];
  return items.filter((item) =>
    [item.id, ...LABEL_LANGS.map((lang) => describeInsertItem(item, (key, args) => interpolateMessage(MESSAGES[lang][key] ?? key, args)))].some(
      (text) => text.toLowerCase().includes(needle),
    ),
  );
}

/** 아이콘 고르기 목록 — 키 · 두 이름으로 거르고, merged는 목록에서 빼고 그 키 · 이름으로 찾으면 끝 아이콘을 보인다. 차례는 사전 차례 */
export function findIconChoices(icons: readonly IconEntry[], query: string): IconChoice[] {
  const needle = query.trim().toLowerCase();
  const byKey = new Map(icons.map((icon) => [icon.key, icon]));
  const choices = new Map<string, IconChoice>();
  for (const icon of icons) {
    if (needle !== "" && ![icon.key, icon.name_ko, icon.name_en].some((text) => text.toLowerCase().includes(needle))) continue;
    if (icon.status !== "merged") {
      choices.set(icon.key, { icon, via: null });
      continue;
    }
    const end = needle === "" || icon.merged_into === null ? undefined : byKey.get(icon.merged_into);
    if (end && end.status !== "merged" && !choices.has(end.key)) choices.set(end.key, { icon: end, via: icon.key });
  }
  const order = new Map(icons.map((icon, index) => [icon.key, index]));
  return [...choices.values()].sort((a, b) => (order.get(a.icon.key) ?? 0) - (order.get(b.icon.key) ?? 0));
}
