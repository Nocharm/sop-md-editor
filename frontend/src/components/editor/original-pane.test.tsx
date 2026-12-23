// 원래 Word 칸 시험 — 진짜 React · 그리개(jsdom)에서 처음 보일 때 한 번 그리기, 커서 따라가기(사람이 굴리는 동안은 쉼), 문단 · 링크 · 글쇠, 다시 떠도 다시 그리지 않기, 실패하면 까닭만.
// jsdom의 틀은 srcdoc을 읽지 않는 빈 문서다 — 막는 속성과 CSP는 original-render.test가 글자로 본다.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { act, useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { DocLang } from "@/lib/api-documents";
import type { BlockInfo } from "@/lib/api-preview";
import { MESSAGES } from "@/lib/i18n-messages";
import type { ConvertResult } from "@/lib/metafile";
import { forgetOriginal } from "@/lib/use-original-view";
import { clickTestId, findTestId, hasTestId, installDomHarness, json, listCalls, readTestId, renderUi, settle, stubApi } from "@/test-utils/dom-harness";

import { OriginalPane } from "./original-pane";

const { convertImageToPng } = vi.hoisted(() => ({ convertImageToPng: vi.fn<(bytes: ArrayBuffer, kind: string, signal?: AbortSignal) => Promise<ConvertResult>>() }));
vi.mock("@/lib/metafile", async (load) => ({ ...(await load<typeof import("@/lib/metafile")>()), convertImageToPng })); // jsdom에는 Worker가 없다

installDomHarness();
beforeEach(forgetOriginal);
beforeEach(() => {
  convertImageToPng.mockReset().mockResolvedValue({ failure: "unsupported" });
});

const VIEW = "GET /api/imports/5/view";
const PLAIN = "GET /api/imports/5/view?plain=true";
const KO = "GET /api/imports/5/marks?lang=ko";
const EN = "GET /api/imports/5/marks?lang=en";
const samples = JSON.parse(readFileSync(resolve(import.meta.dirname, "../../../../backend/tests/word/view_samples.json"), "utf8")) as { name: string; docx: string; paragraphs: { mark: number; text: string }[] }[];
const findSample = (wanted: string) => samples.find(({ name }) => name === wanted) as (typeof samples)[number];
const sample = findSample("SHAPE_6_page_frame");
const unpack = ({ docx: packed }: { docx: string }) => Uint8Array.from(atob(packed), (char) => char.charCodeAt(0));
const docx = unpack(sample);

function findMark(text: string): number {
  const found = sample.paragraphs.find((paragraph) => paragraph.text === text);
  if (!found) throw new Error(`the sample has no ${text}`);
  return found.mark;
}

const PURPOSE = findMark("1.목적");
const STEP = findMark("2.2실행");
const TABLE = findMark("항목");
const BLOCKS: BlockInfo[] = [
  { id: "b-goal", kind: "heading", line_start: 3, line_end: 4 },
  { id: "b-table", kind: "table", line_start: 6, line_end: 10 },
  { id: "b-step", kind: "heading", line_start: 12, line_end: 13 },
  { id: "b-new", kind: "paragraph", line_start: 14, line_end: 15 }, // 들여온 뒤에 썼다
  { id: null, kind: "paragraph", line_start: 16, line_end: 17 }, // 아직 저장하지 않았다
];
const MARKS = { "b-goal": PURPOSE, "b-table": TABLE, "b-step": STEP };

interface PaneState {
  isActive: boolean;
  isMounted: boolean;
  cursorBlockId: string | null;
  lang: DocLang;
  beside: HTMLElement | null;
}

