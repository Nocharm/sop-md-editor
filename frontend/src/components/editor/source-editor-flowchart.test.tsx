// 편집 화면의 흐름도 이음 시험 — 여는 길 넷(넣기 메뉴 · 커서가 흐름도 안 · /flowchart · 미리보기 두 번 누름), 그 줄만 바꾸는 적용, 목록 안, 열지 못하는 때(너무 큼 · 흐름도 아님 · 읽기 전용 · 그사이 바뀜), 첫 미리보기 전에 연 흐름도 · 표, 검토 중에 상자를 눌러 의견을 달기와 두 번 눌러 열기, 그리다 로그인이 끝난 뒤 돌아와 이어서 그리기를 fetch 스텁으로 본다. 그림 칸은 대역이다.
import { EditorView } from "@codemirror/view";
import { act, useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { SourceView } from "@/lib/api-documents";
import type { BlockInfo } from "@/lib/api-preview";
import { MESSAGES } from "@/lib/i18n-messages";
import { buildKeptFlowKey, keepFlow } from "@/lib/kept-flow";
import { SignInAgainContext } from "@/lib/sign-in-again";
import { LoginIdContext } from "@/lib/signed-in-user";
import { useForgetOthers } from "@/lib/use-forget-others";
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

type Routes = Parameters<typeof stubApi>[0];

interface MountOptions {
  text?: string;
  blocks?: BlockInfo[];
  html?: string;
  source?: Partial<SourceView>;
  routes?: Routes;
}

function stubEditorApi({ blocks = [BLOCK], html = FIGURE, routes }: Omit<MountOptions, "text" | "source">) {
  const graph = makeSampleGraph();
  return stubApi({
    ...makeQuietReview(7),
    [PREVIEW]: () => json(200, { html, checks: [], blocks }),
    [SAVE]: () => json(200, { version: 2, id_edits: [], saved_at: "2026-12-22T13:05:00+09:00" }),
    [PARSE]: () => json(200, { graph, drawing: drawGraph(graph), issues: [] }),
    [DRAW]: (init) => json(200, { drawing: drawGraph(JSON.parse(String(init?.body)).graph), issues: [] }),
    [FORMAT]: () => json(200, { markdown: WRITTEN }),
    ...routes,
  });
}

function makeEditor(text: string, source?: Partial<SourceView>) {
  return (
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
        steps: [],
        addable_langs: [],
        review: { round: null, open_counts: {}, closed_no: null },
        imported: null,
        previous: null,
        next_rev: null,
        reimport: null,
      }}
      header={{ crumbs: [], title: "칭량", meta: null }}
      source={{ lang: "ko", source: text, version: 1, author_login: "qa.jung", author_name: "Minseo Jung", updated_at: "2026-12-22T12:00:00+09:00", can_write: true, ...source }}
      onReload={() => {}}
      onRevisionChanged={() => {}}
      onOpenedNext={() => {}}
      onOpenSource={() => {}}
      onOpenPairs={() => {}}
      onOpenReport={() => {}}
      onOpenThread={() => {}}
      onLanguageAdded={async () => {}}
    />
  );
}

function findEditor(): EditorView {
  const content = document.querySelector<HTMLElement>(".cm-content");
  const view = content ? EditorView.findFromDOM(content) : null;
  if (!view) throw new Error("the editor was not mounted");
  return view;
}

async function mountEditor({ text = TEXT, source, ...api }: MountOptions = {}) {
  const fetchMock = stubEditorApi(api);
  await renderUi(makeEditor(text, source));
  return { view: findEditor(), fetchMock };
}

async function putCursor(view: EditorView, pos: number) {
  await act(async () => view.dispatch({ selection: { anchor: pos } }));
}

async function insertFromToolbar() {
  await clickTestId("insert-flowchart");
}

