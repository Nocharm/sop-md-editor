// 짝 보기 계산 시험 — 살펴볼 행(어긋남 · 확인하지 않은 초안)과 이전 · 다음(끝에서 돌지 않음), AI 일의 사정(만들 수 있는 쪽 · 못 만든 까닭 · 장 묶음 · 다음 초안), 바뀐 행만 바꿔 끼우기.
import { describe, expect, it } from "vitest";

import { makeAiState, makeCopiedRow, makeDraftRow, makeMissingRow, makePairRow, makeSide } from "@/test-utils/pair-fixtures";

import { acceptAnswer, buildDraftPlan, createRun, takeBatches, type AiRun } from "./ai-run-model";
import type { PairRow } from "./api-pairs";
import { MESSAGES } from "./i18n-messages";
import {
  buildPairView,
  CONFIRM_HOLD_MS,
  explainChanged,
  findNextDraft,
  judgeConfirm,
  listMismatchRows,
  listRowDrafts,
  listSkipped,
  placeReread,
  replaceRows,
  stepMismatch,
  type ChangedReason,
  type PairViewInput,
  type RowNotice,
  type ShownPairs,
} from "./pairs-model";

const NONE: ReadonlySet<string> = new Set();

function makeRow(blockId: string, withIssue: boolean): PairRow {
  const issues = withIssue ? [{ lang: "ko" as const, code: "pair_order", severity: "block" as const, line: 1, args: {} }] : [];
  return makePairRow(blockId, { issues });
}

const ROWS = [makeRow("front-matter", false), makeRow("b-a", true), makeRow("b-b", false), makeRow("b-c", true)];

function view(rows: PairRow[], input: Partial<PairViewInput> = {}) {
  return buildPairView(rows, { state: makeAiState([]), run: null, settling: NONE, notices: new Map(), ask: null, ...input });
}

function show(rows: PairRow[], notices: [string, RowNotice][] = [], readAt = 0): ShownPairs {
  return { rows, notices: new Map(notices), confirmed: new Set(), readAt };
}

function runOne(blockId: string, batches: string[][]): AiRun {
  const plan = buildDraftPlan(makeAiState(batches), "en", blockId);
  if (!plan) throw new Error("no plan");
  return takeBatches(createRun(plan)).run;
}

describe("listMismatchRows", () => {
  it("lists the rows that have issues", () => {
    expect(listMismatchRows(ROWS)).toEqual([1, 3]);
    expect(listMismatchRows([])).toEqual([]);
  });

  it("lists AI drafts nobody has confirmed too, in either language", () => {
    expect(listMismatchRows([makePairRow("b-1"), makeDraftRow("b-2"), makePairRow("b-3", { ko: makeSide("x", { is_draft: true }) })])).toEqual([1, 2]);
  });
});

describe("stepMismatch", () => {
  it("steps forward and back without wrapping", () => {
    expect(stepMismatch(ROWS, null, 1)).toBe(1);
    expect(stepMismatch(ROWS, 1, 1)).toBe(3);
    expect(stepMismatch(ROWS, 3, 1)).toBeNull();
    expect(stepMismatch(ROWS, 3, -1)).toBe(1);
    expect(stepMismatch(ROWS, 1, -1)).toBeNull();
  });

  it("steps from a row that has no issue", () => {
    expect(stepMismatch(ROWS, 2, 1)).toBe(3);
    expect(stepMismatch(ROWS, 2, -1)).toBe(1);
    expect(stepMismatch(ROWS, null, -1)).toBe(3);
  });
});

