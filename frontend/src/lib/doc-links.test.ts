// 링크를 따라가기 시험 — 칸 안에 있으면 그 칸만 굴리고(이미 보이면 그대로), 칸이 없으면 페이지가 구른다.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { followWithin, readPressedLink, showBlock } from "./doc-links";

const scrollIntoView = vi.fn();

beforeEach(() => {
  scrollIntoView.mockReset();
  Element.prototype.scrollIntoView = scrollIntoView;
  let now = 0;
  vi.stubGlobal("requestAnimationFrame", (callback: FrameRequestCallback) => {
    callback((now += 1000)); // 굴러가는 동안은 use-roll 시험의 몫 — 여기서는 도착한 자리만 본다
    return 0;
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
  document.body.replaceChildren();
});

function mountPane(isScrolling: boolean, blockTop: number): { pane: HTMLElement; block: HTMLElement } {
  document.body.innerHTML = '<section><div class="md-doc"><p data-block-id="b-aaaa">가</p></div></section>';
  const pane = document.querySelector("section") as HTMLElement;
  const block = document.querySelector("p") as HTMLElement;
  if (isScrolling) pane.style.overflowY = "auto";
  Object.defineProperties(pane, { scrollHeight: { value: 2000 }, clientHeight: { value: 400 } });
  pane.getBoundingClientRect = () => new DOMRect(0, 100, 500, 400);
  block.getBoundingClientRect = () => new DOMRect(0, blockTop, 500, 20);
  return { pane, block };
}

describe("showBlock", () => {
  it("rolls the pane the block is in, and leaves the page alone", () => {
    const { pane, block } = mountPane(true, 900);
    showBlock(block);
    expect(pane.scrollTop).toBe(900 + 10 - (100 + 200)); // 칸 가운데로
    expect(scrollIntoView).not.toHaveBeenCalled();
  });

  it("does not move what can be seen already", () => {
    const { pane, block } = mountPane(true, 300);
    showBlock(block);
    expect(pane.scrollTop).toBe(0);
  });

  it("rolls the page when nothing around the block scrolls", () => {
    const { block } = mountPane(false, 900);
    showBlock(block);
    expect(scrollIntoView).toHaveBeenCalledTimes(1);
  });
});

it("follows only to a block of this text", () => {
  const { pane } = mountPane(false, 900);
  followWithin(pane, "b-none");
  expect(scrollIntoView).not.toHaveBeenCalled();
  followWithin(pane, "b-aaaa");
  expect(scrollIntoView).toHaveBeenCalledTimes(1);
});

it("tells a link of the text from a linked box, and either from anything else", () => {
  document.body.innerHTML = '<a href="#b-aaaa" data-ref="b-aaaa"><b>1</b></a><a href="https://a.example">2</a><svg><g class="md-flow-box" data-ref="b-bbbb"><text>3</text></g><g class="md-flow-box"><rect/></g></svg>';
  expect(readPressedLink(document.querySelector("b"))).toEqual({ blockId: "b-aaaa", isBox: false });
  expect(readPressedLink(document.querySelector("text"))).toEqual({ blockId: "b-bbbb", isBox: true });
  expect([readPressedLink(document.querySelectorAll("a")[1]), readPressedLink(document.querySelector("rect")), readPressedLink(null)]).toEqual([null, null, null]);
});
