// 출력물 보기의 순수 계산 시험 — 맞춤과 단계 배율, 종이의 자리, 지금 쪽과 그려 둘 쪽, 캔버스 크기의 한도.
import { describe, expect, it } from "vitest";

import { CSS_PER_POINT, findNearPages, findPageAt, formatPercent, layOutPages, PAGE_GAP, pickPixelRatio, pickScale, stepZoom } from "./print-model";

const A4 = { width: 595, height: 842 };
const WIDE = { width: 842, height: 595 };

describe("the scale", () => {
  it("fits each sheet to the room on its own, so that one wide sheet does not shrink the rest", () => {
    const room = 595 * CSS_PER_POINT * 0.8 + PAGE_GAP * 2;
    expect(pickScale("fit", A4.width, room)).toBeCloseTo(0.8);
    expect(pickScale("fit", WIDE.width, room)).toBeCloseTo((0.8 * 595) / 842);
  });

  it("does not blow a sheet up without end, nor shrink it to nothing, and is 100 % before the room is known", () => {
    expect([pickScale("fit", A4.width, 9_000), pickScale("fit", A4.width, 60), pickScale("fit", A4.width, 0)]).toEqual([2, 0.2, 1]);
    expect(pickScale(1.5, A4.width, 300)).toBe(1.5);
  });

  it("steps to the next round number from wherever it stands, and stops at the ends", () => {
    expect([stepZoom(0.83, 1), stepZoom(0.83, -1), stepZoom(1, 1), stepZoom(1, -1), stepZoom(3, 1), stepZoom(0.5, -1)]).toEqual([0.9, 0.75, 1.1, 0.9, 3, 0.5]);
    expect(stepZoom(0.749, 1)).toBe(0.9); // 75 %로 보이는 배율에서 더하기를 눌렀는데 그대로면 고장으로 읽힌다
    expect([formatPercent(0.67), formatPercent(1.25)]).toEqual(["67%", "125%"]);
  });
});

describe("the sheets", () => {
  const layout = layOutPages([A4, WIDE, A4], [1, 0.5, 1]);

  it("stand one below another with a gap around", () => {
    const [first, second, third] = layout;
    expect(first).toEqual({ top: PAGE_GAP, left: 0, width: 595 * CSS_PER_POINT, height: 842 * CSS_PER_POINT });
    expect(second.top).toBeCloseTo(first.top + first.height + PAGE_GAP);
    expect(third.top).toBeCloseTo(second.top + (595 * CSS_PER_POINT) / 2 + PAGE_GAP);
  });

  it("tells the sheet at a height, the one above in a gap", () => {
    expect([0, layout[1].top - 1, layout[1].top, 1e9].map((y) => findPageAt(layout, y))).toEqual([0, 0, 1, 2]);
    expect(findPageAt([], 100)).toBe(0);
  });

  it("keeps drawn only what is within a screen of the view", () => {
    const many = layOutPages(Array(200).fill(A4), Array(200).fill(1));
    expect(findNearPages(many, 0, 800)).toEqual([0, 1]);
    const [first, last] = findNearPages(many, many[100].top, 800);
    expect([first, last]).toEqual([99, 101]);
  });
});

describe("the canvas", () => {
  it("is as sharp as the screen, unless the sheet would take too much memory", () => {
    expect(pickPixelRatio(794, 1123, 2)).toBe(2);
    const huge = pickPixelRatio(6_000, 8_000, 2);
    expect(huge).toBeLessThan(1);
    expect(6_000 * huge * 8_000 * huge).toBeLessThanOrEqual(16_000_001);
    expect(pickPixelRatio(0, 0, 2)).toBe(2);
  });
});
