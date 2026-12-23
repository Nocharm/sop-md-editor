// AI 한 번 돌리기의 실행 — 묶음을 둘씩 보내고(순수 상태는 ai-run-model.ts), 자리가 없던 묶음은 BUSY_RETRY_MS 뒤 다시, 멈추거나 화면을 떠나면 요청을 끊는다. 번역 초안과 번역 확인이 같이 쓴다.
// 타이머 · AbortController · effect는 여기에만 둔다. 답(바뀐 행 · 남은 수)을 어디에 놓을지와 끝난 뒤 다시 읽기는 부르는 쪽이 한다.
"use client";

import { useEffect, useRef, useState } from "react";

import {
  acceptAnswer,
  acceptRefusal,
  BUSY_RETRY_MS,
  createRun,
  isAiAnswerLost,
  isBusyRefusal,
  stopRun,
  takeBatches,
  wakeBatch,
  type AiRun,
  type AiRunPlan,
  type AiRunTarget,
  type RunBatch,
  type RunFailure,
} from "./ai-run-model";
import type { AiRunResult } from "./api-ai";
import { genId } from "./id";

export interface AiRunHandlers {
  send: (target: AiRunTarget, blockIds: string[], runId: string, signal: AbortSignal) => Promise<AiRunResult>;
  onAnswer: (result: AiRunResult) => void;
  onCut: (target: AiRunTarget) => void; // 답을 모르게 됐다(멈춤 · 떠남 · 끊김) — 서버가 이미 넣던 묶음은 조금 뒤에 들어갈 수 있다
  onEnd: () => void; // 끝남 · 멈춤 · 못 함 — 화면을 떠난 때는 부르지 않는다
}

export interface AiRunController {
  isRunning: () => boolean;
  stop: () => void;
  dispose: () => void; // 화면을 떠난다
}

/** 돌리기 하나 — 만들자마자 첫 묶음들을 보낸다. 시험을 위해 React 밖에 둔다 */
export function startAiRun(
  plan: AiRunPlan,
  earlier: readonly RunFailure[],
  { send, onAnswer, onCut, onEnd, onChange }: AiRunHandlers & { onChange: (run: AiRun) => void },
): AiRunController {
  const runId = genId();
  const abort = new AbortController(); // 함께 보낸 묶음을 한꺼번에 끊는다
  const timers = new Set<ReturnType<typeof setTimeout>>(); // 쉬는 묶음마다 하나
  let run: AiRun = { ...createRun(plan, earlier), startedAt: Date.now() };

  function clearTimers(): void {
    timers.forEach((timer) => clearTimeout(timer));
    timers.clear();
  }

  function pump(): void {
    const taken = takeBatches(run);
    run = taken.run;
    onChange(run);
    for (const batch of taken.batches) sendBatch(batch);
    if (run.status === "running") return;
    clearTimers(); // 까닭이 있어 끝난 돌리기에 쉬던 묶음의 타이머가 남아 있다
    onEnd();
  }

  function sendBatch({ id, blockIds }: RunBatch): void {
    send(plan.target, blockIds, runId, abort.signal).then(
      (result) => {
        if (abort.signal.aborted) return; // 멈춘 사이 온 답 — 다시 읽으며 보인다
        run = { ...acceptAnswer(run, id, result), answeredAt: Date.now() };
        onAnswer(result);
        pump();
      },
      (error: unknown) => {
        if (abort.signal.aborted) return; // 끊은 요청의 실패는 까닭이 아니다
        run = acceptRefusal(run, id, error);
        if (isBusyRefusal(error)) wakeLater(id);
        else if (isAiAnswerLost(error)) onCut(plan.target);
        pump();
      },
    );
  }

  function wakeLater(batchId: number): void {
    const timer = setTimeout(() => {
      timers.delete(timer);
      run = wakeBatch(run, batchId);
      pump();
    }, BUSY_RETRY_MS);
    timers.add(timer);
  }

  function cut(): void {
    const isSending = run.sent.length > 0;
    abort.abort();
    clearTimers();
    run = stopRun(run);
    onChange(run); // 떠날 때도 — 숨겼다 다시 보이는 화면(Activity)에 끊긴 돌리기가 도는 것으로 남지 않게
    if (isSending) onCut(plan.target);
  }

  pump();
  return {
    isRunning: () => run.status === "running",
    stop() {
      if (run.status !== "running") return;
      cut();
      onEnd();
    },
    dispose() {
      if (run.status === "running") cut();
    },
  };
}

export interface AiRunControls {
  run: AiRun | null; // 지금 돌거나 마지막으로 돈 것
  start: (plan: AiRunPlan) => void; // 도는 동안은 아무 일도 하지 않는다
  stop: () => void;
}

/** 화면 하나에 돌리기 하나. 처리기는 늘 최신 것을 부른다 */
export function useAiRun(handlers: AiRunHandlers): AiRunControls {
  const [run, setRun] = useState<AiRun | null>(null);
  const controller = useRef<AiRunController | null>(null);
  const latest = useRef(handlers);
  useEffect(() => {
    latest.current = handlers;
  });
  useEffect(
    () => () => {
      controller.current?.dispose();
      controller.current = null;
    },
    [],
  );

  return {
    run,
    start(plan) {
      if (controller.current?.isRunning()) return;
      controller.current = startAiRun(plan, run?.failed ?? [], {
        send: (...args) => latest.current.send(...args),
        onAnswer: (result) => latest.current.onAnswer(result),
        onCut: (target) => latest.current.onCut(target),
        onEnd: () => latest.current.onEnd(),
        onChange: setRun,
      });
    },
    stop: () => controller.current?.stop(),
  };
}
