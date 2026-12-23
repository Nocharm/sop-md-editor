// 글 조각의 표시 가르기 시험 — 링크 · 굵게, 칠할 자리와 겹칠 때, 이스케이프와 짝 없는 별표, 이어 붙이면 처음 글.
import { describe, expect, it } from "vitest";

import { readPieceText, splitPiece, type PiecePart } from "./piece-text";

const describePart = ({ text, isMarked, isSyntax, isLink, isStrong }: PiecePart) => [text, [isMarked && "mark", isSyntax && "syntax", isLink && "link", isStrong && "strong"].filter(Boolean).join(" ")];

describe("splitPiece", () => {
  it("tells the words of a link and of bold text from their marks", () => {
    const text = "Wet **20 min** as in [4.2.2](#b-muyh).";
    const parts = splitPiece({ text, marks: [[6, 8]] });
    expect(parts.map(describePart)).toEqual([
      ["Wet ", ""], ["**", "syntax"], ["20", "mark strong"], [" min", "strong"], ["**", "syntax"], [" as in ", ""], ["[", "syntax"], ["4.2.2", "link"], ["](#b-muyh)", "syntax"], [".", ""],
    ]);
    expect(parts.map((part) => part.text).join("")).toBe(text);
  });

  it("leaves what is not markup as text", () => {
    const text = String.raw`2 ** 3, \[4.2](#b-aaaa), :icon[goggles] [note] (see)`;
    expect(splitPiece({ text, marks: [] })).toEqual([{ text, isMarked: false, isSyntax: false, isLink: false, isStrong: false }]);
    expect(splitPiece({ text: "", marks: [] })).toEqual([]);
  });

  it("reads the words only", () => {
    expect(readPieceText("Hang **the tag**, see [Table 2](#b-t001) and [the guide](https://example.test/x).")).toBe("Hang the tag, see Table 2 and the guide.");
  });
});
