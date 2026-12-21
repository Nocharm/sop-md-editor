// 블록 표지 보기 단위 시험 — {#b-…}만 흐리게 칠하고, 그 자리를 커서가 한 덩어리로 건너뛴다.
import { EditorState, type RangeSet, type RangeValue } from "@codemirror/state";
import { EditorView } from "@codemirror/view";
import { afterEach, describe, expect, it } from "vitest";

import { blockMarkerExtension } from "./cm-markers";

function readRanges(set: RangeSet<RangeValue>): [number, number][] {
  const found: [number, number][] = [];
  for (let cursor = set.iter(); cursor.value; cursor.next()) found.push([cursor.from, cursor.to]);
  return found;
}

afterEach(() => {
  document.body.replaceChildren();
});

describe("blockMarkerExtension", () => {
  it("marks block markers only and makes each one atomic", () => {
    const doc = "# 제목 {#b-aaaa}\n\n본문 {#b-bbbb1234}\n\n{#b-ABCD} {#b-toolongtoolong} {#x-aaaa}\n";
    const parent = document.createElement("div");
    document.body.append(parent);
    const view = new EditorView({ parent, state: EditorState.create({ doc, extensions: [blockMarkerExtension()] }) });

    const marked = [...view.contentDOM.querySelectorAll(".cm-block-marker")].map((node) => node.textContent);
    expect(marked).toEqual(["{#b-aaaa}", "{#b-bbbb1234}"]);

    const first = doc.indexOf("{#b-aaaa}");
    const second = doc.indexOf("{#b-bbbb1234}");
    const atomic = view.state.facet(EditorView.atomicRanges).flatMap((source) => readRanges(source(view)));
    expect(atomic).toEqual([
      [first, first + "{#b-aaaa}".length],
      [second, second + "{#b-bbbb1234}".length],
    ]);
    view.destroy();
  });
});
