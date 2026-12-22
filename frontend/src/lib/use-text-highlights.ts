// 미리보기 위 의견 칠하기 — CSS Custom Highlight API로 DOM을 바꾸지 않고(미리보기는 서버 HTML 그대로다) 열린 의견의 글은 옅게, 고른 것은 진하게. 색은 app/review.css.
// 이 API가 없는 브라우저 · 글 자리를 모르는 의견(문단 전체 · 낡음)은 고른 것의 블록에 테두리만 — 그 표시 하나만 속성으로 단다.
// 흐름도의 상자 · 화살표 글은 늘 상자에 표시한다(열린 것 · 고른 것 모두 속성) — SVG 글에 이 API의 바탕이 칠해지는지는 브라우저마다 다르다.
"use client";

import { useLayoutEffect } from "react";

import { findBlock, findFlowText, findMarkRange } from "./block-text";
import type { SelectedMark, TextMark } from "./review-model";

const OPEN_NAME = "review-open"; // review.css의 ::highlight(...) 이름과 같게
const SELECTED_NAME = "review-selected";
const CURRENT_ATTRIBUTE = "data-review-current";
const OPEN_ATTRIBUTE = "data-review-open"; // 흐름도의 상자 · 화살표 글에만

function readRegistry(): HighlightRegistry | null {
  if (typeof CSS === "undefined" || typeof Highlight === "undefined") return null; // jsdom · 오래된 브라우저
  return CSS.highlights;
}

/** html은 미리보기 글 — 바뀌면 옛 글 노드가 사라져 다시 칠한다. marks · selected는 부르는 쪽이 같은 값이면 같은 객체로 준다. 이름이 문서에 하나라 한 화면에 한 번만 쓴다 */
export function useTextHighlights(root: HTMLElement | null, html: string, marks: readonly TextMark[], selected: SelectedMark | null): void {
  useLayoutEffect(() => {
    if (!root || !html) return;
    const registry = readRegistry();
    const openRanges = marks.flatMap((mark) => findMarkRange(root, mark) ?? []);
    const openBoxes = openRanges.flatMap((range) => findFlowText(range.startContainer) ?? []);
    const selectedRange = selected ? findMarkRange(root, selected) : null;
    const selectedBox = selectedRange && findFlowText(selectedRange.startContainer);
    const current = selectedBox ?? (selected && (!registry || !selectedRange) ? findBlock(root, selected.block_id) : null);
    for (const box of openBoxes) box.setAttribute(OPEN_ATTRIBUTE, "");
    current?.setAttribute(CURRENT_ATTRIBUTE, "");
    if (registry) {
      registry.set(OPEN_NAME, new Highlight(...openRanges.filter((range) => !findFlowText(range.startContainer))));
      const strong = new Highlight(...(selectedRange && !selectedBox ? [selectedRange] : []));
      strong.priority = 1; // 겹친 자리는 고른 색으로
      registry.set(SELECTED_NAME, strong);
    }
    return () => {
      for (const box of openBoxes) box.removeAttribute(OPEN_ATTRIBUTE);
      current?.removeAttribute(CURRENT_ATTRIBUTE);
      registry?.delete(OPEN_NAME);
      registry?.delete(SELECTED_NAME);
    };
  }, [root, html, marks, selected]);
}
