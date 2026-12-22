// 흐름도의 글을 글쇠로 고르기 시험 — 그림마다 Tab 한 자리, 화살표 키로 옮기고 Enter · Space로 고르기, 고를 수 없으면 아무것도 달지 않기, 골라 둔 상자의 표시.
import { act, useState } from "react";
import { describe, expect, it } from "vitest";

import { clickTestId, installDomHarness, renderUi } from "@/test-utils/dom-harness";
import { FLOW_HTML, pressKey } from "@/test-utils/review-page";

import { useFlowTexts } from "./use-flow-texts";

installDomHarness();

const EMPTY_BOX = '<g class="md-flow-box" data-box-id="n9"><rect fill="#fff"/><text x="1" y="1"></text></g>';
const HTML = `${FLOW_HTML.replace("</svg>", `${EMPTY_BOX}</svg>`)}<p data-block-id="b-aaaa">글</p>${FLOW_HTML.replace("b-flow", "b-more")}`;
const LABEL = "Flowchart";

function Host() {
  const [root, setRoot] = useState<HTMLDivElement | null>(null);
  const [canPick, setCanPick] = useState(true);
  const [picked, setPicked] = useState<number | null>(null);
  const [html] = useState({ __html: HTML });
  useFlowTexts(root, HTML, { canPick, label: LABEL, picked: picked === null ? null : { block_id: "b-flow", quote: "확인", prefix: "", suffix: "", start: picked } });
  return (
    <>
      <div ref={setRoot} data-testid="doc" dangerouslySetInnerHTML={html} />
      <button type="button" data-testid="stop" onClick={() => setCanPick(false)} />
      <button type="button" data-testid="pick" onClick={() => setPicked((start) => (start === 12 ? 15 : start === 15 ? null : 12))} />
    </>
  );
}

function listBoxes(host: Element, blockId = "b-flow"): SVGElement[] {
  return [...host.querySelectorAll<SVGElement>(`[data-block-id="${blockId}"] g`)];
}

const readTabStops = (boxes: readonly Element[]) => boxes.map((box) => box.getAttribute("tabindex"));

describe("useFlowTexts", () => {
  it("makes one tab stop of a drawing and moves between its texts with the arrow keys", async () => {
    const host = await renderUi(<Host />);
    const boxes = listBoxes(host);
    expect(readTabStops(boxes)).toEqual(["0", "-1", "-1", "-1", null]); // 글 없는 상자는 고를 것이 없다
    expect(readTabStops(listBoxes(host, "b-more"))).toEqual(["0", "-1", "-1", "-1"]);
    expect(boxes[1].getAttribute("role")).toBe("button");
    expect([...host.querySelectorAll("svg")].map((svg) => [svg.getAttribute("role"), svg.getAttribute("aria-label")])).toEqual([["group", LABEL], ["group", LABEL]]);

    await act(async () => boxes[0].focus());
    await pressKey(boxes[0], "ArrowDown");
    await pressKey(boxes[1], "ArrowRight");
    expect(document.activeElement).toBe(boxes[2]);
    expect(readTabStops(boxes)).toEqual(["-1", "-1", "0", "-1", null]); // Tab으로 나갔다 오면 읽던 상자로
    await pressKey(boxes[2], "ArrowUp");
    expect(document.activeElement).toBe(boxes[1]);
    await pressKey(boxes[1], "ArrowLeft");
    await pressKey(boxes[0], "ArrowLeft");
    expect(document.activeElement).toBe(boxes[0]);
  });

  it.each(["Enter", " "])("selects the whole text of the box with %j", async (key) => {
    const host = await renderUi(<Host />);
    const [first] = listBoxes(host);
    await act(async () => first.focus());
    const event = new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true });
    await act(async () => first.dispatchEvent(event));
    expect(event.defaultPrevented).toBe(true); // Space가 칸을 굴리지 않게
    expect(document.getSelection()?.toString().replace(/\s+/g, " ")).toBe("칭량실의 온도를 잰다");
  });

  it("leaves other keys and the rest of the document alone", async () => {
    const host = await renderUi(<Host />);
    const [first] = listBoxes(host);
    for (const init of [{ key: "a" }, { key: "Enter", ctrlKey: true }, { key: "ArrowUp" }]) {
      const event = new KeyboardEvent("keydown", { ...init, bubbles: true, cancelable: true });
      await act(async () => first.dispatchEvent(event));
      expect(event.defaultPrevented, init.key).toBe(false); // 첫 상자에서 더 올라가면 칸이 구른다
    }
    await pressKey(host.querySelector("p") as Element, "Enter");
    expect(document.getSelection()?.toString()).toBe("");
  });

  it("takes everything back when comments are no longer possible", async () => {
    const host = await renderUi(<Host />);
    await clickTestId("stop");
    expect(host.querySelector("[tabindex], [role], [aria-label]")).toBeNull();
    await pressKey(listBoxes(host)[0], "Enter");
    expect(document.getSelection()?.toString()).toBe("");
  });

  it("marks the box that is picked, not the other one with the same text", async () => {
    const host = await renderUi(<Host />);
    const readMarked = () => listBoxes(host).map((box) => box.hasAttribute("data-review-picked"));
    await clickTestId("pick");
    expect(readMarked()).toEqual([false, true, false, false, false]);
    await clickTestId("pick");
    expect(readMarked()).toEqual([false, false, true, false, false]);
    await clickTestId("pick");
    expect(readMarked()).toEqual([false, false, false, false, false]);
  });
});
