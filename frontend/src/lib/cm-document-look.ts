// 원문을 마크다운인 채로 읽기 좋게 — 제목 크기와 절을 따른 들여쓰기 · 문법 표시(# · 1. · **)는 흐리게 · 표와 울타리만 고정폭, 서버가 센 조항 번호를 줄 앞에, 빈 장에는 안내 글을(설계 S11 · S12), 표의 구분 줄 끝에는 열의 폭을(S28).
// 보기일 뿐 글은 그대로다. 번호 · 안내 · 폭은 미리보기 답(numbers · guides · tables)에서 오고 여기서 세지 않는다 — 새 답이 오기까지는 친 글을 따라 옮겨 둔다.
import { HighlightStyle, syntaxHighlighting } from "@codemirror/language";
import { RangeSetBuilder, StateEffect, StateField, type EditorState, type Extension, type Line, type Range, type Text } from "@codemirror/state";
import { Decoration, EditorView, ViewPlugin, WidgetType, type DecorationSet, type ViewUpdate } from "@codemirror/view";
import { tags } from "@lezer/highlight";

import { readHead } from "./cm-front-matter";
import { readBlockMarker } from "./marker-model";
import type { WidthsLabel } from "./table-widths";
import { scaleText } from "./text-size";

const HEADING_RE = /^ {0,3}(#{1,6})(?:[ \t]|$)/;
const TABLE_ROW_RE = /^[ \t>]*\|/;
const FENCE_RE = /^[ \t>]*(?:(?:[-+*]|\d{1,9}[.)])[ \t]+)*(`{3,}|~{3,})(.*)$/;
const BOX_EDGE_RE = /^[ \t>]*:::/; // 상자(::: why · note · warning)를 여닫는 줄
const LIST_HEAD_RE = /^[ \t>]*/; // 번호를 놓을 자리 — 들여쓴 목록이면 그 표시 앞
const DELIMITER_ROW_RE = /^[ \t>|:]*-[ \t|:-]*$/; // 표의 구분 줄로 보이는 줄 — 폭의 꼬리표가 아직 제 줄에 있는지만 본다(구분 줄인지는 서버가 정했다)
const MOVED_MS = 1400; // 밀린 번호를 칠하는 동안 — app/motion.css number-moved와 같게
const MAX_DEPTH = 5; // 들여쓰기 걸음 — 6단계 절의 내용(preview.css와 같은 규칙)

type LineKind = "text" | "heading" | "mono" | "hidden";

interface LineLook {
  kind: LineKind;
  level: number; // 제목이면 그 단계, 아니면 0
  depth: number; // 들여쓰기 걸음
  isInFence: boolean;
}

/** 1 · 2단계 제목은 왼쪽 끝, 그 아래로 한 걸음씩. 절의 내용은 제목보다 한 걸음 안(preview.css · 인쇄 꼴과 같다) */
function countSteps(level: number, isHeading: boolean): number {
  if (level === 0) return 0;
  return Math.min(Math.max(level - 1, 1), MAX_DEPTH) - (isHeading ? 1 : 0);
}

/** 줄마다의 모습 — 글이 바뀔 때마다 처음부터(정규식 몇 번이라 긴 문서에서도 몇 ms) */
export function readLooks(doc: Text): LineLook[] {
  const looks: LineLook[] = [];
  const head = readHead(doc).lines;
  let section = 0; // 든 절의 제목 단계
  let fence = "";
  for (let number = 1; number <= doc.lines; number += 1) {
    const { text } = doc.line(number);
    const isHead = number <= head;
    const found = isHead ? null : FENCE_RE.exec(text);
    const wasInFence = fence !== "";
    if (found) {
      if (!wasInFence) fence = found[1];
      else if (found[1].startsWith(fence) && found[2].trim() === "") fence = "";
    }
    const isMono = wasInFence || found !== null || (!isHead && TABLE_ROW_RE.test(text));
    const heading = isHead || isMono ? null : HEADING_RE.exec(text);
    if (heading) section = heading[1].length;
    const marker = isHead || isMono || !text.includes("{#b-") ? null : readBlockMarker(doc, number);
    const kind: LineKind = heading ? "heading" : isMono ? "mono" : marker && !marker.isDraft ? "hidden" : "text";
    looks.push({ kind, level: heading ? heading[1].length : 0, depth: countSteps(section, heading !== null), isInFence: wasInFence });
  }
  return looks;
}

const hideLine = Decoration.replace({ block: true });

interface Looks {
  lines: LineLook[];
  hidden: DecorationSet; // 표 · 울타리 위의 표지 줄 — 사람이 손댈 일이 없어 줄째 숨긴다
  skipped: DecorationSet; // 커서가 건너뛸 자리 — 앞 줄 끝에서 바로 표 첫 줄로
}

function buildLooks(doc: Text): Looks {
  const lines = readLooks(doc);
  const hidden = new RangeSetBuilder<Decoration>();
  const skipped = new RangeSetBuilder<Decoration>();
  lines.forEach(({ kind }, index) => {
    if (kind !== "hidden") return;
    const line = doc.line(index + 1);
    hidden.add(line.from, line.to, hideLine);
    skipped.add(Math.max(line.from - 1, 0), Math.min(line.to + 1, doc.length), hideLine);
  });
  return { lines, hidden: hidden.finish(), skipped: skipped.finish() };
}

const looksField = StateField.define<Looks>({
  create: (state) => buildLooks(state.doc),
  update: (looks, tr) => (tr.docChanged ? buildLooks(tr.newDoc) : looks),
  provide: (field) => [EditorView.decorations.from(field, ({ hidden }) => hidden), EditorView.atomicRanges.of((view) => view.state.field(field, false)?.skipped ?? Decoration.none)],
});

/** 울타리 안의 줄인가 — 그 안의 표지 모양 글은 코드라 숨기지 않는다(cm-markers) */
export function isLineInFence(state: EditorState, pos: number): boolean {
  return state.field(looksField, false)?.lines[state.doc.lineAt(pos).number - 1]?.isInFence ?? false;
}

function buildLineClasses(view: EditorView): DecorationSet {
  const builder = new RangeSetBuilder<Decoration>();
  const looks = view.state.field(looksField).lines;
  for (const { from, to } of view.visibleRanges) {
    for (let pos = from; pos <= to; ) {
      const line = view.state.doc.lineAt(pos);
      const look = looks[line.number - 1];
      if (look && look.kind !== "hidden") {
        const names = [`cm-depth-${look.depth}`, ...(look.level > 0 ? ["cm-heading", `cm-heading-${look.level}`] : []), ...(look.kind === "mono" ? ["cm-mono"] : BOX_EDGE_RE.test(line.text) ? ["cm-box-edge"] : [])];
        builder.add(line.from, line.from, Decoration.line({ class: names.join(" ") }));
      }
      pos = line.to + 1;
    }
  }
  return builder.finish();
}

const lineClasses = ViewPlugin.fromClass(
  class {
    decorations: DecorationSet;

    constructor(view: EditorView) {
      this.decorations = buildLineClasses(view);
    }

    update(update: ViewUpdate) {
      if (update.docChanged || update.viewportChanged) this.decorations = buildLineClasses(update.view);
    }
  },
  { decorations: (plugin) => plugin.decorations },
);

// ── 번호 · 안내 · 표의 폭

/** 줄 머리의 자리(지금 글)와 거기 보일 것 */
export interface NumberMark {
  pos: number;
  label: string;
  kind: "heading" | "step";
}

export interface GuideMark {
  pos: number; // 빈 장의 제목 줄
  text: string;
}

export interface WidthsMark extends WidthsLabel {
  pos: number; // 표의 구분 줄
}

interface DocumentMarks {
  numbers: readonly NumberMark[];
  guides: readonly GuideMark[];
  tables: readonly WidthsMark[];
}

export const setDocumentMarks = StateEffect.define<DocumentMarks>();

class NumberWidget extends WidgetType {
  constructor(
    readonly label: string,
    readonly kind: NumberMark["kind"],
    readonly movedAt: number | null, // 앞에 조항이 들어가 번호가 밀린 때(ms) — 그 줄이 나중에 다시 그려져도 또 칠하지 않게 때로 적는다
  ) {
    super();
  }

  eq(other: NumberWidget): boolean {
    return other.label === this.label && other.kind === this.kind; // 밀린 때는 보지 않는다 — 곧이어 온 같은 번호의 답이 칠을 끊지 않게
  }

  toDOM(): HTMLElement {
    const span = document.createElement("span");
    const isJustMoved = this.movedAt !== null && performance.now() - this.movedAt < MOVED_MS;
    span.className = `cm-clause-number cm-clause-${this.kind}${isJustMoved ? " cm-clause-moved" : ""}`;
    span.textContent = this.label;
    return span;
  }

  ignoreEvent(): boolean {
    return false; // 번호를 누르면 그 줄에 커서가 선다
  }
}

class GuideWidget extends WidgetType {
  constructor(
    readonly text: string,
    readonly isInline: boolean,
  ) {
    super();
  }

  eq(other: GuideWidget): boolean {
    return other.text === this.text && other.isInline === this.isInline;
  }

  toDOM(): HTMLElement {
    const guide = document.createElement(this.isInline ? "span" : "div");
    guide.className = "cm-guide";
    guide.textContent = this.text;
    return guide;
  }

  ignoreEvent(): boolean {
    return false;
  }
}

class WidthsWidget extends WidgetType {
  constructor(
    readonly label: string,
    readonly hint: string,
    readonly isAuto: boolean,
  ) {
    super();
  }

  eq(other: WidthsWidget): boolean {
    return other.label === this.label && other.hint === this.hint && other.isAuto === this.isAuto;
  }

  toDOM(): HTMLElement {
    const tag = document.createElement("span");
    tag.className = `cm-table-widths ${this.isAuto ? "" : "cm-table-widths-typed"}`;
    tag.textContent = this.label;
    tag.title = this.hint;
    return tag;
  }

  ignoreEvent(): boolean {
    return false; // 누르면 그 줄 끝에 커서가 선다
  }
}

const typedWidths = Decoration.line({ class: "cm-typed-widths" }); // 줄표가 폭을 뜻하는 줄 — 셋뿐인 줄과 갈린다

/** 지금 보이는 번호 — 줄 머리의 자리마다 */
function readLabels(marks: DecorationSet): Map<number, string> {
  const labels = new Map<number, string>();
  for (const cursor = marks.iter(); cursor.value; cursor.next()) {
    const { widget } = cursor.value.spec;
    if (widget instanceof NumberWidget) labels.set(cursor.from, widget.label);
  }
  return labels;
}

function buildMarks(doc: Text, { numbers, guides, tables }: DocumentMarks, shown: DecorationSet): DecorationSet {
  const labels = readLabels(shown);
  const now = performance.now();
  const marks = numbers.map(({ pos, label, kind }) => {
    const line = doc.lineAt(Math.min(pos, doc.length));
    const at = kind === "heading" ? line.from : line.from + (LIST_HEAD_RE.exec(line.text)?.[0].length ?? 0);
    return Decoration.widget({ widget: new NumberWidget(label, kind, (labels.get(at) ?? label) === label ? null : now), side: -1 }).range(at);
  });
  const notes = guides.map(({ pos, text }) => placeGuide(doc, doc.lineAt(Math.min(pos, doc.length)), text));
  const widths = tables.flatMap(({ pos, label, hint, isAuto }) => {
    const line = doc.lineAt(Math.min(pos, doc.length));
    const tag = Decoration.widget({ widget: new WidthsWidget(label, hint, isAuto), side: 1 }).range(line.to);
    return !DELIMITER_ROW_RE.test(line.text) ? [] : isAuto ? [tag] : [typedWidths.range(line.from), tag];
  });
  return Decoration.set([...marks, ...notes, ...widths], true);
}

// 제목 아래 빈 줄이 있으면 그 줄에(누르면 거기서 쓰기 시작한다), 없으면 제목 밑에 따로
function placeGuide(doc: Text, heading: Line, text: string): Range<Decoration> {
  const below = heading.number < doc.lines ? doc.line(heading.number + 1) : null;
  if (below && below.text.trim() === "") return Decoration.widget({ widget: new GuideWidget(text, true), side: 1 }).range(below.to);
  return Decoration.widget({ widget: new GuideWidget(text, false), side: 1, block: true }).range(heading.to);
}

/** 다음 미리보기를 기다리지 않고 바로 치울 것 — 글을 쓰기 시작한 줄의 안내와, 구분 줄을 떠난 폭(그 줄 끝에서 줄을 바꾸거나 표를 지웠다) */
function dropMisplaced(marks: DecorationSet, doc: Text): DecorationSet {
  return marks.update({
    filter: (from, _to, value) => {
      if (value.spec.widget instanceof GuideWidget) return !value.spec.widget.isInline || doc.lineAt(from).text.trim() === "";
      return !(value === typedWidths || value.spec.widget instanceof WidthsWidget) || DELIMITER_ROW_RE.test(doc.lineAt(from).text);
    },
  });
}

const marksField = StateField.define<DecorationSet>({
  create: () => Decoration.none,
  update(marks, tr) {
    const mapped = tr.docChanged ? dropMisplaced(marks.map(tr.changes), tr.newDoc) : marks;
    return tr.effects.reduce((shown, effect) => (effect.is(setDocumentMarks) ? buildMarks(tr.newDoc, effect.value, shown) : shown), mapped);
  },
  provide: (field) => EditorView.decorations.from(field),
});

// ── 꼴

const highlighting = HighlightStyle.define([
  { tag: tags.heading, fontWeight: "650", color: "var(--ink)" }, // 크기는 줄(cm-heading-n)이 정한다. 기본 꼴의 밑줄은 쓰지 않는다
  { tag: tags.strong, fontWeight: "650" },
  { tag: tags.emphasis, fontStyle: "italic" },
  { tag: tags.strikethrough, textDecoration: "line-through" },
  { tag: tags.link, color: "var(--accent-soft-ink)" },
  { tag: tags.url, color: "var(--ink-3)" },
  { tag: tags.monospace, fontFamily: "var(--font-mono)", fontSize: "0.92em" },
  { tag: [tags.processingInstruction, tags.contentSeparator], color: "var(--ink-4)", fontWeight: "400" }, // 문법 표시 — 있다는 것만 보이게
]);

const STEP = scaleText("1.4rem"); // 들여쓰기 한 걸음 — 글자와 함께 커진다
const HEADING_SIZES = ["1.3em", "1.17em", "1.07em", "1em", "1em", "1em"];

const theme = EditorView.theme({
  ".cm-scroller": { overflow: "auto", fontFamily: "var(--font-ui)", lineHeight: "1.75" },
  ".cm-content": { fontSize: scaleText("15px"), padding: "14px 0 40vh" }, // 마지막 줄도 화면 가운데에서 쓰게 아래를 비운다
  ".cm-line": { paddingRight: "16px" },
  ".cm-mono": { fontFamily: "var(--font-mono)", fontSize: scaleText("13px"), lineHeight: "1.6" },
  ".cm-box-edge": { color: "var(--ink-4)" },
  ".cm-heading": { paddingTop: "0.45em", paddingBottom: "0.1em" },
  ...Object.fromEntries(HEADING_SIZES.map((fontSize, index) => [`.cm-heading-${index + 1}`, { fontSize }])),
  ...Object.fromEntries(Array.from({ length: MAX_DEPTH + 1 }, (_, depth) => [`.cm-depth-${depth}`, { paddingLeft: `calc(12px + ${depth} * ${STEP})` }])),
  ".cm-clause-number": { marginRight: "0.6em", color: "var(--accent)", fontFamily: "var(--font-ui)", fontVariantNumeric: "tabular-nums", userSelect: "none" },
  ".cm-clause-heading": { fontWeight: "650" },
  ".cm-clause-step": { fontSize: "0.9em", fontWeight: "550" },
  ".cm-typed-widths": { color: "var(--accent)" },
  ".cm-table-widths": { marginLeft: "12px", padding: "1px 7px", borderRadius: "4px", border: "1px solid var(--line)", backgroundColor: "var(--sunken)", color: "var(--ink-3)", fontFamily: "var(--font-ui)", fontSize: scaleText("11.5px"), fontWeight: "550", fontVariantNumeric: "tabular-nums", whiteSpace: "nowrap", userSelect: "none" },
  ".cm-table-widths-typed": { borderColor: "color-mix(in srgb, var(--accent) 25%, transparent)", backgroundColor: "var(--accent-soft)", color: "var(--accent-soft-ink)" },
  ".cm-guide": { color: "var(--ink-3)", fontSize: scaleText("14px") },
  "div.cm-guide": { padding: `0 16px 0 calc(12px + ${STEP})` },
  "&.cm-focused": { outline: "none" },
  ".cm-activeLine": { backgroundColor: "color-mix(in srgb, var(--accent) 5%, transparent)" }, // 비치게 — 고른 글의 바탕은 그 아래에 그려진다
  ".cm-gutters": { backgroundColor: "transparent", borderRight: "none", color: "var(--ink-4)", fontSize: scaleText("11px") },
  ".cm-activeLineGutter": { backgroundColor: "transparent", color: "var(--ink-2)" },
  ".cm-gutterElement": { display: "flex", alignItems: "center", justifyContent: "flex-end" },
});

export function documentLookExtension(): Extension {
  return [looksField, marksField, lineClasses, syntaxHighlighting(highlighting), theme];
}
