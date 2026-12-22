// 고른 상자가 그림 칸 밖에 있으면 보이는 곳까지 보기를 옮긴다 — 방금 더한 상자는 맨 아래에 놓이고, 글쇠 · 목록으로 고른 상자는 어디에나 있다. effect는 여기에만 둔다.
"use client";

import { useEffect } from "react";

import type { FlowRect } from "./api-flowchart";
import { computeRevealView, type FlowViewport } from "./flow-geometry";

/** 그림 칸의 보기 — React Flow 인스턴스에서 쓰는 둘만 */
export interface FlowView {
  getViewport: () => FlowViewport;
  setViewport: (viewport: FlowViewport) => unknown;
}

/** box는 고른 상자의 그려진 자리 — 새 그림이 오거나 다른 상자를 고르면 다른 객체라 그때마다 한 번 본다 */
export function useFlowReveal(view: FlowView | null, pane: HTMLElement, box: FlowRect | null): void {
  useEffect(() => {
    if (!view || !box) return;
    const next = computeRevealView(view.getViewport(), { width: pane.clientWidth, height: pane.clientHeight }, box);
    if (next) view.setViewport(next);
  }, [view, pane, box]);
}