async function mountPane(routes: Parameters<typeof stubApi>[0] = {}, given: Partial<PaneState> = {}) {
  const fetchMock = stubApi({ [VIEW]: () => new Response(docx), [KO]: () => json(200, { marks: MARKS }), [EN]: () => json(200, { marks: {} }), ...routes });
  const onSelectLine = vi.fn<(line: number) => void>();
  let patch: (next: Partial<PaneState>) => void = () => {};
  function Host() {
    const [state, setState] = useState<PaneState>({ isActive: true, isMounted: true, cursorBlockId: null, lang: "ko", beside: null, ...given });
    patch = (next) => setState((current) => ({ ...current, ...next }));
    const { isMounted, ...props } = state;
    return isMounted ? <OriginalPane importId={5} readBlocks={() => BLOCKS} onSelectLine={onSelectLine} {...props} /> : null;
  }
  await renderUi(<Host />);
  await waitForDrawing();
  return {
    fetchMock,
    onSelectLine,
    update: async (next: Partial<PaneState>) => {
      await act(async () => patch(next));
      await waitForDrawing();
    },
  };
}

/** 그리개를 불러오고 그리는 동안 — 그리거나 실패할 때까지, 그리고 틀이 뜰 때까지 */
async function waitForDrawing(): Promise<void> {
  for (let turn = 0; turn < 50 && hasTestId("original-loading"); turn += 1) await settle(); // 시험이 답을 붙들어 두었거나 칸이 숨어 있으면 그대로 돌아간다
  await settle();
}

function getFrameDoc(): Document {
  const doc = findTestId<HTMLIFrameElement>("original-frame").contentDocument;
  if (!doc) throw new Error("the frame has no document");
  return doc;
}

function readPicked(): string[] {
  return Array.from(getFrameDoc().querySelectorAll(".original-picked"), (element) => `${element.localName}:${element.textContent?.trim().slice(0, 6)}`);
}

const ROW_HEIGHT = 100; // 문단 n은 위에서 n × 100px, 틀의 높이는 300px

/** jsdom은 배치하지 않는다 — 문단 번호대로 줄을 세우고 틀의 높이를 준다 */
function installLayout(): void {
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function measure(this: Element) {
    const mark = this.querySelector('span[id^="p"]');
    const top = Number(mark?.id.slice(1) ?? 0) * ROW_HEIGHT - (this.ownerDocument.documentElement.scrollTop ?? 0);
    return DOMRect.fromRect({ x: 0, y: top, width: 100, height: 20 });
  });
}

function giveHeight(): void {
  Object.defineProperty(getFrameDoc().documentElement, "clientHeight", { configurable: true, value: 300 });
}

async function dispatchInFrame(target: Element | Document, event: Event): Promise<boolean> {
  let isPassed = true;
  await act(async () => {
    isPassed = target.dispatchEvent(event);
  });
  await settle();
  return isPassed;
}

function press(text: string): Promise<boolean> {
  const mark = getFrameDoc().getElementById(`p${findMark(text)}`);
  return dispatchInFrame(mark?.parentElement as Element, new MouseEvent("click", { bubbles: true, cancelable: true }));
}

