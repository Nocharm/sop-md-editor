// 원래 Word 칸의 순수 계산 시험 — 블록과 문단 잇기, 종이 배율.
import { describe, expect, it } from "vitest";

import { findBlock, findPlace, fitPaper, pickInk, readColor, readPaperWidth, type OriginalMarks, type Rgb } from "./original-model";

const MARKS: OriginalMarks = { ko: { "b-1": 1, "b-2": 3, "b-3": 5 }, en: { "b-1": 2, "b-2": 4, "b-4": 6 } }; // 국문 · 영문이 번갈아

describe("findPlace", () => {
  const ids = ["b-top", "b-1", "b-new", "b-2", "b-3", "b-split", "b-more"]; // b-1 · b-2 · b-3만 들여온 것이다

  it("takes the paragraph of this language, then of the other one — a language added later copied its blocks", () => {
    expect(findPlace(MARKS, "ko", ids, "b-2")).toEqual({ paragraph: 3, blockId: "b-2" });
    expect(findPlace(MARKS, "en", ids, "b-2")).toEqual({ paragraph: 4, blockId: "b-2" });
    expect(findPlace(MARKS, "en", ids, "b-3")).toEqual({ paragraph: 5, blockId: "b-3" });
  });

  it("gives the nearest block above for one written or split off after the import", () => {
    expect(findPlace(MARKS, "ko", ids, "b-new")).toEqual({ paragraph: 1, blockId: "b-1" });
    expect(findPlace(MARKS, "ko", ids, "b-more")).toEqual({ paragraph: 5, blockId: "b-3" });
    expect(findPlace(MARKS, "en", ids, "b-new")).toEqual({ paragraph: 2, blockId: "b-1" });
  });

  it("still finds the shared paragraphs after one language went back to an earlier Word file, and the one above for what only the later file had", () => {
    // 국문만 앞 Word로 되돌렸다 — 표는 앞 Word의 것이다. 영문의 b-1 · b-2는 물려받은 표지고 b-later는 뒤 Word에서 새로 생겼다
    const english = ["b-1", "b-2", "b-later"];
    expect(findPlace(MARKS, "en", english, "b-2")).toEqual({ paragraph: 4, blockId: "b-2" });
    expect(findPlace(MARKS, "en", english, "b-later")).toEqual({ paragraph: 4, blockId: "b-2" });
  });

  it("finds nothing above the first imported block, for a block it does not see, or without any marks", () => {
    expect(findPlace(MARKS, "ko", ids, "b-top")).toBeNull();
    expect(findPlace(MARKS, "ko", ids, "b-gone")).toBeNull();
    expect(findPlace({ ko: {}, en: {} }, "ko", ids, "b-3")).toBeNull();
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
    expect(findBlock(MARKS, "ko", ids, paragraph, new Set())).toBe(block);
  });

  it("skips a block that is no longer in the source, and finds none before the first", () => {
    expect(findBlock(MARKS, "ko", ["b-1", "b-3"], 4, new Set())).toBe("b-1");
    expect(findBlock({ ko: { "b-1": 5 }, en: {} }, "ko", ["b-1"], 4, new Set())).toBeNull();
  });

  it("passes over a table inside the pressed table — it became a block of its own below", () => {
    const marks: OriginalMarks = { ko: { "b-outer": 2, "b-inner": 6, "b-after": 15 }, en: {} };
    const blockIds = Object.keys(marks.ko);
    expect(findBlock(marks, "ko", blockIds, 11, new Set([6, 7, 8, 9]))).toBe("b-outer");
    expect(findBlock(marks, "ko", blockIds, 7, new Set())).toBe("b-inner");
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

describe("ink that can be seen", () => {
  const [black, white, navy, yellow, grey]: Rgb[] = [[0, 0, 0], [255, 255, 255], [31, 73, 125], [255, 255, 0], [192, 192, 192]];

  it.each([
    ["white on paper", white, white, "black"],
    ["yellow on paper", yellow, white, "black"],
    ["black on navy, which Word draws white", black, navy, "white"],
    ["white on navy", white, navy, null],
    ["black on grey", black, grey, null],
    ["grey on paper, as the author chose", grey, white, null],
    ["black on a highlight", black, yellow, null],
  ])("%s", (_, ink, ground, expected) => {
    expect(pickInk(ink, ground)).toBe(expected);
  });

  it("reads what the browser computed, and nothing it cannot be sure of", () => {
    expect(readColor("rgb(31, 73, 125)")).toEqual(navy);
    expect(readColor("rgba(0, 0, 0, 0.9)")).toEqual(black);
    for (const css of ["rgba(0, 0, 0, 0)", "transparent", "", "var(--x)", "color(srgb 1 1 1)"]) expect(readColor(css)).toBeNull();
  });
});