describe("buildPairView", () => {
  it("offers a draft for a copied text and for an empty cell the server counted, not for a translated one", () => {
    const rows = [makePairRow("b-1"), makeCopiedRow("b-2"), makeMissingRow("b-3"), makeMissingRow("b-4")];
    const { works } = view(rows, { state: makeAiState([["b-2", "b-3"]]) });
    expect(works.map((work) => work.makeLang)).toEqual([null, "en", "en", null]); // b-4는 서버가 대상에서 뺀 블록(굳은 줄바꿈 등)
  });

  it("offers nothing to make when AI is off, but the drafts can still be confirmed", () => {
    const rows = [makeCopiedRow("b-1"), makeDraftRow("b-2")];
    const off = view(rows, { state: makeAiState([["b-1"]], { is_on: false }) });
    expect(off.works.map((work) => work.makeLang)).toEqual([null, null]);
    expect(off).toMatchObject({ writable: ["en"], draftCount: 1 });
  });

  it("offers nothing at all for a language the person cannot write", () => {
    const rows = [makeCopiedRow("b-1", { en: makeSide("b-1 한국어") }), makeDraftRow("b-2")];
    const other = view(rows, { state: makeAiState([], { drafts: [] }) });
    expect(other).toMatchObject({ writable: [], draftCount: 0, chapters: new Map() });
    expect(view(rows, { state: null }).writable).toEqual([]);
  });

  it("shows which row is being made, and holds the others back", () => {
    const rows = [makeCopiedRow("b-1"), makeCopiedRow("b-2"), makePairRow("b-3")];
    const state = makeAiState([["b-1"], ["b-2"]]);
    const { works } = view(rows, { state, run: runOne("b-1", [["b-1"], ["b-2"]]) });
    expect(works.map((work) => work.makeState)).toEqual(["making", "blocked", "ready"]); // 만들 것이 없는 행은 돌리는 동안에도 그대로 — 다시 그려지지 않게
  });

  it("keeps the reason a draft was not made only while it can still be made", () => {
    const state = makeAiState([["b-1"]]);
    const failed = acceptAnswer(runOne("b-1", [["b-1"]]), 0, { failed: [{ block_id: "b-1", reason: "language" }], state });
    const before = view([makeCopiedRow("b-1")], { state, run: failed });
    expect(before.works[0].failure).toBe("language");
    expect(before.failures).toEqual([{ row: makeCopiedRow("b-1"), lang: "en", reason: "language" }]);
    expect(view([makePairRow("b-1")], { state: makeAiState([]), run: failed }).failures).toEqual([]);
  });

  it("groups the drafts of a chapter under its heading, whatever the heading itself says", () => {
    const rows = [
      makePairRow("b-h1", { chapter: null }),
      makeDraftRow("b-1", { chapter: "b-h1" }),
      makeDraftRow("b-2", { chapter: "b-h1" }),
      makeDraftRow("b-h2", { chapter: "b-h1" }), // 제목의 chapter가 앞 장을 가리켜도
      makePairRow("b-3", { chapter: "b-h2" }),
      makeDraftRow("b-4", { chapter: "b-h2" }),
    ];
    const { chapters, works } = view(rows);
    expect(chapters.get("b-h1")?.map((target) => target.block_id)).toEqual(["b-1", "b-2"]);
    expect(chapters.get("b-h2")?.map((target) => target.block_id)).toEqual(["b-h2", "b-4"]);
    expect(works.map((work) => work.chapterDrafts)).toEqual([2, 0, 0, 2, 0, 0]);
    expect(view(rows, { settling: new Set(["b-1"]) }).works[0].chapterDrafts).toBe(1);
  });

  it("does not count drafts that are being sent, and names what was skipped — also when it is no draft any more", () => {
    const rows = [makeDraftRow("b-1"), makeDraftRow("b-2"), makePairRow("b-3")];
    expect(view(rows, { settling: new Set(["b-1"]) }).draftCount).toBe(1);
    const notices = new Map<string, RowNotice>([["b-3", { reason: "confirmed", at: 0 }], ["b-2", { reason: "ko", at: 0 }], ["b-1", { reason: null, at: 0 }], ["b-gone", { reason: "both", at: 0 }]]);
    const skipped = view(rows, { notices });
    expect(skipped.changedIds).toEqual(["b-2", "b-3"]);
    expect(skipped.works.map((work) => work.changed)).toEqual([null, "ko", "confirmed"]);
  });

  it("gives the same language list for the same meaning — a new list would redraw every row", () => {
    expect(view(ROWS).writable).toBe(view(ROWS, { state: makeAiState([["b-9"]]) }).writable);
  });
});

describe("listRowDrafts", () => {
  it("takes the hashes of both texts as they stand side by side — null where the other language has no such block", () => {
    expect(listRowDrafts(makeDraftRow("b-1"), ["en", "ko"])).toEqual([{ lang: "en", block_id: "b-1", hash: "hash of b-1 by AI", partner_hash: "hash of b-1 한국어" }]);
    expect(listRowDrafts(makeDraftRow("b-1", { ko: null }), ["en"])).toEqual([{ lang: "en", block_id: "b-1", hash: "hash of b-1 by AI", partner_hash: null }]);
  });

  it("gives each of two drafts in a row the other one as its partner", () => {
    const row = makeDraftRow("b-1", { ko: makeSide("AI가 쓴 글", { is_draft: true }) });
    expect(listRowDrafts(row, ["en", "ko"]).map(({ lang, partner_hash }) => [lang, partner_hash])).toEqual([["en", "hash of AI가 쓴 글"], ["ko", "hash of b-1 by AI"]]);
  });
});