describe("OriginalPane — drawing", () => {
  it("asks for nothing until it is shown, then draws once", async () => {
    const { fetchMock, update } = await mountPane({}, { isActive: false });
    expect(listCalls(fetchMock)).not.toContain(VIEW);
    await update({ isActive: true });
    expect(getFrameDoc().body.textContent).toContain("이 절차는 합성 틀 표를 시험한다.");
    await update({ isActive: false });
    await update({ isActive: true });
    expect(listCalls(fetchMock).filter((call) => call === VIEW)).toHaveLength(1);
  });

  it("keeps the drawing when the editor is built again, as for the other language", async () => {
    const { fetchMock, update } = await mountPane();
    const drawn = getFrameDoc().querySelector("section");
    await update({ isMounted: false });
    await update({ isMounted: true, lang: "en" });
    expect(getFrameDoc().querySelector("section")).toBe(drawn);
    expect(listCalls(fetchMock).filter((call) => call === VIEW)).toHaveLength(1);
  });

  it("takes up the drawing it had begun when the editor is built again in the meantime", async () => {
    let answer: (response: Response) => void = () => {};
    const { fetchMock, update } = await mountPane({ [VIEW]: () => new Promise<Response>((resolve) => (answer = resolve)) });
    expect(readTestId("original-loading")).toBe(MESSAGES.en["original.loading"]);
    await update({ isMounted: false });
    answer(new Response(docx));
    await update({ isMounted: true });
    expect(getFrameDoc().querySelectorAll("section").length).toBeGreaterThan(0);
    expect(listCalls(fetchMock).filter((call) => call === VIEW)).toHaveLength(1);
  });

  it("does not let the browser keep the file", async () => {
    const { fetchMock } = await mountPane();
    expect(fetchMock.mock.calls.map(([, init]) => init?.cache)).toEqual(["no-store", "no-store", "no-store"]);
  });

  it("writes the words on boxes in the language of the screen", async () => {
    await mountPane({ [VIEW]: () => new Response(unpack(findSample("look"))) });
    const { style } = getFrameDoc().documentElement;
    for (const name of ["shape", "picture", "altered", "redrawn"] as const) expect(style.getPropertyValue(`--original-${name}`)).toBe(JSON.stringify(MESSAGES.en[`original.${name}`]));
    expect(getFrameDoc().querySelector<HTMLElement>(".ov_smde-altered")?.title).toBe(MESSAGES.en["original.altered"]);
  });
});

describe("OriginalPane — pictures the browser does not know", () => {
  const DIAGRAM = { [VIEW]: () => new Response(unpack(findSample("SHAPE_5_format_traps"))) }; // EMF 하나와 PNG 하나가 들었다
  const countMissing = () => getFrameDoc().querySelectorAll(".original-missing").length;
  const readRedrawn = () => Array.from(getFrameDoc().querySelectorAll<HTMLElement>(".original-redrawn"), ({ title, firstElementChild }) => [firstElementChild?.getAttribute("src")?.slice(0, 22), title]);

  it("shows the page first, then draws the picture in its place and says it is not the original one", async () => {
    let answer: (result: ConvertResult) => void = () => {};
    convertImageToPng.mockImplementation(() => new Promise((resolve) => (answer = resolve)));
    await mountPane(DIAGRAM);
    expect(countMissing()).toBe(1);
    await act(async () => answer({ png: new Blob(["png"], { type: "image/png" }) }));
    await settle();
    await vi.waitFor(() => expect(readRedrawn()).toEqual([["data:image/png;base64,", MESSAGES.en["original.redrawn"]]]));
    expect(countMissing()).toBe(0);
    expect(convertImageToPng.mock.calls.map(([bytes, kind]) => [bytes.byteLength > 0, kind])).toEqual([[true, "emf"]]);
  });

  it("stops drawing while the pane is not looked at, and goes on when it is", async () => {
    const signals: AbortSignal[] = [];
    convertImageToPng.mockImplementation((_bytes, _kind, signal) => {
      if (signal) signals.push(signal);
      return new Promise((resolve) => signal?.addEventListener("abort", () => resolve({ failure: "aborted" })));
    });
    const { update } = await mountPane(DIAGRAM);
    await update({ isActive: false });
    expect(signals.map(({ aborted }) => aborted)).toEqual([true]);
    expect(readRedrawn()).toEqual([]);
    convertImageToPng.mockResolvedValue({ png: new Blob(["png"], { type: "image/png" }) });
    await update({ isActive: true });
    await vi.waitFor(() => expect(readRedrawn()).toHaveLength(1)); // 그린 PNG를 읽는 일(FileReader)은 React 밖이라 settle이 기다리지 않는다
    await update({ isMounted: false });
    await update({ isMounted: true, lang: "en" });
    expect(readRedrawn()).toHaveLength(1);
    expect(convertImageToPng).toHaveBeenCalledTimes(2); // 그린 그림은 편집기가 새로 떠도 다시 그리지 않는다
  });

  it("leaves the box that sends to Word when the picture cannot be drawn", async () => {
    await mountPane(DIAGRAM);
    expect([readRedrawn(), countMissing()]).toEqual([[], 1]);
  });
});

