// 짝 보기의 자료와 AI 초안 일 — 짝 행과 AI가 남긴 일(AiState)을 읽고, 초안 만들기 · 확인 · 버리기 · 고쳐 쓰기의 답에서 바뀐 행만 바꿔 끼운다. 고른 행 · 묻는 일 · 옮겨 가기는 화면의 몫.
// 모두 다시 읽는 때는 넷뿐이다: 줄이 밀렸다(돌리기가 끝남 · 초안을 버림 — 끊은 묶음이 들어갔을 수도 있다) · 답이 끊기거나 거절됐다 · 손대려던 블록이 그사이 지워졌다 · 탭으로 돌아왔다. 그때도 그대로인 행은 다시 그려지지 않고, 글이 바뀐 초안에는 알림이 달린다(placeReread).
// 여기서 보낸 쓰기는 편집기의 마지막 저장처럼 적어 둔다(last-saves) — 확인하자마자 편집 화면을 열어도 그 쓰기가 끝난 원문을 열어, 첫 저장이 제가 시킨 쓰기와 부딪치지 않는다.
"use client";

import { useRef, useState } from "react";

import { buildDraftPlan, isAiAnswerLost, type AiRun, type AiRunPlan } from "./ai-run-model";
import { ApiError } from "./api";
import { checkBatch, draftBatch, getAiState, setPairCheckDismissed, SETTLE_LIMIT, settleDrafts, type AiState, type DraftAction } from "./api-ai";
import type { DocLang } from "./api-documents";
import { getPairs } from "./api-pairs";
import { savePieces } from "./api-report";
import { LAST_SAVE_WAIT_MS } from "./autosave-model";
import { LANG_ORDER } from "./lang-switch-model";
import { trackLastSave, waitForLastSaves } from "./last-saves";
import { dropOldNotices, NO_CONFIRMED, NO_NOTICES, placeReread, placeSettled, replaceRows, type DraftTarget, type ShownPairs } from "./pairs-model";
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
  pairs: KeptResource<ShownPairs>;
  ai: KeptResource<AiState>;
  run: AiRun | null;
  settling: ReadonlySet<string>; // 확인 · 버리기의 답을 기다리는 블록
  settleFailure: SettleFailure | null;
  closing: ReadonlySet<number>; // 닫거나 되돌리는 답을 기다리는 의심의 id
  dismissFailure: unknown; // 닫지 못한 까닭(없으면 null) — 그 의심이 이제 없으면(404) 행을 다시 읽었다
  startRun: (plan: AiRunPlan) => void;
  stopRun: () => void;
  settle: (action: DraftAction, targets: readonly DraftTarget[]) => void;
  rewrite: (target: DraftTarget, texts: readonly string[]) => Promise<boolean>; // 고친 글로 바꾸며 확인까지 — 거짓이면 쓰지 못했다(까닭은 settleFailure, 그사이 글이 바뀌었으면 알림)
  remake: (target: DraftTarget) => void; // 버리고 그 문단만 AI에게 다시 시킨다
  clearNotice: (blockId: string, at: number) => void; // 사람이 본 알림을 거둔다 — at은 누른 때
  dismiss: (checkId: number, isDismissed: boolean) => void; // "문제없음"과 그 되돌리기 — AI가 꺼져도 된다
}

const NONE: ReadonlySet<string> = new Set();
const NO_IDS: ReadonlySet<number> = new Set();

/** 지금 — 누른 사건의 timeStamp와 견줄 수 있게 사건의 시계로(performance.now()와 같지만, 시험의 jsdom은 시작점이 다르다) */
function readEventClock(): number {
  return new Event("clock").timeStamp;
}

async function readPairs(revisionId: number): Promise<ShownPairs> {
  await waitForLastSaves(revisionId); // 편집 화면에서 고치고 곧바로 돌아온 화면이 그 앞의 글을 보이지 않게, 이 판에 쓰고 있는 것을 먼저 기다린다
  const { rows } = await getPairs(revisionId);
  return { rows, notices: NO_NOTICES, confirmed: NO_CONFIRMED, readAt: readEventClock() };
}

function addAll(current: ReadonlySet<string>, blockIds: readonly string[]): ReadonlySet<string> {
  return blockIds.length > 0 ? new Set([...current, ...blockIds]) : current;
}

