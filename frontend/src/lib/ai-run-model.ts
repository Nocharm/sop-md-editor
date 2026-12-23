// AI 한 번 돌리기의 순수 상태(D79) — 서버가 나눠 준 묶음을 둘씩 차례로 보내고, 자리가 없으면(ai_busy) 그 묶음만 쉬었다 다시, 그 밖의 까닭이면 더 보내지 않는다. 번역 초안과 번역 확인이 같이 쓴다.
// 얼마나 했는지 화면이 세지 않는다 — 답마다 오는 서버의 남은 수를 시작할 때와 견줄 뿐이다. 보내기 · 타이머 · 끊기는 use-ai-run.ts.
import { ApiError, describeApiError } from "./api";
import type { AiRunResult, AiState, BlockFailure } from "./api-ai";
import type { DocLang } from "./api-documents";
import type { Translate } from "./i18n-messages";
import { isAnswerLost } from "./review-errors";

export const RUN_LANES = 2; // 함께 보내는 묶음 수 — 서버의 자리(AI_MAX_CONCURRENCY, 기본 2)만큼. 늘리면 ai_busy만 는다
export const BUSY_RETRY_MS = 10_000; // ai_busy 뒤 같은 묶음을 다시 보내기까지(계약) — 줄이면 자리를 기다리는 요청이 쌓인다

export type AiRunTarget = { kind: "draft"; lang: DocLang } | { kind: "check" };

/** 누른 때의 일감 — 서버가 보낸 AiState에서만 만든다 */
export interface AiRunPlan {
  target: AiRunTarget;
  batches: string[][];
  total: number; // 이번에 보낼 블록 수
  left: number; // 누른 때 서버가 센 남은 수 — 한 행만 만들면 total보다 크다
}

/** 보내는 단위 — id는 이번 돌리기 안의 차례. 묶음마다 한 자리(기다림 · 보냄 · 쉼)에만 있어 두 번 보내지 않는다 */
export interface RunBatch {
  id: number;
  blockIds: string[];
}

/** 만들지 못한 블록 — lang은 초안의 언어(번역 확인이면 null). 그 블록을 다시 해 볼 때까지 다음 돌리기에도 남는다 */
export interface RunFailure extends BlockFailure {
  lang: DocLang | null;
}

export type RunStatus = "running" | "done" | "stopped" | "failed";

export interface AiRun {
  status: RunStatus;
  target: AiRunTarget;
  total: number;
  leftAtStart: number;
  left: number; // 답에서 서버가 센 남은 수 가운데 가장 작은 것 — 못 만든 것도 남은 것이다
  waiting: RunBatch[];
  sent: RunBatch[]; // 답을 기다리는 묶음
  resting: RunBatch[]; // 서버에 자리가 없어 쉬는 묶음
  failed: RunFailure[];
  error: unknown; // 더 보내지 않게 된 까닭 — 함께 보낸 묶음의 답은 마저 받는다
  startedAt: number | null; // 첫 묶음을 보낸 때와 마지막 답이 온 때(ms) — 남은 때를 어림하는 데만 쓴다. 적는 것은 use-ai-run
  answeredAt: number | null;
}

/** blockId를 주면 그 블록 하나만. 그 언어를 쓸 수 없거나 보낼 것이 없으면 null */
export function buildDraftPlan(state: AiState, lang: DocLang, blockId: string | null = null): AiRunPlan | null {
  const work = state.drafts.find((entry) => entry.lang === lang);
  if (!work) return null;
  const target: AiRunTarget = { kind: "draft", lang };
  if (blockId !== null) return { target, batches: [[blockId]], total: 1, left: work.blocks };
  return work.batches.length > 0 ? { target, batches: work.batches, total: work.blocks, left: work.blocks } : null;
}

/** 아직 안 본 짝 모두 — 볼 것이 없으면 null */
export function buildCheckPlan(state: AiState): AiRunPlan | null {
  const { batches } = state.check;
  const count = batches.flat().length;
  return count > 0 ? { target: { kind: "check" }, batches, total: count, left: Math.max(count, state.check.unseen) } : null; // 남은 수의 끝은 서버가 센 안 본 짝이다
}

function readLang(target: AiRunTarget): DocLang | null {
  return target.kind === "draft" ? target.lang : null;
}

/** earlier는 앞 돌리기에서 못 만든 것 — 이번에 다시 해 보는 블록의 것만 지운다 */
export function createRun({ target, batches, total, left }: AiRunPlan, earlier: readonly RunFailure[] = []): AiRun {
  const planned = new Set(batches.flat());
  return {
    status: "running",
    target,
    total,
    leftAtStart: left,
    left,
    waiting: batches.map((blockIds, id) => ({ id, blockIds })),
    sent: [],
    resting: [],
    failed: earlier.filter(({ block_id: blockId, lang }) => lang !== readLang(target) || !planned.has(blockId)),
    error: null,
    startedAt: null,
    answeredAt: null,
  };
}

/** 지금 보낼 묶음 — 답을 기다리거나 쉬는 묶음을 더해 RUN_LANES까지. 돌려준 것은 보낸 것으로 적힌다 */
export function takeBatches(run: AiRun): { run: AiRun; batches: RunBatch[] } {
  const free = run.status === "running" ? Math.max(0, RUN_LANES - run.sent.length - run.resting.length) : 0;
  const batches = run.waiting.slice(0, free);
  return { run: { ...run, waiting: run.waiting.slice(free), sent: [...run.sent, ...batches] }, batches };
}

interface LeftWork {
  count: number;
  blockIds: ReadonlySet<string>;
}

