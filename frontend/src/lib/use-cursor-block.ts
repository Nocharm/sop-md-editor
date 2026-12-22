// 커서가 든 블록 — 보인 미리보기의 블록(서버 판정)을 지금 글로 옮겨 커서와 맞춘다. 의견 칸의 "이 문단만"과 문단 의견이 쓴다. 편집기 듣기는 여기에만 둔다.
"use client";

import { Compartment, StateEffect, type EditorState } from "@codemirror/state";
import { EditorView } from "@codemirror/view";
import { useCallback, useSyncExternalStore } from "react";

import type { UsePreviewResult } from "./use-preview";

type PreviewBlocks = Pick<UsePreviewResult, "readBlocks" | "findLinePos">;

/** 표지가 있는 블록의 id — 블록 밖(빈 줄 · 문서 머리)이거나 아직 저장하지 않아 표지가 없으면 null */
function findCursorBlockId({ doc, selection }: EditorState, { readBlocks, findLinePos }: PreviewBlocks): string | null {
  const { head } = selection.main;
  for (const block of readBlocks()) {
    const from = findLinePos(block.line_start);
    const lastLine = findLinePos(block.line_end - 1);
    if (from === null || lastLine === null || from > head) return null; // 블록은 글 차례라 여기부터는 모두 커서 뒤다
    if (head <= doc.lineAt(lastLine).to) return block.id;
  }
  return null;
}

/** view가 null이면 듣지 않는다(의견 칸을 닫아 둔 동안) */
export function useCursorBlock(view: EditorView | null, preview: PreviewBlocks): string | null {
  const subscribe = useCallback(
    (notify: () => void) => {
      if (!view) return () => undefined;
      const listener = new Compartment();
      const watcher = EditorView.updateListener.of((update) => {
        if (update.docChanged || update.selectionSet) notify();
      });
      view.dispatch({ effects: StateEffect.appendConfig.of(listener.of(watcher)) });
      return () => view.dispatch({ effects: listener.reconfigure([]) });
    },
    [view],
  );
  return useSyncExternalStore(
    subscribe,
    () => (view ? findCursorBlockId(view.state, preview) : null),
    () => null,
  );
}
