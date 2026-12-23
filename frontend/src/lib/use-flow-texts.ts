// 흐름도의 그림과 상자 · 화살표 글 — 글쇠로도 고르게 하고(그림마다 Tab 한 번으로 들어와, 그대로 Enter · Space면 흐름도 전체, 화살표 키로 글에 옮겨 가 고르면 그 글) 골라 둔 것에 표시를 단다. 미리보기는 서버 HTML이라 속성은 그린 뒤에 여기서 붙인다.
// 누르는 것은 화면의 처리기가 맡는다(picked-text.ts) — 두 번 누름과 칠한 글의 카드가 화면마다 다르다.
// 고를 수 없는 때에는 링크가 있는 상자만 글쇠로 갈 수 있다 — Tab으로 서고 Enter면 누른 것과 같다(글의 링크처럼).
"use client";

import { useEffect, useLayoutEffect } from "react";

import type { AnchorInput } from "./api-review";
import { findFlowPart, listFlowDrawings, listFlowTexts } from "./block-text";
import { selectFlowPart } from "./picked-text";

const PICKED_ATTRIBUTE = "data-review-picked"; // app/review.css
const STEPS: Readonly<Record<string, number>> = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 };

/** 이것을 다음 Tab의 자리로 — 그림 하나에 Tab은 한 번이라 상자가 많아도 문서를 지나가는 데 걸리지 않는다 */
function setTabStop(stops: readonly SVGElement[], current: SVGElement): void {
  for (const stop of stops) stop.setAttribute("tabindex", stop === current ? "0" : "-1");
}

interface FlowTextOptions {
  canPick: boolean; // 거짓이면 그림은 그저 그림이다(링크가 있는 상자만 링크)
  label: string; // 그림의 이름 — 어떻게 고르는지까지(화면 읽기 프로그램)
  picked: AnchorInput | null; // 골라 둔 것 — 흐름도의 것이면 그 상자나 그림에 표시한다
}

/** html은 미리보기 글 — 바뀌면 그림이 새로 그려져 다시 단다 */
export function useFlowTexts(root: HTMLElement | null, html: string, { canPick, label, picked }: FlowTextOptions): void {
  useEffect(() => {
    if (!root || !html || !canPick) return;
    const drawings = listFlowDrawings(root).map((drawing) => [drawing, ...listFlowTexts(drawing)]); // 그림마다 글쇠가 서는 자리 — 그림이 맨 앞이다
    for (const stops of drawings) {
      const [drawing, ...texts] = stops;
      drawing.setAttribute("role", "group");
      drawing.setAttribute("aria-label", label);
      for (const text of texts) text.setAttribute("role", "button"); // 이름은 상자의 글이다
      setTabStop(stops, drawing);
    }

    function findStops(target: EventTarget | null): { stops: SVGElement[]; at: number } | null {
      for (const stops of drawings) {
        const at = stops.findIndex((stop) => stop === target);
        if (at !== -1) return { stops, at };
      }
      return null;
    }
    function handleFocus(event: FocusEvent) {
      const found = findStops(event.target);
      if (found) setTabStop(found.stops, found.stops[found.at]);
    }
    function handleKeyDown(event: KeyboardEvent) {
      const found = findStops(event.target);
      if (!found || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
      const step = STEPS[event.key];
      const next = step === undefined ? undefined : found.stops[found.at + step];
      if (event.key === "Enter" || event.key === " ") selectFlowPart(found.stops[found.at]);
      else if (next) next.focus();
      else return; // 끝에서 더 가면 여느 화살표 키처럼 칸이 구른다
      event.preventDefault();
    }

    root.addEventListener("focusin", handleFocus);
    root.addEventListener("keydown", handleKeyDown);
    return () => {
      root.removeEventListener("focusin", handleFocus);
      root.removeEventListener("keydown", handleKeyDown);
      for (const stop of drawings.flat()) for (const name of ["role", "aria-label", "tabindex"]) stop.removeAttribute(name);
    };
  }, [root, html, canPick, label]);

  useEffect(() => {
    if (!root || !html || canPick) return;
    const boxes = [...root.querySelectorAll<SVGElement>(".md-flow-box[data-ref]")];
    for (const box of boxes) {
      box.setAttribute("role", "link");
      box.setAttribute("tabindex", "0");
    }
    function handleKeyDown(event: KeyboardEvent) {
      const box = boxes.find((each) => each === event.target);
      if (!box || event.key !== "Enter" || event.ctrlKey || event.metaKey || event.altKey) return;
      event.preventDefault();
      box.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true }));
    }
    root.addEventListener("keydown", handleKeyDown);
    return () => {
      root.removeEventListener("keydown", handleKeyDown);
      for (const box of boxes) for (const name of ["role", "tabindex"]) box.removeAttribute(name);
    };
  }, [root, html, canPick]);

  const { block_id: blockId, start, quote } = picked ?? { block_id: null, start: 0, quote: "" };
  useLayoutEffect(() => {
    const flowPart = root && html && blockId !== null ? findFlowPart(root, { block_id: blockId, start, quote }) : null;
    flowPart?.setAttribute(PICKED_ATTRIBUTE, "");
    return () => flowPart?.removeAttribute(PICKED_ATTRIBUTE);
  }, [root, html, blockId, start, quote]);
}
