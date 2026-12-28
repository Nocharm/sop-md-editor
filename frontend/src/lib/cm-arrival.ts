// 원문에서 방금 온 곳 · 방금 바뀐 곳의 왼쪽 막대(설계 §15 S37) — 줄 꾸밈일 뿐 글은 그대로다. 옅어지면(animationend) 거두고, 사람이 치기 시작하면 바로 거둔다: 쓰는 칸은 움직이지 않는다.
// 앱이 넣거나 고친 글은 거래의 userEvent로 알아 스스로 표시한다 — 부르는 곳마다 적지 않는다.
import { EditorState, StateEffect, StateField, type Extension, type Text, type Transaction, type TransactionSpec } from "@codemirror/state";
import { Decoration, EditorView, type DecorationSet } from "@codemirror/view";

import { MOTION } from "./motion";
import { rollInto } from "./use-roll";

const LIFE_MS = MOTION.base + MOTION.hold + MOTION.fade + 200; // 그어지고 머물고 옅어지기까지에 여유
const MAX_LINES = 200; // 큰 표를 통째로 바꿔도 줄마다 꾸밈을 달지 않게

export interface Arrival {
  from: number;
  to?: number; // 없으면 그 줄만
  isStill?: boolean; // 막대가 이미 그 자리에 있었다(언어 바꾸기) — 긋지 않고 옅어지기만
}

export const showArrival = StateEffect.define<readonly Arrival[]>();
const clearArrival = StateEffect.define<null>();

interface Shown {
  marks: DecorationSet;
  turn: number; // 같은 줄에 거듭 와도 다시 그어지게
  endsAt: number; // performance.now() — 줄이 화면 밖으로 굴러 나가면 끝났다는 사건이 오지 않는다. 나중에 그 줄로 돌아와도 다시 그어지지 않게
}

const NOTHING: Shown = { marks: Decoration.none, turn: 0, endsAt: 0 };

const isBlank = (doc: Text, number: number) => doc.line(number).text.trim() === "";

function buildMarks(doc: Text, arrivals: readonly Arrival[], turn: number): DecorationSet {
  const heads = new Map<number, string>();
  for (const { from, to = from, isStill } of arrivals) {
    // 앞뒤의 빈 줄은 빼고 사이의 빈 줄은 둔다 — 막대가 한 덩이로 이어지게
    let first = doc.lineAt(Math.min(from, doc.length)).number;
    let last = doc.lineAt(Math.min(to, doc.length)).number;
    while (first < last && isBlank(doc, first)) first += 1;
    while (last > first && isBlank(doc, last)) last -= 1;
    if (isBlank(doc, first)) continue;
    for (let number = first; number <= last && heads.size < MAX_LINES; number += 1) {
      heads.set(doc.line(number).from, `cm-arrival ${isStill ? "cm-arrival-still" : turn % 2 === 0 ? "cm-arrival-again" : ""}`);
    }
  }
  return Decoration.set([...heads].map(([at, name]) => Decoration.line({ class: name.trim() }).range(at)), true);
}

const arrivalField = StateField.define<Shown>({
  create: () => NOTHING,
  update(shown, tr) {
    for (const effect of tr.effects) {
      if (effect.is(showArrival)) return { marks: buildMarks(tr.newDoc, effect.value, shown.turn + 1), turn: shown.turn + 1, endsAt: performance.now() + LIFE_MS };
      if (effect.is(clearArrival)) return { ...shown, marks: Decoration.none };
    }
    if (!tr.docChanged || shown.marks.size === 0) return shown;
    return { ...shown, marks: tr.isUserEvent("input") || tr.isUserEvent("delete") ? Decoration.none : shown.marks.map(tr.changes) };
  },
  provide: (field) =>
    EditorView.decorations.of((view) => {
      const { marks, endsAt } = view.state.field(field);
      return performance.now() < endsAt ? marks : Decoration.none;
    }),
});

export interface ArrivalOptions {
  insertEvent: string; // 새 문단을 넣은 거래 — 줄이 늘었을 때만(글 안에 넣은 아이콘 · 링크는 치는 것과 같다)
  fixEvent: string; // 검사의 고침
}

/** 이 거래가 넣거나 고친 자리(바뀐 뒤의 글) */
function listChanged(tr: Transaction, { insertEvent, fixEvent }: ArrivalOptions): Arrival[] {
  const isInsert = tr.isUserEvent(insertEvent);
  if (!tr.docChanged || !(isInsert || tr.isUserEvent(fixEvent))) return [];
  const found: Arrival[] = [];
  tr.changes.iterChanges((_fromA, _toA, from, to, inserted) => {
    const isBelow = inserted.lines > 1 && inserted.line(1).text.trim() === ""; // 줄 끝에서 줄을 바꿔 넣었다 — 그 앞의 글은 바뀐 것이 아니다
    if (!isInsert || inserted.lines > 1) found.push({ from: isBelow ? from + inserted.line(1).length + 1 : from, to });
  });
  return found;
}

export function arrivalExtension(options: ArrivalOptions): Extension {
  return [
    arrivalField,
    EditorState.transactionExtender.of((tr): Pick<TransactionSpec, "effects"> | null => {
      const changed = listChanged(tr, options);
      return changed.length > 0 ? { effects: showArrival.of(changed) } : null;
    }),
    EditorView.domEventHandlers({
      animationend(event, view) {
        if (event.animationName.startsWith("bar-fade")) view.dispatch({ effects: clearArrival.of(null) });
      },
    }),
  ];
}

/** 보이게 굴린 뒤 표시한다 — scroll은 편집기의 scrollIntoView 효과를 짓고, 도착했을 때 한 번 더 부른다(굴러가는 사이 줄 높이를 새로 잰다) */
function arrive(view: EditorView, scroll: () => StateEffect<unknown>, readArrival: () => Arrival): void {
  rollInto(
    view.scrollDOM,
    () => {
      view.dispatch({ effects: scroll() });
      if (view.scrollDOM.clientHeight > 0) view.lineBlockAtHeight(0); // 재는 일을 지금 시킨다 — 두면 다음 그리기 틀에 굴러 갈 곳을 알 수 없다
    },
    (isWhole) => {
      if (view.dom.isConnected) view.dispatch({ effects: [showArrival.of([readArrival()]), ...(isWhole ? [scroll()] : [])] });
    },
  );
}

/** 커서를 그 자리로 옮기고 가운데로 굴려 표시한다. to가 있으면(표 · 흐름도) 그 끝 줄까지. userEvent를 적지 않는다 — 굴림 맞춤이 청한 이동으로 안다(use-scroll-sync) */
export function goToPosition(view: EditorView, pos: number, to: number = pos): void {
  view.dispatch({ selection: { anchor: pos } });
  const length = to - pos;
  const readHead = () => view.state.selection.main.head;
  arrive(
    view,
    () => EditorView.scrollIntoView(readHead(), { y: "center" }),
    () => ({ from: readHead(), to: Math.min(readHead() + length, view.state.doc.length) }),
  );
}

/** 커서는 두고 그 글이 보이게 굴려 표시한다 — 이미 보이면 굴리지 않는다 */
export function revealRange(view: EditorView, scroll: () => StateEffect<unknown>, range: Arrival): void {
  arrive(view, scroll, () => ({ from: Math.min(range.from, view.state.doc.length), to: Math.min(range.to ?? range.from, view.state.doc.length) }));
}
