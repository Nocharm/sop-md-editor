// 그래프 셈 시험 — 눈금은 깔끔한 수로 가장 큰 값을 덮고, 추세선의 바닥은 0이다.
import { describe, expect, it } from "vitest";

import { buildTicks, getTipShift, placeSparkPoints } from "./chart-model";

describe("buildTicks", () => {
  it.each([
    [0, [0, 1]],
    [1, [0, 1]],
    [3, [0, 1, 2, 3]],
    [5, [0, 2, 4, 6]],
    [15, [0, 5, 10, 15]],
    [23, [0, 10, 20, 30]],
    [180, [0, 50, 100, 150, 200]],
    [4000, [0, 1000, 2000, 3000, 4000]],
  ])("covers %i with round whole numbers", (max, ticks) => {
    expect(buildTicks(max)).toEqual(ticks);
  });
});

describe("placeSparkPoints", () => {
  it("puts zero on the floor and the largest value at the top", () => {
    expect(placeSparkPoints([2, 0, 4], 80, 20)).toEqual([{ x: 0, y: 10 }, { x: 40, y: 20 }, { x: 80, y: 0 }]);
  });

  it("draws a flat line on the floor when there is nothing, and one point for one value", () => {
    expect(placeSparkPoints([0, 0], 80, 20).map(({ y }) => y)).toEqual([20, 20]);
    expect(placeSparkPoints([3], 80, 20)).toEqual([{ x: 0, y: 0 }]);
    expect(placeSparkPoints([], 80, 20)).toEqual([]);
  });
});

it("leans the bubble inward at both ends", () => {
  expect([1, 50, 99].map(getTipShift)).toEqual([-12, -50, -88]);
});
