// 고른 글 읽기 시험 — 블록 안의 글이면 닻과 도구 자리(굴린 만큼 내용 안의 자리로), 블록 밖이면 null. 흐름도는 누르면 상자의 글이나 흐름도 전체가 골라지고 도구는 누른 것을 덮지 않는다.
import { afterEach, describe, expect, it, vi } from "vitest";

import { FLOW_HTML } from "@/test-utils/review-page";

import { getPickKey, readPickedText, releaseFlowPart, selectFlowPart } from "./picked-text";

const TOOLBAR = { width: 100, height: 30 };
const PRESSED = { top: 420, left: 330, width: 0, height: 0 }; // 화면에서 손을 뗀 자리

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
  document.getSelection()?.removeAllRanges();
  vi.restoreAllMocks();
  document.body.replaceChildren();
});

describe("readPickedText", () => {
  it("gives the anchor and a place under the words, inside the scrolled content", () => {
    const { pane, block } = mountPane();
    vi.spyOn(pane, "getBoundingClientRect").mockReturnValue(new DOMRect(200, 100, 400, 500));
    pane.scrollTop = 1000;
    const picked = readPickedText(pane, selectText(block, 4, 8), TOOLBAR, PRESSED);
    expect(picked?.anchor).toMatchObject({ block_id: "b-aaaa", quote: "0.5%", start: 4 });
    expect(picked?.place).toEqual({ center: 300 + 20 - 200, top: 240 + 20 + 6 - 100 + 1000 }); // 6px는 고른 글과 도구 사이
  });

  it("puts the tools under the whole box when the words are in a flowchart, so that they never cover what was pressed", () => {
    const { pane } = mountPane();
    pane.innerHTML = FLOW_HTML;
    vi.spyOn(pane, "getBoundingClientRect").mockReturnValue(new DOMRect(200, 100, 400, 500));
    const box = pane.querySelectorAll("g")[1];
    box.getBoundingClientRect = () => new DOMRect(260, 200, 160, 60); // 글(300, 240, 40, 20)은 그 가운데다
    const picked = readPickedText(pane, selectText(box.querySelector("text")?.firstChild as Text, 0, 2), TOOLBAR, PRESSED);
    expect(picked).toMatchObject({ anchor: { quote: "확인", start: 12 }, how: "flow" });
    expect(picked?.place).toEqual({ center: 260 + 80 - 200, top: 200 + 60 + 6 - 100 });
  });

  it("puts the tools for a whole flowchart where it was pressed — its lower end may be far away — and under it when it was picked by keys", () => {
    const { pane } = mountPane();
    pane.innerHTML = FLOW_HTML;
    vi.spyOn(pane, "getBoundingClientRect").mockReturnValue(new DOMRect(200, 100, 400, 500));
    const drawing = pane.querySelector("svg") as SVGElement;
    drawing.getBoundingClientRect = () => new DOMRect(220, 120, 200, 440);
    drawing.setAttribute("tabindex", "0");
    selectFlowPart(drawing);
    const range = document.getSelection()?.getRangeAt(0) as Range;
    const pressed = readPickedText(pane, range, TOOLBAR, PRESSED);
    expect(pressed).toEqual({ anchor: { block_id: "b-flow", quote: "", prefix: "", suffix: "", start: 0 }, place: { center: 330 - 200, top: 420 + 6 - 100 }, how: "flow", linkTo: null });
    drawing.focus();
    const byKeys = readPickedText(pane, range, TOOLBAR, null);
    expect(byKeys).toMatchObject({ anchor: { quote: "" }, place: { center: 320 - 200, top: 600 - 30 - 6 - 100 }, how: "flow-keys" }); // 아래도 위도 모자라 칸 안쪽 끝에
  });

  it("tells one pick from another, and the way it was made, so that the tools open anew", () => {
    const place = { center: 0, top: 0 };
    const whole = { block_id: "b-flow", quote: "", prefix: "", suffix: "", start: 0 };
    const box = { ...whole, quote: "확인" };
    const keys = [
      { anchor: whole, place, how: "flow" as const },
      { anchor: box, place, how: "flow" as const },
      { anchor: box, place, how: "flow-keys" as const },
      { anchor: { ...box, start: 3 }, place, how: "flow" as const },
      { anchor: { ...box, block_id: "b-more" }, place, how: "flow" as const },
    ].map((pick) => getPickKey({ ...pick, linkTo: null }));
    expect(new Set(keys).size).toBe(keys.length);
  });

  it("gives nothing for text outside a block with a marker, or for spaces only", () => {
    const { pane, block, outside } = mountPane();
    expect(readPickedText(pane, selectText(outside, 0, 2), TOOLBAR, PRESSED)).toBeNull();
    expect(readPickedText(pane, selectText(block, 3, 4), TOOLBAR, PRESSED)).toBeNull();
  });
});

describe("selectFlowPart", () => {
  function mountFlow(html: string): SVGElement[] {
    const { pane } = mountPane();
    pane.innerHTML = html;
    return [...pane.querySelectorAll("g")];
  }

  it("selects all the lines of the pressed box", () => {
    const [first, second] = mountFlow(FLOW_HTML);
    expect(selectFlowPart(first)).toBe(true);
    expect(document.getSelection()?.toString().replace(/\s+/g, " ")).toBe("칭량실의 온도를 잰다");
    expect(selectFlowPart(second.querySelector("path") as Element)).toBe(true); // 글 밖을 눌러도 그 상자다
    expect(document.getSelection()?.toString()).toBe("확인");
  });

  it("selects the whole flowchart from an empty spot, an arrow or a box without text", () => {
    const html = FLOW_HTML.replace("</svg>", '<g class="md-flow-box"><rect></rect><text></text></g></svg>');
    const boxes = mountFlow(html);
    const figure = boxes[0].closest("figure") as Element;
    for (const target of [figure.querySelector("svg"), figure.querySelector("path.md-flow-line"), boxes[4].querySelector("rect")]) {
      document.getSelection()?.removeAllRanges();
      expect(selectFlowPart(target as Element)).toBe(true);
      expect(document.getSelection()?.getRangeAt(0).startContainer).toBe(figure);
    }
  });

  it("has nothing to select outside the drawing, or in a flowchart the save has not marked yet", () => {
    const [first] = mountFlow(FLOW_HTML);
    expect(selectFlowPart(first.closest("figure") as Element)).toBe(false); // 그림 옆의 빈 곳은 여느 블록처럼
    const [unmarked] = mountFlow(FLOW_HTML.replace(' data-block-id="b-flow"', ""));
    expect(selectFlowPart(unmarked)).toBe(false);
    expect(document.getSelection()?.rangeCount).toBe(0);
  });

  const press = (target: Element | null, init: { button?: number; shiftKey?: boolean; ctrlKey?: boolean } = {}) =>
    releaseFlowPart({ target, button: 0, shiftKey: false, ctrlKey: false, ...init });

  it("lets go of a whole flowchart when anything in it is pressed", () => {
    const [first] = mountFlow(FLOW_HTML);
    for (const target of [first.querySelector("rect"), first.closest("svg")]) {
      selectFlowPart(first.closest("svg") as Element);
      press(document.body);
      expect(document.getSelection()?.isCollapsed).toBe(false);
      press(target);
      expect(document.getSelection()?.isCollapsed).toBe(true);
    }
  });

  it("lets go of a box that is pressed again, but not of text picked elsewhere", () => {
    const [first, second] = mountFlow(FLOW_HTML);
    selectFlowPart(first);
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
