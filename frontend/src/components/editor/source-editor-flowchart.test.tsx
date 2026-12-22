// 편집 화면의 흐름도 이음 시험 — 여는 길 넷(넣기 메뉴 · 커서가 흐름도 안 · /flowchart · 미리보기 두 번 누름), 그 줄만 바꾸는 적용, 목록 안, 열지 못하는 때(너무 큼 · 흐름도 아님 · 읽기 전용 · 그사이 바뀜), 검토 중에 상자를 눌러 의견을 달기와 두 번 눌러 열기를 fetch 스텁으로 본다. 그림 칸은 대역이다.
import { EditorView } from "@codemirror/view";
import { act } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { SourceView } from "@/lib/api-documents";
import type { BlockInfo } from "@/lib/api-preview";
import { MESSAGES } from "@/lib/i18n-messages";
import { changeValue, clickTestId, findTestId, hasTestId, installDomHarness, json, listCalls, readTestId, renderUi, settle, stubApi } from "@/test-utils/dom-harness";
import { readFlowCanvas } from "@/test-utils/flow-canvas-stub";
import { drawGraph, makeSampleGraph } from "@/test-utils/flow-fixtures";
import { makeOverview, makeQuietReview, makeRound, makeThread } from "@/test-utils/review-fixtures";
import { installRangeBoxes, pressOn, readBody } from "@/test-utils/review-page";

import { SourceEditor } from "./source-editor";

vi.mock("./flow-canvas", () => import("@/test-utils/flow-canvas-stub"));

installDomHarness();
beforeEach(installRangeBoxes); // CodeMirror가 커서 자리로 굴릴 때 쓴다

const PREVIEW = "POST /api/revisions/7/preview";
const SAVE = "PUT /api/revisions/7/sources/ko"; // 시험이 끝나 편집기가 내려갈 때 남은 글을 한 번 보낸다
const PARSE = "POST /api/dialect/flowcharts/parse";
const DRAW = "POST /api/dialect/flowcharts/draw";
const FORMAT = "POST /api/dialect/flowcharts/format";

const FENCE = ["```mermaid", "flowchart TD", '    n1(["시작"])', "```"];
const WRITTEN = ["```mermaid", "flowchart TD", '    n1(["처음"])', "```"].join("\n");
/** 문단 · 표지 줄을 단 흐름도(3 ~ 6줄) · 문단 */
const TEXT = ["앞 문단 {#b-aaaa}", "", "{#b-flow}", ...FENCE, "", "뒤 문단 {#b-bbbb}", ""].join("\n");
const BLOCK: BlockInfo = { id: "b-flow", kind: "fence", line_start: 3, line_end: 7 };
const FIGURE = '<p data-line="0" data-block-id="b-aaaa">앞 문단</p><figure class="md-flow-figure" data-line="3" data-block-id="b-flow"><svg class="md-flow" viewBox="0 0 92 26" width="129" height="36"><g class="md-flow-box" data-box-id="n1"><text x="46" y="16">시작</text></g></svg></figure>';

interface MountOptions {
  text?: string;
  blocks?: BlockInfo[];
  html?: string;
  source?: Partial<SourceView>;
  routes?: Parameters<typeof stubApi>[0];
}

async function mountEditor({ text = TEXT, blocks = [BLOCK], html = FIGURE, source, routes }: MountOptions = {}) {
  const graph = makeSampleGraph();
  const fetchMock = stubApi({
    ...makeQuietReview(7),
    [PREVIEW]: () => json(200, { html, checks: [], blocks }),
    [SAVE]: () => json(200, { version: 2, id_edits: [], saved_at: "2026-12-22T13:05:00+09:00" }),
    [PARSE]: () => json(200, { graph, drawing: drawGraph(graph), issues: [] }),
    [DRAW]: (init) => json(200, { drawing: drawGraph(JSON.parse(String(init?.body)).graph), issues: [] }),
    [FORMAT]: () => json(200, { markdown: WRITTEN }),
    ...routes,
  });
  await renderUi(
    <SourceEditor
      revision={{
        id: 7,
        document: { id: 3, doc_no: null, title: "칭량", kind: "SOP" },
        seq: 1,
        state: "draft",
        rev: null,
        rule_set: { id: 1, version: 1 },
        frozen_at: null,
        published_at: null,
        approved_on: null,
        effective_on: null,
        sources: [],
        actions: [],
        addable_langs: [],
        review: { round: null, open_counts: {} },
      }}
      header={{ crumbs: [], title: "칭량", meta: null }}
      source={{ lang: "ko", source: text, version: 1, author_login: "qa.jung", author_name: "Minseo Jung", updated_at: "2026-12-22T12:00:00+09:00", can_write: true, ...source }}
      onReload={() => {}}
      onRevisionChanged={() => {}}
      onOpenedNext={() => {}}
      onOpenSource={() => {}}
      onOpenPairs={() => {}}
      onOpenThread={() => {}}
      onLanguageAdded={async () => {}}
    />,
  );
  const content = document.querySelector<HTMLElement>(".cm-content");
  const view = content ? EditorView.findFromDOM(content) : null;
  if (!view) throw new Error("the editor was not mounted");
  return { view, fetchMock };
}

