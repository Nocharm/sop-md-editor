// 커서가 선 낱말을 원문과 미리보기에 함께 표시한다(설계 §15 S38). 미리보기를 누르면 어디로 갔는지, 원문을 누르면 그 글이 어디에 그려졌는지가 같은 표시로 보인다.
// 글을 고치는 동안은 두 쪽 모두 비워 둔다 — 쓰는 사람 곁에서 표시가 따라 움직이지 않게. 다시 커서를 옮기면 선다. 편집기 듣기는 여기에만 둔다.
"use client";

import { Compartment, StateEffect } from "@codemirror/state";
import { EditorView } from "@codemirror/view";
import { useEffect, useRef } from "react";

import { findTextRange, listTextBlocks, readBlockText } from "./block-text";
import { setCursorWord } from "./cm-cursor-word";
import { findWordAt } from "./text-places";
import type { UsePreviewResult } from "./use-preview";

const HIGHLIGHT_NAME = "cursor-word"; // app/motion.css의 ::highlight(...) 이름과 같게

type TextFinder = Pick<UsePreviewResult, "findSpotAt" | "findTextPos">;

interface CursorWord {
  range: Range; // 미리보기의 낱말
  from: number; // 원문의 낱말
  to: number;
}

function findCursorWord(view: EditorView, root: HTMLElement, { findSpotAt, findTextPos }: TextFinder): CursorWord | null {
  const { main } = view.state.selection;
  const spot = main.empty ? findSpotAt(main.head) : null;
  const block = spot && listTextBlocks(root).find((item) => Number(item.dataset.line) === spot.line);
  if (!spot || !block) return null;
  const text = readBlockText(block);
  const word = text.length === spot.length ? findWordAt(text, spot.offset) : null;
  if (!word) return null;
  const { line, length } = spot;
  const from = findTextPos({ line, length, offset: word.start + 1 }); // 첫 글자의 뒤 — 낱말 앞의 표시(`**`)를 칠하지 않게
  const to = findTextPos({ line, length, offset: word.end });
  const range = findTextRange(block, word.start, word.end);
  return range && from !== null && to !== null && from <= to && from > 0 ? { range, from: from - 1, to } : null;
}

/** root가 null이면(미리보기가 가려진 동안) 표시하지 않는다. html은 그린 글 — 바뀌면 옛 글 노드가 사라져 다시 칠한다 */
export function useCursorWord(view: EditorView | null, root: HTMLElement | null, html: string, finder: TextFinder): void {
  const isShown = useRef(false); // 새 미리보기가 오거나 탭을 다녀와도 — 표시하던 낱말이면 다시 칠한다
  useEffect(() => {
    if (!view || !root || html === "") return;
    const listener = new Compartment();
    let frame = 0;

    const clear = () => {
      if (typeof Highlight !== "undefined") CSS.highlights.delete(HIGHLIGHT_NAME); // jsdom · 오래된 브라우저에는 없다
    };
    const draw = () => {
      const word = findCursorWord(view, root, finder);
      clear();
      if (word && typeof Highlight !== "undefined") CSS.highlights.set(HIGHLIGHT_NAME, new Highlight(word.range));
      if (word || isShown.current) view.dispatch({ effects: setCursorWord.of(word && { from: word.from, to: word.to }) });
      isShown.current = word !== null;
    };
    const watcher = EditorView.updateListener.of((update) => {
      if (!update.docChanged && !update.selectionSet) return;
      cancelAnimationFrame(frame);
      if (update.docChanged) {
        clear();
        isShown.current = false;
      } else frame = requestAnimationFrame(draw); // 화살표를 누르고 있어도 한 틀에 한 번
    });
    view.dispatch({ effects: StateEffect.appendConfig.of(listener.of(watcher)) });
    if (isShown.current) draw();

    return () => {
      cancelAnimationFrame(frame);
      clear();
      view.dispatch({ effects: [listener.reconfigure([]), setCursorWord.of(null)] });
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- finder는 그릴 때마다 새 객체지만 안의 함수는 늘 최신을 읽는다
  }, [view, root, html]);
}
