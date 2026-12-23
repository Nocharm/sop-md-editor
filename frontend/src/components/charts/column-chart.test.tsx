// 세로 막대 그래프 시험 — 올리거나 포커스가 가면 말풍선, Tab은 한 번에 지나가고 화살표로 옮긴다.
import { act } from "react";
import { describe, expect, it } from "vitest";

import type { ChartColumn } from "@/lib/chart-model";
import { findTestId, hasTestId, installDomHarness, readTestId, renderUi } from "@/test-utils/dom-harness";

import { ColumnChart } from "./column-chart";

installDomHarness();

const COLUMNS: ChartColumn[] = [
  { key: "a", value: 4, name: "12-19 Sat", text: "4", isFaint: true },
  { key: "b", value: 0, name: "12-20 Sun", text: "0", isFaint: true },
  { key: "c", value: 8, name: "12-21 Mon", text: "8", tick: "12-21" },
];

async function fire(id: string, event: Event) {
  await act(async () => {
    findTestId(id).dispatchEvent(event);
  });
}

function press(id: string, key: string) {
  return fire(id, new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }));
}

describe("ColumnChart", () => {
  it("draws each column against the top tick and says its value without a pointer", async () => {
    await renderUi(<ColumnChart label="People each day" columns={COLUMNS} testId="chart" />);
    expect(findTestId("chart").getAttribute("aria-label")).toBe("People each day");
    expect(["a", "b", "c"].map((key) => findTestId(`chart-${key}`).getAttribute("aria-label"))).toEqual(["12-19 Sat · 4", "12-20 Sun · 0", "12-21 Mon · 8"]);
    expect(["a", "b", "c"].map((key) => (findTestId(`chart-${key}`).firstElementChild as HTMLElement).style.height)).toEqual(["50%", "0%", "100%"]);
    expect(hasTestId("chart-tip")).toBe(false);
  });

  it("shows the bubble over a column the pointer is on, also over a day of zero, and drops it on leaving", async () => {
    await renderUi(<ColumnChart label="People each day" columns={COLUMNS} testId="chart" />);
    await fire("chart-b", new PointerEvent("pointerover", { bubbles: true }));
    expect(readTestId("chart-tip")).toBe("12-20 Sun · 0");
    await fire("chart-b", new PointerEvent("pointerout", { bubbles: true, relatedTarget: document.body }));
    expect(hasTestId("chart-tip")).toBe(false);
  });

  it("is one stop for Tab, and the arrows walk along the columns with the bubble", async () => {
    await renderUi(<ColumnChart label="People each day" columns={COLUMNS} testId="chart" />);
    const listStops = () => ["a", "b", "c"].filter((key) => findTestId(`chart-${key}`).tabIndex === 0);
    expect(listStops()).toEqual(["c"]); // 가장 최근 것부터
    await act(async () => findTestId("chart-c").focus());
    expect(readTestId("chart-tip")).toBe("12-21 Mon · 8");
    await press("chart-c", "ArrowRight"); // 끝에서는 머문다
    expect(document.activeElement).toBe(findTestId("chart-c"));
    await press("chart-c", "ArrowLeft");
    expect(document.activeElement).toBe(findTestId("chart-b"));
    expect(listStops()).toEqual(["b"]);
    await press("chart-b", "Home");
    expect(readTestId("chart-tip")).toBe("12-19 Sat · 4");
    await press("chart-a", "End");
    expect(document.activeElement).toBe(findTestId("chart-c"));
    await act(async () => findTestId("chart-c").blur());
    expect(hasTestId("chart-tip")).toBe(false);
  });
});