describe("OriginalPane — what cannot be shown", () => {
  it("says why the file did not come, and tries again when it is opened again", async () => {
    let isGone = true;
    const { fetchMock, update } = await mountPane({ [VIEW]: () => (isGone ? json(503, { detail: { code: "import_busy" } }) : new Response(docx)) });
    expect(readTestId("original-error")).toContain(MESSAGES.en["rule.import_busy"]);
    expect(hasTestId("original-frame")).toBe(false);
    isGone = false;
    await update({ isActive: false });
    await update({ isActive: true });
    expect(hasTestId("original-error")).toBe(false);
    expect(getFrameDoc().querySelectorAll("section").length).toBeGreaterThan(0);
    expect(listCalls(fetchMock).filter((call) => call === VIEW)).toHaveLength(2);
  });

  it("tries again on a press", async () => {
    let isBusy = true;
    const { fetchMock } = await mountPane({ [VIEW]: () => (isBusy ? json(503, { detail: { code: "import_busy" } }) : new Response(docx)) });
    await clickTestId("original-retry");
    expect(readTestId("original-error")).toContain(MESSAGES.en["rule.import_busy"]); // 아직 바쁘다
    isBusy = false;
    await clickTestId("original-retry");
    await waitForDrawing();
    expect(hasTestId("original-error")).toBe(false);
    expect(getFrameDoc().querySelectorAll("section").length).toBeGreaterThan(0);
    expect(listCalls(fetchMock).filter((call) => call === VIEW)).toHaveLength(3);
  });

  it("draws a plainer copy when the painter stops, and says so", async () => {
    const { fetchMock, update } = await mountPane({ [VIEW]: () => new Response("not a zip"), [PLAIN]: () => new Response(docx) });
    expect(readTestId("original-plain")).toBe(MESSAGES.en["original.plain"]);
    expect(getFrameDoc().body.textContent).toContain("이 절차는 합성 틀 표를 시험한다.");
    await update({ isMounted: false });
    await update({ isMounted: true, lang: "en" });
    expect(readTestId("original-plain")).toBe(MESSAGES.en["original.plain"]);
    expect(listCalls(fetchMock).filter((call) => call.includes("/view"))).toEqual([VIEW, PLAIN]);
  });

  it("says so when even that cannot be drawn, without the text of the document", async () => {
    await mountPane({ [VIEW]: () => new Response("not a zip"), [PLAIN]: () => new Response("not a zip either") });
    expect(readTestId("original-error")).toBe(MESSAGES.en["original.draw-failed"]);
    expect(hasTestId("original-frame")).toBe(false);
    expect(hasTestId("original-plain")).toBe(false);
    expect(hasTestId("original-retry")).toBe(false); // 다시 해도 같은 문서다
  });

  it("does not ask for the plainer copy when the file did not come at all", async () => {
    const { fetchMock } = await mountPane({ [VIEW]: () => json(404, { detail: { code: "import_file_gone" } }) });
    expect(readTestId("original-error")).toContain(MESSAGES.en["rule.import_file_gone"]);
    expect(hasTestId("original-retry")).toBe(false);
    expect(listCalls(fetchMock)).not.toContain(PLAIN);
  });

  it("still shows the document when the places did not come, and says it does not follow", async () => {
    await mountPane({ [KO]: () => json(500, {}) }, { cursorBlockId: "b-goal" });
    expect(readTestId("original-marks-error")).toContain(MESSAGES.en["status.500"]);
    expect(getFrameDoc().querySelectorAll("section").length).toBeGreaterThan(0);
    expect(readPicked()).toEqual([]);
  });
});