describe("explainChanged", () => {
  const draft = makeSide("new", { is_draft: true });

  it.each<[ChangedReason, string, PairRow | null]>([
    ["en", "the draft was changed", makeDraftRow("b-1", { en: draft })],
    ["en", "the draft was deleted", makeDraftRow("b-1", { en: null })],
    ["ko", "the original was changed", makeDraftRow("b-1", { ko: makeSide("new") })],
    ["ko", "the original was deleted", makeDraftRow("b-1", { ko: null })],
    ["both", "both were changed", makeDraftRow("b-1", { en: draft, ko: makeSide("new") })],
    ["both", "the block is gone", null],
    ["confirmed", "the same texts, confirmed in another tab", makePairRow("b-1", { en: makeSide("b-1 by AI") })],
    ["kept", "nothing changed", makeDraftRow("b-1")],
  ])("says %s when %s", (reason, _, row) => {
    const answer = { rows: row ? [row] : [], changed: ["b-1"] };
    expect([...explainChanged(listRowDrafts(makeDraftRow("b-1"), ["en"]), answer)]).toEqual([["b-1", reason]]);
    expect(MESSAGES.en[`pairs.ai.changed-row.${reason}`]).toBeDefined();
  });

  it("names the language, not the side — the same change seen by the other language's author", () => {
    const row = makePairRow("b-1", { ko: makeSide("AI가 쓴 글", { is_draft: true }) });
    const changed = explainChanged(listRowDrafts(row, ["ko"]), { rows: [{ ...row, en: makeSide("new") }], changed: ["b-1"] });
    expect(changed.get("b-1")).toBe("en");
  });

  it("speaks only of the blocks the server skipped", () => {
    const targets = ["b-1", "b-2"].flatMap((blockId) => listRowDrafts(makeDraftRow(blockId), ["en"]));
    const rows = [makePairRow("b-1", { en: makeSide("b-1 by AI") }), makeDraftRow("b-2", { ko: makeSide("new") })];
    expect([...explainChanged(targets, { rows, changed: ["b-2"] })]).toEqual([["b-2", "ko"]]);
  });
});

describe("judgeConfirm", () => {
  const at = 5000;
  const late = at + CONFIRM_HOLD_MS;

  it("confirms a row that has no notice, however fast", () => {
    expect(judgeConfirm(undefined, at)).toBe("confirm");
  });

  it.each<[ChangedReason | null, "clear" | "confirm"]>([
    ["en", "clear"],
    ["ko", "clear"],
    ["both", "clear"],
    ["kept", "confirm"], // 글은 읽은 그대로다
    ["confirmed", "confirm"],
    [null, "confirm"], // 이미 거뒀다
  ])("%s — hears nothing right after the notice came or went, then %s", (reason, turn) => {
    expect(judgeConfirm({ reason, at }, at - 10)).toBe("wait"); // 그리느라 늦게 처리된 누름
    expect(judgeConfirm({ reason, at }, late - 1)).toBe("wait");
    expect(judgeConfirm({ reason, at }, late)).toBe(turn);
  });
});

describe("findNextDraft", () => {
  const rows = [makeDraftRow("b-1"), makePairRow("b-2"), makeDraftRow("b-3"), makeDraftRow("b-4")];

  it("goes down from the row and does not wrap", () => {
    expect(findNextDraft(rows, null, ["en"], NONE)).toBe("b-1");
    expect(findNextDraft(rows, "b-1", ["en"], NONE)).toBe("b-3");
    expect(findNextDraft(rows, "b-4", ["en"], NONE)).toBeNull();
  });

  it("skips drafts that are being sent and drafts of the other language", () => {
    expect(findNextDraft(rows, "b-1", ["en"], new Set(["b-3"]))).toBe("b-4");
    expect(findNextDraft(rows, null, ["ko"], NONE)).toBeNull();
  });
});

