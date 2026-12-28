// 원문 위 의견 표시 시험 — 열린 의견 · 고른 의견을 칠하고, 친 글 · 받은 글을 따라 옮기고, 글 자리를 모르면 문단 첫 줄에, 겹친 자리와 굴릴 자리.
import { EditorState } from "@codemirror/state";
import { EditorView } from "@codemirror/view";
import { afterEach, describe, expect, it, vi } from "vitest";

import { GENERAL_ANCHOR, makeAnchor, makeThread, STALE_ANCHOR } from "@/test-utils/review-fixtures";

import type { ThreadView } from "./api-review";
import { placeReviewThreads, readMarkedThreads, revealReviewThread, reviewMarksExtension, selectReviewThread } from "./cm-review-marks";

const DOC = "# 칭량\n\n칭량은 0.5% 이내로 한다.\n저울을 닦는다.\n";
const WEIGH = DOC.indexOf("0.5%");
const WIPE = DOC.indexOf("닦는다");

/** 원문 자리를 아는 의견 — 글 from부터 quote만큼 */
function makePlaced(id: number, from: number, quote: string, extra: Partial<ThreadView> = {}): ThreadView {
  return makeThread(id, { quote, anchor: makeAnchor(0, quote.length, { block_line: 2, source_from: from, source_to: from + quote.length }), ...extra });
}

function mount(threads: ThreadView[], selectedId: number | null = null, doc = DOC): EditorView {
  const parent = document.createElement("div");
  document.body.append(parent);
  const view = new EditorView({ parent, state: EditorState.create({ doc, extensions: reviewMarksExtension() }) });
  view.dispatch({ effects: [placeReviewThreads.of(threads), selectReviewThread.of(selectedId)] });
  return view;
}

/** 칠한 글 — "의견 id:꼴:글" */
function listMarks(view: EditorView): string[] {
  return [...view.contentDOM.querySelectorAll<HTMLElement>("[data-review-thread]")].map(
    (mark) => `${mark.dataset.reviewThread}:${mark.classList.contains("cm-review-selected") ? "selected" : "open"}:${mark.textContent}`,
  );
}

function listMarkedLines(view: EditorView): (string | null)[] {
  return [...view.contentDOM.querySelectorAll(".cm-review-line")].map((line) => line.textContent);
}

afterEach(() => {
  vi.restoreAllMocks();
  document.body.replaceChildren();
});

describe("review marks — what is painted", () => {
  it("paints open comments, the chosen one strongly, and closed ones only when chosen", () => {
    const threads = [makePlaced(1, WEIGH, "0.5%"), makePlaced(2, WIPE, "닦는다", { state: "resolved" })];
    const view = mount(threads);
    expect(listMarks(view)).toEqual(["1:open:0.5%"]);
    view.dispatch({ effects: selectReviewThread.of(2) });
    expect(listMarks(view)).toEqual(["1:open:0.5%", "2:selected:닦는다"]);
    view.dispatch({ effects: selectReviewThread.of(1) });
    expect(listMarks(view)).toEqual(["1:selected:0.5%"]);
  });

  it("marks only the first line of the paragraph when the place in it is not known, and nothing for the whole document", () => {
    const threads = [makeThread(1, { anchor: { ...STALE_ANCHOR, block_line: 2 } }), makeThread(2, { anchor: GENERAL_ANCHOR, quote: "" })];
    const view = mount(threads);
    expect(listMarks(view)).toEqual([]);
    expect(listMarkedLines(view)).toEqual([]);
    view.dispatch({ effects: selectReviewThread.of(1) });
    expect(listMarkedLines(view)).toEqual(["칭량은 0.5% 이내로 한다."]);
    view.dispatch({ effects: selectReviewThread.of(2) });
    expect(listMarkedLines(view)).toEqual([]);
  });

  it("does not bring the editor down for a place outside the text", () => {
    const view = mount([makePlaced(1, DOC.length - 2, "길게 넘치는 글")]);
    view.dispatch({ changes: { from: 0, insert: "앞 " } }); // 넘친 자리를 그대로 두면 다음 타자가 던져 아무것도 칠 수 없다
    expect(listMarks(view)).toHaveLength(1);
  });

  it("takes the comments in any order — outdated ones come last whatever their place", () => {
    const view = mount([makePlaced(2, WIPE, "닦는다"), makePlaced(1, WEIGH, "0.5%")]);
    expect(listMarks(view)).toEqual(["1:open:0.5%", "2:open:닦는다"]);
  });
});

