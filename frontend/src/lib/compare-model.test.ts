// 비교 화면의 순수 판단 시험 — 같은 블록 접기 · 낱말 쪽 고르기 · 비교 주소.
import { describe, expect, it } from "vitest";

import type { BlockDiff } from "./api-revisions";
import { buildCompareHref, buildPreviousCompareHref, groupUnchanged, isFrontMatter, locateGroups, nameFieldKeys, pickWordsForSide } from "./compare-model";
import { MESSAGES } from "./i18n-messages";

function makeBlock(status: BlockDiff["status"], id: string): BlockDiff {
  return { status, block_id: id, old_source: id, new_source: id, old_html: null, new_html: null, words: null, layout_only: false, old_marks: null, new_marks: null };
}

function same(id: string): BlockDiff {
  return makeBlock("same", id);
}

describe("groupUnchanged", () => {
  it("keeps one same block on each side of a run and folds the middle", () => {
    const blocks = [same("a"), same("b"), same("c"), same("d"), same("e"), makeBlock("changed", "f"), same("g")];
    expect(groupUnchanged(blocks, 1)).toEqual([blocks[0], { folded: 3 }, blocks[4], blocks[5], blocks[6]]);
  });

  it("folds every run on its own and keeps the order of the changes between them", () => {
    const blocks = [same("a"), same("b"), same("c"), makeBlock("added", "d"), same("e"), same("f"), same("g"), same("h"), makeBlock("removed", "i")];
    expect(groupUnchanged(blocks)).toEqual([blocks[0], { folded: 1 }, blocks[2], blocks[3], blocks[4], { folded: 2 }, blocks[7], blocks[8]]);
  });

  it("leaves a run alone when it is no longer than what is kept", () => {
    const blocks = [same("a"), same("b"), makeBlock("changed", "c"), same("d")];
    expect(groupUnchanged(blocks, 1)).toEqual(blocks);
  });

  it("keeps more blocks around a change with a larger keep and folds all with keep 0", () => {
    const blocks = [same("a"), same("b"), same("c"), same("d"), same("e"), same("f"), makeBlock("changed", "g")];
    expect(groupUnchanged(blocks, 2)).toEqual([blocks[0], blocks[1], { folded: 2 }, blocks[4], blocks[5], blocks[6]]);
    expect(groupUnchanged(blocks, 0)).toEqual([{ folded: 6 }, blocks[6]]);
  });

  it("never folds moved blocks and returns nothing for no blocks", () => {
    const blocks = [same("a"), makeBlock("moved", "b"), same("c")];
    expect(groupUnchanged(blocks, 0)).toEqual([{ folded: 1 }, blocks[1], { folded: 1 }]);
    expect(groupUnchanged([], 1)).toEqual([]);
  });
});

describe("locateGroups", () => {
  it("gives every entry the index of its first block in the original list", () => {
    const blocks = [same("a"), same("b"), same("c"), same("d"), makeBlock("changed", "e")];
    const grouped = groupUnchanged(blocks, 1);
    expect(locateGroups(grouped).map((entry) => entry.start)).toEqual([0, 1, 3, 4]);
  });
});

describe("pickWordsForSide", () => {
  const words: ["same" | "add" | "del", string][] = [
    ["same", "Wear "],
    ["del", "red"],
    ["add", "blue"],
    ["same", " gloves"],
  ];

  it("shows the same and removed words on the old side", () => {
    expect(pickWordsForSide(words, "old")).toEqual([
      ["same", "Wear "],
      ["del", "red"],
      ["same", " gloves"],
    ]);
  });

  it("shows the same and added words on the new side", () => {
    expect(pickWordsForSide(words, "new")).toEqual([
      ["same", "Wear "],
      ["add", "blue"],
      ["same", " gloves"],
    ]);
  });
});

describe("nameFieldKeys", () => {
  it("names the fields of the document information in the language of the screen, and only those", () => {
    const head = { old_source: null, new_source: '---\ndoc_no: "SOP-1"\nowner: x\nrev: "2.0"\n---' };
    expect([isFrontMatter(head), isFrontMatter({ old_source: "rev: 1", new_source: null }), isFrontMatter({ old_source: "---", new_source: "---" })]).toEqual([true, false, false]);
    expect(nameFieldKeys(head.new_source, (key) => MESSAGES.ko[key])).toBe('---\n문서 번호: "SOP-1"\nowner: x\nRev.: "2.0"\n---');
  });
});

describe("buildCompareHref", () => {
  it("puts the language and both sides in the query of the compare page", () => {
    expect(buildCompareHref(3, "ko", "snap-12", "rev-7")).toBe("/documents/3/compare?lang=ko&old=snap-12&new=rev-7");
  });
});

describe("buildPreviousCompareHref", () => {
  const revision = { id: 9, document: { id: 3, doc_no: null, title: "", kind: "SOP" }, sources: [{ lang: "en" as const }, { lang: "ko" as const }].map((meta) => ({ ...meta, version: 1, author_login: "", author_name: "", updated_at: "", updated_by: "" })) };

  it("compares with the revision before it in the wanted language", () => {
    const previous = { id: 7, rev: "5.0", langs: ["en" as const, "ko" as const] };
    expect(buildPreviousCompareHref({ ...revision, previous }, "ko")).toBe("/documents/3/compare?lang=ko&old=rev-7&new=rev-9");
  });

  it("falls back to a language both have, and gives nothing without one or without an earlier revision", () => {
    expect(buildPreviousCompareHref({ ...revision, previous: { id: 7, rev: "5.0", langs: ["en"] } }, "ko")).toBe("/documents/3/compare?lang=en&old=rev-7&new=rev-9");
    expect(buildPreviousCompareHref({ ...revision, previous: { id: 7, rev: "5.0", langs: [] } }, "ko")).toBeNull();
    expect(buildPreviousCompareHref({ ...revision, previous: null }, "ko")).toBeNull();
  });
});
