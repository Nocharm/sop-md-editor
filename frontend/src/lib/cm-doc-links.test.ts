// 원문의 문서 안 링크 시험 — 이름표만 보이고 대괄호와 주소는 숨어 한 덩어리이며, 지우기는 보이는 글자에 닿고 반쪽만 남지 않는다. 고른 글을 감싸 넣기 · Ctrl+누름 · 갈 곳이 없는 링크의 색도.
import { markdown } from "@codemirror/lang-markdown";
import { EditorState, type RangeSet, type RangeValue } from "@codemirror/state";
import { EditorView, runScopeHandlers } from "@codemirror/view";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import type { LinkTarget } from "./api-preview";
import { docLinkExtension, insertDocLink, setLinkPlaces } from "./cm-doc-links";
import { editorSetup } from "./cm-history";
import { blockMarkerExtension } from "./cm-markers";
import { serverEditAnnotation } from "./editor-sync";

beforeAll(() => {
  Range.prototype.getClientRects = () => [] as unknown as DOMRectList; // jsdom에는 글자 자리가 없다
  Range.prototype.getBoundingClientRect = () => new DOMRect();
});

let view: EditorView | null = null;

afterEach(() => {
  view?.destroy();
  view = null;
  document.body.replaceChildren();
});

/** 글의 "|"가 커서 — 둘이면 그 사이를 고른다 */
function open(marked: string, onFollow?: (blockId: string) => void): EditorView {
  const [first, second] = [marked.indexOf("|"), marked.lastIndexOf("|")];
  return mount(marked.replaceAll("|", ""), first === -1 ? undefined : { anchor: first, head: second === first ? first : second - 1 }, onFollow);
}

function mount(doc: string, selection?: { anchor: number; head: number }, onFollow: (blockId: string) => void = () => undefined): EditorView {
  const parent = document.body.appendChild(document.createElement("div"));
  view = new EditorView({
    parent,
    state: EditorState.create({
      doc,
      selection,
      extensions: [
        editorSetup,
        markdown(),
        blockMarkerExtension(),
        docLinkExtension({ describe: ({ ids }, id) => ({ title: `to ${id}`, isMissing: ids !== null && !ids.has(id) }), onFollow: (_view, id) => onFollow(id) }),
      ],
    }),
  });
  return view;
}

function readMarked(editor: EditorView): string {
  const { head } = editor.state.selection.main;
  const text = editor.state.doc.toString();
  return `${text.slice(0, head)}|${text.slice(head)}`;
}

function press(editor: EditorView, key: string, extra: KeyboardEventInit = {}) {
  const keyCode = { Backspace: 8, Delete: 46 }[key];
  runScopeHandlers(editor, new KeyboardEvent("keydown", { key, keyCode, bubbles: true, cancelable: true, ...extra }), "editor");
}

function readRanges(set: RangeSet<RangeValue>): [number, number][] {
  const found: [number, number][] = [];
  for (let cursor = set.iter(); cursor.value; cursor.next()) found.push([cursor.from, cursor.to]);
  return found;
}

const readShown = (editor: EditorView) => [...editor.contentDOM.querySelectorAll(".cm-line")].map((line) => line.textContent);

