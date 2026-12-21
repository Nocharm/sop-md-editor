// 블록 표지 {#b-…} 보기 — 흐리게 칠하고 한 덩어리로(커서가 표지 안에 들어가지 않는다). 보기일 뿐 판정이 아니다(표지 판정은 backend app/dialect/markers.py).
import type { Extension } from "@codemirror/state";
import { Decoration, EditorView, MatchDecorator, ViewPlugin, type DecorationSet, type ViewUpdate } from "@codemirror/view";

// backend BLOCK_ID_PATTERN(b- + 소문자 · 숫자 4–12자)과 같은 폭 — 그 밖의 글은 흐리지 않아 사람이 틀린 표지를 본다
const BLOCK_MARKER_RE = /\{#b-[a-z0-9]{4,12}\}/g;

const markerDecorator = new MatchDecorator({
  regexp: BLOCK_MARKER_RE,
  decoration: Decoration.mark({ class: "cm-block-marker" }),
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
});

export function blockMarkerExtension(): Extension {
  return [markerPlugin, markerTheme];
}
