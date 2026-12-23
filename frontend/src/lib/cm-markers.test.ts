// 블록 표지 보기 단위 시험 — {#b-…}만 흐리게 칠하고 한 덩어리로 건너뛰며, 줄 끝 표지 뒤에 친 글은 표지 앞으로 옮겨 표지가 블록 끝에 남는다.
import { markdown } from "@codemirror/lang-markdown";
import { EditorSelection, EditorState, Text, type RangeSet, type RangeValue } from "@codemirror/state";
import { EditorView, runScopeHandlers } from "@codemirror/view";
import { afterEach, beforeAll, describe, expect, it } from "vitest";

import { editorSetup } from "./cm-history";
import { blockMarkerExtension } from "./cm-markers";
import { serverEditAnnotation } from "./editor-sync";
import { placeChange } from "./marker-model";

function readRanges(set: RangeSet<RangeValue>): [number, number][] {
  const found: [number, number][] = [];
  for (let cursor = set.iter(); cursor.value; cursor.next()) found.push([cursor.from, cursor.to]);
  return found;
}

afterEach(() => {
  document.body.replaceChildren();
});

describe("blockMarkerExtension", () => {
  it("hides block markers only and makes each one atomic", () => {
    const doc = "# 제목 {#b-aaaa}\n\n본문 {#b-bbbb1234}\n\n{#b-ABCD} {#b-toolongtoolong} {#x-aaaa}\n";
    const parent = document.createElement("div");
    document.body.append(parent);
    const view = new EditorView({ parent, state: EditorState.create({ doc, extensions: [blockMarkerExtension()] }) });

    const lines = [...view.contentDOM.querySelectorAll(".cm-line")].map((node) => node.textContent);
    expect(lines).toEqual(["# 제목 ", "", "본문 ", "", "{#b-ABCD} {#b-toolongtoolong} {#x-aaaa}", ""]); // 표지가 아닌 글은 사람이 봐야 고친다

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

describe("typing after a block-end marker", () => {
  const line = "가 {#b-aaaa}";

  function typeAtEnd(doc: string, text: string, spec: { userEvent?: string; isServerEdit?: boolean } = {}): EditorState {
    const state = EditorState.create({ doc, extensions: [blockMarkerExtension()] });
    const at = doc.indexOf("\n") === -1 ? doc.length : doc.indexOf("\n");
    return state.update({
      changes: { from: at, insert: text },
      selection: { anchor: at + text.length },
      userEvent: spec.userEvent ?? "input.type",
      annotations: spec.isServerEdit ? serverEditAnnotation.of(true) : [],
    }).state;
  }

  it("puts typed text in front of the marker and the cursor after the text", () => {
    const next = typeAtEnd(line, "x");
    expect(next.doc.toString()).toBe("가x {#b-aaaa}");
    expect(next.selection.main.head).toBe(2);
  });

  it("keeps the cursor where the typing put it inside the moved text (closeBrackets puts it between the pair)", () => {
    const state = EditorState.create({ doc: line, extensions: [blockMarkerExtension()] });
    const next = state.update({ changes: { from: line.length, insert: "()" }, selection: { anchor: line.length + 1 }, userEvent: "input.type" }).state;
    expect(next.doc.toString()).toBe("가() {#b-aaaa}");
    expect(next.selection.main.head).toBe(2);
  });

  it("moves a one-line paste the same way", () => {
    expect(typeAtEnd(line + "  ", "붙임", { userEvent: "input.paste" }).doc.toString()).toBe("가붙임 {#b-aaaa}  ");
  });

  it("keeps Enter at the line end after the marker", () => {
    expect(typeAtEnd(line, "\n", { userEvent: "input" }).doc.toString()).toBe("가 {#b-aaaa}\n");
  });

  it("does not move a server edit", () => {
    expect(typeAtEnd(line, "x", { isServerEdit: true }).doc.toString()).toBe("가 {#b-aaaa}x");
  });

  it("leaves typing at the end of a line without a marker", () => {
    expect(typeAtEnd("가 나", "x").doc.toString()).toBe("가 나x");
  });

  // 전에는 그 줄에 그대로 두었다 — 표지 줄에 글이 섞이면 저장이 그 글을 표지의 주인으로 읽어 표가 짝과 표시를 잃는다
  it("puts typed text above a marker-only line, which belongs to the table or fence below", () => {
    const next = typeAtEnd("{#b-aaaa}\n| a |", "x");
    expect(next.doc.toString()).toBe("x\n{#b-aaaa}\n| a |");
    expect(next.selection.main.head).toBe(1);
  });

  it("leaves spaces typed on a marker-only line", () => {
    expect(typeAtEnd("{#b-aaaa}\n| a |", " ").doc.toString()).toBe("{#b-aaaa} \n| a |");
  });

  it("leaves IME composition where the browser put it", () => {
    expect(typeAtEnd(line, "ㄱ", { userEvent: "input.type.compose" }).doc.toString()).toBe("가 {#b-aaaa}ㄱ");
  });

  it("moves the cursor in front of the marker when an IME is about to compose", () => {
    const parent = document.createElement("div");
    document.body.append(parent);
    const view = new EditorView({
      parent,
      state: EditorState.create({ doc: line + "\n", selection: { anchor: line.length }, extensions: [blockMarkerExtension()] }),
    });
    view.contentDOM.dispatchEvent(new KeyboardEvent("keydown", { key: "a", keyCode: 65, bubbles: true }));
    expect(view.state.selection.main.head).toBe(line.length);
    view.contentDOM.dispatchEvent(new KeyboardEvent("keydown", { key: "Process", keyCode: 229, bubbles: true }));
    expect(view.state.selection.main.head).toBe(1);
    view.destroy();
  });
});

// 표시가 없는 표지도 글 곁에 둔다 — 두 언어의 짝과 의견의 닻이 표지의 id에 걸려, 문단 끝의 Enter나 Backspace 한 번에 id가 다음 문단으로 넘어가거나 새로 뽑히면 짝이 끊긴다
describe("a plain marker stays beside its text", () => {
  beforeAll(() => {
    Range.prototype.getClientRects = () => [] as unknown as DOMRectList; // jsdom에는 글자 자리가 없다
    Range.prototype.getBoundingClientRect = () => new DOMRect();
  });

  function pressAt(doc: string, at: number, key: "Enter" | "Backspace" | "Delete", times = 1): string {
    const parent = document.createElement("div");
    document.body.append(parent);
    const view = new EditorView({ parent, state: EditorState.create({ doc, selection: { anchor: at }, extensions: [editorSetup, markdown(), blockMarkerExtension()] }) });
    const keyCode = { Enter: 13, Backspace: 8, Delete: 46 }[key];
    for (let turn = 0; turn < times; turn += 1) runScopeHandlers(view, new KeyboardEvent("keydown", { key, keyCode, bubbles: true, cancelable: true }), "editor");
    const { main } = view.state.selection;
    const text = view.state.doc.toString();
    view.destroy();
    return text.slice(0, main.head) + "‸" + text.slice(main.head);
  }

  it.each([
    ["Enter at the end of the text goes behind the marker", "가 나 {#b-aaaa}\n", "가 나".length, "Enter", "가 나 {#b-aaaa}\n‸\n"],
    ["Backspace behind the marker deletes the text", "가 나 {#b-aaaa}\n", "가 나 {#b-aaaa}".length, "Backspace", "가 ‸ {#b-aaaa}\n"],
    ["Delete at the end of the text joins the next line", "가 {#b-aaaa}\n나 {#b-bbbb}\n", 1, "Delete", "가 {#b-aaaa}‸나 {#b-bbbb}\n"],
    ["Backspace at a table takes the blank line above", "가 {#b-aaaa}\n\n{#b-tttt}\n| a |\n", "가 {#b-aaaa}\n\n{#b-tttt}\n".length, "Backspace", "가 {#b-aaaa}\n{#b-tttt}\n‸| a |\n"],
  ] as const)("%s", (_, doc, at, key, expected) => {
    expect(pressAt(doc, at, key)).toBe(expected);
  });

  it("deletes a plain marker that a person selects", () => {
    const doc = "가 {#b-aaaa}\n";
    const state = EditorState.create({ doc, extensions: [blockMarkerExtension()] });
    expect(state.update({ changes: { from: 1, to: doc.length - 1 }, userEvent: "delete.selection" }).state.doc.toString()).toBe("가\n");
  });

  // 저장이 바꾸게 두면 위에 붙인 사본이 짝을 가져가고, 서버의 고침은 되돌리기 기록 밖이라 붙인 것을 되돌려도 표지가 남는다
  it("gives a pasted copy its own id and leaves the original's alone, wherever it lands", () => {
    const doc = "가 나 {#b-aaaa}\n";
    const state = EditorState.create({ doc, extensions: [blockMarkerExtension()] });
    const next = state.update({ changes: { from: 0, insert: doc }, selection: { anchor: doc.length }, userEvent: "input.paste" }).state;
    const [pasted, original] = next.doc.toString().split("\n");
    expect(original).toBe("가 나 {#b-aaaa}");
    expect(pasted).toMatch(/^가 나 \{#b-[a-z0-9]{4}\}$/);
    expect(pasted).not.toBe(original);
    expect(next.selection.main.head).toBe(doc.length);
  });

  it("keeps the id of a block pasted over itself or back after a cut", () => {
    const doc = "가 {#b-aaaa}\n나 {#b-bbbb}\n";
    const state = EditorState.create({ doc, extensions: [blockMarkerExtension()] });
    const paste = (from: number, to: number, insert: string) => state.update({ changes: { from, to, insert }, userEvent: "input.paste" }).state.doc.toString();
    expect(paste(0, "가 {#b-aaaa}".length, "다 {#b-aaaa}")).toBe("다 {#b-aaaa}\n나 {#b-bbbb}\n");
    expect(paste(doc.length, doc.length, "라 {#b-cccc}\n")).toBe(doc + "라 {#b-cccc}\n");
  });

  it("keeps every marker when two cursors type at two line ends", () => {
    const doc = "가 {#b-aaaa}\n나 {#b-bbbb}";
    const ends = [doc.indexOf("\n"), doc.length];
    const state = EditorState.create({ doc, selection: EditorSelection.create(ends.map((at) => EditorSelection.cursor(at))), extensions: [EditorState.allowMultipleSelections.of(true), blockMarkerExtension()] });
    const next = state.update({ ...state.changeByRange(({ from }) => ({ changes: { from, insert: "x" }, range: EditorSelection.cursor(from + 1) })), userEvent: "input.type" }).state;
    expect(next.doc.toString()).toBe("가x {#b-aaaa}\n나x {#b-bbbb}");
    expect(next.selection.ranges.map(({ head }) => head)).toEqual([2, "가x {#b-aaaa}\n나x".length]);
  });

  it("gives each of many pasted copies an id nobody else has", () => {
    const doc = Array.from({ length: 300 }, (_, number) => `문단 {#b-${String(number).padStart(4, "0")}}\n`).join("\n");
    const state = EditorState.create({ doc, extensions: [blockMarkerExtension()] });
    const next = state.update({ changes: { from: doc.length, insert: "\n" + doc }, userEvent: "input.paste" }).state.doc.toString();
    expect(next.startsWith(doc)).toBe(true);
    expect(new Set(next.match(/\{#b-\w+\}/g)).size).toBe(600);
  });

  it("reads a line with a long run of spaces in linear time", () => {
    const gap = " ".repeat(60_000);
    const doc = Text.of([`a${gap}b {#b-aaaa .ai-draft}${gap}`, `a {#b-bbbb}${gap}x`]);
    const started = performance.now();
    placeChange(doc, { from: doc.line(1).to, to: doc.line(1).to, text: "x" });
    placeChange(doc, { from: doc.line(2).to, to: doc.line(2).to, text: "x" });
    expect(performance.now() - started).toBeLessThan(500); // 앞 공백까지 정규식에 넣었을 때는 몇 초였다
  });
});