async function putCursor(view: EditorView, pos: number) {
  await act(async () => view.dispatch({ selection: { anchor: pos } }));
}

async function insertFromMenu() {
  await clickTestId("insert-more");
  await clickTestId("insert-flowchart");
}

/** 브라우저의 두 번 누름 차례 그대로 — 누름마다 detail이 1 · 2다. 돌려주는 것은 둘째 누름이 막혔는지(낱말 고르기) */
async function doubleClick(target: Element, secondTarget: Element = target): Promise<boolean> {
  const fire = (type: string, element: Element, detail: number) => {
    const event = new MouseEvent(type, { bubbles: true, cancelable: true, detail });
    element.dispatchEvent(event);
    return event.defaultPrevented;
  };
  let isBlocked = false;
  await act(async () => {
    for (const type of ["mousedown", "mouseup", "click"]) fire(type, target, 1);
  });
  await act(async () => {
    isBlocked = fire("mousedown", secondTarget, 2);
    for (const type of ["mouseup", "click", "dblclick"]) fire(type, secondTarget, 2);
  });
  await settle();
  return isBlocked;
}

function findFigure(): Element {
  const figure = findTestId("preview-pane").querySelector(".md-flow-figure text");
  if (!figure) throw new Error("the flowchart is not in the preview");
  return figure;
}

function defer() {
  let answer: (response: Response) => void = () => undefined;
  const promise = new Promise<Response>((resolve) => (answer = resolve));
  return {
    promise,
    answer: async (response: Response) => {
      await act(async () => answer(response));
      await settle();
    },
  };
}

describe("SourceEditor — a new flowchart", () => {
  it("is drawn from the insert menu and written under the cursor line, one undo away from the old text", async () => {
    const { view, fetchMock } = await mountEditor();
    await insertFromMenu();
    expect(findTestId("flow-dialog").querySelector("h2")?.textContent).toBe(MESSAGES.en["flow.title-new"]);
    expect(listCalls(fetchMock)).not.toContain(PARSE);
    await clickTestId("flow-apply");
    expect(readBody(fetchMock, FORMAT)).toMatchObject({ markdown: null });
    expect(hasTestId("flow-dialog")).toBe(false);
    expect(view.state.doc.toString()).toBe(TEXT.replace("앞 문단 {#b-aaaa}\n", `앞 문단 {#b-aaaa}\n\n${WRITTEN}\n`));
    expect(document.activeElement?.closest(".cm-editor")).not.toBeNull();

    await act(async () => {
      view.contentDOM.dispatchEvent(new KeyboardEvent("keydown", { key: "z", code: "KeyZ", ctrlKey: true, bubbles: true, cancelable: true }));
    });
    expect(view.state.doc.toString()).toBe(TEXT);
  });

  it("belongs to the step it is put into", async () => {
    const { view } = await mountEditor({ text: "1. 칭량한다\n2. 닦는다\n", blocks: [] });
    await putCursor(view, 4);
    await insertFromMenu();
    await clickTestId("flow-apply");
    const inside = WRITTEN.split("\n").map((line) => `   ${line}`).join("\n");
    expect(view.state.doc.toString()).toBe(`1. 칭량한다\n\n${inside}\n\n2. 닦는다\n`);
  });

  it("opens from /flowchart typed at the head of a line, taking the typed text away", async () => {
    const { view } = await mountEditor({ text: "앞 문단\n\n", blocks: [] });
    await putCursor(view, view.state.doc.length);
    for (const char of "/flow") {
      const at = view.state.doc.length;
      await act(async () => view.dispatch({ changes: { from: at, insert: char }, selection: { anchor: at + 1 }, userEvent: "input.type" }));
    }
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 250)); // 자동 완성이 목록을 띄우고 Enter를 받기까지
    });
    await act(async () => {
      view.contentDOM.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", code: "Enter", bubbles: true, cancelable: true }));
    });
    await settle();
    expect(hasTestId("flow-dialog")).toBe(true);
    expect(view.state.doc.toString()).toBe("앞 문단\n\n");
    await clickTestId("flow-apply");
    expect(view.state.doc.toString()).toBe(`앞 문단\n\n${WRITTEN}`);
  });
});

