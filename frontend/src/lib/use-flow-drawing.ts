// 흐름도 그림 받기 — 고친 그래프를 조용해지면 서버에 보내 그림을 받는다. 늦게 온 앞 답은 버리고, 실패하면 앞 그림을 둔 채 까닭만 내고 부르면 다시 청한다. 타이머 · effect는 여기에만 둔다.
"use client";

import { useEffect, useState } from "react";

import { drawFlowchart, type FlowDrawing, type FlowGraph } from "./api-flowchart";
import type { Issue } from "./api-preview";
import type { DrawnFlow } from "./flow-model";

export const DRAW_DELAY_MS = 150; // 마지막 고침 뒤 그림을 청하기까지 — 줄이면 글자마다 청하고, 늘리면 놓은 상자가 늦게 자리를 잡는다

export interface FlowDrawingState {
  drawn: DrawnFlow | null; // 보이는 그림과 그것을 그린 그래프 — 실패해도 앞의 것
  issues: readonly Issue[]; // 그 그래프의 검사(서버) — 빠진 것 알림
  isPending: boolean; // 지금 그래프의 그림을 기다린다
  error: unknown; // 지금 그래프를 그리지 못한 까닭
  retry: () => void; // 그리지 못한 그래프를 다시 청한다
}

const NO_ISSUES: readonly Issue[] = [];

interface FlowAnswer {
  drawing: FlowDrawing | null;
  issues: readonly Issue[];
}

/** initial은 이미 받은 그림(흐름도를 열 때 parse의 답) — 그림이 없으면 바로 청한다. 그린 그래프로 되돌아오면 다시 청하지 않는다. 글을 치는 중(isTyping)만 조용해지기를 기다리고, 상자 · 화살표를 고친 것은 바로 청한다 */
export function useFlowDrawing(graph: FlowGraph, initial: FlowAnswer | null, isTyping: boolean): FlowDrawingState {
  const [answer, setAnswer] = useState<(DrawnFlow & FlowAnswer) | null>(initial?.drawing ? { graph, ...initial } : null);
  const drawn: DrawnFlow | null = answer;
  const [failure, setFailure] = useState<{ graph: FlowGraph; error: unknown } | null>(null);
  const isCurrent = drawn?.graph === graph;
  const failed = !isCurrent && failure?.graph === graph ? failure : null;
  const isPending = !isCurrent && failed === null;
  const delay = drawn === null || !isTyping ? 0 : DRAW_DELAY_MS;

  useEffect(() => {
    if (!isPending) return;
    const abort = new AbortController();
    const timer = setTimeout(() => {
      drawFlowchart(graph, abort.signal).then(
        ({ drawing, issues }) => {
          if (abort.signal.aborted) return;
          setAnswer({ graph, drawing, issues });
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

  return { drawn, issues: answer?.issues ?? NO_ISSUES, isPending, error: failed?.error ?? null, retry: () => setFailure(null) };
}