describe("OriginalPane — following the cursor", () => {
  it("marks where the block came from and brings it into view, a table as a whole", async () => {
    installLayout();
    const { update } = await mountPane({}, { cursorBlockId: "b-goal" });
    giveHeight();
    expect(readPicked()).toEqual(["p:1. 목적"]);
    await update({ cursorBlockId: "b-step" });
    expect(readPicked()).toEqual(["p:2.2 실행"]);
    expect(getFrameDoc().documentElement.scrollTop).toBe(STEP * ROW_HEIGHT + 10 - 150); // 가운데로
    await update({ cursorBlockId: "b-table" });
    expect(readPicked()).toEqual(["table:항목값압력1"]);
  });

  it("points at the paragraph before, in another way, for a block written after the import", async () => {
    installLayout();
    const { update } = await mountPane({}, { cursorBlockId: "b-step" });
    giveHeight();
    const readNear = () => Array.from(getFrameDoc().querySelectorAll<HTMLElement>(".original-near"), ({ title }) => title);
    const before = getFrameDoc().documentElement.scrollTop;
    expect([readPicked(), readNear()]).toEqual([["p:2.2 실행"], []]);
    await update({ cursorBlockId: "b-new" });
    expect([readPicked(), readNear()]).toEqual([["p:2.2 실행"], [MESSAGES.en["original.near"]]]);
    expect(getFrameDoc().documentElement.scrollTop).toBe(before); // 같은 문단이라 굴리지 않는다
    await update({ cursorBlockId: "b-step" });
    expect(readNear()).toEqual([]);
    await update({ cursorBlockId: null });
    expect(readPicked()).toEqual([]);
  });

  it("points at the whole table when that is what stands before the new block", async () => {
    await mountPane({ [KO]: () => json(200, { marks: { "b-goal": PURPOSE, "b-table": TABLE } }) }, { cursorBlockId: "b-step" });
    expect(readPicked()).toEqual(["table:항목값압력1"]);
  });

  it("points at nothing for a block above everything that was imported", async () => {
    await mountPane({ [KO]: () => json(200, { marks: { "b-step": STEP } }) }, { cursorBlockId: "b-goal" });
    expect(readPicked()).toEqual([]);
  });

  it("does not pull the page from under a scrolling hand, and follows again a moment later", async () => {
    installLayout();
    let now = 10_000;
    vi.spyOn(performance, "now").mockImplementation(() => now);
    const { update } = await mountPane({}, { cursorBlockId: "b-goal" });
    giveHeight();
    const doc = getFrameDoc();
    doc.documentElement.scrollTop = 40;
    await dispatchInFrame(doc, new Event("scroll"));
    await update({ cursorBlockId: "b-step" });
    expect(readPicked()).toEqual(["p:2.2 실행"]); // 표시는 옮긴다
    expect(doc.documentElement.scrollTop).toBe(40);
    now += 1_001;
    await update({ cursorBlockId: "b-goal" });
    await update({ cursorBlockId: "b-step" });
    expect(doc.documentElement.scrollTop).toBe(STEP * ROW_HEIGHT + 10 - 150);
  });

  it("comes back to where the person left it when the cursor has not moved, however long that was", async () => {
    installLayout();
    let now = 10_000;
    vi.spyOn(performance, "now").mockImplementation(() => now);
    const { update } = await mountPane({}, { cursorBlockId: "b-step" });
    giveHeight();
    const doc = getFrameDoc();
    doc.documentElement.scrollTop = 70;
    await dispatchInFrame(doc, new Event("scroll"));
    now += 60_000;
    await update({ isActive: false, cursorBlockId: null });
    doc.documentElement.scrollTop = 0; // 숨은 동안 브라우저가 되돌렸다
    await update({ isActive: true, cursorBlockId: "b-step" });
    expect(doc.documentElement.scrollTop).toBe(70);
  });
});

