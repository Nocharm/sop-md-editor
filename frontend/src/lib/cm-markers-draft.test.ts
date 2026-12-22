// 초안 표시가 든 표지 `{#b-… .ai-draft}`(D73)도 한 덩어리(원자 범위)에 경고 색 클래스가 붙고, 다른 클래스가 든 표지는 흐리지 않으며, 줄 끝 뒤에 친 글은 표지 앞으로 간다.
import { EditorState } from "@codemirror/state";
import { EditorView } from "@codemirror/view";
import { describe, expect, it } from "vitest";

import { blockMarkerExtension } from "./cm-markers";
import { sanitizePreviewHtml } from "./preview-html";

describe("draft markers", () => {
  it("marks a draft marker as one piece with its own class", () => {
    const parent = document.createElement("div");
    document.body.append(parent);
    const view = new EditorView({ parent, state: EditorState.create({ doc: "Weigh. {#b-aaaa .ai-draft}\n\n본문 {#b-bbbb}\n\n{#b-cccc .other}\n", extensions: [blockMarkerExtension()] }) });
    expect([...view.contentDOM.querySelectorAll(".cm-block-marker")].map((node) => node.textContent)).toEqual(["{#b-aaaa .ai-draft}", "{#b-bbbb}"]);
    expect([...view.contentDOM.querySelectorAll(".cm-block-marker-draft")].map((node) => node.textContent)).toEqual(["{#b-aaaa .ai-draft}"]);
    view.destroy();
  });

  it("puts typed text in front of a draft marker", () => {
    const doc = "Weigh. {#b-aaaa .ai-draft}";
    const state = EditorState.create({ doc, extensions: [blockMarkerExtension()] });
    const next = state.update({ changes: { from: doc.length, insert: "x" }, selection: { anchor: doc.length + 1 }, userEvent: "input.type" }).state;
    expect(next.doc.toString()).toBe("Weigh.x {#b-aaaa .ai-draft}");
  });

  it("keeps the draft attribute through the sanitizer", () => {
    expect(sanitizePreviewHtml('<p data-line="0" data-block-id="b-aaaa" data-ai-draft="true">x</p>')).toContain('data-ai-draft="true"');
  });
});
