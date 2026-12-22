// 짝 보기 계산 시험 — 어긋난 행 색인과 이전 · 다음(끝에서 돌지 않음).
import { describe, expect, it } from "vitest";

import type { PairRow } from "./api-pairs";
import { listMismatchRows, stepMismatch } from "./pairs-model";

function makeRow(blockId: string, withIssue: boolean): PairRow {
  const issues = withIssue ? [{ lang: "ko" as const, code: "pair_order", severity: "block" as const, line: 1, args: {} }] : [];
  return { block_id: blockId, en: { line: 0, html: "<p>x</p>" }, ko: { line: 0, html: "<p>x</p>" }, issues };
}

const ROWS = [makeRow("front-matter", false), makeRow("b-a", true), makeRow("b-b", false), makeRow("b-c", true)];

describe("listMismatchRows", () => {
  it("lists the rows that have issues", () => {
    expect(listMismatchRows(ROWS)).toEqual([1, 3]);
    expect(listMismatchRows([])).toEqual([]);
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
