// 흐름도 그림 칸의 대역 — React Flow는 jsdom에서 크기를 재지 못해 끌기 · 잇기를 흉내 낼 수 없다. 상자마다 단추 하나를 그리고(글쇠 · 고르기), 끌어 놓기 · 잇기 · 그 자리에서 쓰기는 시험이 readFlowCanvas()의 처리기를 불러 갈음한다.
// 쓰는 법: vi.mock("./flow-canvas", () => import("@/test-utils/flow-canvas-stub")). 진짜 칸은 flow-canvas.test.tsx와 브라우저 스모크가 본다.
import { useImperativeHandle, useLayoutEffect } from "react";

import type { FlowCanvasProps } from "@/components/editor/flow-canvas";

let latest: FlowCanvasProps | null = null;

/** 마지막으로 그린 칸이 받은 것 */
export function readFlowCanvas(): FlowCanvasProps {
  if (!latest) throw new Error("the flowchart canvas is not on the screen");
  return latest;
}

export function FlowCanvas(props: FlowCanvasProps) {
  useLayoutEffect(() => {
    latest = props;
  });
  const { handleRef, graph, drawn, isPending, boxId, onSelectBox } = props;
  useImperativeHandle(handleRef, () => ({
    focusBox: (id) => document.querySelector<HTMLElement>(`[data-testid="flow-box-${id}"]`)?.focus(),
    focusPane: () => document.querySelector<HTMLElement>('[data-testid="flow-canvas"]')?.focus(),
  }));
  const ids = new Set(graph.boxes.map(({ id }) => id));
  return (
    <div data-testid="flow-canvas" tabIndex={-1} data-pending={isPending || undefined}>
      {drawn?.drawing?.boxes
        .filter(({ id }) => ids.has(id))
        .map(({ id, row, col, lines }) => (
          <button key={id} type="button" data-testid={`flow-box-${id}`} data-row={row} data-col={col} data-picked={id === boxId ? "" : undefined} onFocus={() => onSelectBox(id)} onClick={() => onSelectBox(id)}>
            {lines.map(({ v }) => v).join("")}
          </button>
        ))}
    </div>
  );
}
