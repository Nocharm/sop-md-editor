// 짧게 굴리기 시험 — 멀면 마지막 한 화면만 굴러 정확히 그 자리에 서는지, 사람이 손대면 그치는지, 누르는 동안은 멈춰 있는지.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ROLL_MS, rollInto } from "./use-roll";

let frames: FrameRequestCallback[] = [];

function makePane(): HTMLElement {
  const pane = document.createElement("div");
  Object.defineProperty(pane, "clientHeight", { value: 100 });
  return pane;
}

function runFrame(now: number) {
  const due = frames;
  frames = [];
  due.forEach((callback) => callback(now));
}

beforeEach(() => {
  frames = [];
  vi.stubGlobal("requestAnimationFrame", (callback: FrameRequestCallback) => frames.push(callback));
  vi.stubGlobal("cancelAnimationFrame", () => (frames = []));
});
afterEach(() => vi.unstubAllGlobals());

describe("rollInto", () => {
  it("rolls only the last screen of a long way and lands on the spot", () => {
    const pane = makePane();
    const arrived = vi.fn();
    rollInto(pane, () => (pane.scrollTop = 5000), arrived);
    expect([pane.scrollTop, arrived.mock.calls.length]).toEqual([4910, 0]);
    runFrame(0);
    runFrame(ROLL_MS);
    expect([pane.scrollTop, arrived.mock.calls]).toEqual([5000, [[true]]]);
  });

  it("comes from below when the spot is above", () => {
    const pane = makePane();
    pane.scrollTop = 5000;
    rollInto(pane, () => (pane.scrollTop = 0), vi.fn());
    expect(pane.scrollTop).toBe(90);
  });

  it("stops where it is when the person takes over", () => {
    const pane = makePane();
    const arrived = vi.fn();
    rollInto(pane, () => (pane.scrollTop = 5000), arrived);
    window.dispatchEvent(new Event("wheel"));
    runFrame(ROLL_MS);
    expect([pane.scrollTop, arrived.mock.calls]).toEqual([4910, [[false]]]);
  });

  it("lands at once when something is pressed on the way", () => {
    const pane = makePane();
    const arrived = vi.fn();
    rollInto(pane, () => (pane.scrollTop = 5000), arrived);
    window.dispatchEvent(new Event("keydown"));
    runFrame(ROLL_MS);
    expect([pane.scrollTop, arrived.mock.calls]).toEqual([5000, [[true]]]);
  });

  it("holds still while the pointer is down, so the press reaches what is under it, then lands", () => {
    const pane = makePane();
    const arrived = vi.fn();
    rollInto(pane, () => (pane.scrollTop = 5000), arrived);
    window.dispatchEvent(new Event("pointerdown"));
    runFrame(ROLL_MS);
    expect([pane.scrollTop, arrived.mock.calls.length]).toEqual([4910, 0]);
    window.dispatchEvent(new Event("pointerup"));
    runFrame(ROLL_MS);
    expect([pane.scrollTop, arrived.mock.calls]).toEqual([5000, [[true]]]);
  });

  it("leaves the pane where the scroll bar was dragged to", () => {
    const pane = makePane();
    const arrived = vi.fn();
    rollInto(pane, () => (pane.scrollTop = 5000), arrived);
    window.dispatchEvent(new Event("pointerdown"));
    pane.scrollTop = 200;
    window.dispatchEvent(new Event("pointerup"));
    runFrame(ROLL_MS);
    expect([pane.scrollTop, arrived.mock.calls]).toEqual([200, [[false]]]);
  });

  it("arrives at once when it is already there", () => {
    const pane = makePane();
    const arrived = vi.fn();
    rollInto(pane, () => {}, arrived);
    expect(arrived).toHaveBeenCalledWith(true);
  });
});
