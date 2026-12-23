// 원문 ↔ 미리보기 굴림 맞추기 계산 시험 — 기준(줄 · 높이) 사이를 줄 비율로, 끝 밖은 끝 기준으로.
import { describe, expect, it } from "vitest";

import { findPreviewTop, findRevealTop, findSourceLine, normalizeAnchors } from "./scroll-sync-model";

describe("findPreviewTop · findSourceLine", () => {
  it("interpolates between anchors", () => {
    const a = [
      { line: 0, top: 0 },
      { line: 10, top: 200 },
    ];
    expect(findPreviewTop(a, 5)).toBe(100);
    expect(findSourceLine(a, 150)).toBe(7);
    expect(findPreviewTop(a, 30)).toBe(200);
    expect(findPreviewTop([], 3)).toBe(0);
  });

  it("picks the segment the line or height falls in", () => {
    const a = [
      { line: 0, top: 0 },
      { line: 2, top: 100 },
      { line: 10, top: 180 },
      { line: 12, top: 400 },
    ];
    expect(findPreviewTop(a, 6)).toBe(140);
    expect(findPreviewTop(a, 2)).toBe(100);
    expect(findSourceLine(a, 150)).toBe(7);
    expect(findSourceLine(a, 290)).toBe(11);
  });

  it("holds at the first and last anchor outside them", () => {
    const a = [
      { line: 4, top: 50 },
      { line: 8, top: 90 },
    ];
    expect(findPreviewTop(a, 1)).toBe(50);
    expect(findSourceLine(a, 10)).toBe(4);
    expect(findSourceLine(a, 1000)).toBe(8);
    expect(findSourceLine([], 300)).toBe(0);
  });
});

describe("normalizeAnchors", () => {
  it("orders by line and keeps only anchors that go further down", () => {
    const anchors = normalizeAnchors([
      { line: 5, top: 100 },
      { line: 0, top: 0 },
      { line: 5, top: 120 },
      { line: 7, top: 90 },
      { line: 8, top: 100 },
      { line: 9, top: 300 },
    ]);
    expect(anchors).toEqual([
      { line: 0, top: 0 },
      { line: 5, top: 100 },
      { line: 9, top: 300 },
    ]);
  });
});

describe("findRevealTop", () => {
  const pane = { scrollTop: 1000, height: 500 };

  it("leaves the preview alone while the text of the cursor is seen", () => {
    expect(findRevealTop(1000, pane, 200)).toBeNull();
    expect(findRevealTop(1476, pane, 200)).toBeNull();
  });

  it("puts the text beside the cursor line when it is above or below the pane", () => {
    expect(findRevealTop(1490, pane, 200)).toBe(1290); // 마지막 줄이 칸 끝에 걸렸다
    expect(findRevealTop(400, pane, 200)).toBe(200);
    expect(findRevealTop(60, pane, 200)).toBe(0);
  });

  it("keeps the text inside a preview that is shorter than the source", () => {
    expect(findRevealTop(3000, pane, 900)).toBe(3000 - 452);
    expect(findRevealTop(3000, { scrollTop: 0, height: 30 }, 900)).toBe(2976);
  });
});