describe("OriginalPane — beside the preview", () => {
  /** 나란히 선 미리보기 — 블록은 위에서 40px마다 하나씩, 그 원본은 문단 번호 × 100px */
  function makePreview(): HTMLElement {
    const preview = document.createElement("div");
    for (const [index, { id }] of BLOCKS.entries()) {
      const block = document.createElement("p");
      if (id !== null) block.dataset.blockId = id;
      block.getBoundingClientRect = () => DOMRect.fromRect({ y: index * 40 - preview.scrollTop, width: 100, height: 20 });
      preview.append(block);
    }
    preview.getBoundingClientRect = () => DOMRect.fromRect({ width: 100, height: 300 });
    Object.defineProperties(preview, { clientHeight: { value: 30 }, scrollHeight: { value: 1_000 } });
    return preview;
  }

  const scroll = (target: EventTarget) => act(async () => void target.dispatchEvent(new Event("scroll")));

  it("keeps the two at the same paragraph, whichever is scrolled, and does not answer its own scroll", async () => {
    installLayout();
    let now = 10_000;
    vi.spyOn(performance, "now").mockImplementation(() => now);
    const preview = makePreview();
    await mountPane({}, { beside: preview });
    giveHeight();
    const doc = getFrameDoc();
    Object.defineProperty(doc.documentElement, "scrollHeight", { configurable: true, value: 50_000 });
    now += 1_000;
    preview.scrollTop = 80; // b-step
    await scroll(preview);
    expect(doc.documentElement.scrollTop).toBe(STEP * ROW_HEIGHT);
    await scroll(doc); // 브라우저가 알리는 메아리
    expect(preview.scrollTop).toBe(80);
    doc.documentElement.scrollTop = PURPOSE * ROW_HEIGHT;
    await scroll(doc);
    expect(preview.scrollTop).toBe(0);
    for (const [top, expected] of [[STEP * ROW_HEIGHT, 80], [0, 0]]) {
      doc.documentElement.scrollTop = top; // 손으로 이어 굴려 맨 위까지
      await scroll(doc);
      expect(preview.scrollTop).toBe(expected);
    }
  });

  it("stands still for a moment after a press, while the other side brings the paragraph into view", async () => {
    installLayout();
    let now = 10_000;
    vi.spyOn(performance, "now").mockImplementation(() => now);
    const preview = makePreview();
    await mountPane({}, { beside: preview });
    giveHeight();
    const doc = getFrameDoc();
    now += 1_000;
    await press("2.2실행");
    preview.scrollTop = 80;
    await scroll(preview);
    expect(doc.documentElement.scrollTop).toBe(0);
    now += 501;
    await scroll(preview);
    expect(doc.documentElement.scrollTop).toBe(STEP * ROW_HEIGHT);
  });
});

describe("OriginalPane — the hand on the page", () => {
  function countFrom(start: number): (more: number) => void {
    let now = start;
    vi.spyOn(performance, "now").mockImplementation(() => now);
    return (more) => {
      now += more;
    };
  }

  it("keeps still under a press — only the mark moves, even when the block came from far away", async () => {
    installLayout();
    const wait = countFrom(10_000);
    let update: (next: Partial<PaneState>) => Promise<void> = async () => {};
    const mounted = await mountPane({}, { cursorBlockId: "b-goal" });
    update = mounted.update;
    giveHeight();
    const doc = getFrameDoc();
    doc.documentElement.scrollTop = 5_000; // 여기서 누른다 — 그 블록이 온 문단은 멀리 있다
    await dispatchInFrame(doc, new Event("scroll"));
    wait(60_000);
    await press("2.2실행");
    expect(mounted.onSelectLine).toHaveBeenLastCalledWith(12);
    await update({ cursorBlockId: "b-step" });
    expect(readPicked()).toEqual(["p:2.2 실행"]);
    expect(doc.documentElement.scrollTop).toBe(5_000);
    wait(1_001);
    await update({ cursorBlockId: "b-goal" }); // 그 뒤 원문에서 옮긴 커서는 다시 따라간다
    expect(doc.documentElement.scrollTop).toBe(PURPOSE * ROW_HEIGHT + 10 - 150);
  });

  it("does not throw a scroll away when the cursor moves before the browser has told of it", async () => {
    installLayout();
    countFrom(10_000);
    const { update } = await mountPane({}, { cursorBlockId: "b-goal" });
    giveHeight();
    const doc = getFrameDoc();
    doc.documentElement.scrollTop = 900; // 굴림 사건은 다음 틀에야 온다
    await update({ cursorBlockId: "b-step" });
    expect(readPicked()).toEqual(["p:2.2 실행"]);
    expect(doc.documentElement.scrollTop).toBe(900);
  });
});

