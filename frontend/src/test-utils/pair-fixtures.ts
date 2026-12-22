// 짝 보기 견본 — 짝 행(옮긴 것 · 번역 안 한 사본 · 빈 칸 · AI 초안)과 AiState, 그리고 초안을 만들고 확인하는 가짜 서버(계약 docs/architecture/ai-api.md). 시험 파일에서만 부른다.
import type { AiRunResult, AiState, DraftAction, DraftFailure, SeenBlock } from "@/lib/api-ai";
import type { DocLang } from "@/lib/api-documents";
import type { PairRow, PairSide } from "@/lib/api-pairs";

import { json, type stubApi } from "./dom-harness";

export function makeSide(text: string, extra: Partial<PairSide> = {}): PairSide {
  return { line: 0, html: `<p>${text}</p>`, hash: `hash of ${text}`, is_draft: false, can_draft: false, ...extra };
}

/** 두 언어가 다 있는 행 — 기본은 사람이 옮긴 것 */
export function makePairRow(blockId: string, extra: Partial<PairRow> = {}): PairRow {
  return { block_id: blockId, en: makeSide(`${blockId} in English`), ko: makeSide(`${blockId} 한국어`), issues: [], chapter: null, suspect: null, ...extra };
}

/** 영어가 한국어의 사본 그대로다(D23) */
export function makeCopiedRow(blockId: string, extra: Partial<PairRow> = {}): PairRow {
  return makePairRow(blockId, {
    en: makeSide(`${blockId} 한국어`, { can_draft: true }),
    issues: [{ lang: "en", code: "pair_same_text", severity: "warn", line: 0, args: {} }],
    ...extra,
  });
}

/** 영어에 없는 블록 */
export function makeMissingRow(blockId: string, extra: Partial<PairRow> = {}): PairRow {
  return makePairRow(blockId, { en: null, issues: [{ lang: "en", code: "pair_missing", severity: "block", line: 11, args: { lang: "ko" } }], ...extra });
}

/** 영어가 확인하지 않은 AI 초안이다 */
export function makeDraftRow(blockId: string, extra: Partial<PairRow> = {}): PairRow {
  return makePairRow(blockId, { en: makeSide(`${blockId} by AI`, { is_draft: true }), ...extra });
}

/** 영어만 쓸 수 있는 작성자 — batches는 영어의 번역 안 한 블록 */
export function makeAiState(batches: string[][] = [], extra: Partial<AiState> = {}): AiState {
  return { is_on: true, can_check: true, drafts: [{ lang: "en", blocks: batches.flat().length, batches }], check: { seen: 0, suspects: 0, unseen: 0, skipped: {}, batches: [] }, ...extra };
}

/** 답을 기다리는 만들기 요청 하나 */
export interface PendingDraft {
  lang: DocLang;
  blockIds: string[];
  run: string;
  signal: AbortSignal;
  /** 초안을 넣고 답한다 — failed에 적은 블록은 넣지 않고 까닭만 */
  answer: (failed?: Record<string, DraftFailure>) => void;
  refuse: (status: number, code: string | null, context?: Record<string, string>) => void;
  drop: () => void; // 답이 오다 끊긴다
}

export interface PairServer {
  rows: PairRow[];
  isOn: boolean;
  writable: DocLang[]; // 이 사람이 작성자인 언어 — 얼린 판이면 비운다
  pending: PendingDraft[]; // 아직 답하지 않은 것 — 보낸 차례
  settled: { lang: DocLang; action: DraftAction; blocks: SeenBlock[] }[];
  buildState: () => AiState;
  setRow: (row: PairRow) => void; // 다른 탭이 고쳤다
  routes: Parameters<typeof stubApi>[0]; // 판 5의 길 — stubApi에 준다
}

const REVISION_PATH = "/api/revisions/5";

