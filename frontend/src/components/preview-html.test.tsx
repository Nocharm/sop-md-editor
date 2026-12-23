// 미리보기 HTML 부품 시험 — 부모가 다시 그려도 DOM을 그대로 둔다(고른 글 · 칠한 글 · 채운 그림이 사라지지 않게), 글이 바뀌면 바꾼다. 문서 안 링크는 페이지를 옮기지 않고 그 블록을 보인다.
import { act, useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { installDomHarness, renderUi } from "@/test-utils/dom-harness";

import { PreviewHtml } from "./preview-html";

installDomHarness();

describe("PreviewHtml", () => {
  it("keeps its nodes when the parent draws again with the same HTML", async () => {
    let setValue: (value: { html: string; count: number }) => void = () => undefined;
    function Host() {
      const [value, set] = useState({ html: "<p>가</p>", count: 0 });
      setValue = set;
      return (
        <div data-count={value.count}>
          <PreviewHtml html={value.html} />
        </div>
      );
    }
    const host = await renderUi(<Host />);
    const paragraph = host.querySelector("p");
    await act(async () => setValue({ html: "<p>가</p>", count: 1 }));
    expect(host.querySelector("p")).toBe(paragraph);
    await act(async () => setValue({ html: "<p>나</p>", count: 2 }));
    expect(host.querySelector("p")?.textContent).toBe("나");
  });
});

describe("PreviewHtml — a link inside the document", () => {
  const HTML =
    '<div class="md-clause"><span class="md-number">1</span><h1 data-block-id="b-head">세척</h1></div>' +
    '<p data-block-id="b-para"><a class="md-ref" href="#b-head" data-ref="b-head"><strong>1</strong></a> <a class="md-ref" href="#b-gone" data-ref="b-gone">2</a> <a href="https://example.com/x">밖</a></p>' +
    '<figure class="md-flow-figure" data-block-id="b-flow"><svg class="md-flow" viewBox="0 0 9 9"><g class="md-flow-box" data-box-id="n1" data-ref="b-para"><text>상자</text></g></svg></figure>';
  const scrolled: Element[] = [];
  const flashed: Element[] = [];

  beforeEach(() => {
    scrolled.length = 0;
    flashed.length = 0;
    Element.prototype.scrollIntoView = function scrollIntoView(this: Element) {
      scrolled.push(this);
    };
    Element.prototype.animate = vi.fn(function animate(this: Element) {
      flashed.push(this);
      return {} as Animation;
    });
  });

  /** 누름이 막혔으면(브라우저가 주소를 따라가지 않으면) 참 */
  async function press(target: Element | null): Promise<boolean> {
    const event = new MouseEvent("click", { bubbles: true, cancelable: true });
    await act(async () => target?.dispatchEvent(event));
    return event.defaultPrevented;
  }

  it("shows the block it leads to, the number of a heading with it", async () => {
    const onAround = vi.fn();
    const host = await renderUi(
      <div onClick={onAround}>
        <PreviewHtml html={HTML} />
      </div>,
    );
    expect(await press(host.querySelector("a strong"))).toBe(true);
    expect(scrolled).toEqual([host.querySelector("h1")]);
    expect(flashed).toEqual([host.querySelector(".md-clause")]);
    expect(await press(host.querySelector("g text"))).toBe(true);
    expect(scrolled.at(-1)).toBe(host.querySelector("p"));
    expect(onAround).not.toHaveBeenCalled(); // 둘레를 누른 것이 아니다
  });

  it("does nothing for a place that is not on the page, and leaves other links to the browser", async () => {
    const host = await renderUi(<PreviewHtml html={HTML} />);
    host.addEventListener("click", (event) => {
      if (!event.defaultPrevented) event.preventDefault(); // jsdom은 주소를 따라가지 못한다
    });
    expect(await press(host.querySelector('a[data-ref="b-gone"]'))).toBe(true);
    await press(host.querySelector('a[href^="https"]'));
    expect(scrolled).toEqual([]);
  });

  it("hands the place over when the page knows better where it is", async () => {
    const onFollow = vi.fn();
    const host = await renderUi(<PreviewHtml html={HTML} onFollow={onFollow} />);
    await press(host.querySelector("a"));
    expect(onFollow.mock.calls).toEqual([["b-head"]]);
    expect(scrolled).toEqual([]);
  });

  it("leaves the boxes of a flowchart alone where a press picks them", async () => {
    const onAround = vi.fn();
    const host = await renderUi(
      <div onClick={onAround}>
        <PreviewHtml html={HTML} picksBoxes />
      </div>,
    );
    await press(host.querySelector("g text"));
    expect([scrolled.length, onAround.mock.calls.length]).toEqual([0, 1]);
    await press(host.querySelector("a"));
    expect(scrolled).toHaveLength(1);
  });
});
