// 글 고르기 듣기 — 칸(root) 안에서 고르기가 끝나면 그 범위와 마지막으로 누른 자리를, 풀리면 null을 알린다. 끄는 동안에는 알리지 않는다(도구가 손을 따라다니며 깜빡이지 않게). 듣기 · 타이머는 여기에만 둔다.
"use client";

import { useEffect, useEffectEvent } from "react";

import type { Box } from "./reveal-model";

const SELECTION_TOOL = "[data-selection-tool]"; // 고른 글 도구(selection-toolbar) — 이 상자를 누르는 것은 고르기가 아니다

type Press = "none" | "inside" | "outside"; // 누르고 있는 곳 — 칸 안에서 시작한 누름만 고르기다

function readRange(root: HTMLElement): Range | null {
  const selection = document.getSelection();
  if (!selection || selection.isCollapsed || selection.rangeCount === 0) return null;
  const range = selection.getRangeAt(0);
  return root.contains(range.startContainer) ? range : null;
}

/** onSelect는 늘 최신 것을 부른다 — 바뀔 때마다 다시 걸지 않게. pressed는 손을 뗀 자리(화면 px, 크기 없는 상자)이고 글쇠(Enter · Space)로 골랐으면 null */
export function useTextSelection(root: HTMLElement | null, onSelect: (range: Range | null, pressed: Box | null) => void): void {
  const report = useEffectEvent(onSelect);

  useEffect(() => {
    if (!root) return;
    const area = root;
    let press: Press = "none";
    let pressed: Box | null = null;
    let timer: ReturnType<typeof setTimeout> | null = null;

    function handlePointerDown(event: PointerEvent) {
      const target = event.target;
      if (target instanceof Element && target.closest(SELECTION_TOOL)) return;
      press = target instanceof Node && area.contains(target) ? "inside" : "outside";
    }
    function handlePointerEnd({ clientX: left, clientY: top }: PointerEvent) {
      const wasInside = press === "inside";
      press = "none";
      pressed = { top, left, width: 0, height: 0 };
      // 골라 둔 글을 다시 누르면 고르기는 손을 뗀 뒤에야 풀린다 — 한 박자 뒤에 읽는다
      if (wasInside) timer = setTimeout(() => report(readRange(area), pressed), 0);
    }
    function handleKeyDown({ key }: KeyboardEvent) {
      if (key === "Enter" || key === " ") pressed = null;
    }
    // 글쇠로 넓히거나 다른 곳에 포커스가 가서 풀릴 때 — 누르고 있는 동안의 것은 손을 뗄 때 읽는다.
    // 도구에 포커스가 있는 동안은(글쇠로 골랐다) 골라 둔 것이 그대로다 — 포커스가 옮겨 가며 고르기를 푸는 브라우저에서 도구가 뜨자마자 닫히지 않게
    function handleSelectionChange() {
      if (press === "none" && !document.activeElement?.closest(SELECTION_TOOL)) report(readRange(area), pressed);
    }

    document.addEventListener("pointerdown", handlePointerDown, true);
    document.addEventListener("pointerup", handlePointerEnd, true);
    document.addEventListener("pointercancel", handlePointerEnd, true); // 손가락으로 고를 때는 브라우저가 누름을 가져간다
    document.addEventListener("selectionchange", handleSelectionChange);
    document.addEventListener("keydown", handleKeyDown, true); // 흐름도의 처리기(use-flow-texts.ts)가 고르기 전에
    return () => {
      if (timer !== null) clearTimeout(timer);
      document.removeEventListener("pointerdown", handlePointerDown, true);
      document.removeEventListener("pointerup", handlePointerEnd, true);
      document.removeEventListener("pointercancel", handlePointerEnd, true);
      document.removeEventListener("selectionchange", handleSelectionChange);
      document.removeEventListener("keydown", handleKeyDown, true);
    };
  }, [root]);
}
