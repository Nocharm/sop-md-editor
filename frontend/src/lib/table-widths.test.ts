// 표의 열 폭 셈 시험 — 자동과 정한 폭의 꼬리표, 경계를 옮길 때 이웃한 두 열.
import { describe, expect, it } from "vitest";

import { describeWidths, moveBorder } from "./table-widths";

const t = (key: string) => key;

describe("moveBorder", () => {
  it("trades width between the two columns beside the border and keeps the least share of both", () => {
    expect(moveBorder([20, 45, 35], 0, 7, 6)).toEqual([27, 38, 35]);
    expect(moveBorder([20, 45, 35], 1, -50, 6)).toEqual([20, 6, 74]);
    expect(moveBorder([20, 45, 35], 1, 50, 6)).toEqual([20, 74, 6]);
  });
});

describe("describeWidths", () => {
  it("says the widths a person set, and only that they are automatic when nobody did", () => {
    const table = { line: 3, shares: [20, 45, 35], min_share: 6 };
    expect(describeWidths({ ...table, is_auto: false }, t)).toEqual({ label: "20 · 45 · 35%", hint: "table-widths.hint", isAuto: false });
    expect(describeWidths({ ...table, is_auto: true }, t)).toEqual({ label: "table-widths.auto", hint: "20 · 45 · 35%\ntable-widths.hint", isAuto: true });
  });
});