describe("OriginalPane — pressing the page", () => {
  it("goes to the block of the pressed paragraph, or of the one before it", async () => {
    const { onSelectLine } = await mountPane();
    await press("2.2실행");
    await press("압력"); // 표 안 — 표 블록
    await press("이절차는합성틀표를시험한다."); // 블록의 표에 없는 문단
    expect(onSelectLine.mock.calls).toEqual([[12], [6], [3]]);
  });

  it("goes to the outer table from a cell below a table inside it", async () => {
    const look = findSample("look");
    const find = (text: string) => look.paragraphs.find((paragraph) => paragraph.text === text)?.mark ?? 0;
    const marks = { "b-goal": find("내용"), "b-table": find("탱크"), "b-step": find("표뒤의글") }; // 안쪽 표는 들여오면 바깥 표 뒤의 딴 블록이다
    const { onSelectLine } = await mountPane({ [VIEW]: () => new Response(unpack(look)), [KO]: () => json(200, { marks }) });
    for (const text of ["없음", "300L", "표뒤의글"]) {
      await dispatchInFrame(getFrameDoc().getElementById(`p${find(text)}`)?.parentElement as Element, new MouseEvent("click", { bubbles: true, cancelable: true }));
    }
    expect(onSelectLine.mock.calls).toEqual([[3], [6], [12]]);
  });

  it("leaves the cursor alone while text is being selected", async () => {
    const { onSelectLine } = await mountPane();
    const doc = getFrameDoc();
    vi.spyOn(doc, "getSelection").mockReturnValue({ isCollapsed: false } as Selection);
    await press("2.2실행");
    expect(onSelectLine).not.toHaveBeenCalled();
  });

  it("opens a link in a new tab from this screen — the frame may open none", async () => {
    const opened: string[][] = [];
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function open(this: HTMLAnchorElement) {
      opened.push([this.getAttribute("href") ?? "", this.target, this.rel]);
    });
    const { onSelectLine } = await mountPane();
    const paragraph = getFrameDoc().querySelector("section p") as Element;
    const link = document.createElement("a");
    link.setAttribute("href", "https://example.com/a");
    paragraph.append(link);
    expect(await dispatchInFrame(link, new MouseEvent("click", { bubbles: true, cancelable: true }))).toBe(false); // 틀이 옮겨 가지 않는다
    expect(opened).toEqual([["https://example.com/a", "_blank", "noopener noreferrer"]]);
    expect(onSelectLine).not.toHaveBeenCalled();
  });

  it("passes shortcuts on to the app, and keeps the browser's own when the app wants them", async () => {
    await mountPane();
    const heard: string[] = [];
    const listen = (event: KeyboardEvent) => {
      heard.push(`${event.ctrlKey ? "Ctrl+" : ""}${event.key}`);
      if (event.key === "s") event.preventDefault();
    };
    window.addEventListener("keydown", listen);
    const send = (init: KeyboardEventInit) => dispatchInFrame(getFrameDoc(), new KeyboardEvent("keydown", { bubbles: true, cancelable: true, ...init }));
    expect(await send({ key: "s", ctrlKey: true })).toBe(false); // 브라우저의 "페이지 저장" 창이 뜨지 않는다
    expect(await send({ key: "c", ctrlKey: true })).toBe(true); // 복사는 그대로
    expect(await send({ key: "PageDown" })).toBe(true);
    window.removeEventListener("keydown", listen);
    expect(heard).toEqual(["Ctrl+s", "Ctrl+c"]);
  });
});
