// 굴림 칸 안 자리 시험 — 고른 것이 보이게 굴릴 만큼, 고른 글 옆 도구가 보이는 칸 안에 서는지.
import { describe, expect, it } from "vitest";

import { clipToViewport, computeReveal, placeToolbar } from "./reveal-model";

const PANE = { top: 100, left: 50, width: 600, height: 400 };
const TOOLBAR = { width: 240, height: 34 };

function line(top: number, height = 20) {
  return { top, left: 60, width: 100, height };
}

describe("computeReveal", () => {
  it("does not move what is already in view", () => {
    expect(computeReveal(PANE, line(300), "center")).toBe(0);
    expect(computeReveal(PANE, line(300), "nearest")).toBe(0);
  });

  it("brings text above or below into the middle", () => {
    expect(computeReveal(PANE, line(900), "center")).toBe(900 + 10 - 300);
    expect(computeReveal(PANE, line(-500), "center")).toBe(-500 + 10 - 300);
  });

  it("moves a card only as far as it takes to show it all", () => {
    expect(computeReveal(PANE, line(490), "nearest")).toBe(490 + 20 + 8 - 500); // 아래로 걸친 카드
    expect(computeReveal(PANE, line(90), "nearest")).toBe(90 - 8 - 100); // 위로 걸친 카드
  });

  it("shows the start of something taller than the pane", () => {
    expect(computeReveal(PANE, line(700, 900), "center")).toBe(700 - 8 - 100);
  });

  it("puts a paragraph back at the height it had, even above the edge", () => {
    expect(computeReveal(PANE, line(300), 17)).toBe(300 - 100 - 17);
    expect(computeReveal(PANE, line(300), -40)).toBe(300 - 100 + 40);
  });
});

describe("placeToolbar", () => {
  it("stands under the middle of the selection", () => {
    expect(placeToolbar({ top: 200, left: 300, width: 100, height: 20 }, PANE, TOOLBAR)).toEqual({ top: 226, center: 350 });
  });

  it("goes above when there is no room below, and stays inside when there is none at all", () => {
    expect(placeToolbar({ top: 470, left: 300, width: 100, height: 20 }, PANE, TOOLBAR).top).toBe(470 - 6 - 34);
    const tall = placeToolbar({ top: 50, left: 300, width: 100, height: 900 }, PANE, TOOLBAR);
    expect(tall.top).toBe(500 - 34 - 6);
  });

  it("does not run out of the pane at the left or right edge", () => {
    expect(placeToolbar({ top: 200, left: 52, width: 10, height: 20 }, PANE, TOOLBAR).center).toBe(50 + 6 + 120);
    expect(placeToolbar({ top: 200, left: 640, width: 10, height: 20 }, PANE, TOOLBAR).center).toBe(650 - 6 - 120);
  });
});

describe("clipToViewport", () => {
  it("keeps only the part of the pane the window shows", () => {
    expect(clipToViewport(PANE, { width: 500, height: 300 })).toEqual({ top: 100, left: 50, width: 450, height: 200 });
    expect(clipToViewport({ ...PANE, top: -50 }, { width: 1080, height: 800 })).toEqual({ top: 0, left: 50, width: 600, height: 350 });
  });
});