describe("SourceEditor — a flowchart that is there", () => {
  it("opens from the insert menu when the cursor is in it, and only its lines change", async () => {
    const { view, fetchMock } = await mountEditor();
    await putCursor(view, TEXT.indexOf("n1"));
    await insertFromMenu();
    expect(readBody(fetchMock, PARSE)).toEqual({ markdown: FENCE.join("\n") }); // 위 표지 줄은 빼고
    expect(findTestId("flow-dialog").querySelector("h2")?.textContent).toBe(MESSAGES.en["flow.title-edit"]);
    await clickTestId("flow-box-n1");
    await changeValue("flow-box-text", "처음");
    await clickTestId("flow-apply");
    expect(readBody(fetchMock, FORMAT)).toMatchObject({ markdown: FENCE.join("\n") });
    expect(view.state.doc.toString()).toBe(TEXT.replace(FENCE.join("\n"), WRITTEN));
  });

  it("opens with a double click in the preview, even when the first click scrolled something else under the hand", async () => {
    await mountEditor();
    const paragraph = findTestId("preview-pane").querySelector('[data-line="0"]') as Element;
    expect(await doubleClick(findFigure(), paragraph)).toBe(true); // 둘째 누름은 낱말을 고르지 않는다
    expect(readFlowCanvas().graph).toEqual(makeSampleGraph());
    await clickTestId("flow-cancel");
    expect(hasTestId("flow-dialog")).toBe(false);

    expect(await doubleClick(paragraph, findFigure())).toBe(false);
    expect(hasTestId("flow-dialog")).toBe(false);
  });

  it("sends the lines of a list item with their indent and puts back what the server wrote", async () => {
    const lines = FENCE.map((line) => `   ${line}`);
    const written = WRITTEN.split("\n").map((line) => `   ${line}`).join("\n");
    const { view, fetchMock } = await mountEditor({
      text: `1. 칭량한다\n\n${lines.join("\n")}\n2. 닦는다\n`,
      blocks: [{ id: null, kind: "fence", line_start: 2, line_end: 6 }],
      html: FIGURE.replace('data-line="3"', 'data-line="2"'),
      routes: { [FORMAT]: () => json(200, { markdown: written }) },
    });
    await doubleClick(findFigure());
    expect(readBody(fetchMock, PARSE)).toEqual({ markdown: lines.join("\n") });
    await clickTestId("flow-apply");
    expect(view.state.doc.toString()).toBe(`1. 칭량한다\n\n${written}\n2. 닦는다\n`);
  });

  it("leaves the source alone when nothing was changed", async () => {
    const { view } = await mountEditor({ routes: { [FORMAT]: () => json(200, { markdown: FENCE.join("\n") }) } });
    await doubleClick(findFigure());
    await clickTestId("flow-apply");
    expect(hasTestId("flow-dialog")).toBe(false);
    expect(view.state.doc.toString()).toBe(TEXT);
    expect(readTestId("editor-save-status")).not.toBe(MESSAGES.en["editor.status.unsaved"]);
  });

  it("follows what is typed around it, while it opens and while it is open", async () => {
    const parsed = defer();
    const { view } = await mountEditor({ routes: { [PARSE]: () => parsed.promise } });
    await doubleClick(findFigure());
    expect(readTestId("flow-open-note")).toBe(MESSAGES.en["flow.opening"]);
    await act(async () => view.dispatch({ changes: { from: 0, insert: "새 줄\n\n" } }));
    await parsed.answer(json(200, { graph: makeSampleGraph(), drawing: null, issues: [] }));
    expect(hasTestId("flow-open-note")).toBe(false);
    await act(async () => view.dispatch({ changes: { from: view.state.doc.length, insert: "끝줄\n" } }));
    await clickTestId("flow-apply");
    expect(view.state.doc.toString()).toBe(`새 줄\n\n${TEXT.replace(FENCE.join("\n"), WRITTEN)}끝줄\n`);
  });

  it("keeps the window and the drawing when the lines changed under it", async () => {
    const { view } = await mountEditor();
    await doubleClick(findFigure());
    const changed = TEXT.replace('n1(["시작"])', 'n1(["바뀜"])');
    await act(async () => view.dispatch({ changes: { from: TEXT.indexOf("시작"), to: TEXT.indexOf("시작") + 2, insert: "바뀜" } }));
    await clickTestId("flow-apply");
    expect(readTestId("flow-error")).toBe(MESSAGES.en["flow.not-applied"]);
    expect(hasTestId("flow-copy")).toBe(true);
    expect(view.state.doc.toString()).toBe(changed);
  });
});