/** 판 5 — batchSize 블록씩 나눠 준다(서버의 2,000자 · 40조각 대신) */
export function createPairServer(rows: PairRow[], { batchSize = 1 }: { batchSize?: number } = {}): PairServer {
  function listUntranslated(lang: DocLang): string[] {
    return server.rows.filter((row) => row[lang]?.can_draft ?? true).map((row) => row.block_id);
  }

  function cut(blockIds: string[]): string[][] {
    return Array.from({ length: Math.ceil(blockIds.length / batchSize) }, (_, index) => blockIds.slice(index * batchSize, (index + 1) * batchSize));
  }

  function listRows(blockIds: string[]): PairRow[] {
    return server.rows.filter((row) => blockIds.includes(row.block_id));
  }

  function changeSide(blockId: string, lang: DocLang, side: PairSide): void {
    server.rows = server.rows.map((row) => (row.block_id === blockId ? { ...row, [lang]: side, issues: [] } : row));
  }

  function putDrafts(lang: DocLang, blockIds: string[], failed: Record<string, DraftFailure>): AiRunResult {
    for (const blockId of blockIds) if (!(blockId in failed)) changeSide(blockId, lang, makeSide(`${blockId} by AI`, { is_draft: true }));
    return {
      rows: listRows(blockIds.filter((blockId) => (failed[blockId] ?? "changed") === "changed")), // 넣은 것과, 그사이 바뀌어 못 넣은 것의 지금 글
      failed: Object.entries(failed).map(([block_id, reason]) => ({ block_id, reason })),
      state: server.buildState(),
    };
  }

  function handleDraft(init: RequestInit | undefined): Promise<Response> {
    const { lang, block_ids: blockIds, run } = JSON.parse(String(init?.body)) as { lang: DocLang; block_ids: string[]; run: string };
    const signal = init?.signal;
    if (!signal) throw new Error("a draft request must be able to be cut");
    return new Promise<Response>((resolve, reject) => {
      const end = (finish: () => void) => () => {
        server.pending = server.pending.filter((each) => each !== request);
        finish();
      };
      const request: PendingDraft = {
        lang,
        blockIds,
        run,
        signal,
        answer: (failed = {}) => end(() => resolve(json(200, putDrafts(lang, blockIds, failed))))(),
        refuse: (status, code, context = {}) => end(() => resolve(json(status, code === null ? {} : { detail: { code, ...context } })))(),
        drop: end(() => reject(new TypeError("Failed to fetch"))),
      };
      server.pending = [...server.pending, request];
      signal.addEventListener("abort", end(() => reject(new DOMException("aborted", "AbortError"))));
    });
  }

  function handleSettle(lang: DocLang, init: RequestInit | undefined): Response {
    const { action, blocks } = JSON.parse(String(init?.body)) as { action: DraftAction; blocks: SeenBlock[] };
    if (blocks.some((block) => !("partner_hash" in block))) return json(422, {}); // 한쪽 글만 본 확인은 받지 않는다
    server.settled.push({ lang, action, blocks });
    const blockIds = blocks.map((block) => block.block_id);
    const changed = blocks.filter(({ block_id: blockId, hash, partner_hash: partnerHash }) => {
      const row = server.rows.find((each) => each.block_id === blockId);
      const side = row?.[lang];
      const other = lang === "en" ? row?.ko : row?.en;
      if (!side || side.hash !== hash || (other?.hash ?? null) !== partnerHash) return true;
      if (action === "discard" && !(side.is_draft && other)) return true; // 이미 확인된 글과, 돌아갈 글이 없는 초안은 버리지 않는다
      changeSide(blockId, lang, action === "discard" && other ? { ...other, is_draft: false, can_draft: true } : { ...side, is_draft: false });
      return false;
    });
    return json(200, { rows: listRows(blockIds), changed: changed.map((block) => block.block_id), state: server.buildState() }); // 건너뛴 것도 지금 행으로, 지워진 블록은 빠진다
  }

  const server: PairServer = {
    rows,
    isOn: true,
    writable: ["en"],
    pending: [],
    settled: [],
    buildState: () =>
      makeAiState([], {
        is_on: server.isOn,
        drafts: server.writable.map((lang) => ({ lang, blocks: listUntranslated(lang).length, batches: cut(listUntranslated(lang)) })),
      }),
    setRow(row) {
      server.rows = server.rows.map((each) => (each.block_id === row.block_id ? row : each));
    },
    routes: {
      [`GET ${REVISION_PATH}/pairs`]: () => json(200, { rows: server.rows }),
      "GET /api/ai/revisions/5": () => json(200, server.buildState()),
      "POST /api/ai/revisions/5/draft": handleDraft,
      [`POST ${REVISION_PATH}/sources/en/drafts`]: (init) => handleSettle("en", init),
      [`POST ${REVISION_PATH}/sources/ko/drafts`]: (init) => handleSettle("ko", init),
    },
  };
  return server;
}