describe("review marks — following the text", () => {
  it("moves with typing before it, grows with typing inside, and leaves out typing at its edges", () => {
    const view = mount([makePlaced(1, WEIGH, "0.5%")]);
    view.dispatch({ changes: { from: 0, insert: "앞 글\n" } });
    expect(listMarks(view)).toEqual(["1:open:0.5%"]);
    const at = view.state.doc.toString().indexOf("0.5%");
    view.dispatch({ changes: { from: at + 3, insert: "0" } });
    expect(listMarks(view)).toEqual(["1:open:0.50%"]);
    view.dispatch({ changes: [{ from: at, insert: "±" }, { from: at + 5, insert: "!" }] });
    expect(listMarks(view)).toEqual(["1:open:0.50%"]);
  });

  it("stays on the words the server put in place of the chosen ones", () => {
    const view = mount([makePlaced(1, WEIGH, "0.5%")], 1);
    view.dispatch({ changes: { from: WEIGH, to: WEIGH + 4, insert: "0.3 퍼센트" } });
    expect(listMarks(view)).toEqual(["1:selected:0.3 퍼센트"]);
  });

  it("does not turn over when text wider than the marked words is replaced", () => {
    const view = mount([makePlaced(1, WEIGH, "0.5%")], 1);
    view.dispatch({ changes: { from: WEIGH - 1, to: WEIGH + 5, insert: "새 글" } });
    expect(listMarks(view)).toEqual([]);
    expect(listMarkedLines(view)).toEqual(["칭량은새 글이내로 한다."]);
  });

  it("stays with its paragraph when a new one is put in front of it", () => {
    const view = mount([makeThread(1, { anchor: { ...STALE_ANCHOR, block_line: 2 } })], 1);
    view.dispatch({ changes: { from: DOC.indexOf("칭량은"), insert: "새 문단\n\n" } });
    expect(listMarkedLines(view)).toEqual(["칭량은 0.5% 이내로 한다."]);
  });

  it("follows the paragraph line, and falls back to its line when the words are deleted", () => {
    const view = mount([makeThread(1, { anchor: { ...STALE_ANCHOR, block_line: 2 } }), makePlaced(2, WIPE, "닦는다")], 1);
    view.dispatch({ changes: { from: 0, insert: "앞 글\n" } });
    view.dispatch({ changes: { from: view.state.doc.line(4).from, insert: "먼저 " } });
    expect(listMarkedLines(view)).toEqual(["먼저 칭량은 0.5% 이내로 한다."]);

    const at = view.state.doc.toString().indexOf("닦는다");
    view.dispatch({ changes: { from: at, to: at + 3 }, effects: selectReviewThread.of(2) });
    expect(listMarks(view)).toEqual([]);
    expect(listMarkedLines(view)).toEqual(["저울을 ."]);
  });
});

describe("review marks — finding them", () => {
  it("reads every comment on the pressed text, the inner one first", () => {
    const view = mount([makePlaced(1, WEIGH - 4, "칭량은 0.5% 이내로"), makePlaced(2, WEIGH, "0.5%")]);
    const inner = [...view.contentDOM.querySelectorAll("[data-review-thread]")].find((mark) => mark.textContent === "0.5%");
    expect(inner && readMarkedThreads(inner)).toEqual([2, 1]);
    expect(readMarkedThreads(view.contentDOM)).toEqual([]);
  });

  it("scrolls to the words, or to the paragraph line when it was not placed yet", () => {
    // jsdom에는 글 범위의 자리 재기가 없다 — CodeMirror가 다음 틀에서 잰다
    Range.prototype.getClientRects ??= () => document.createElement("span").getClientRects();
    const view = mount([makePlaced(1, WEIGH, "0.5%")]);
    const scrollIntoView = vi.spyOn(EditorView, "scrollIntoView");
    const readRange = () => {
      const range = scrollIntoView.mock.lastCall?.[0];
      return typeof range === "object" ? [range.from, range.to, range.head] : range;
    };
    revealReviewThread(view, makePlaced(1, WEIGH, "0.5%"));
    expect(readRange()).toEqual([WEIGH, WEIGH + 4, WEIGH]);
    expect(scrollIntoView.mock.lastCall?.[1]).toMatchObject({ y: "nearest" }); // 이미 보이면 움직이지 않는다
    revealReviewThread(view, makePlaced(9, WIPE, "닦는다"));
    expect(readRange()).toEqual([DOC.indexOf("칭량은"), DOC.indexOf("칭량은"), DOC.indexOf("칭량은")]);
    scrollIntoView.mockClear();
    revealReviewThread(view, makeThread(10, { anchor: GENERAL_ANCHOR }));
    expect(scrollIntoView).not.toHaveBeenCalled();
    revealReviewThread(view, makeThread(11, { anchor: { ...STALE_ANCHOR, block_line: 99 } })); // 그 사이 줄을 많이 지웠다
    expect(readRange()).toEqual([DOC.length, DOC.length, DOC.length]);
  });
});
