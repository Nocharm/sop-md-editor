// window-state 시험 — 창 크기 · 자리 파일 읽기 쓰기, 화면 밖 자리는 버리고 너무 작은 크기는 최소로.
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { DEFAULT_WINDOW_SIZE, fitWindowState, MIN_WINDOW_SIZE, parseWindowState, readWindowState, writeWindowState } from "../src/window-state";

const SCREEN = { x: 0, y: 0, width: 1920, height: 1040 };
const RIGHT_SCREEN = { x: 1920, y: 0, width: 2560, height: 1400 };

let dir: string;

beforeEach(() => {
  dir = mkdtempSync(join(tmpdir(), "smde-window-"));
});

afterEach(() => {
  rmSync(dir, { recursive: true, force: true });
});

describe("parseWindowState", () => {
  it("reads bounds and the maximized flag", () => {
    expect(parseWindowState({ x: 10, y: 20, width: 1500, height: 950, isMaximized: true })).toEqual({ bounds: { x: 10, y: 20, width: 1500, height: 950 }, isMaximized: true });
    expect(parseWindowState({ width: 1500, height: 950, isMaximized: false })).toEqual({ bounds: { width: 1500, height: 950 }, isMaximized: false });
  });

  it("refuses broken shapes", () => {
    const bad = [null, "x", [], { width: 1500 }, { width: "1500", height: 950, isMaximized: false }, { width: -1, height: 950, isMaximized: false }, { width: Number.NaN, height: 950, isMaximized: false }, { x: 10, width: 1500, height: 950, isMaximized: false }, { width: 1500, height: 950, isMaximized: "no" }];
    for (const value of bad) expect(parseWindowState(value), JSON.stringify(value)).toBeNull();
  });
});

describe("fitWindowState", () => {
  it("uses the default size, centered, when nothing was saved", () => {
    expect(fitWindowState(null, [SCREEN])).toEqual({ bounds: { ...DEFAULT_WINDOW_SIZE }, isMaximized: false });
  });

  it("keeps a place that is on a screen, the second screen too", () => {
    const onFirst = { bounds: { x: 100, y: 50, width: 1500, height: 900 }, isMaximized: false };
    expect(fitWindowState(onFirst, [SCREEN])).toEqual(onFirst);
    const onSecond = { bounds: { x: 2100, y: 100, width: 1500, height: 900 }, isMaximized: true };
    expect(fitWindowState(onSecond, [SCREEN, RIGHT_SCREEN])).toEqual(onSecond);
  });

  it("drops a place whose title bar is off every screen and keeps the size", () => {
    expect(fitWindowState({ bounds: { x: 2100, y: 100, width: 1500, height: 900 }, isMaximized: false }, [SCREEN])).toEqual({ bounds: { width: 1500, height: 900 }, isMaximized: false });
    expect(fitWindowState({ bounds: { x: 100, y: -500, width: 1500, height: 900 }, isMaximized: false }, [SCREEN])).toEqual({ bounds: { width: 1500, height: 900 }, isMaximized: false });
    expect(fitWindowState({ bounds: { x: 1900, y: 100, width: 1500, height: 900 }, isMaximized: false }, [SCREEN])).toEqual({ bounds: { width: 1500, height: 900 }, isMaximized: false });
  });

  it("grows a size below the minimum", () => {
    expect(fitWindowState({ bounds: { x: 100, y: 50, width: 300, height: 200 }, isMaximized: false }, [SCREEN])).toEqual({ bounds: { x: 100, y: 50, ...MIN_WINDOW_SIZE }, isMaximized: false });
  });
});

describe("window state file", () => {
  it("round-trips", () => {
    const file = join(dir, "window-state.json");
    const state = { bounds: { x: 100, y: 50, width: 1500, height: 900 }, isMaximized: true };
    writeWindowState(file, state);
    expect(readWindowState(file)).toEqual(state);
  });

  it("gives null for a missing or broken file", () => {
    const broken = join(dir, "broken.json");
    writeFileSync(broken, "{");
    expect(readWindowState(join(dir, "missing.json"))).toBeNull();
    expect(readWindowState(broken)).toBeNull();
  });
});