/** 맨 끝 빈 줄에서 "/flow"를 치고 Enter */
async function insertFromSlash(view: EditorView) {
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
    await insertFromToolbar();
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
    await insertFromToolbar();
    await clickTestId("flow-apply");
    const inside = WRITTEN.split("\n").map((line) => `   ${line}`).join("\n");
    expect(view.state.doc.toString()).toBe(`1. 칭량한다\n\n${inside}\n\n2. 닦는다\n`);
  });

  it("opens from /flowchart typed at the head of a line, taking the typed text away", async () => {
    const { view } = await mountEditor({ text: "앞 문단\n\n", blocks: [] });
    await insertFromSlash(view);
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
    await insertFromToolbar();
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

describe("SourceEditor — opened before the first preview", () => {
  const TABLE = ["| 항목 | 값 |", "| --- | --- |", "| 무게 | 5 |"].join("\n");
  const PARSE_TABLE = "POST /api/dialect/tables/parse";

  it("waits until it knows whether the cursor is in a flowchart — never one flowchart inside another", async () => {
    const first = defer();
    const { view, fetchMock } = await mountEditor({ routes: { [PREVIEW]: () => first.promise } });
    await putCursor(view, TEXT.indexOf("n1"));
    await insertFromToolbar();
    expect(hasTestId("flow-dialog")).toBe(false);
    expect(readTestId("flow-open-note")).toBe(MESSAGES.en["insert.waiting"]);
    await first.answer(json(200, { html: FIGURE, checks: [], numbers: [], targets: [], guides: [], blocks: [BLOCK] }));
    expect(findTestId("flow-dialog").querySelector("h2")?.textContent).toBe(MESSAGES.en["flow.title-edit"]);
    expect(readBody(fetchMock, PARSE)).toEqual({ markdown: FENCE.join("\n") });
    expect(hasTestId("flow-open-note")).toBe(false);
    await clickTestId("flow-apply");
    expect(view.state.doc.toString()).toBe(TEXT.replace(FENCE.join("\n"), WRITTEN));
  });

  it("opens a new flowchart after it when the cursor is in none", async () => {
    const first = defer();
    await mountEditor({ routes: { [PREVIEW]: () => first.promise } });
    await insertFromToolbar();
    await first.answer(json(200, { html: FIGURE, checks: [], numbers: [], targets: [], guides: [], blocks: [BLOCK] }));
    expect(findTestId("flow-dialog").querySelector("h2")?.textContent).toBe(MESSAGES.en["flow.title-new"]);
  });

  it("waits the same way for a table", async () => {
    const first = defer();
    const { view, fetchMock } = await mountEditor({ text: `${TABLE}\n`, routes: { [PREVIEW]: () => first.promise, [PARSE_TABLE]: () => json(422, { detail: { code: "not_a_table" } }) } });
    await putCursor(view, TABLE.indexOf("무게"));
    await clickTestId("insert-table");
    expect(hasTestId("table-grid")).toBe(false);
    expect(readTestId("table-open-note")).toBe(MESSAGES.en["insert.waiting"]);
    await first.answer(json(200, { html: "", checks: [], numbers: [], targets: [], guides: [], blocks: [{ id: null, kind: "table", line_start: 0, line_end: 3 }] }));
    expect(findTestId("table-grid").querySelector("h2")?.textContent).toBe(MESSAGES.en["table-grid.title-edit"]);
    expect(readBody(fetchMock, PARSE_TABLE)).toEqual({ markdown: TABLE });
  });

  it("says why when that preview does not come, and asks for it again the next time", async () => {
    let isUp = false;
    await mountEditor({ routes: { [PREVIEW]: () => (isUp ? json(200, { html: FIGURE, checks: [], numbers: [], targets: [], guides: [], blocks: [BLOCK] }) : json(503, {})) } });
    await insertFromToolbar();
    expect(hasTestId("flow-dialog")).toBe(false);
    expect(readTestId("flow-open-note")).toBe(`Could not open it, because the preview did not come — ${MESSAGES.en["status.503"]}`);
    isUp = true;
    await insertFromToolbar();
    expect(hasTestId("flow-open-note")).toBe(false);
    expect(hasTestId("flow-dialog")).toBe(true);
  });

  it("opens nothing when the source was locked while it waited", async () => {
    const first = defer();
    const { view } = await mountEditor({ routes: { [PREVIEW]: () => first.promise, [SAVE]: () => json(403, { detail: { code: "not_author" } }) } });
    await insertFromToolbar();
    await act(async () => view.dispatch({ changes: { from: 0, insert: "새 글" } }));
    await act(async () => {
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "s", code: "KeyS", ctrlKey: true }));
    });
    await settle();
    expect(view.state.readOnly).toBe(true); // 저장을 거절당했다
    await first.answer(json(200, { html: FIGURE, checks: [], numbers: [], targets: [], guides: [], blocks: [BLOCK] }));
    expect(hasTestId("flow-dialog")).toBe(false);
    expect(hasTestId("flow-open-note")).toBe(false);
  });

  it("opens nothing when something else is inserted while it waits", async () => {
    const first = defer();
    await mountEditor({ routes: { [PREVIEW]: () => first.promise } });
    await insertFromToolbar();
    await clickTestId("insert-numbered");
    expect(hasTestId("flow-open-note")).toBe(false);
    await first.answer(json(200, { html: FIGURE, checks: [], numbers: [], targets: [], guides: [], blocks: [BLOCK] }));
    expect(hasTestId("flow-dialog")).toBe(false);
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

  it("opens the flowchart whose box was picked when a new preview came between the two presses", async () => {
    const moved = { html: FIGURE.replace('data-line="3"', 'data-line="5"'), checks: [], numbers: [], targets: [], guides: [], blocks: [{ ...BLOCK, line_start: 5, line_end: 9 }] };
    const { view, fetchMock } = await mountEditor({
      routes: { ...routes, [PREVIEW]: (init) => json(200, String(init?.body).includes("새 줄") ? moved : { html: FIGURE, checks: [], numbers: [], targets: [], guides: [], blocks: [BLOCK] }) },
    });
    await act(async () => view.dispatch({ changes: { from: 0, insert: "새 줄\n\n" } }));
    await pressOn(findFigure()); // 아직 앞의 미리보기다
    expect(hasTestId("review-toolbar")).toBe(true);
    while (findFigure().closest("figure")?.dataset.line !== "5") await settle(); // 새 미리보기는 타자가 멎고 PREVIEW_DELAY_MS 뒤에 온다
    await pressOn(findFigure(), 2);
    await act(async () => {
      findFigure().dispatchEvent(new MouseEvent("dblclick", { bubbles: true, cancelable: true, detail: 2 }));
    });
    await settle();
    expect(readBody(fetchMock, PARSE)).toEqual({ markdown: FENCE.join("\n") });
    expect(readFlowCanvas().graph).toEqual(makeSampleGraph());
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
    await insertFromToolbar();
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
    expect(hasTestId("insert-toolbar")).toBe(false);
    expect(await doubleClick(findFigure())).toBe(false); // 낱말 고르기도 그대로
    expect(hasTestId("flow-dialog")).toBe(false);
    expect(listCalls(fetchMock)).not.toContain(PARSE);
  });
});

describe("SourceEditor — signed out while drawing", () => {
  const KEPT_KEY = buildKeptFlowKey("writer.one", 7, "ko");

  /** 원문마다 그 흐름도의 자리로 — 서버처럼 보낸 글을 읽는다 */
  function answerPreview(init: RequestInit | undefined): Response {
    const lines = String(JSON.parse(String(init?.body)).source).split("\n");
    const start = lines.indexOf(FENCE[0]);
    if (start === -1) return json(200, { html: "", checks: [], numbers: [], targets: [], guides: [], blocks: [] });
    const block = { ...BLOCK, line_start: start, line_end: lines.indexOf("```", start) + 1 };
    return json(200, { html: FIGURE.replace('data-line="3"', `data-line="${start}"`), checks: [], numbers: [], targets: [], guides: [], blocks: [block] });
  }

  /** 인증 층처럼 — 로그인하지 않은 동안은 화면이 없고, 로그인한 사람을 알면 다른 사람의 것을 지운다 */
  function App({ textOnReturn }: { textOnReturn: string }) {
    const [loginId, setLoginId] = useState<string | null>("writer.one");
    const [text, setText] = useState(TEXT);
    useForgetOthers(loginId);
    function signIn(id: string) {
      setText(textOnReturn);
      setLoginId(id);
    }
    if (loginId === null) return ["writer.one", "one"].map((id) => <button key={id} type="button" data-testid={`sign-in-${id}`} onClick={() => signIn(id)} />);
    return (
      <SignInAgainContext.Provider value={async () => setLoginId(null)}>
        <LoginIdContext.Provider value={loginId}>{makeEditor(text)}</LoginIdContext.Provider>
      </SignInAgainContext.Provider>
    );
  }

  /** open으로 연 흐름도의 상자 하나를 고치다 로그인이 끝나, 창 안의 단추로 로그인하러 갔다가 돌아온다 */
  async function drawAndComeBack(open: () => Promise<unknown>, as = "writer.one", textOnReturn = TEXT) {
    let isSignedIn = true;
    const refuse = () => json(401, { detail: "missing bearer token" });
    stubEditorApi({ routes: { [PREVIEW]: answerPreview, [FORMAT]: () => (isSignedIn ? json(200, { markdown: WRITTEN }) : refuse()) } });
    await renderUi(<App textOnReturn={textOnReturn} />);
    await open();
    await clickTestId("flow-box-n1");
    await changeValue("flow-box-text", "오래 그린 것");
    isSignedIn = false;
    await clickTestId("flow-apply");
    await clickTestId("flow-signin");
    expect(document.querySelector(".cm-content")).toBeNull();
    isSignedIn = true;
    await clickTestId(`sign-in-${as}`);
  }

  const openFigure = () => doubleClick(findFigure());
  const readDrawnText = () => readFlowCanvas().graph.boxes[0].text;

  it("lets the same person go on with it, and forgets it once it is applied", async () => {
    await drawAndComeBack(openFigure);
    expect(readTestId("editor-kept-flow")).toContain(MESSAGES.en["flow.kept.banner-edit"]);
    await openFigure();
    expect(findTestId("flow-kept").dataset.kind).toBe("same");
    await clickTestId("flow-kept-resume");
    expect(readDrawnText()).toBe("오래 그린 것");
    await clickTestId("flow-apply");
    expect(findEditor().state.doc.toString()).toBe(TEXT.replace(FENCE.join("\n"), WRITTEN));
    expect(hasTestId("editor-kept-flow")).toBe(false);
    expect(window.sessionStorage.getItem(KEPT_KEY)).toBeNull();
  });

  it("keeps a flowchart that was not in the source yet", async () => {
    await drawAndComeBack(insertFromToolbar);
    expect(readTestId("editor-kept-flow")).toContain(MESSAGES.en["flow.kept.banner-new"]);
    await openFigure();
    expect(hasTestId("flow-kept")).toBe(false); // 이 흐름도의 것이 아니다
    await clickTestId("flow-cancel");

    await putCursor(findEditor(), TEXT.indexOf("뒤 문단"));
    await insertFromToolbar();
    await clickTestId("flow-kept-resume");
    expect(readDrawnText()).toBe("오래 그린 것");
    await clickTestId("flow-apply");
    expect(findEditor().state.doc.toString()).toBe(TEXT.replace("뒤 문단 {#b-bbbb}\n", `뒤 문단 {#b-bbbb}\n\n${WRITTEN}\n`));
  });

  it("shows nothing of it to someone else, and leaves nothing of it in the tab", async () => {
    await drawAndComeBack(openFigure, "one"); // 앞사람의 아이디 끝과 같은 아이디
    expect(hasTestId("editor-kept-flow")).toBe(false);
    expect(Object.keys(window.sessionStorage)).toEqual([]);
    await openFigure();
    expect(hasTestId("flow-kept")).toBe(false);
  });

  it("tells when the flowchart was changed in the source meanwhile, and asks before replacing it", async () => {
    const changed = TEXT.replace("시작", "다른 곳에서 고침");
    await drawAndComeBack(openFigure, "writer.one", changed);
    await openFigure();
    expect(findTestId("flow-kept").dataset.kind).toBe("changed");
    await clickTestId("flow-kept-resume");
    await clickTestId("flow-apply");
    expect(findEditor().state.doc.toString()).toBe(changed);
    await clickTestId("flow-overwrite-apply");
    expect(findEditor().state.doc.toString()).toBe(TEXT.replace(FENCE.join("\n"), WRITTEN));
  });

  it("offers it as a new flowchart when it is gone from the source", async () => {
    const without = "앞 문단 {#b-aaaa}\n";
    await drawAndComeBack(openFigure, "writer.one", without);
    await insertFromToolbar();
    expect(findTestId("flow-kept").dataset.kind).toBe("gone");
    await clickTestId("flow-kept-resume");
    await clickTestId("flow-apply");
    expect(findEditor().state.doc.toString()).toBe(`${without}\n${WRITTEN}\n`);
  });

  it("can be copied as text or thrown away from the bar", async () => {
    const copied: string[] = [];
    Object.defineProperty(document, "execCommand", {
      configurable: true,
      value: () => {
        copied.push(document.querySelector<HTMLTextAreaElement>("textarea[readonly]")?.value ?? "");
        return true;
      },
    });
    await drawAndComeBack(openFigure);
    await clickTestId("editor-kept-flow-copy");
    expect(copied[0].split("\n")[0]).toBe("1. Start/end: 오래 그린 것");
    await clickTestId("editor-kept-flow-discard");
    expect(hasTestId("editor-kept-flow")).toBe(false);
    expect(window.sessionStorage.getItem(KEPT_KEY)).toBeNull();
    await openFigure();
    expect(hasTestId("flow-kept")).toBe(false);
  });

  it("does not say to open it when the source is read only now", async () => {
    keepFlow(buildKeptFlowKey("dev.admin", 7, "ko"), { origin: { id: "b-flow", markdown: FENCE.join("\n") }, graph: makeSampleGraph() });
    await mountEditor({ source: { can_write: false } });
    expect(readTestId("editor-kept-flow")).toContain(MESSAGES.en["flow.kept.banner-readonly"]);
    expect(hasTestId("editor-kept-flow-copy")).toBe(true);
  });

  it("is offered from /flowchart too", async () => {
    keepFlow(buildKeptFlowKey("dev.admin", 7, "ko"), { origin: { id: null, markdown: null }, graph: makeSampleGraph() });
    const { view } = await mountEditor({ text: "앞 문단\n\n", blocks: [] });
    await insertFromSlash(view);
    expect(hasTestId("flow-kept")).toBe(true);
  });
});
