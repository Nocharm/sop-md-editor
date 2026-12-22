// 짝 보기의 자료와 AI 초안 일 — 짝 행과 AI가 남긴 일(AiState)을 읽고, 초안 만들기 · 확인 · 버리기의 답에서 바뀐 행만 바꿔 끼운다. 고른 행 · 묻는 일 · 옮겨 가기는 화면의 몫.
// 모두 다시 읽는 때는 넷뿐이다: 돌리기가 끝났다(넣은 블록 뒤의 줄 번호가 밀렸고, 끊은 묶음이 들어갔을 수 있다) · 답이 끊기거나 거절됐다 · 그사이 글이 바뀐 블록이 있다 · 탭으로 돌아왔다. 그때도 그대로인 행은 다시 그려지지 않는다.
// 여기서 보낸 쓰기는 편집기의 마지막 저장처럼 적어 둔다(last-saves) — 확인하자마자 편집 화면을 열어도 그 쓰기가 끝난 원문을 열어, 첫 저장이 제가 시킨 쓰기와 부딪치지 않는다.
"use client";

import { useRef, useState } from "react";

import { isAiAnswerLost, type AiRun, type AiRunPlan } from "./ai-run-model";
import { checkBatch, draftBatch, getAiState, settleDrafts, type AiState, type DraftAction } from "./api-ai";
import type { DocLang } from "./api-documents";
import { getPairs, type PairRow, type PairsResult } from "./api-pairs";
import { LAST_SAVE_WAIT_MS } from "./autosave-model";
import { LANG_ORDER } from "./lang-switch-model";
import { trackLastSave, waitForLastSaves } from "./last-saves";
import { replaceRows, reusePairRows, type DraftTarget } from "./pairs-model";
import { useAiRun } from "./use-ai-run";
import { endWithin, sleep } from "./use-deadline";
import { useKeptResource, useRereadUntilReached, type KeptResource } from "./use-kept-resource";
import { useOnVisible } from "./use-on-visible";

/** 답을 모르게 된 쓰기가 끝날 때까지 — 서버는 끊긴 것을 1초 안에 알지만(계약) 이미 넣던 묶음은 마저 넣는다. 줄이면 그 초안이 안 보이거나, 연 편집기가 그 쓰기와 부딪친다 */
export const CUT_WRITE_MS = 1500;

/** 확인하거나 버리지 못한 까닭 */
export interface SettleFailure {
  action: DraftAction;
  error: unknown;
}

export interface PairWork {
  pairs: KeptResource<PairsResult>;
  ai: KeptResource<AiState>;
  run: AiRun | null;
  settling: ReadonlySet<string>; // 확인 · 버리기의 답을 기다리는 블록
  changed: ReadonlySet<string>; // 그사이 글이 바뀌어 서버가 건너뛴 블록 — 그 행에 다시 손댈 때까지
  settleFailure: SettleFailure | null;
  startRun: (plan: AiRunPlan) => void;
  stopRun: () => void;
  settle: (action: DraftAction, targets: readonly DraftTarget[]) => void;
}

const NONE: ReadonlySet<string> = new Set();

function addAll(current: ReadonlySet<string>, blockIds: readonly string[]): ReadonlySet<string> {
  return blockIds.length > 0 ? new Set([...current, ...blockIds]) : current;
}

function removeAll(current: ReadonlySet<string>, blockIds: readonly string[]): ReadonlySet<string> {
  const removed = new Set(blockIds);
  return blockIds.some((blockId) => current.has(blockId)) ? new Set([...current].filter((blockId) => !removed.has(blockId))) : current;
}

export function usePairWork(revisionId: number): PairWork {
  // 편집 화면에서 고치고 곧바로 돌아온 화면이 그 앞의 글을 보이지 않게, 이 판에 쓰고 있는 것을 먼저 기다린다
  const pairs = useKeptResource(`pairs-${revisionId}`, () => waitForLastSaves(revisionId).then(() => getPairs(revisionId)), { reuse: reusePairRows });
  const ai = useKeptResource(`ai-${revisionId}`, () => waitForLastSaves(revisionId).then(() => getAiState(revisionId)));
  const [settling, setSettling] = useState(NONE);
  const [changed, setChanged] = useState(NONE);
  const [settleFailure, setSettleFailure] = useState<SettleFailure | null>(null);
  const settleQueue = useRef<Promise<void>>(Promise.resolve()); // 하나씩 보낸다 — 답의 남은 수가 보낸 차례로 놓이게
  useRereadUntilReached(pairs);
  useRereadUntilReached(ai, { withFirst: true }); // AI 줄이 없는 것만 보고 화면을 다시 열 사람은 없다
  useOnVisible(reread);

  function reread(): void {
    pairs.reload();
    ai.reload();
  }

  function placeAnswer({ rows, state }: { rows: PairRow[]; state: AiState }): void {
    pairs.patch((shown) => ({ ...shown, rows: replaceRows(shown.rows, rows) }));
    ai.patch(() => state);
  }

  function expectCutWrite(langs: readonly DocLang[]): void {
    for (const lang of langs) trackLastSave(revisionId, lang, sleep(CUT_WRITE_MS));
  }

  const { run, start, stop } = useAiRun({
    send: (target, blockIds, runId, signal) =>
      target.kind === "draft" ? draftBatch(revisionId, { lang: target.lang, block_ids: blockIds, run: runId }, signal) : checkBatch(revisionId, blockIds, signal),
    onAnswer: placeAnswer,
    onCut: (target) => expectCutWrite(target.kind === "draft" ? [target.lang] : LANG_ORDER),
    onEnd: reread,
  });

  async function sendSettle(action: DraftAction, targets: readonly DraftTarget[]): Promise<void> {
    for (const lang of LANG_ORDER) {
      const seen = targets.filter((target) => target.lang === lang).map(({ block_id, hash }) => ({ block_id, hash }));
      if (seen.length === 0) continue;
      try {
        const answer = await settleDrafts(revisionId, lang, action, seen);
        placeAnswer(answer);
        setChanged((current) => addAll(current, answer.changed));
        const answered = new Set(answer.rows.map((row) => row.block_id));
        if (seen.some(({ block_id: blockId }) => !answered.has(blockId))) pairs.reload(); // 건너뛴 블록의 지금 글은 답에 없을 수 있다
      } catch (error) {
        setSettleFailure({ action, error });
        if (isAiAnswerLost(error)) expectCutWrite([lang]);
        reread(); // 답이 끊겼으면 이미 됐을 수 있고, 거절이면 판이나 작성자가 바뀌었다
      }
    }
    setSettling((current) => removeAll(current, targets.map(({ block_id: blockId }) => blockId)));
  }

  return {
    pairs,
    ai,
    run,
    settling,
    changed,
    settleFailure,
    startRun(plan) {
      setSettleFailure(null);
      setChanged((current) => removeAll(current, plan.batches.flat()));
      start(plan);
    },
    stopRun: stop,
    settle(action, targets) {
      const blockIds = targets.map(({ block_id: blockId }) => blockId);
      setSettling((current) => addAll(current, blockIds));
      setChanged((current) => removeAll(current, blockIds));
      setSettleFailure(null);
      settleQueue.current = settleQueue.current.then(() => sendSettle(action, targets));
      const ended = endWithin(settleQueue.current, LAST_SAVE_WAIT_MS);
      for (const lang of new Set(targets.map((target) => target.lang))) trackLastSave(revisionId, lang, ended);
    },
  };
}
