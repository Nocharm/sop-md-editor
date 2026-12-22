// 고른 글 읽기 시험 — 블록 안의 글이면 닻과 도구 자리(굴린 만큼 내용 안의 자리로), 블록 밖이면 null. 흐름도의 상자는 누르면 그 글 전체가 골라지고 도구는 상자를 덮지 않는다.
import { afterEach, describe, expect, it, vi } from "vitest";

import { FLOW_HTML } from "@/test-utils/review-page";

import { readPickedText, releaseFlowText, selectFlowText } from "./picked-text";

const TOOLBAR = { width: 100, height: 30 };

function mountPane(): { pane: HTMLElement; block: Text; outside: Text } {
  const pane = document.createElement("div");
  pane.innerHTML = '<p data-block-id="b-aaaa">칭량은 0.5% 이내로</p><p>표지 없는 글</p>';
  document.body.append(pane);
  const [block, outside] = [...pane.querySelectorAll("p")].map((paragraph) => paragraph.firstChild as Text);
  return { pane, block, outside };
}

function selectText(node: Text, start: number, end: number): Range {
  const range = document.createRange();
  range.setStart(node, start);
  range.setEnd(node, end);
  range.getBoundingClientRect = () => new DOMRect(300, 240, 40, 20); // 화면에서 고른 글의 자리
  return range;
}

afterEach(() => {
  vi.restoreAllMocks();
  document.body.replaceChildren();
});

describe("readPickedText", () => {
  it("gives the anchor and a place under the words, inside the scrolled content", () => {
    const { pane, block } = mountPane();
    vi.spyOn(pane, "getBoundingClientRect").mockReturnValue(new DOMRect(200, 100, 400, 500));
    pane.scrollTop = 1000;
    const picked = readPickedText(pane, selectText(block, 4, 8), TOOLBAR);
    expect(picked?.anchor).toMatchObject({ block_id: "b-aaaa", quote: "0.5%", start: 4 });
    expect(picked?.place).toEqual({ center: 300 + 20 - 200, top: 240 + 20 + 6 - 100 + 1000 }); // 6px는 고른 글과 도구 사이
  });

  it("puts the tools under the whole box when the words are in a flowchart, so that they never cover what was pressed", () => {
    const { pane } = mountPane();
    pane.innerHTML = FLOW_HTML;
    vi.spyOn(pane, "getBoundingClientRect").mockReturnValue(new DOMRect(200, 100, 400, 500));
    const box = pane.querySelectorAll("g")[1];
    box.getBoundingClientRect = () => new DOMRect(260, 200, 160, 60); // 글(300, 240, 40, 20)은 그 가운데다
    const picked = readPickedText(pane, selectText(box.querySelector("text")?.firstChild as Text, 0, 2), TOOLBAR);
    expect(picked).toMatchObject({ anchor: { quote: "확인", start: 12 }, how: "flow" });
    expect(picked?.place).toEqual({ center: 260 + 80 - 200, top: 200 + 60 + 6 - 100 });
  });

  it("gives nothing for text outside a block with a marker, or for spaces only", () => {
    const { pane, block, outside } = mountPane();
    expect(readPickedText(pane, selectText(outside, 0, 2), TOOLBAR)).toBeNull();
    expect(readPickedText(pane, selectText(block, 3, 4), TOOLBAR)).toBeNull();
  });
});

describe("selectFlowText", () => {
  function mountFlow(html: string): SVGElement[] {
    const { pane } = mountPane();
    pane.innerHTML = html;
    return [...pane.querySelectorAll("g")];
  }

  it("selects all the lines of the pressed box", () => {
    const [first, second] = mountFlow(FLOW_HTML);
    expect(selectFlowText(first)).toBe(true);
    expect(document.getSelection()?.toString().replace(/\s+/g, " ")).toBe("칭량실의 온도를 잰다");
    expect(selectFlowText(second)).toBe(true);
    expect(document.getSelection()?.toString()).toBe("확인");
  });

  it("has nothing to select in a box without text, or in a flowchart the save has not marked yet", () => {
    const [empty] = mountFlow('<figure data-block-id="b-flow"><svg><g class="md-flow-box"><rect></rect><text></text></g></svg></figure>');
    expect(selectFlowText(empty)).toBe(false);
    const [unmarked] = mountFlow(FLOW_HTML.replace(' data-block-id="b-flow"', ""));
    expect(selectFlowText(unmarked)).toBe(false);
  });

  it("lets go of a box that is pressed again, but not of text picked elsewhere", () => {
    const [first, second] = mountFlow(FLOW_HTML);
    const press = (target: Element | null, init: { button?: number; shiftKey?: boolean; ctrlKey?: boolean } = {}) =>
      releaseFlowText({ target, button: 0, shiftKey: false, ctrlKey: false, ...init });
    selectFlowText(first);
    press(second.querySelector("path"));
    const inside = first.querySelector("rect");
    press(inside, { button: 2 }); // 고른 글을 복사하려는 메뉴
    press(inside, { ctrlKey: true }); // 맥의 같은 메뉴
    press(inside, { shiftKey: true }); // 넓히기
    expect(document.getSelection()?.isCollapsed).toBe(false);
    press(inside);
    expect(document.getSelection()?.isCollapsed).toBe(true);
  });
});
