// 대시보드의 셈 시험 — 행마다 볼 까닭, 까닭마다 다음 행(끝에서 처음으로), 고리의 비율, 장마다의 막대와 이름, 칸에 다는 칩의 자리와 값.
import { describe, expect, it } from "vitest";

import type { PairIssue, PairSuspect } from "@/lib/api-pairs";
import { makeAiState, makeCopiedRow, makeDraftRow, makeMissingRow, makePairRow, makeSide } from "@/test-utils/pair-fixtures";

import { buildChapterProgress, countLooks, findNextLook, listIssueChips, listLookKinds, listTopTopics, readShare } from "./pair-progress";

const SUSPECT: PairSuspect = { id: 1, verdict: "meaning", en: "", ko: "", note_en: "", note_ko: "", dismissed_by: null, dismissed_at: null };

function makeIssue(code: string, lang: "en" | "ko", args: PairIssue["args"] = {}, severity: PairIssue["severity"] = "warn"): PairIssue {
  return { lang, code, severity, line: 0, args };
}

const NUMBERS = [makeIssue("pair_numbers", "en", { mine: "30", other: "20" }), makeIssue("pair_numbers", "ko", { mine: "20", other: "30" })];

describe("why a row needs a look", () => {
  it("tells the four reasons apart, and one row can have two", () => {
    expect(listLookKinds(makePairRow("a"))).toEqual([]);
    expect(listLookKinds(makeCopiedRow("a"))).toEqual(["untranslated"]);
    expect(listLookKinds(makeMissingRow("a"))).toEqual(["untranslated"]);
    expect(listLookKinds(makeDraftRow("a", { issues: NUMBERS }))).toEqual(["draft", "differ"]);
    expect(listLookKinds(makePairRow("a", { suspect: SUSPECT }))).toEqual(["suspect"]);
    expect(listLookKinds(makePairRow("a", { suspect: { ...SUSPECT, dismissed_by: { login_id: "x", name: "", korean_name: "", department: "", korean_dept: "" } } }))).toEqual([]);
  });

  it("counts them and walks through one kind, from the end back to the start", () => {
    const rows = [makeDraftRow("a"), makePairRow("b"), makeDraftRow("c", { issues: NUMBERS }), makeMissingRow("d")];
    expect(countLooks(rows)).toEqual({ untranslated: 1, draft: 2, suspect: 0, differ: 1 });
    expect([null, 0, 2].map((current) => findNextLook(rows, current, "draft"))).toEqual(["a", "c", "a"]);
    expect(findNextLook(rows, null, "suspect")).toBeNull();
  });
});

describe("the ring", () => {
  it("is about the check when it is on and there is something to check, otherwise about the translation", () => {
    const rows = [makePairRow("a"), makeMissingRow("b")];
    const check = { seen: 3, suspects: 0, unseen: 1, skipped: {}, batches: [] };
    expect(readShare(makeAiState([], { check }), rows, 1)).toEqual({ kind: "check", done: 3, total: 4 });
    for (const state of [null, makeAiState(), makeAiState([], { is_on: false, check })]) expect(readShare(state, rows, 1)).toEqual({ kind: "translated", done: 1, total: 2 });
  });
});

describe("the bar of each chapter", () => {
  it("names the chapter in the language of the screen and counts its rows once", () => {
    const heading = makePairRow("h", { chapter: "h", en: makeSide("", { html: '<div class="md-clause"><span class="md-number">5</span><h1>Procedures</h1></div>' }), ko: makeSide("", { html: '<div class="md-clause"><span class="md-number">5</span><h1>절차 (Procedures)</h1></div>' }) });
    const rows = [makePairRow("front-matter"), heading, makeDraftRow("a", { chapter: "h" }), makeDraftRow("b", { chapter: "h", issues: NUMBERS }), makePairRow("c", { chapter: "h" })];
    expect(buildChapterProgress(rows, "ko")).toEqual([{ blockId: "h", number: "5", name: "절차", total: 4, drafts: 1, looks: 1 }]);
    expect(buildChapterProgress(rows, "en")[0].name).toBe("Procedures");
  });
});

describe("the chips in a cell", () => {
  it("says a number that differs once, English first, in the first cell", () => {
    expect(listIssueChips(makePairRow("a", { issues: NUMBERS })).map(({ topic, lang, values, tone }) => [topic, lang, values, tone])).toEqual([["number", "en", "30 ≠ 20", "warn"]]);
    const onlyKorean = [makeIssue("pair_numbers", "ko", { mine: "20", other: "" })];
    expect(listIssueChips(makePairRow("a", { issues: onlyKorean }))[0]).toMatchObject({ lang: "ko", values: "- ≠ 20" });
  });

  it("puts a missing link on the side that lacks it, a blocking one in red, and leaves out what it does not know", () => {
    const issues = [makeIssue("pair_links", "en", { links: "5.1" }), makeIssue("pair_table_size", "ko", {}, "block"), makeIssue("pair_new_thing", "en"), makeIssue("pair_missing", "en", {}, "block")];
    expect(listIssueChips(makePairRow("a", { issues })).map(({ topic, lang, tone }) => [topic, lang, tone])).toEqual([["link", "en", "warn"], ["table", "ko", "bad"]]);
  });

  it("names the two most common differences for the tile, without the texts that are only the same", () => {
    const links = [makeIssue("pair_links", "en")];
    const rows = [makePairRow("a", { issues: links }), makePairRow("b", { issues: [...links, ...NUMBERS] }), makeCopiedRow("c")];
    expect(listTopTopics(rows)).toEqual(["link", "number"]);
  });
});