/** 한 요청의 한도에 맞게 — 장 하나의 초안이 그보다 많을 일은 드물지만, 넘으면 하나도 확인되지 않는다 */
function cutByLimit(targets: readonly DraftTarget[]): DraftTarget[][] {
  return Array.from({ length: Math.ceil(targets.length / SETTLE_LIMIT) }, (_, index) => targets.slice(index * SETTLE_LIMIT, (index + 1) * SETTLE_LIMIT));
}

function removeAll(current: ReadonlySet<string>, blockIds: readonly string[]): ReadonlySet<string> {
  const removed = new Set(blockIds);
  return blockIds.some((blockId) => current.has(blockId)) ? new Set([...current].filter((blockId) => !removed.has(blockId))) : current;
}

export function usePairWork(revisionId: number): PairWork {
  const pairs = useKeptResource(`pairs-${revisionId}`, () => readPairs(revisionId), { reuse: placeReread });
  const ai = useKeptResource(`ai-${revisionId}`, () => waitForLastSaves(revisionId).then(() => getAiState(revisionId)));
  const [settling, setSettling] = useState(NONE);
  const [settleFailure, setSettleFailure] = useState<SettleFailure | null>(null);
  const [closing, setClosing] = useState(NO_IDS);
  const [dismissFailure, setDismissFailure] = useState<unknown>(null);
  const dismissQueue = useRef<Promise<void>>(Promise.resolve()); // 하나씩 보낸다 — 겹친 닫기의 낡은 수가 뒤에 와서 새 수를 덮지 않게
  const settleQueue = useRef<Promise<void>>(Promise.resolve()); // 하나씩 보낸다 — 답의 남은 수가 보낸 차례로 놓이게
  useRereadUntilReached(pairs);
  useRereadUntilReached(ai, { withFirst: true }); // AI 줄이 없는 것만 보고 화면을 다시 열 사람은 없다
  useOnVisible(reread);

  function reread(): void {
    pairs.reload();
    ai.reload();
  }

  function expectCutWrite(langs: readonly DocLang[]): void {
    for (const lang of langs) trackLastSave(revisionId, lang, sleep(CUT_WRITE_MS));
  }

  const { run, start, stop } = useAiRun({
    send: (target, blockIds, runId, signal) =>
      target.kind === "draft" ? draftBatch(revisionId, { lang: target.lang, block_ids: blockIds, run: runId }, signal) : checkBatch(revisionId, blockIds, signal),
    onAnswer({ rows, state }) {
      pairs.patch((shown) => ({ ...shown, rows: replaceRows(shown.rows, rows) }));
      ai.patch(() => state);
    },
    onCut: (target) => expectCutWrite(target.kind === "draft" ? [target.lang] : LANG_ORDER),
    onEnd: reread,
  });

  async function sendTargets(action: DraftAction, lang: DocLang, targets: readonly DraftTarget[]): Promise<void> {
    try {
      const blocks = targets.map(({ block_id, hash, partner_hash }) => ({ block_id, hash, partner_hash }));
      const answer = await settleDrafts(revisionId, lang, action, blocks);
      const at = readEventClock();
      pairs.patch((shown) => placeSettled(shown, action, targets, answer, at));
      ai.patch(() => answer.state);
      const answered = new Set(answer.rows.map((row) => row.block_id));
      const hasGone = targets.some(({ block_id: blockId }) => !answered.has(blockId)); // 그사이 지워진 블록 — 그 행을 걷는다
      if (action === "discard" || hasGone) pairs.reload(); // 사람이 줄을 더해 둔 초안을 버리면 그 아래 행들의 줄이 밀린다
    } catch (error) {
      setSettleFailure({ action, error });
      if (isAiAnswerLost(error)) expectCutWrite([lang]);
      reread(); // 답이 끊겼으면 이미 됐을 수 있고, 거절이면 판이나 작성자가 바뀌었다
    }
  }

  async function sendRewrite(target: DraftTarget, texts: readonly string[]): Promise<boolean> {
    const { lang, block_id: blockId, hash, partner_hash } = target;
    try {
      const answer = await savePieces(revisionId, lang, blockId, { hash, partner_hash, texts: [...texts], confirm: true });
      const at = readEventClock();
      pairs.patch((shown) => placeSettled(shown, "confirm", [target], answer, at));
      ai.patch(() => answer.state);
      return !answer.changed.includes(blockId);
    } catch (error) {
      setSettleFailure({ action: "confirm", error });
      if (isAiAnswerLost(error)) expectCutWrite([lang]);
      if (!(error instanceof ApiError && error.code === "piece_text_invalid")) reread(); // 쓸 수 없는 글이면 고쳐서 다시 누르면 된다
      return false;
    }
  }

  async function sendRemake(target: DraftTarget): Promise<void> {
    const { lang, block_id: blockId, hash, partner_hash } = target;
    try {
      const answer = await settleDrafts(revisionId, lang, "discard", [{ block_id: blockId, hash, partner_hash }]);
      const at = readEventClock();
      pairs.patch((shown) => placeSettled(shown, "discard", [target], answer, at));
      ai.patch(() => answer.state);
      const plan = buildDraftPlan(answer.state, lang, blockId);
      if (plan && !answer.changed.includes(blockId)) start(plan);
      else reread();
    } catch (error) {
      setSettleFailure({ action: "discard", error });
      if (isAiAnswerLost(error)) expectCutWrite([lang]);
      reread();
    }
  }

  /** 쓰기 하나를 차례에 세운다 — 답이 올 때까지 그 블록은 settling이고, 곧바로 편집 화면을 열면 그 답을 기다린다 */
  function queueWrite<T>(target: DraftTarget, send: () => Promise<T>): Promise<T> {
    setSettling((current) => addAll(current, [target.block_id]));
    startAnew();
    const sent = settleQueue.current.then(send);
    settleQueue.current = sent.then(() => setSettling((current) => removeAll(current, [target.block_id])));
    trackLastSave(revisionId, target.lang, endWithin(settleQueue.current, LAST_SAVE_WAIT_MS));
    return sent;
  }

  async function sendSettle(action: DraftAction, targets: readonly DraftTarget[]): Promise<void> {
    for (const lang of LANG_ORDER) {
      for (const part of cutByLimit(targets.filter((target) => target.lang === lang))) await sendTargets(action, lang, part);
    }
    setSettling((current) => removeAll(current, targets.map(({ block_id: blockId }) => blockId)));
  }

  /** 새 일을 시작한다 — 끝난 일의 알림과 까닭을 걷는다 */
  function startAnew(): void {
    if (pairs.data && pairs.data.notices.size > 0) pairs.patch(dropOldNotices); // 없으면 얹지 않는다 — 얹으면 나가 있던 다시 읽기를 버리고 또 읽는다
    setSettleFailure(null);
    setDismissFailure(null);
  }

  // 의심을 닫는 사이 그 글이 바뀌었으면(404) · 판이 얼었으면(409) · 답이 끊겼으면 어느 쪽인지 모르니 모두 다시 읽는다. 쓰기가 아니라 last-saves에는 적지 않는다
  async function sendDismiss(checkId: number, isDismissed: boolean): Promise<void> {
    setDismissFailure(null);
    try {
      const answer = await setPairCheckDismissed(checkId, isDismissed);
      pairs.patch((shown) => ({ ...shown, rows: replaceRows(shown.rows, answer.rows) }));
      ai.patch(() => answer.state);
    } catch (error) {
      setDismissFailure(error);
      reread();
    } finally {
      setClosing((current) => new Set([...current].filter((id) => id !== checkId)));
    }
  }

  return {
    pairs,
    ai,
    run,
    settling,
    settleFailure,
    closing,
    dismissFailure,
    dismiss(checkId, isDismissed) {
      if (closing.has(checkId)) return;
      setClosing((current) => new Set([...current, checkId]));
      dismissQueue.current = dismissQueue.current.then(() => sendDismiss(checkId, isDismissed));
    },
    startRun(plan) {
      startAnew();
      start(plan);
    },
    stopRun: stop,
    settle(action, targets) {
      setSettling((current) => addAll(current, targets.map(({ block_id: blockId }) => blockId)));
      startAnew();
      settleQueue.current = settleQueue.current.then(() => sendSettle(action, targets));
      const ended = endWithin(settleQueue.current, LAST_SAVE_WAIT_MS);
      for (const lang of new Set(targets.map((target) => target.lang))) trackLastSave(revisionId, lang, ended);
    },
    rewrite: (target, texts) => queueWrite(target, () => sendRewrite(target, texts)),
    remake: (target) => void queueWrite(target, () => sendRemake(target)),
    clearNotice(blockId, at) {
      pairs.patch((shown) => ({ ...shown, notices: new Map(shown.notices).set(blockId, { reason: null, at }) }));
    },
  };
}