describe("what is shown", () => {
  it("shows the label alone, as one atomic piece with the brackets and the address around it", () => {
    const doc = "앞 [5.3.2 **세척**](#b-wash) 뒤 {#b-p001}";
    const editor = open(doc);
    expect(readShown(editor)).toEqual(["앞 5.3.2 **세척** 뒤 "]);
    const label = [...editor.contentDOM.querySelectorAll<HTMLElement>(".cm-doc-link")];
    expect(label.map(({ textContent }) => textContent).join("")).toBe("5.3.2 **세척**");
    expect(label[0].title).toBe("to b-wash");
    const [open_, close] = [doc.indexOf("["), doc.indexOf("](")];
    const atomic = editor.state.facet(EditorView.atomicRanges).flatMap((source) => readRanges(source(editor)));
    expect(atomic).toContainEqual([open_, open_ + 1]);
    expect(atomic).toContainEqual([close, doc.indexOf(" 뒤")]);
  });

  it("leaves other links, code, and a link without a label as they are written", () => {
    const lines = ["[밖](https://a.example) `[5](#b-wash)` [](#b-wash) [5](#5.3.2) ![그림](asset:a-abcd1234)", "", "```mermaid", "[5](#b-wash)", "```"];
    const editor = open(lines.join("\n"));
    expect(readShown(editor)).toEqual(lines);
    expect(editor.contentDOM.querySelector(".cm-doc-link")).toBeNull();
  });

  it("works in a heading, a list and a table row", () => {
    expect(readShown(mount("## [1](#b-wash) 다음\n\n- [2](#b-wash)\n\n| [3](#b-wash) | 값 |\n|---|---|"))).toEqual(["## 1 다음", "", "- 2", "", "| 3 | 값 |", "|---|---|"]);
  });

  it("paints a link that leads nowhere once it is known which places there are", () => {
    const editor = open("[1](#b-wash) [2](#b-gone)");
    const readMissing = () => [...editor.contentDOM.querySelectorAll(".cm-doc-link-missing")].map(({ textContent }) => textContent);
    expect(readMissing()).toEqual([]);
    editor.dispatch({ effects: setLinkPlaces.of({ targets: [], ids: new Set(["b-wash"]) }) });
    expect(readMissing()).toEqual(["2"]);
    editor.dispatch({ effects: setLinkPlaces.of({ targets: [], ids: new Set(["b-wash", "b-gone"]) }) });
    expect(readMissing()).toEqual([]);
  });
});

describe("deleting beside what is hidden", () => {
  it.each([
    ["the last letter of the label", "[세척 단게](#b-wash)| 뒤", "Backspace", "[세척 단|](#b-wash) 뒤"],
    ["the first letter of the label", "앞 |[세척](#b-wash)", "Delete", "앞 [|척](#b-wash)"],
    ["the letter in front of the link", "앞 [|세척](#b-wash)", "Backspace", "앞|[세척](#b-wash)"],
    ["the letter after the link", "[세척|](#b-wash) 뒤", "Delete", "[세척](#b-wash)|뒤"],
    ["a number as a whole — the save would bring it back", "앞 [5.3.2](#b-wash)|에 따라", "Backspace", "앞 |에 따라"],
    ["a number as a whole from the front", "앞 |[5.3.2](#b-wash)에 따라", "Delete", "앞 |에 따라"],
    ["the link with the last letter it had", "앞 [표](#b-wash)|", "Backspace", "앞 |"],
    ["the label from behind the marker of the paragraph", "[세척](#b-wash) {#b-p001}|", "Backspace", "[세|](#b-wash) {#b-p001}"],
    ["a number from behind the marker of the paragraph", "앞 [5.3.2](#b-wash) {#b-p001}|", "Backspace", "앞 | {#b-p001}"],
    ["inside the label as anywhere", "[세척| 단계](#b-wash)", "Backspace", "[세| 단계](#b-wash)"],
  ])("takes %s", (_name, before, key, after) => {
    const editor = open(before);
    press(editor, key);
    expect(readMarked(editor)).toBe(after);
  });

  it("does nothing where the source cannot be edited", () => {
    const editor = open("[5.3.2](#b-wash)|");
    editor.dispatch({ effects: [] });
    const locked = EditorState.create({ doc: editor.state.doc, selection: editor.state.selection, extensions: [EditorState.readOnly.of(true), markdown(), docLinkExtension({ describe: () => ({ title: "", isMissing: false }), onFollow: () => undefined })] });
    editor.setState(locked);
    press(editor, "Backspace");
    expect(readMarked(editor)).toBe("[5.3.2](#b-wash)|");
  });
});

