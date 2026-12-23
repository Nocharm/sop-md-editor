// 대신할 글꼴 시험 — 문서가 고른 글꼴이 늘 먼저고, 한글은 같은 갈래로, 기호 글꼴은 건드리지 않는다.
import { describe, expect, it } from "vitest";

import { addFallbacks } from "./original-fonts";

const split = (families: string) => families.split(", ").map((name) => name.replaceAll('"', ""));

describe("addFallbacks", () => {
  it("keeps the fonts of the document first, then those of the same width, then Korean ones of the same kind", () => {
    const names = split(addFallbacks('"Times New Roman", "바탕"'));
    expect(names.slice(0, 2)).toEqual(["Times New Roman", "Liberation Serif"]);
    expect(names.indexOf("바탕")).toBeLessThan(names.indexOf("AppleMyungjo"));
    expect(names.at(-1)).toBe("serif");
    expect(names).not.toContain("Malgun Gothic");
  });

  it.each([
    ['Arial, "맑은 고딕"', "Apple SD Gothic Neo", "sans-serif"],
    ["Calibri", "Malgun Gothic", "sans-serif"],
    ['"Times New Roman"', "Batang", "serif"],
    ['Arial, "굴림체"', "D2Coding", "monospace"],
    ['"HY신명조"', "Batang", "serif"],
    ['"Noto Sans Serif Display"', "Malgun Gothic", "sans-serif"],
  ])("follows the kind of the last font — %s", (families, korean, generic) => {
    const names = split(addFallbacks(families));
    expect([names.includes(korean), names.at(-1)]).toEqual([true, generic]);
    expect(new Set(names).size).toBe(names.length);
  });

  it("leaves a symbol font alone — another font would show a wrong letter instead of an empty box", () => {
    expect(addFallbacks("Wingdings")).toBe("Wingdings");
  });
});
