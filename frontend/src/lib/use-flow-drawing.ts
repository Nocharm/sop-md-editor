// 흐름도 그림 받기 — 고친 그래프를 조용해지면 서버에 보내 그림을 받는다. 늦게 온 앞 답은 버리고, 실패하면 앞 그림을 둔 채 까닭만 내고 부르면 다시 청한다. 타이머 · effect는 여기에만 둔다.
"use client";

import { useEffect, useState } from "react";

import { drawFlowchart, type FlowDrawing, type FlowGraph } from "./api-flowchart";
import type { DrawnFlow } from "./flow-model";

export const DRAW_DELAY_MS = 150; // 마지막 고침 뒤 그림을 청하기까지 — 줄이면 글자마다 청하고, 늘리면 놓은 상자가 늦게 자리를 잡는다

export interface FlowDrawingState {
  drawn: DrawnFlow | null; // 보이는 그림과 그것을 그린 그래프 — 실패해도 앞의 것
  isPending: boolean; // 지금 그래프의 그림을 기다린다
  error: unknown; // 지금 그래프를 그리지 못한 까닭
  retry: () => void; // 그리지 못한 그래프를 다시 청한다
}

/** initial은 이미 받은 그림(흐름도를 열 때 parse의 답) — 없으면 바로 청한다. 그린 그래프로 되돌아오면 다시 청하지 않는다 */
export function useFlowDrawing(graph: FlowGraph, initial: FlowDrawing | null): FlowDrawingState {
  const [drawn, setDrawn] = useState<DrawnFlow | null>(initial && { graph, drawing: initial });
  const [failure, setFailure] = useState<{ graph: FlowGraph; error: unknown } | null>(null);
  const isCurrent = drawn?.graph === graph;
  const failed = !isCurrent && failure?.graph === graph ? failure : null;
  const isPending = !isCurrent && failed === null;
  const delay = drawn === null ? 0 : DRAW_DELAY_MS;

  useEffect(() => {
    if (!isPending) return;
    const abort = new AbortController();
    const timer = setTimeout(() => {
      drawFlowchart(graph, abort.signal).then(
        ({ drawing }) => {
          if (abort.signal.aborted) return;
          setDrawn({ graph, drawing });
          setFailure(null); // 앞에서 못 그린 그래프로 되돌아가면 다시 청하게
        },
        (error: unknown) => {
          if (!abort.signal.aborted) setFailure({ graph, error }); // 끊은 요청의 실패는 까닭이 아니다
        },
      );
    }, delay);
    return () => {
      clearTimeout(timer);
      abort.abort();
    };
  }, [graph, isPending, delay]);

  return { drawn, isPending, error: failed?.error ?? null, retry: () => setFailure(null) };
}