describe("deleting a part that holds half of a link", () => {
  it.each([
    ["from the middle of the label to behind the link", "가 [세|척](#b-wash) 뒤| 끝", "", "가 세| 끝"],
    ["from before the link into the label", "가| 나 [세|척](#b-wash) 끝", "", "가|척 끝"],
    ["the whole label", "가 [|세척|](#b-wash) 끝", "", "가 | 끝"],
    ["the whole link", "가 |[세척](#b-wash)| 끝", "", "가 | 끝"],
    ["from one link into another", "[가|나](#b-wash) 와 [다|라](#b-dries)", "", "가|라"],
    ["half of it, writing something else", "가 [세|척](#b-wash) 뒤| 끝", "탁", "가 세탁| 끝"],
    ["the label, writing another one", "가 [|세척|](#b-wash) 끝", "헹굼", "가 [헹굼|](#b-wash) 끝"],
  ])("%s", (_name, before, insert, after) => {
    const editor = open(before);
    const { from, to } = editor.state.selection.main;
    editor.dispatch({ changes: { from, to, insert }, selection: { anchor: from + insert.length }, userEvent: insert ? "input.type" : "delete.selection" });
    expect(readMarked(editor)).toBe(after);
  });

  it("leaves what the server or an input method changes", () => {
    const doc = "[세척](#b-wash)";
    const byServer = open(doc);
    byServer.dispatch({ changes: { from: 0, to: 2 }, annotations: serverEditAnnotation.of(true), userEvent: "input" });
    expect(byServer.state.doc.toString()).toBe("척](#b-wash)");
    byServer.destroy();
    const composing = open(doc);
    composing.dispatch({ changes: { from: 0, to: 2, insert: "ㅅ" }, userEvent: "input.type.compose" });
    expect(composing.state.doc.toString()).toBe("ㅅ척](#b-wash)");
  });
});

describe("insertDocLink", () => {
  const WASH: LinkTarget = { id: "b-wash", kind: "step", label: "5.3.2", text: "세척액 순환", line: 0 };
  const TABLE: LinkTarget = { id: "b-tabl", kind: "table", label: "", text: "표 1. 조건", line: 0 };
  const t = (key: string) => key;

  it.each([
    ["the number at the cursor", "가 |나", WASH, "가 [5.3.2](#b-wash)|나"],
    ["the text of a place without a number", "가 |나", TABLE, "가 [표 1. 조건](#b-tabl)|나"],
    ["the picked text as the label", "가 |세척 단계|를 본다", WASH, "가 [세척 단계](#b-wash)|를 본다"],
    ["behind a picked text that cannot be a label", "가 |[밖](https://a.example)| 나", WASH, "가 [밖](https://a.example)[5.3.2](#b-wash)| 나"],
    ["another place for the link the cursor is in", "가 [5.|1](#b-dries) 나", WASH, "가 [5.3.2](#b-wash)| 나"],
    ["another place, keeping the words of a person", "가 [건조 |단계|](#b-dries) 나", WASH, "가 [건조 단계](#b-wash)| 나"],
    ["beside a link, not into it", "[5.1](#b-dries)|", WASH, "[5.1](#b-dries)[5.3.2](#b-wash)|"],
    ["in front of the marker of the paragraph", "가 {#b-p001}|", WASH, "가[5.3.2](#b-wash)| {#b-p001}"],
  ])("puts %s", (_name, before, target, after) => {
    const editor = open(before);
    expect(insertDocLink(editor, target, t)).toBe(true);
    expect(readMarked(editor)).toBe(after);
  });

  it("is one step to undo", () => {
    const editor = open("가 |세척| 나");
    insertDocLink(editor, WASH, t);
    runScopeHandlers(editor, new KeyboardEvent("keydown", { key: "z", keyCode: 90, ctrlKey: true, bubbles: true, cancelable: true }), "editor");
    expect(editor.state.doc.toString()).toBe("가 세척 나");
  });
});

describe("following a link in the source", () => {
  function click(editor: EditorView, extra: MouseEventInit): boolean {
    const event = new MouseEvent("mousedown", { bubbles: true, cancelable: true, button: 0, ...extra });
    editor.contentDOM.querySelector(".cm-doc-link")?.dispatchEvent(event);
    return event.defaultPrevented;
  }

  it("goes there with Ctrl or Cmd held down, and only then", () => {
    const onFollow = vi.fn();
    const editor = open("앞 [5.3.2](#b-wash) 뒤", onFollow);
    expect(click(editor, { ctrlKey: true })).toBe(true);
    expect(click(editor, { metaKey: true })).toBe(true);
    expect(onFollow.mock.calls).toEqual([["b-wash"], ["b-wash"]]);
    expect(editor.state.selection.ranges).toHaveLength(1); // 커서가 하나 더 생기지 않는다
    click(editor, {});
    click(editor, { ctrlKey: true, button: 2 });
    expect(onFollow).toHaveBeenCalledTimes(2);
  });
});
