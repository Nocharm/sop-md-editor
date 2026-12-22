// 의견 칠하기 시험 — CSS Custom Highlight 등록부를 가짜로 두고, 열린 의견과 고른 것이 어느 글을 칠하는지, 낡은 미리보기는 건너뛰는지, 떠날 때 거두는지. 등록부가 없으면(jsdom · 오래된 브라우저) 고른 문단에 테두리만.
import { useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { clickTestId, installDomHarness, renderUi } from "@/test-utils/dom-harness";

import type { SelectedMark, TextMark } from "./review-model";
import { useTextHighlights } from "./use-text-highlights";

installDomHarness();

const HTML = '<p data-block-id="b-aaaa">칭량은 0.5% 이내로</p><p data-block-id="b-bbbb">저울을 닦는다</p>';
const OPEN: TextMark[] = [
  { block_id: "b-aaaa", start: 4, quote: "0.5%" },
  { block_id: "b-bbbb", start: 0, quote: "바닥을" }, // 서버는 새 원문에서 찾았는데 화면은 옛 글이다
];

class FakeHighlight extends Set<Range> {
  priority = 0;
  constructor(...ranges: Range[]) {
    super(ranges);
  }
}

let registry: Map<string, FakeHighlight>;

function readPainted(name: string): string[] {
  return [...(registry.get(name) ?? [])].map((range) => range.toString());
}

/** 단추 하나에 고를 것 하나 — 마지막은 풀기 */
const CHOICES: (SelectedMark | null)[] = [
  { block_id: "b-aaaa", start: 4, quote: "0.5%" },
  { block_id: "b-bbbb", start: 4, quote: "닦는다" },
  { block_id: "b-bbbb", start: null, quote: "켠다" },
  null,
];

function Host() {
  const [root, setRoot] = useState<HTMLDivElement | null>(null);
  const [selected, setSelected] = useState<SelectedMark | null>(null);
  const [html] = useState({ __html: HTML });
  useTextHighlights(root, HTML, OPEN, selected);
  return (
    <>
      <div ref={setRoot} dangerouslySetInnerHTML={html} />
      {CHOICES.map((choice, index) => (
        <button key={index} type="button" data-testid={`choose-${index}`} onClick={() => setSelected(choice)} />
      ))}
    </>
  );
}

function findOutlined(host: HTMLElement): (string | undefined)[] {
  return [...host.querySelectorAll<HTMLElement>("[data-review-current]")].map((block) => block.dataset.blockId);
}

describe("useTextHighlights — with the browser's highlights", () => {
  beforeEach(() => {
    registry = new Map();
    vi.stubGlobal("Highlight", FakeHighlight);
    vi.stubGlobal("CSS", { highlights: registry });
  });

  it("paints open comments and the selected one over them, without touching the document", async () => {
    const host = await renderUi(<Host />);
    expect(readPainted("review-open")).toEqual(["0.5%"]);
    expect(readPainted("review-selected")).toEqual([]);
    await clickTestId("choose-1");
    expect(readPainted("review-selected")).toEqual(["닦는다"]);
    expect(registry.get("review-selected")?.priority).toBeGreaterThan(registry.get("review-open")?.priority ?? 0);
    expect(findOutlined(host)).toEqual([]);
  });

  it("outlines the paragraph when the place in it is not known, and clears everything on leaving", async () => {
    const host = await renderUi(<Host />);
    await clickTestId("choose-2");
    expect(findOutlined(host)).toEqual(["b-bbbb"]);
    await clickTestId("choose-3");
    expect(findOutlined(host)).toEqual([]);
  });
});

describe("useTextHighlights — without them", () => {
  it("only outlines the paragraph of the selected comment", async () => {
    const host = await renderUi(<Host />);
    expect(findOutlined(host)).toEqual([]);
    await clickTestId("choose-0");
    expect(findOutlined(host)).toEqual(["b-aaaa"]);
  });
});
