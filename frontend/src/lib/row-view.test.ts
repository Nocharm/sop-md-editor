// 짝 보기 행 굴리기 시험 — 붙은 머리에 가린 행은 보이지 않는 것이고, 창보다 긴 행은 첫머리로, 이미 온전히 보이는 행은 그대로.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { isRowSeen, revealRow, scrollToRow } from "./row-view";

const HEAD_HEIGHT = 100;

function place(top: number, height = 40): HTMLElement {
  const element = document.createElement("div");
  element.getBoundingClientRect = () => new DOMRect(0, top, 800, height);
  document.body.append(element);
  return element;
}

const scrolls = vi.fn<(options: ScrollIntoViewOptions) => void>();

beforeEach(() => {
  scrolls.mockReset();
  window.innerHeight = 800;
  Element.prototype.scrollIntoView = scrolls as typeof Element.prototype.scrollIntoView;
  const head = place(0, HEAD_HEIGHT);
  head.dataset.pairsHead = "";
});

afterEach(() => {
  document.body.replaceChildren();
});

describe("isRowSeen", () => {
  it.each([
    ["in the middle", 400, 40, true],
    ["under the head of the table", 50, 40, false],
    ["with one line left under the head", 84, 40, true],
    ["with less than a line left", 80, 40, false],
    ["below the window", 790, 40, false],
    ["longer than the window, being read", -500, 2000, true],
    ["shorter than a line of text but all there", 200, 10, true],
  ])("a row %s", (_, top, height, isSeen) => {
    expect(isRowSeen(place(top, height))).toBe(isSeen);
  });
});

describe("scrollToRow", () => {
  it("starts a row that is longer than the window at its beginning", () => {
    scrollToRow(place(900, 700), "center");
    expect(scrolls).toHaveBeenLastCalledWith({ block: "start" });
    scrollToRow(place(900, 600), "center");
    expect(scrolls).toHaveBeenLastCalledWith({ block: "center" });
    scrollToRow(place(900, 40), "nearest");
    expect(scrolls).toHaveBeenLastCalledWith({ block: "nearest" });
  });
});

describe("revealRow", () => {
  it("leaves a row that is all there where it is", () => {
    revealRow(place(300, 100));
    expect(scrolls).not.toHaveBeenCalled();
    revealRow(place(760, 100));
    revealRow(place(100, 100)); // 붙은 머리에 가린다
    expect(scrolls).toHaveBeenCalledTimes(2);
  });
});
