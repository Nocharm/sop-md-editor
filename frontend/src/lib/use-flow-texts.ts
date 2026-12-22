// 흐름도의 상자 · 화살표 글 — 글쇠로도 고르게 하고(그림마다 Tab 한 번으로 들어와 화살표 키로 옮기고 Enter · Space로 고른다) 골라 둔 것에 표시를 단다. 미리보기는 서버 HTML이라 속성은 그린 뒤에 여기서 붙인다.
// 누르는 것은 화면의 처리기가 맡는다(picked-text.ts) — 두 번 누름과 칠한 글의 카드가 화면마다 다르다.
"use client";

import { useEffect, useLayoutEffect } from "react";

import type { AnchorInput } from "./api-review";
import { findBlockRange, findFlowText, listFlowTexts } from "./block-text";
import { selectFlowText } from "./picked-text";

const PICKED_ATTRIBUTE = "data-review-picked"; // app/review.css
const STEPS: Readonly<Record<string, number>> = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 };

/** 이 글을 다음 Tab의 자리로 — 그림 하나에 Tab은 한 번이라 상자가 많아도 문서를 지나가는 데 걸리지 않는다 */
function setTabStop(items: readonly SVGElement[], current: SVGElement): void {
  for (const item of items) item.setAttribute("tabindex", item === current ? "0" : "-1");
}

interface FlowTextOptions {
  canPick: boolean; // 거짓이면 그림은 그저 그림이다
  label: string; // 그림의 이름 — 어떻게 고르는지까지(화면 읽기 프로그램)
  picked: AnchorInput | null; // 골라 둔 글 — 흐름도의 것이면 그 상자에 표시한다
}

/** html은 미리보기 글 — 바뀌면 그림이 새로 그려져 다시 단다 */
export function useFlowTexts(root: HTMLElement | null, html: string, { canPick, label, picked }: FlowTextOptions): void {
  useEffect(() => {
    if (!root || !html || !canPick) return;
    const drawings = Array.from(root.querySelectorAll("[data-block-id] svg.md-flow"), (svg) => ({ svg, items: listFlowTexts(svg) })).filter(({ items }) => items.length > 0);
    for (const { svg, items } of drawings) {
      svg.setAttribute("role", "group");
      svg.setAttribute("aria-label", label);
      for (const item of items) item.setAttribute("role", "button"); // 이름은 상자의 글이다
      setTabStop(items, items[0]);
    }

    function findItems(flowText: SVGElement): SVGElement[] {
      return drawings.find(({ items }) => items.includes(flowText))?.items ?? [];
    }
    function handleFocus(event: FocusEvent) {
      const flowText = findFlowText(event.target);
      if (flowText) setTabStop(findItems(flowText), flowText);
    }
    function handleKeyDown(event: KeyboardEvent) {
      const flowText = findFlowText(event.target);
      if (!flowText || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
      const items = findItems(flowText);
      const step = STEPS[event.key];
      const next = step === undefined ? undefined : items[items.indexOf(flowText) + step];
      if (event.key === "Enter" || event.key === " ") selectFlowText(flowText);
      else if (next) next.focus();
      else return; // 끝에서 더 가면 여느 화살표 키처럼 칸이 구른다
      event.preventDefault();
    }

    root.addEventListener("focusin", handleFocus);
    root.addEventListener("keydown", handleKeyDown);
    return () => {
      root.removeEventListener("focusin", handleFocus);
      root.removeEventListener("keydown", handleKeyDown);
      for (const { svg, items } of drawings) {
        for (const name of ["role", "aria-label"]) svg.removeAttribute(name);
        for (const item of items) for (const name of ["role", "tabindex"]) item.removeAttribute(name);
      }
    };
  }, [root, html, canPick, label]);

  const { block_id: blockId, start, quote } = picked ?? { block_id: null, start: 0, quote: "" };
  useLayoutEffect(() => {
    const range = root && html && blockId !== null ? findBlockRange(root, blockId, start, start + quote.length) : null;
    const flowText = range && findFlowText(range.startContainer);
    flowText?.setAttribute(PICKED_ATTRIBUTE, "");
    return () => flowText?.removeAttribute(PICKED_ATTRIBUTE);
  }, [root, html, blockId, start, quote]);
}
