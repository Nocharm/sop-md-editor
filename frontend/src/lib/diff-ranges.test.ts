// 다른 낱말의 자리 시험 — 숫자는 더 긴 숫자의 가운데를 짚지 않고, 조항 번호는 건너뛰며, 여러 자리를 모두 찾는다.
import { describe, expect, it } from "vitest";

import { findWordRanges } from "./diff-ranges";

function find(html: string, words: string[]): string[] {
  const root = document.createElement("div");
  root.innerHTML = html;
  return findWordRanges(root, words).map((range) => `${range.toString()}@${range.startOffset}`);
}

describe("findWordRanges", () => {
  it("finds every place of a number, but not inside a longer one", () => {
    expect(find("<p>20 min, 120 min, 20.5 bar, 20.</p>", ["20"])).toEqual(["20@0", "20@27"]);
  });

  it("skips the clause number and empty words", () => {
    expect(find('<div><span class="md-number">5</span><h2>5 steps</h2></div>', ["5", ""])).toEqual(["5@0"]);
  });

  it("finds words of a suspicion as they are", () => {
    expect(find("<p>Do not open.</p>", ["Do not"])).toEqual(["Do not@0"]);
  });
});
