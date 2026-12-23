// 블록 표지 {#b-…} — 사람이 손댈 일이 없어 숨기고 한 덩어리로 둔다(커서가 표지 안에 들어가지 않는다. 설계 S11). 확인하지 않은 AI 초안만 "AI 초안" 꼬리표로 보인다. 사람이 친 · 지운 · 붙인 고침은 표지가 제 글 곁에 남게 옮긴다(자리는 marker-model.ts).
// 보기 · 입력 도움일 뿐 판정이 아니다(표지 판정은 backend app/dialect/markers.py).
import { EditorSelection, EditorState, Prec, Transaction, type ChangeSet, type Extension } from "@codemirror/state";
import { Decoration, EditorView, keymap, MatchDecorator, ViewPlugin, WidgetType, type DecorationSet, type ViewUpdate } from "@codemirror/view";

import { isLineInFence } from "./cm-document-look";
import { serverEditAnnotation } from "./editor-sync";
import { genId } from "./id";
import { listKept, MARKER_RE, placeChange, planCut, readBlockMarker, readTextMarker, renewCopiedIds, stepBackspace, stepDelete, type PlacedChange } from "./marker-model";

const CUT_ID_LENGTH = 8; // 잘라낸 글에 싣는 새 표지의 글자 수(b- 뒤) — 다른 문서에 붙여도 겹치지 않을 만큼, backend가 읽는 4–12 안에서

function drawId(length: number): string {
  return genId().replaceAll("-", "").slice(0, length); // 16진 글자라 표지의 글자(소문자 · 숫자) 안이다
}

class DraftWidget extends WidgetType {
  constructor(readonly label: string) {
    super();
  }

  eq(other: DraftWidget): boolean {
    return other.label === this.label;
  }

  toDOM(): HTMLElement {
    const span = document.createElement("span");
    span.className = "cm-draft-tag";
    span.textContent = this.label;
    return span;
  }
}

const hidden = Decoration.replace({});
const codeText = Decoration.mark({ class: "cm-block-marker" }); // 울타리 안의 표지 모양 글은 코드다 — 보이게 두되 흐리게

function buildMarkerPlugin(readDraftLabel: () => string) {
  const decorator = new MatchDecorator({
    regexp: MARKER_RE,
    decoration(match, view, pos) {
      if (isLineInFence(view.state, pos)) return codeText;
      return match[0].includes(".ai-draft") ? Decoration.replace({ widget: new DraftWidget(readDraftLabel()) }) : hidden;
    },
  });
  return ViewPlugin.fromClass(
    class {
      decorations: DecorationSet;

      constructor(view: EditorView) {
        this.decorations = decorator.createDeco(view);
      }

      update(update: ViewUpdate) {
        this.decorations = decorator.updateDeco(update, this.decorations);
      }
    },
    {
      decorations: (plugin) => plugin.decorations,
      // 같은 자리를 원자 범위로 — 화살표는 표지를 건너뛰고 지우기는 표지를 통째로 지운다
      provide: (plugin) => EditorView.atomicRanges.of((view) => view.plugin(plugin)?.decorations ?? Decoration.none),
    },
  );
}

const markerTheme = EditorView.baseTheme({
  ".cm-block-marker": { color: "var(--ink-4)" },
  ".cm-draft-tag": {
    marginLeft: "0.4em", padding: "1px 6px", borderRadius: "5px", border: "1px solid var(--status-draft-line)", backgroundColor: "var(--status-draft-bg)", color: "var(--status-draft-ink)",
    fontFamily: "var(--font-ui)", fontSize: "11px", fontWeight: "600", verticalAlign: "0.12em", userSelect: "none",
  },
});

interface TypedPlace {
  fromB: number; // 옮기기 전의 새 글에서 이 고침이 넣은 글의 자리
  toB: number;
  placed: readonly PlacedChange[];
}

// 옮기기 전의 새 글 자리 → 옮긴 뒤의 자리. 넣은 글 안의 커서는 그 글을 따라간다(closeBrackets는 "()" 사이에 둔다)
function mapPlaced(pos: number, tr: Transaction, places: readonly TypedPlace[], changes: ChangeSet): number {
  const typed = places.find(({ fromB, toB }) => pos >= fromB && pos <= toB);
  if (!typed) return changes.mapPos(tr.changes.invertedDesc.mapPos(pos), 1);
  const offset = pos - typed.fromB;
  const piece = typed.placed.find(({ textFrom, length }) => offset <= textFrom + length) ?? typed.placed[typed.placed.length - 1];
  return changes.mapPos(piece.from, -1) + piece.lead + Math.max(0, offset - piece.textFrom);
}

