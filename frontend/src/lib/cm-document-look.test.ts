// 원문의 모습 시험 — 줄마다의 들여쓰기 · 제목 · 고정폭 · 숨긴 표지 줄, 번호와 안내의 자리(친 글을 따라간다).
import { EditorSelection, EditorState, Text } from "@codemirror/state";
import { EditorView } from "@codemirror/view";
import { afterEach, describe, expect, it } from "vitest";

import { documentLookExtension, readLooks, setDocumentMarks } from "./cm-document-look";
import { blockMarkerExtension } from "./cm-markers";

let view: EditorView | null = null;

afterEach(() => {
  view?.destroy();
  view = null;
});

function mount(doc: string, anchor = 0): EditorView {
  view = new EditorView({ parent: document.body, state: EditorState.create({ doc, selection: { anchor }, extensions: [documentLookExtension(), blockMarkerExtension()] }) });
  return view;
}

function readLook(...lines: string[]): string[] {
  return readLooks(Text.of(lines)).map(({ kind, level, depth }) => `${kind}${level || ""}:${depth}`);
}

const readTexts = (selector: string) => [...(view?.contentDOM.querySelectorAll(selector) ?? [])].map((node) => node.textContent);

describe("readLooks", () => {
  it("steps headings and their contents in like the preview does", () => {
    expect(readLook("머리말", "# 목적", "글", "## 준비", "글", "### 점검", "글", "#### 개봉", "글")).toEqual([
      "text:0", "heading1:0", "text:1", "heading2:0", "text:1", "heading3:1", "text:2", "heading4:2", "text:3",
    ]);
    expect(readLook("###### 여섯", "글")).toEqual(["heading6:4", "text:5"]);
  });

  it("keeps the front matter flat and does not take its lines for headings", () => {
    expect(readLook("---", 'title: "x"', "# not a heading", "---", "# 목적")).toEqual(["text:0", "text:0", "text:0", "text:0", "heading1:0"]);
  });

  it("sets tables and fences in the fixed width face and hides the marker line above them", () => {
    expect(readLook("# 가", "{#b-aaaa}", "| a | b |", "| - | - |", "", "{#b-bbbb}", "```mermaid", "# not a heading", "{#b-cccc}", "```", "글")).toEqual([
      "heading1:0", "hidden:1", "mono:1", "mono:1", "text:1", "hidden:1", "mono:1", "mono:1", "mono:1", "mono:1", "text:1",
    ]);
  });

  it("leaves a marker line with a draft mark, or with nothing under it, in sight", () => {
    expect(readLook("{#b-aaaa .ai-draft}", "| a |")).toEqual(["text:0", "mono:0"]);
    expect(readLook("{#b-aaaa}", "", "글")).toEqual(["text:0", "text:0", "text:0"]);
  });
});

describe("documentLookExtension", () => {
  it("steps over a hidden marker line in one key", () => {
    const doc = "글\n{#b-aaaa}\n| a |";
    const mounted = mount(doc, 1);
    expect(mounted.contentDOM.textContent).not.toContain("{#b-");
    expect(mounted.moveByChar(EditorSelection.cursor(1), true).head).toBe(doc.indexOf("| a |"));
    expect(mounted.moveByChar(EditorSelection.cursor(doc.indexOf("| a |")), false).head).toBe(1);
  });

  it("shows marker-shaped text inside a fence, because it is code", () => {
    mount("```\n{#b-aaaa}\n```\n글 {#b-bbbb}");
    expect(readTexts(".cm-line")).toEqual(["```", "{#b-aaaa}", "```", "글 "]);
  });

  it("puts the numbers in front of headings and steps, and the guide in the empty line of an empty chapter", () => {
    const doc = "# 목적\n\n# 절차\n\n1. 칭량한다\n   1. 닫는다";
    const mounted = mount(doc);
    const at = (text: string) => doc.lastIndexOf("\n", doc.indexOf(text)) + 1;
    mounted.dispatch({
      effects: setDocumentMarks.of({
        numbers: [
          { pos: 0, label: "1", kind: "heading" },
          { pos: at("절차"), label: "2", kind: "heading" },
          { pos: at("칭량"), label: "2.1", kind: "step" },
          { pos: at("닫는다"), label: "2.1.1", kind: "step" },
        ],
        guides: [{ pos: 0, text: "목적을 쓰세요." }],
      }),
    });
    expect(readTexts(".cm-line")).toEqual(["1# 목적", "목적을 쓰세요.", "2# 절차", "", "2.11. 칭량한다", "   2.1.11. 닫는다"]);
    expect(mounted.state.doc.toString()).toBe(doc); // 보기일 뿐이다
  });

  it("clears the guide as soon as its line is written in, and puts it under a heading that has no empty line", () => {
    const mounted = mount("# 목적\n\n# 절차\n# 기록");
    const guides = [
      { pos: 0, text: "목적을 쓰세요." },
      { pos: 7, text: "순서대로 쓰세요." },
    ];
    mounted.dispatch({ effects: setDocumentMarks.of({ numbers: [], guides }) });
    expect(readTexts(".cm-line")).toEqual(["# 목적", "목적을 쓰세요.", "# 절차", "# 기록"]);
    expect(readTexts("div.cm-guide")).toEqual(["순서대로 쓰세요."]);
    mounted.dispatch({ changes: { from: 5, insert: "이" } });
    expect(readTexts(".cm-guide")).toEqual(["순서대로 쓰세요."]);
  });

  it("keeps a number beside its heading while text is typed above it", () => {
    const mounted = mount("글\n# 절차");
    mounted.dispatch({ effects: setDocumentMarks.of({ numbers: [{ pos: 2, label: "2", kind: "heading" }], guides: [] }) });
    mounted.dispatch({ changes: { from: 0, insert: "앞\n\n" } });
    expect(readTexts(".cm-line")).toEqual(["앞", "", "글", "2# 절차"]);
  });
});
