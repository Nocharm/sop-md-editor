// 점검 보고서 모양 시험 — 장으로 거르기(수도 그 장의 것), 칠할 조각, 언어마다의 값이 제 언어에, 고칠 자리의 주소, 모든 검사 코드에 묶음 이름이 있다.
import { describe, expect, it } from "vitest";

import type { ReportGroup, ReportItem } from "./api-report";
import { MESSAGES } from "./i18n-messages";
import { buildItemHref, buildSingleHref, describePlace, pickChapter, pickHeadline, readValues, splitMarks } from "./report-model";

const t = (key: string) => key;

function makeItem(change: Partial<ReportItem> = {}): ReportItem {
  return { lang: null, line: 3, args: {}, block_id: "b-aaaa", chapter: "b-ch01", place: { number: "5.1", names: { ko: "세척" } }, en: { line: 4, text: "30 minutes", marks: [[0, 2]] }, ko: null, suspect: null, ...change };
}

describe("report model", () => {
  it("keeps only the items of the chosen chapter and counts them", () => {
    const groups: ReportGroup[] = [
      { code: "pair_numbers", severity: "warn", count: 9, items: [makeItem(), makeItem({ chapter: "b-ch02" }), makeItem()] },
      { code: "freeze_doc_no", severity: "block", count: 1, items: [makeItem({ chapter: null, block_id: null })] },
    ];
    expect(pickChapter(groups, undefined).map(({ count }) => count)).toEqual([9, 1]);
    expect(pickChapter(groups, "b-ch01").map(({ code, count }) => [code, count])).toEqual([["pair_numbers", 2]]);
    expect(pickChapter(groups, null).map(({ code }) => code)).toEqual(["freeze_doc_no"]);
  });

  it("cuts a text into marked and plain parts without empty ones", () => {
    expect(splitMarks({ text: "20 or 30 min", marks: [[0, 2], [6, 8]] })).toEqual([
      { text: "20", isMarked: true },
      { text: " or ", isMarked: false },
      { text: "30", isMarked: true },
      { text: " min", isMarked: false },
    ]);
    expect(splitMarks({ text: "plain", marks: [] })).toEqual([{ text: "plain", isMarked: false }]);
  });

  it("puts each value under its own language, whichever side reported it", () => {
    const args = { mine: "3×2", other: "4×2" };
    expect(readValues("pair_table_size", makeItem({ args }), t)).toEqual({ en: "3×2", ko: "4×2" });
    expect(readValues("pair_table_size", makeItem({ args, lang: "ko" }), t)).toEqual({ en: "4×2", ko: "3×2" });
    expect(readValues("pair_numbers", makeItem({ args }), t)).toBeNull();
  });

  it("names a clause in the screen language, or in the one that has it, and the head of the document", () => {
    expect(describePlace("pair_numbers", makeItem(), "en", t)).toEqual({ number: "5.1", name: "세척" });
    const nowhere = { number: "", names: {} };
    expect(describePlace("freeze_doc_no", makeItem({ place: nowhere, block_id: null }), "en", t).name).toBe("report.place.head");
    expect(describePlace("pair_front_matter", makeItem({ place: nowhere, block_id: null, args: { field: "title" } }), "en", t).name).toBe("report.place.head - check-value.title");
    expect(describePlace("glyph_missing", makeItem({ place: nowhere }), "en", t).name).toBe("report.place.front");
  });

  it("leads to the line of the text, to the pair where the text is missing, and to the original check", () => {
    expect(buildItemHref("7", 9, makeItem(), "en")).toBe("/documents/7/revisions/9?lang=en&line=4");
    expect(buildItemHref("7", 9, makeItem(), "ko")).toBe("/documents/7/revisions/9/pairs?block=b-aaaa");
    expect(buildItemHref("7", 9, makeItem({ block_id: null, en: null }), "ko")).toBe("/documents/7/revisions/9?lang=ko&line=3");
    expect(buildSingleHref("7", 9, "import_not_confirmed", makeItem())).toBe("/documents/7/revisions/9?import=check");
    expect(buildSingleHref("7", 9, "typed_numbers", makeItem({ lang: "ko" }))).toBe("/documents/7/revisions/9?lang=ko&line=3");
  });

  it("says what stands between a draft and confirming it", () => {
    const counts = { block: 0, warn: 3, suspect: 0 };
    expect([pickHeadline({ counts }, true), pickHeadline({ counts: { ...counts, block: 1 } }, true), pickHeadline({ counts }, false)]).toEqual(["ready", "blocked", "closed"]);
  });

  it("has a group name for every check", () => {
    const codes = Object.keys(MESSAGES.en).filter((key) => key.startsWith("check.")).map((key) => key.slice("check.".length));
    expect(codes.filter((code) => !(`report.group.${code}` in MESSAGES.en))).toEqual([]);
  });
});