// 사람의 고침만 — 되돌리기 · 서버 고침 · 확인(check.fix)은 그대로 둔다. 줄째 옮기기(move.line)는 표지 줄도 옮기는 것이라 뺀다.
// IME 조합(input.type.compose)은 옮기지 않는다 — 브라우저가 조합 중인 자리와 글이 어긋나 조합이 깨진다. 조합은 아래 keydown이 미리 커서를 옮긴다.
const keepMarkersByText = EditorState.transactionFilter.of((tr) => {
  const isByHand = tr.isUserEvent("input") || tr.isUserEvent("delete") || tr.isUserEvent("move.drop");
  if (!tr.docChanged || !isByHand || tr.isUserEvent("input.type.compose") || tr.annotation(serverEditAnnotation)) return tr;
  const places: TypedPlace[] = [];
  let isPlaced = false;
  tr.changes.iterChanges((from, to, fromB, toB, inserted) => {
    const typed = inserted.toString();
    const text = tr.isUserEvent("input") ? renewCopiedIds(tr.startState.doc, { from, to, text: typed }, drawId) : typed;
    const placed = placeChange(tr.startState.doc, { from, to, text });
    isPlaced ||= placed !== null || text !== typed;
    places.push({ fromB, toB, placed: placed ?? [{ from, to, insert: text, lead: 0, textFrom: 0, length: text.length }] });
  });
  if (!isPlaced) return tr;
  const changes = tr.startState.changes(places.flatMap(({ placed }) => placed.map(({ from, to, insert }) => ({ from, to, insert }))));
  const { ranges, mainIndex } = tr.newSelection;
  return {
    changes,
    selection: EditorSelection.create(
      ranges.map(({ anchor, head }) => EditorSelection.range(mapPlaced(anchor, tr, places, changes), mapPlaced(head, tr, places, changes))),
      mainIndex,
    ),
    effects: tr.effects,
    userEvent: tr.annotation(Transaction.userEvent),
    scrollIntoView: tr.scrollIntoView,
  };
});

// 표지는 글자가 아니다 — 표지 뒤의 Backspace가 표지를 지우면 한 번에 짝과 초안 표시를 잃는다. 커서를 글 끝으로 옮겨 원래 글쇠(낱말 · 줄 단위도)가 글을 지우게 한다
function handleMarkerKey(view: EditorView, event: KeyboardEvent): boolean {
  if ((event.key !== "Backspace" && event.key !== "Delete") || event.isComposing || view.state.readOnly) return false;
  if (event.key === "Delete" && event.shiftKey) return false; // 윈도우의 잘라내기
  const { doc, selection } = view.state;
  if (selection.ranges.length !== 1 || !selection.main.empty) return false;
  const step = event.key === "Backspace" ? stepBackspace(doc, selection.main.head) : stepDelete(doc, selection.main.head);
  if (!step) return false;
  if (step.remove) view.dispatch({ changes: step.remove, userEvent: "delete.backward", scrollIntoView: true });
  if (step.cursor !== undefined) view.dispatch({ selection: { anchor: step.cursor }, scrollIntoView: true });
  return step.isDone;
}

// IME(한글 등)는 조합을 시작하기 전에 keydown(keyCode 229)이 먼저 온다 — 그때 조합이 표지를 건드리지 않을 자리로 커서 · 고른 범위를 옮긴다
const prepareComposing = EditorView.domEventHandlers({
  keydown(event, view) {
    // keyCode는 낡은 칸이지만 IME 키를 알리는 값이 이것뿐인 브라우저가 있다
    if (event.isComposing || (event.key !== "Process" && event.keyCode !== 229) || view.state.readOnly) return false;
    const { doc, selection } = view.state;
    const { ranges, main } = selection;
    if (ranges.length !== 1) return false;
    if (!main.empty) {
      const kept = listKept(doc, main.from, main.to);
      if (kept.length === 1 && kept[0].to >= main.to) view.dispatch({ selection: { anchor: main.from, head: Math.max(main.from, kept[0].from) } });
      return false;
    }
    const line = doc.lineAt(main.head);
    const marker = readTextMarker(line);
    const block = readBlockMarker(doc, line.number);
    if (marker && main.head >= marker.to) view.dispatch({ selection: { anchor: marker.textEnd } });
    // 표 위의 표지 줄에서 치기 시작했다 — 그 위에 빈 줄을 만들어 거기서
    if (block) view.dispatch({ changes: { from: line.from, insert: block.head + "\n" }, selection: { anchor: line.from + block.head.length }, userEvent: "input" });
    return false;
  },
});

const cutWithMarker = EditorView.domEventHandlers({
  cut(event, view) {
    const { doc, selection, readOnly } = view.state;
    const { main, ranges } = selection;
    if (readOnly || ranges.length !== 1 || main.empty || !event.clipboardData) return false;
    const plan = planCut(doc, main.from, main.to);
    if (!plan) return false; // CodeMirror가 자른다
    event.clipboardData.setData("text/plain", doc.sliceString(plan.from, plan.to) + (plan.needsMarker ? ` {#b-${drawId(CUT_ID_LENGTH)} .ai-draft}` : ""));
    view.dispatch({ changes: { from: plan.from, to: plan.to }, userEvent: "delete.cut", scrollIntoView: true });
    return true;
  },
});

/** readDraftLabel은 지금 화면 언어의 "AI 초안" — 확장은 한 번 짜인다 */
export function blockMarkerExtension(readDraftLabel: () => string = () => "AI draft"): Extension {
  // Prec.highest — markdown()의 Enter · Backspace(Prec.high)보다 먼저. 자동 완성의 글쇠도 highest지만 basicSetup이 앞이라 열린 / 메뉴가 먼저 받는다
  return [buildMarkerPlugin(readDraftLabel), markerTheme, keepMarkersByText, Prec.highest(keymap.of([{ any: handleMarkerKey }])), prepareComposing, cutWithMarker];
}
