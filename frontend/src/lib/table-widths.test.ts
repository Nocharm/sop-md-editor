// 표의 열 폭을 말로 적기 시험 — 자동과 정한 폭의 꼬리표.
import { describe, expect, it } from "vitest";

import { describeWidths } from "./table-widths";

const t = (key: string) => key;

describe("describeWidths", () => {
  it("says the widths a person set, and only that they are automatic when nobody did", () => {
    const table = { line: 3, shares: [20, 45, 35], min_share: 6 };
    expect(describeWidths({ ...table, is_auto: false }, t)).toEqual({ label: "20 · 45 · 35%", hint: "table-widths.hint", isAuto: false });
    expect(describeWidths({ ...table, is_auto: true }, t)).toEqual({ label: "table-widths.auto", hint: "20 · 45 · 35%\ntable-widths.hint", isAuto: true });
  });
});
