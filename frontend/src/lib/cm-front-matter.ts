// 문서 머리(맨 위 --- … ---) 보기 — 마크다운 강조가 이 덩이를 밑줄 제목으로 읽어 굵게 칠하던 것을 걷고, 칸 이름(doc_no:)을 화면 말로 보인다. 원문 글은 그대로다.
// 이름은 한 덩어리라 커서가 들어가지 않고, 그 뒤에서 지우기 · 그 앞에 치기로 칸이 사라지지 않게 한다 — 칸의 뜻은 서버가 읽는다(backend app/dialect/parser.py).
import { EditorSelection, EditorState, Prec, StateEffect, type Extension, type Range, type Text } from "@codemirror/state";
import { Decoration, EditorView, keymap, ViewPlugin, WidgetType, type DecorationSet, type ViewUpdate } from "@codemirror/view";

import { scaleText } from "./text-size";

const MAX_LINES = 40; // 머리는 몇 줄뿐이다 — 닫는 줄이 없는 긴 글을 끝까지 훑지 않게
const KEYS: ReadonlySet<string> = new Set(["doc_no", "title", "type", "lang", "rev", "dept"]); // 화면 말이 있는 칸 — front-matter.<이름> 문구
const KEY_RE = /^([a-z_]+):[ \t]*/;

/** 화면 언어가 바뀌었다 — 이름을 다시 그린다 */
export const refreshFrontMatter = StateEffect.define<null>();

export interface HeadKey {
  name: string;
  from: number; // 줄 머리
  to: number; // 값이 시작하는 자리
}

interface Head {
  lines: number; // 여는 줄부터 닫는 줄까지의 줄 수, 머리가 없으면 0
  keys: HeadKey[];
}

/** 문서 머리의 줄 수와 화면 말이 있는 칸 이름의 자리 */
export function readHead(doc: Text): Head {
  if (!/^---+[ \t]*$/.test(doc.line(1).text)) return { lines: 0, keys: [] };
  const keys: HeadKey[] = [];
  for (let number = 2; number <= Math.min(doc.lines, MAX_LINES); number += 1) {
    const line = doc.line(number);
    if (/^(?:---+|\.\.\.)[ \t]*$/.test(line.text)) return { lines: number, keys };
    const found = KEY_RE.exec(line.text);
    if (found && KEYS.has(found[1])) keys.push({ name: found[1], from: line.from, to: line.from + found[0].length });
  }
  return { lines: 0, keys: [] };
}

class KeyWidget extends WidgetType {
  constructor(readonly label: string) {
    super();
  }

  eq(other: KeyWidget): boolean {
    return other.label === this.label;
  }

  toDOM(): HTMLElement {
    const span = document.createElement("span");
    span.className = "cm-front-key";
    span.textContent = this.label;
    return span;
  }
}

const headLine = Decoration.line({ class: "cm-front-matter" });

const theme = EditorView.baseTheme({
  // 강조는 글자마다 클래스를 단다 — 줄 안의 것까지 눌러야 굵기와 밑줄이 걷힌다
  ".cm-front-matter, .cm-front-matter *": { fontWeight: "400 !important", textDecoration: "none !important" },
  ".cm-front-key": { display: "inline-block", minWidth: "7.5em", paddingRight: "1em", color: "var(--ink-3)", fontFamily: "var(--font-ui)", fontSize: scaleText("13px") },
});

/** readLabel은 지금 화면 언어의 칸 이름 — 확장은 한 번 짜이므로 늘 최신을 읽는 함수로 받는다 */
export function frontMatterExtension(readLabel: (name: string) => string): Extension {
  function build(doc: Text): { all: DecorationSet; keys: DecorationSet } {
    const { lines, keys } = readHead(doc);
    const labels = keys.map(({ name, from, to }) => Decoration.replace({ widget: new KeyWidget(readLabel(name)) }).range(from, to));
    const marks: Range<Decoration>[] = [...labels];
    for (let number = 1; number <= lines; number += 1) marks.push(headLine.range(doc.line(number).from));
    return { all: Decoration.set(marks, true), keys: Decoration.set(labels, true) };
  }

  const plugin = ViewPlugin.fromClass(
    class {
      drawn: { all: DecorationSet; keys: DecorationSet };

      constructor(view: EditorView) {
        this.drawn = build(view.state.doc);
      }

      update(update: ViewUpdate) {
        const isRefresh = update.transactions.some((tr) => tr.effects.some((effect) => effect.is(refreshFrontMatter)));
        if (update.docChanged || isRefresh) this.drawn = build(update.state.doc);
      }
    },
    {
      decorations: (value) => value.drawn.all,
      provide: (of) => EditorView.atomicRanges.of((view) => view.plugin(of)?.drawn.keys ?? Decoration.none),
    },
  );

  // 이름 바로 뒤의 Backspace · 바로 앞의 Delete는 덩어리를 통째로 지운다 — 값만 고치는 자리라 아무 일도 하지 않는다
  function keepKey(view: EditorView, event: KeyboardEvent): boolean {
    if (event.key !== "Backspace" && event.key !== "Delete") return false;
    const { main } = view.state.selection;
    if (!main.empty) return false;
    return readHead(view.state.doc).keys.some(({ from, to }) => main.head === (event.key === "Backspace" ? to : from));
  }

  // 커서는 이름 앞(줄 머리)에 서지 않는다 — 거기서 친 글은 칸 이름을 깨뜨린다. 값 머리에서 왼쪽으로 가면 앞 줄 끝으로
  const keepCursorInValue = EditorState.transactionFilter.of((tr) => {
    if (!tr.selection || tr.docChanged || !tr.newSelection.main.empty) return tr;
    const { head } = tr.newSelection.main;
    const key = readHead(tr.newDoc).keys.find(({ from }) => from === head);
    if (!key) return tr;
    const isMovingBack = tr.startState.selection.main.head === key.to;
    return [tr, { selection: EditorSelection.cursor(isMovingBack ? key.from - 1 : key.to), sequential: true }];
  });

  return [plugin, theme, keepCursorInValue, Prec.highest(keymap.of([{ any: keepKey }]))];
}
