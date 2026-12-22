// 고른 글 읽기 시험 — 블록 안의 글이면 닻과 도구 자리(굴린 만큼 내용 안의 자리로), 블록 밖이면 null.
import { afterEach, describe, expect, it, vi } from "vitest";

import { readPickedText } from "./picked-text";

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

  it("gives nothing for text outside a block with a marker, or for spaces only", () => {
    const { pane, block, outside } = mountPane();
    expect(readPickedText(pane, selectText(outside, 0, 2), TOOLBAR)).toBeNull();
    expect(readPickedText(pane, selectText(block, 3, 4), TOOLBAR)).toBeNull();
  });
});