function readLeftWork(state: AiState, target: AiRunTarget): LeftWork | null {
  if (target.kind === "check") {
    return { count: state.check.unseen, blockIds: new Set(state.check.batches.flat()) }; // 권한이 없어 batches가 비면 수보다 적게 온 목록이라 dropDone이 거르지 않는다
  }
  const work = state.drafts.find((entry) => entry.lang === target.lang);
  return work ? { count: work.blocks, blockIds: new Set(work.batches.flat()) } : null; // 없으면 이제 쓸 수 없는 언어다
}

/**
 * 서버가 이제 남지 않았다고 한 블록은 보내지 않는다 — 다른 탭이 먼저 만들었거나 사람이 옮겼다. 언어째 없으면 그대로 둔다(다음 묶음이 까닭과 함께 거절된다).
 * 수보다 적게 온 목록으로도 거르지 않는다 — 다 담지 않은 목록을 믿으면 남은 묶음을 말없이 버린다
 */
function dropDone(batches: RunBatch[], work: LeftWork | null): RunBatch[] {
  if (work === null || work.blockIds.size < work.count) return batches;
  return batches.flatMap(({ id, blockIds }) => {
    const left = blockIds.filter((blockId) => work.blockIds.has(blockId));
    return left.length > 0 ? [{ id, blockIds: left }] : [];
  });
}

function closeIfIdle(run: AiRun): AiRun {
  if (run.waiting.length + run.sent.length + run.resting.length > 0) return run;
  return { ...run, status: run.error === null ? "done" : "failed" };
}

function removeBatch(batches: RunBatch[], batchId: number): RunBatch[] {
  return batches.filter(({ id }) => id !== batchId);
}

export function acceptAnswer(run: AiRun, batchId: number, { failed, state }: Pick<AiRunResult, "failed" | "state">): AiRun {
  const work = readLeftWork(state, run.target);
  const lang = readLang(run.target);
  return closeIfIdle({
    ...run,
    left: Math.min(run.left, work?.count ?? run.left), // 줄기만 — 함께 보낸 두 답은 차례가 바뀌어 올 수 있고, 뒤에 온 낡은 수를 따르면 끝나고도 하나가 모자라 보인다
    waiting: dropDone(run.waiting, work),
    sent: removeBatch(run.sent, batchId),
    resting: dropDone(run.resting, work),
    failed: [...run.failed, ...failed.map((failure) => ({ ...failure, lang }))],
  });
}

export function isBusyRefusal(error: unknown): boolean {
  return error instanceof ApiError && error.code === "ai_busy";
}

/** 자리가 없으면 그 묶음만 쉬고, 그 밖이면(모델이 답하지 않음 · 거절 · 답이 끊김) 남은 것을 보내지 않는다 — 다시 누르면 남은 것부터다 */
export function acceptRefusal(run: AiRun, batchId: number, error: unknown): AiRun {
  const batch = run.sent.find(({ id }) => id === batchId);
  const sent = removeBatch(run.sent, batchId);
  if (batch && run.error === null && isBusyRefusal(error)) return { ...run, sent, resting: [...run.resting, batch] };
  return closeIfIdle({ ...run, waiting: [], sent, resting: [], error: run.error ?? error });
}

/** 쉬던 묶음을 맨 앞으로 — 그사이 멈췄거나 다른 탭이 끝낸 묶음이면 그대로 */
export function wakeBatch(run: AiRun, batchId: number): AiRun {
  const batch = run.resting.find(({ id }) => id === batchId);
  return batch ? { ...run, waiting: [batch, ...run.waiting], resting: removeBatch(run.resting, batchId) } : run;
}

/** 멈춤 · 떠남 — 답을 기다리던 묶음도 끊는다 */
export function stopRun(run: AiRun): AiRun {
  return run.status === "running" ? { ...run, status: "stopped", waiting: [], sent: [], resting: [] } : run;
}

/** 끝낸 블록 수 — 남은 수가 준 만큼. 다른 탭이 더 끝냈어도 total까지 */
export function countDone(run: AiRun): number {
  return Math.min(run.leftAtStart - run.left, run.total);
}

/** 남은 초의 어림 — 지금까지 하나에 걸린 때로. 답이 하나도 오지 않았거나 끝났으면 null */
export function estimateSecondsLeft(run: AiRun): number | null {
  const done = countDone(run);
  if (run.status !== "running" || run.startedAt === null || run.answeredAt === null || done === 0 || done >= run.total) return null;
  return ((run.answeredAt - run.startedAt) / 1000 / done) * (run.total - done);
}

/** 보낸 묶음이 모두 자리를 기다린다 — 움직이지 않는 까닭을 알릴 때 */
export function isWaitingForRoom(run: AiRun): boolean {
  return run.status === "running" && run.resting.length > 0 && run.sent.length === 0;
}

/** 지금 하고 있는 블록 — 답을 기다리거나 쉬는 것 */
export function listWorkingBlocks(run: AiRun): string[] {
  return [...run.sent, ...run.resting].flatMap(({ blockIds }) => blockIds);
}

/** 서버가 했는지 모른다 — 503이어도 까닭 코드가 있으면(ai_busy · ai_unavailable) 서버가 하지 않았다고 답한 것이다 */
export function isAiAnswerLost(error: unknown): boolean {
  return !(error instanceof ApiError && error.code !== null) && isAnswerLost(error);
}

/** AI 부탁(만들기 · 확인 · 버리기)이 안 된 까닭을 말로. 답이 끊긴 것은 이미 됐을 수 있어 "못 했다"고 하지 않는다. refusedKey는 거절 앞에 붙일 문구 */
export function describeAiError(error: unknown, t: Translate, refusedKey: string | null = null): string {
  if (isAiAnswerLost(error)) return t("pairs.ai.answer-lost");
  const reason = describeApiError(error, t);
  return refusedKey === null ? reason : t(refusedKey, { reason });
}
