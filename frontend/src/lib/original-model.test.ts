// 원래 Word 칸의 순수 계산 시험 — 블록과 문단 잇기, 종이 배율.
import { describe, expect, it } from "vitest";

import { findBlock, findParagraph, fitPaper, readPaperWidth, type OriginalMarks } from "./original-model";

const MARKS: OriginalMarks = { ko: { "b-1": 1, "b-2": 3, "b-3": 5 }, en: { "b-1": 2, "b-2": 4, "b-4": 6 } }; // 국문 · 영문이 번갈아

describe("findParagraph", () => {
  it("takes the paragraph of this language, then of the other one — a language added later copied its blocks", () => {
    expect(findParagraph(MARKS, "ko", "b-2")).toBe(3);
    expect(findParagraph(MARKS, "en", "b-2")).toBe(4);
    expect(findParagraph(MARKS, "en", "b-3")).toBe(5);
  });

  it("knows nothing about a block written after the import", () => {
    expect(findParagraph(MARKS, "ko", "b-new")).toBeNull();
  });
});

describe("findBlock", () => {
  const ids = ["b-1", "b-2", "b-3", "b-4", "b-new"];

  it.each([
    [3, "b-2"], // 바로 그 문단
    [4, "b-2"], // 다른 언어의 문단 — 그 번역인 이쪽 블록
    [2, "b-1"],
    [9, "b-4"], // 블록이 되지 않은 문단 — 바로 앞의 것
  ])("finds the block of paragraph %i", (paragraph, block) => {
    expect(findBlock(MARKS, "ko", ids, paragraph)).toBe(block);
  });

  it("skips a block that is no longer in the source, and finds none before the first", () => {
    expect(findBlock(MARKS, "ko", ["b-1", "b-3"], 4)).toBe("b-1");
    expect(findBlock({ ko: { "b-1": 5 }, en: {} }, "ko", ["b-1"], 4)).toBeNull();
  });
});

describe("the paper", () => {
  it("reads the width the painter wrote and shrinks the page to the pane, never past its own size", () => {
    expect(readPaperWidth("595.30pt")).toBeCloseTo(793.7, 1);
    expect(readPaperWidth("")).toBe(0);
    expect(fitPaper(800, 400)).toBe(0.5);
    expect(fitPaper(800, 1600)).toBe(1);
    expect(fitPaper(0, 400)).toBe(1);
  });
});
