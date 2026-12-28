// 움직임 부품 시험 — CSS와 코드의 시간이 같은지, 막대가 하나만 서고 스스로 사라지는지.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { afterEach, describe, expect, it, vi } from "vitest";

import { drawBar, holdBar, MOTION, releaseBar } from "./motion";

const read = (path: string) => readFileSync(resolve(import.meta.dirname, path), "utf8");

function makeBlock(html: string): HTMLElement {
  document.body.innerHTML = html;
  const block = document.querySelector<HTMLElement>("[data-block]");
  if (!block) throw new Error("no block");
  vi.spyOn(block, "getBoundingClientRect").mockReturnValue(new DOMRect(40, 100, 300, 24));
  return block;
}

function endAnimation(bar: Element, animationName: string) {
  bar.dispatchEvent(Object.assign(new Event("animationend", { bubbles: true }), { animationName }));
}

afterEach(() => {
  vi.restoreAllMocks();
  document.body.innerHTML = "";
});

describe("motion times", () => {
  it("are the same in tokens.css and in the code", () => {
    const [root] = read("../styles/tokens.css").split("@media"); // 움직임을 줄인 값은 뒤에 온다
    const found = Object.fromEntries([...root.matchAll(/--dur-(\w+): (\d+)ms/g)].map(([, name, ms]) => [name, Number(ms)]));
    expect(found).toEqual(MOTION);
  });

  it("keep the moved number lit as long as the editor marks it", () => {
    const seconds = Number(/number-moved ([\d.]+)s/.exec(read("../app/motion.css"))?.[1]);
    expect(read("./cm-document-look.ts")).toContain(`const MOVED_MS = ${seconds * 1000};`);
  });
});

describe("drawBar", () => {
  it("stands in the margin of the document, one at a time, and goes away once it has faded", () => {
    const block = makeBlock('<div class="md-doc"><p data-block>글</p></div>');
    drawBar(block);
    drawBar(block, "done");
    const bars = document.querySelectorAll<HTMLElement>(".md-doc > .margin-bar");
    expect([bars.length, bars[0].dataset.tone, bars[0].style.height, bars[0].style.top]).toEqual([1, "done", "24px", "100px"]);
    endAnimation(bars[0], "bar-draw");
    expect(document.querySelectorAll(".margin-bar").length).toBe(1);
    endAnimation(bars[0], "bar-fade");
    expect(document.querySelectorAll(".margin-bar").length).toBe(0);
  });

  it("draws nothing for a hidden block", () => {
    const block = makeBlock("<p data-block>글</p>");
    vi.mocked(block.getBoundingClientRect).mockReturnValue(new DOMRect());
    drawBar(block);
    expect(document.querySelector(".margin-bar")).toBeNull();
  });
});

describe("holdBar", () => {
  it("stays on the page until it is released", () => {
    holdBar({ left: 10, top: 20, height: 24 });
    const bar = document.querySelector<HTMLElement>("body > .margin-bar");
    expect(bar?.dataset.held).toBe("true");
    releaseBar();
    expect(bar?.dataset.held).toBe("leaving");
    if (bar) endAnimation(bar, "bar-fade-again");
    expect(document.querySelector(".margin-bar")).toBeNull();
  });
});