describe("SourceEditor — a flowchart under review", () => {
  const NEW_THREAD = "POST /api/revisions/7/review/threads";
  const routes = {
    "GET /api/revisions/7/review": () => json(200, makeOverview({ rounds: [makeRound()], actions: ["comment"] })),
    [NEW_THREAD]: () => json(201, makeThread(8, { revision_id: 7, quote: "시작" })),
  };

  it("takes a comment on the box that was pressed, and leaves the cursor where it was", async () => {
    const { view, fetchMock } = await mountEditor({ routes });
    await putCursor(view, 2);
    await pressOn(findFigure());
    await clickTestId("review-toolbar-comment");
    expect(readTestId("review-compose-quote")).toBe("시작");
    await changeValue("review-compose-body", "누가 시작하나요?");
    await clickTestId("review-compose-submit");
    expect(readBody(fetchMock, NEW_THREAD)).toMatchObject({ kind: "comment", anchor: { block_id: "b-flow", quote: "시작", prefix: "", suffix: "", start: 0 } });
    expect(view.state.selection.main.head).toBe(2);
  });

  it("still opens the window with a double click, without the tools of the first press", async () => {
    await mountEditor({ routes });
    await pressOn(findFigure());
    expect(await doubleClick(findFigure())).toBe(true);
    expect(readFlowCanvas().graph).toEqual(makeSampleGraph());
    expect(hasTestId("review-toolbar")).toBe(false);
    await clickTestId("flow-cancel");
    expect(hasTestId("flow-dialog")).toBe(false);
    expect(hasTestId("review-toolbar")).toBe(false);
  });
});

describe("SourceEditor — a flowchart that cannot be opened", () => {
  it("says it is too large instead of opening, so applying cannot lose what was not read", async () => {
    const issue = { code: "flowchart_too_big", severity: "block", line: 0, args: { boxes: 61, arrows: 2 }, block_id: null, fix: [] };
    await mountEditor({ routes: { [PARSE]: () => json(200, { graph: { direction: "TD", boxes: [], arrows: [], comments: [] }, drawing: null, issues: [issue] }) } });
    await doubleClick(findFigure());
    expect(hasTestId("flow-dialog")).toBe(false);
    expect(findTestId("flow-open-note").dataset.kind).toBe("too-big");
    expect(readTestId("flow-open-note")).toContain("61 boxes");

    await clickTestId("insert-numbered"); // 다른 것을 넣으면 지난 까닭은 거둔다
    expect(hasTestId("flow-open-note")).toBe(false);
  });

  it("says so when the cursor is in a code block that is not a flowchart", async () => {
    const { view } = await mountEditor({ routes: { [PARSE]: () => json(422, { detail: { code: "not_a_flowchart" } }) } });
    await putCursor(view, TEXT.indexOf("n1"));
    await insertFromMenu();
    expect(hasTestId("flow-dialog")).toBe(false);
    expect(readTestId("flow-open-note")).toBe(`Could not open the flowchart — ${MESSAGES.en["rule.not_a_flowchart"]}`);
  });

  it("does not open a drawing older than the text it came from", async () => {
    const parsed = defer();
    const { view } = await mountEditor({ routes: { [PARSE]: () => parsed.promise } });
    await doubleClick(findFigure());
    await act(async () => view.dispatch({ changes: { from: TEXT.indexOf("시작"), insert: "다시 " } }));
    await parsed.answer(json(200, { graph: makeSampleGraph(), drawing: null, issues: [] }));
    expect(hasTestId("flow-dialog")).toBe(false);
    expect(readTestId("flow-open-note")).toBe(MESSAGES.en["flow.open-changed"]);
  });

  it("drops an opening when something else is inserted meanwhile", async () => {
    const parsed = defer();
    await mountEditor({ routes: { [PARSE]: () => parsed.promise } });
    await doubleClick(findFigure());
    await clickTestId("insert-table");
    await parsed.answer(json(200, { graph: makeSampleGraph(), drawing: null, issues: [] }));
    expect(hasTestId("table-grid")).toBe(true);
    expect(hasTestId("flow-dialog")).toBe(false);
  });

  it("stays shut on a source that is read only — the preview shows it", async () => {
    const { fetchMock } = await mountEditor({ source: { can_write: false } });
    expect(findTestId<HTMLButtonElement>("insert-more").disabled).toBe(true);
    expect(await doubleClick(findFigure())).toBe(false); // 낱말 고르기도 그대로
    expect(hasTestId("flow-dialog")).toBe(false);
    expect(listCalls(fetchMock)).not.toContain(PARSE);
  });
});
