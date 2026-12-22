// 블록 표지 {#b-…} 보기 — 흐리게 칠하고 한 덩어리로(커서가 표지 안에 들어가지 않는다), 줄 끝 표지 뒤에 친 글은 표지 앞으로.
// 보기 · 입력 도움일 뿐 판정이 아니다(표지 판정은 backend app/dialect/markers.py).
import { EditorState, Transaction, type Extension, type Text } from "@codemirror/state";
import { Decoration, EditorView, MatchDecorator, ViewPlugin, type DecorationSet, type ViewUpdate } from "@codemirror/view";

import { serverEditAnnotation } from "./editor-sync";

// backend BLOCK_ID_PATTERN(b- + 소문자 · 숫자 4–12자)과 같은 폭 — 그 밖의 글은 흐리지 않아 사람이 틀린 표지를 본다
const MARKER_SOURCE = String.raw`\{#b-[a-z0-9]{4,12}(?: \.ai-draft)?\}`; // backend DRAFT_MARK — AI가 쓰고 사람이 아직 확인하지 않은 글
const BLOCK_MARKER_RE = new RegExp(MARKER_SOURCE, "g");
const LINE_END_MARKER_RE = new RegExp(String.raw`[ \t]*` + MARKER_SOURCE + String.raw`[ \t]*$`); // backend TRAILING_MARKER_RE와 같은 꼴
const MARKER_ONLY_HEAD_RE = /^[ \t>]*$/; // 표지 앞이 들여쓰기 · 인용 머리뿐 = 표 · 울타리 위의 표지 줄

const plainMarker = Decoration.mark({ class: "cm-block-marker" });
const draftMarker = Decoration.mark({ class: "cm-block-marker cm-block-marker-draft" });

const markerDecorator = new MatchDecorator({
  regexp: BLOCK_MARKER_RE,
  decoration: (match) => (match[0].includes(".ai-draft") ? draftMarker : plainMarker),
});

const markerPlugin = ViewPlugin.fromClass(
  class {
    decorations: DecorationSet;

    constructor(view: EditorView) {
      this.decorations = markerDecorator.createDeco(view);
    }

    update(update: ViewUpdate) {
      this.decorations = markerDecorator.updateDeco(update, this.decorations);
    }
  },
  {
    decorations: (plugin) => plugin.decorations,
    // 같은 칠을 원자 범위로 — 화살표는 표지를 건너뛰고 지우기는 표지를 통째로 지운다
    provide: (plugin) => EditorView.atomicRanges.of((view) => view.plugin(plugin)?.decorations ?? Decoration.none),
  },
);

const markerTheme = EditorView.baseTheme({
  ".cm-block-marker": { color: "var(--ink-4)", fontSize: "0.85em" },
  ".cm-block-marker-draft": { color: "var(--warn-ink)" }, // 확인하지 않은 AI 초안 — 표시가 든 표지는 경고 색(D73)
});

/**
 * pos가 제목 · 문단 줄 끝 표지 뒤(표지 끝 ~ 줄 끝)면 그 표지 앞 자리(앞 공백 앞), 아니면 null.
 * 표지 뒤에 글이 붙으면 표지가 블록 끝이 아니게 되어 서버가 지우고 새 id를 단다 — 두 언어 짝이 그 id에 걸린다.
 */
export function findLineEndMarkerStart(doc: Text, pos: number): number | null {
  const line = doc.lineAt(pos);
  const found = LINE_END_MARKER_RE.exec(line.text);
  if (!found || MARKER_ONLY_HEAD_RE.test(line.text.slice(0, found.index))) return null;
  const markerEnd = line.from + found.index + found[0].trimEnd().length;
  return pos >= markerEnd ? line.from + found.index : null;
}

// 사람이 친 한 줄 글(타자 · 한 줄 붙여 넣기)이 줄 끝 표지 뒤에 들어가면 표지 앞으로 옮긴다. 줄바꿈(Enter)은 표지 뒤 그대로 — 새 블록이다.
// IME 조합(input.type.compose)은 옮기지 않는다 — 브라우저가 조합 중인 자리와 글이 어긋나 조합이 깨진다. 조합은 아래 keydown이 미리 커서를 옮긴다.
const keepMarkerAtLineEnd = EditorState.transactionFilter.of((tr) => {
  if (!tr.docChanged || !tr.isUserEvent("input") || tr.isUserEvent("input.type.compose") || tr.annotation(serverEditAnnotation)) return tr;
  const moves: { at: number; text: string; cursor: number }[] = [];
  let changeCount = 0;
  tr.changes.iterChanges((fromA, toA, fromB, toB, inserted) => {
    changeCount += 1;
    if (fromA !== toA || inserted.lines !== 1) return;
    const at = findLineEndMarkerStart(tr.startState.doc, fromA);
    const head = tr.newSelection.main.head;
    // 친 글 안의 커서 자리는 그대로(closeBrackets는 "()" 사이에 둔다), 그 밖이면 친 글 끝
    if (at !== null) moves.push({ at, text: inserted.toString(), cursor: head >= fromB && head <= toB ? head - fromB : toB - fromB });
  });
  if (changeCount !== 1 || moves.length !== 1) return tr; // 여러 커서 · 고쳐 쓰기는 그대로
  const [{ at, text, cursor }] = moves;
  return {
    changes: { from: at, insert: text },
    selection: { anchor: at + cursor },
    effects: tr.effects,
    userEvent: tr.annotation(Transaction.userEvent),
    scrollIntoView: tr.scrollIntoView,
  };
});

// IME(한글 등)는 조합을 시작하기 전에 keydown(keyCode 229)이 먼저 온다 — 그때 커서를 표지 앞으로 옮겨 조합이 표지 앞에서 일어나게 한다
const moveCursorBeforeComposing = EditorView.domEventHandlers({
  keydown(event, view) {
    // keyCode는 낡은 칸이지만 IME 키를 알리는 값이 이것뿐인 브라우저가 있다
    if (event.isComposing || (event.key !== "Process" && event.keyCode !== 229)) return false;
    const { ranges, main } = view.state.selection;
    if (ranges.length !== 1 || !main.empty) return false;
    const at = findLineEndMarkerStart(view.state.doc, main.head);
    if (at !== null) view.dispatch({ selection: { anchor: at } });
    return false;
  },
});

export function blockMarkerExtension(): Extension {
  return [markerPlugin, markerTheme, keepMarkerAtLineEnd, moveCursorBeforeComposing];
}
