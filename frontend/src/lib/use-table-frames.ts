// 미리보기의 표에 맞추는 일 둘(설계 S28) — 표 위에 얹은 틀의 자리와, 옮기는 동안의 열 폭. 미리보기는 서버 HTML이라 그린 뒤에 표를 찾아 재고 고친다. effect는 여기에만 둔다.
"use client";

import { useLayoutEffect } from "react";

import type { TableWidths } from "./api-preview";

/** 구분 줄이 line인 표 — HTML의 줄(data-line)은 표의 첫 줄(머리 줄)이고 구분 줄은 그다음이다 */
function findTable(pane: HTMLElement, line: number): HTMLElement | null {
  return pane.querySelector<HTMLElement>(`.md-table[data-line="${line - 1}"]`);
}

// DOM을 바꾸는 일은 훅 밖의 함수로 — 훅 인자에서 온 값을 훅 안에서 고치면 React 컴파일러 규칙에 걸린다
function placeFrames(pane: HTMLElement, layer: HTMLElement): void {
  const origin = layer.getBoundingClientRect();
  const frames = [...layer.querySelectorAll<HTMLElement>("[data-delimiter-line]")];
  const boxes = frames.map((frame) => findTable(pane, Number(frame.dataset.delimiterLine))?.getBoundingClientRect()); // 다 잰 뒤에 놓는다 — 놓을 때마다 다시 재면 표가 많은 문서에서 느리다
  boxes.forEach((box, index) => {
    if (box) Object.assign(frames[index].style, { top: `${box.top - origin.top}px`, left: `${box.left - origin.left}px`, width: `${box.width}px`, height: `${box.height}px` });
  });
}

function paintColumns(table: HTMLElement, shares: readonly number[]): void {
  table.querySelectorAll("col").forEach((column, index) => {
    column.style.width = `${shares[index]}%`;
  });
}

/** layer의 틀(data-delimiter-line)을 제 표 위에 — 새 미리보기가 오거나 표의 크기 · 위 글의 길이가 바뀌면 다시 놓는다. tables는 답마다 새것이라 그려진 표가 갈렸는지도 이것으로 안다 */
export function useTableFrames(pane: HTMLElement | null, layer: HTMLElement | null, tables: readonly TableWidths[]): void {
  useLayoutEffect(() => {
    if (!pane || !layer) return;
    placeFrames(pane, layer);
    if (typeof ResizeObserver === "undefined") return; // jsdom
    const observer = new ResizeObserver(() => placeFrames(pane, layer));
    for (const element of pane.querySelectorAll(".md-doc, .md-table")) observer.observe(element);
    return () => observer.disconnect();
  }, [pane, layer, tables]);
}

/** 표의 열을 이 폭으로 — 새 미리보기가 표를 갈아 끼우면 다시 칠하고, 서버가 준 폭이면(shares가 table의 것) 그대로 둔다 */
export function useColumnWidths(pane: HTMLElement | null, table: TableWidths, shares: readonly number[]): void {
  useLayoutEffect(() => {
    const element = pane && shares !== table.shares ? findTable(pane, table.line) : null;
    if (!element) return;
    paintColumns(element, shares);
    return () => paintColumns(element, table.shares);
  }, [pane, table, shares]);
}