describe("putting answers in the list", () => {
  it("replaces the rows that came and keeps the very same objects for the rest", () => {
    const rows = [makePairRow("b-1"), makeCopiedRow("b-2"), makePairRow("b-3")];
    const next = replaceRows(rows, [makeDraftRow("b-2"), makePairRow("b-3"), makePairRow("b-unknown")]);
    expect(next.map((row) => row.block_id)).toEqual(["b-1", "b-2", "b-3"]);
    expect(next[1].en?.is_draft).toBe(true);
    expect(next[0]).toBe(rows[0]);
    expect(next[2]).toBe(rows[2]); // 답에 왔어도 그대로면 앞의 것
  });

  it("keeps the unchanged rows when everything was read again, also with a row added or gone", () => {
    const previous = show([makePairRow("b-1"), makePairRow("b-2"), makePairRow("b-3")]);
    const next = placeReread(previous, show([makePairRow("b-1"), makePairRow("b-new"), makePairRow("b-3", { ko: null })]));
    expect(next.rows.map((row) => row.block_id)).toEqual(["b-1", "b-new", "b-3"]);
    expect(next.rows[0]).toBe(previous.rows[0]);
    expect(next.rows[2]).not.toBe(previous.rows[2]);
  });

  it("notices a line that moved", () => {
    const moved = show([makePairRow("b-1", { en: makeSide("b-1 in English", { line: 4 }) })]);
    expect(placeReread(show([makePairRow("b-1")]), moved).rows[0].en?.line).toBe(4);
  });

  it("notes a draft whose text changed at the time it was read, and keeps the other notices", () => {
    const shown = show([makeDraftRow("b-1"), makeDraftRow("b-2"), makePairRow("b-3")], [["b-2", { reason: "ko", at: 10 }], ["b-3", { reason: "confirmed", at: 10 }]]);
    const read = show([makeDraftRow("b-1", { ko: null }), makeDraftRow("b-2"), makePairRow("b-3")], [], 70);
    expect([...placeReread(shown, read).notices]).toEqual([["b-2", { reason: "ko", at: 10 }], ["b-3", { reason: "confirmed", at: 10 }], ["b-1", { reason: "ko", at: 70 }]]);
  });

  it.each<[string, ChangedReason | null, ChangedReason]>([
    ["the same language again", "ko", "ko"],
    ["the other language before", "en", "both"],
    ["both before", "both", "both"],
    ["one the person has seen", null, "ko"],
    ["one that was not about the text", "kept", "ko"],
  ])("puts a change of the Korean text together with %s", (_, before, after) => {
    const shown = show([makeDraftRow("b-1")], [["b-1", { reason: before, at: 10 }]]);
    const read = show([makeDraftRow("b-1", { ko: makeSide("new") })], [], 70);
    expect(placeReread(shown, read).notices.get("b-1")).toEqual({ reason: after, at: 70 });
  });
});

describe("AI suspicions in the list of rows to look at", () => {
  const person = { login_id: "kim.qa", name: "Kim", korean_name: "김", department: "", korean_dept: "" };
  const suspect = { id: 1, verdict: "meaning" as const, en: "", ko: "", note_en: "", note_ko: "", dismissed_by: null, dismissed_at: null };

  it("takes an open suspicion in, and lets a closed one go", () => {
    const rows = [makePairRow("a"), makePairRow("b", { suspect }), makePairRow("c", { suspect: { ...suspect, dismissed_by: person, dismissed_at: "2026-12-22T10:00:00+09:00" } })];
    expect(listMismatchRows(rows)).toEqual([1]);
    expect(stepMismatch(rows, 0, 1)).toBe(1);
    expect(stepMismatch(rows, 1, 1)).toBeNull();
  });

  it("lets only those who may check close them, and tells which one is being closed", () => {
    const rows = [makePairRow("a", { suspect })];
    const view = buildPairView(rows, { state: makeAiState([], { can_check: false }), run: null, settling: new Set(), notices: new Map(), ask: null, closing: new Set([1]) });
    expect(view.works[0]).toMatchObject({ canDismiss: false, isClosing: true });
    expect(buildPairView(rows, { state: makeAiState(), run: null, settling: new Set(), notices: new Map(), ask: null }).works[0]).toMatchObject({ canDismiss: true, isClosing: false });
  });

  it("lists the pairs left out by their reason, the known ones first and none at zero", () => {
    const state = makeAiState([], { check: { seen: 1, suspects: 0, unseen: 0, skipped: { too_long: 2, same_text: 1, odd: 4, draft: 0 }, batches: [] } });
    expect(listSkipped(state)).toEqual([
      { reason: "same_text", count: 1 },
      { reason: "too_long", count: 2 },
      { reason: "odd", count: 4 },
    ]);
    expect(listSkipped(null)).toEqual([]);
  });
});
