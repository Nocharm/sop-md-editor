// 초안 확인 화면의 계산 시험 — 본 초안의 상태, 장으로 묶기, 다음 · 이전, 목록에 적을 글.
import { describe, expect, it } from "vitest";

import type { PairRow, PairSide } from "./api-pairs";
import { findNextItem, findPreviousItem, groupByChapter, listDraftKeys, listItems, readRowLabel, sortFacts } from "./draft-focus-model";

const NONE: ReadonlySet<string> = new Set();

function makeSide(change: Partial<PairSide> = {}): PairSide {
  return { line: 0, html: "<p>x</p>", hash: "h", is_draft: false, can_draft: false, ...change };
}

function makeRow(id: string, chapter: string | null, isDraft: boolean): PairRow {
  return { block_id: id, en: makeSide({ is_draft: isDraft }), ko: makeSide(), issues: [], chapter, suspect: null };
}

const ROWS = [makeRow("b-ch1", null, false), makeRow("b-a", "b-ch1", true), makeRow("b-ch2", null, true), makeRow("b-b", "b-ch2", true), makeRow("b-c", "b-ch2", true)];
const CONTEXT = { known: new Set(["en:b-a", "en:b-ch2", "en:b-b", "en:b-c", "en:b-gone"]), writable: ["en"] as const, settling: NONE, making: NONE, emptied: NONE };

describe("draft list", () => {
  it("lists the drafts I may confirm, and keeps the ones seen before with what became of them", () => {
    expect(listDraftKeys(ROWS, ["en"])).toEqual(["en:b-a", "en:b-ch2", "en:b-b", "en:b-c"]);
    expect(listDraftKeys(ROWS, ["ko"])).toEqual([]);
    const rows = [...ROWS.slice(0, 1), makeRow("b-a", "b-ch1", false), ...ROWS.slice(2, 4), makeRow("b-c", "b-ch2", false)];
    const items = listItems(rows, { ...CONTEXT, settling: new Set(["b-ch2"]), emptied: new Set(["en:b-c"]) });
    expect(items.map(({ key, status }) => [key, status])).toEqual([["en:b-a", "confirmed"], ["en:b-ch2", "confirmed"], ["en:b-b", "draft"], ["en:b-c", "empty"]]);
    expect(listItems(rows, { ...CONTEXT, making: new Set(["b-c"]), emptied: new Set(["en:b-c"]) }).at(-1)?.status).toBe("making");
  });

  it("puts a chapter heading with its own chapter", () => {
    const chapters = groupByChapter(listItems(ROWS, CONTEXT), ROWS);
    expect(chapters.map(({ id, heading, items }) => [id, heading?.block_id, items.map((item) => item.row.block_id)])).toEqual([
      ["b-ch1", "b-ch1", ["b-a"]],
      ["b-ch2", "b-ch2", ["b-ch2", "b-b", "b-c"]],
    ]);
  });

  it("goes down to the next one left, then back to what was skipped", () => {
    const items = listItems(ROWS, { ...CONTEXT, settling: new Set(["b-b"]) });
    expect(findNextItem(items, "en:b-ch2")?.key).toBe("en:b-c");
    expect(findNextItem(items, "en:b-c")?.key).toBe("en:b-a");
    expect(findNextItem(items.slice(3), "en:b-c")).toBeNull();
    expect([findPreviousItem(items, "en:b-c")?.key, findPreviousItem(items, "en:b-a")]).toEqual(["en:b-b", null]);
  });
});

describe("readRowLabel", () => {
  it("reads the clause number apart from the text, and names boxes, tables and flowcharts", () => {
    expect(readRowLabel('<ol class="md-steps"><li><span class="md-number">5.1.1</span><div class="md-step"><p>밸브를 <strong>잠근다</strong>.</p></div></li></ol>')).toEqual({ number: "5.1.1", kind: null, text: "밸브를 잠근다." });
    expect(readRowLabel('<div class="md-box"><div class="md-box-label">Why</div><p>압력이 남는다.</p></div>')).toEqual({ number: "Why", kind: null, text: "압력이 남는다." });
    expect(readRowLabel("<table><tr><th>항목</th><th>기준</th></tr></table>")).toEqual({ number: "", kind: "table", text: "항목 기준" });
    expect(readRowLabel('<figure class="md-flow"><svg><text>시작</text><text>끝</text></svg></figure>')).toEqual({ number: "", kind: "flowchart", text: "시작 끝" });
  });
});

it("puts what differs in front", () => {
  const fact = (en: string, isSame: boolean) => ({ kind: "number" as const, en, ko: en, is_same: isSame });
  expect(sortFacts([fact("1", true), fact("2", false), fact("3", true)]).map(({ en }) => en)).toEqual(["2", "1", "3"]);
});
