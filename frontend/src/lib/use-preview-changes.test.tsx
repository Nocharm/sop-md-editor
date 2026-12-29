// 미리보기의 바뀐 곳 — 보고 있으면 표시를 얹고, 다른 칸을 보고 있으면 세어 두었다가 돌아왔을 때 얹는지. 처음 연 글과 저장이 단 표지는 바뀐 것이 아니다.
import { act, useState } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { clickTestId, findTestId, installDomHarness, readTestId } from "@/test-utils/dom-harness";

import { joinLines } from "./change-marks";
import { usePreviewChanges } from "./use-preview-changes";

installDomHarness();

const P = (text: string, line: number, id = `b-${line}`) => `<p data-line="${line}" data-block-id="${id}">${text}</p>`;
const FIRST = P("밸브를 천천히 연다.", 0) + P("배출이 끝나면 닫는다.", 2);

function Host({ html, isSeen }: { html: string; isSeen: boolean }) {
  const [pane, setPane] = useState<HTMLElement | null>(null);
  const { count, latest, turn, dismiss } = usePreviewChanges(pane, html, isSeen);
  return (
    <>
      <div ref={setPane} data-testid="pane">
        <div className="md-doc" dangerouslySetInnerHTML={{ __html: html }} />
        <div className="change-layer" />
      </div>
      <button type="button" data-testid="unseen" onClick={dismiss}>
        {`${count} changed, latest ${latest?.index ?? "none"}, turn ${turn}`}
      </button>
    </>
  );
}

let root: Root;
const show = (html: string, isSeen = true) => act(async () => root.render(<Host html={html} isSeen={isSeen} />));
const readMarks = () => [...findTestId("pane").querySelectorAll(".change-layer > *")].map(({ className, textContent }) => className + (textContent ? `:${textContent}` : ""));

beforeEach(async () => {
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockReturnValue(new DOMRect(40, 100, 300, 24));
  Range.prototype.getClientRects = () => [new DOMRect(60, 100, 50, 16)] as unknown as DOMRectList; // jsdom에는 배치가 없다
  root = createRoot(document.body.appendChild(document.createElement("div")));
  await show(FIRST);
});

afterEach(() => {
  act(() => root.unmount());
  vi.restoreAllMocks();
});

describe("usePreviewChanges", () => {
  it("marks nothing in the preview that was opened", () => {
    expect([readMarks(), readTestId("unseen")]).toEqual([[], "0 changed, latest none, turn 0"]);
  });

  it("marks new words, and the words that were taken out", async () => {
    await show(P("밸브를 빨리 연다.", 0) + P("배출이 끝나면 닫는다.", 2));
    expect(readMarks()).toEqual(["change-bar", "change-ink"]);
    await show(P("밸브를 연다.", 0) + P("배출이 끝나면 닫는다.", 2));
    expect(readMarks()).toEqual(["change-bar", "change-gone:빨리"]);
    await show(P("밸브를 연다.", 0));
    expect(readMarks()).toEqual(["change-gone:배출이 끝나면 닫는다."]);
  });

  it("keeps the marks when a save only gave the blocks their ids", async () => {
    await show(P("밸브를 빨리 연다.", 0) + P("배출이 끝나면 닫는다.", 2));
    await show(P("밸브를 빨리 연다.", 0, "b-new") + P("배출이 끝나면 닫는다.", 2));
    expect(readMarks()).toEqual(["change-bar", "change-ink"]);
  });

  it("takes a mark away once it has faded", async () => {
    await show(P("밸브를 빨리 연다.", 0) + P("배출이 끝나면 닫는다.", 2));
    const ink = findTestId("pane").querySelector(".change-ink");
    ink?.dispatchEvent(Object.assign(new Event("animationend", { bubbles: true }), { animationName: "change-leave" }));
    expect(readMarks()).toEqual(["change-bar"]);
  });

  it("counts the paragraphs changed while another pane was in front, and marks them on the way back", async () => {
    await show(FIRST, false);
    await show(P("밸브를 빨리 연다.", 0) + P("배출이 끝나면 닫는다.", 2), false);
    const next = P("밸브를 빨리 연다.", 0) + P("배출이 모두 끝나면 닫는다.", 2);
    await show(next, false);
    expect([readTestId("unseen"), readMarks()]).toEqual(["2 changed, latest 1, turn 2", []]);
    await show(next);
    expect([readTestId("unseen"), readMarks()]).toEqual(["0 changed, latest none, turn 2", ["change-bar", "change-ink", "change-bar", "change-ink"]]);
  });

  it("counts nothing once the edit is undone", async () => {
    await show(FIRST, false);
    await show(P("밸브를 빨리 연다.", 0) + P("배출이 끝나면 닫는다.", 2), false);
    await clickTestId("unseen");
    expect(readTestId("unseen")).toBe("1 changed, latest none, turn 1");
    await show(FIRST, false);
    expect(readTestId("unseen")).toBe("0 changed, latest none, turn 2");
  });

  it("does not count a paragraph whose link was only renumbered", async () => {
    const link = (number: string) => P(`<a href="#b-2" data-ref="b-2">${number}</a> 참조`, 0) + P("닫는다.", 2);
    await show(link("5.1"));
    await show(link("5.2"), false);
    expect(readTestId("unseen")).toBe("0 changed, latest none, turn 0");
  });
});

describe("joinLines", () => {
  it("makes one box of a line, and keeps lines and cells apart", () => {
    const boxes = [new DOMRect(10, 0, 40, 16), new DOMRect(50, 1, 20, 14), new DOMRect(10, 24, 30, 16), new DOMRect(200, 24, 30, 16)];
    expect(joinLines(boxes).map(({ left, top, width }) => [left, top, width])).toEqual([[10, 0, 60], [10, 24, 30], [200, 24, 30]]);
  });
});
