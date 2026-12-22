// 편집 화면의 검토 이음 시험 — 진짜 React · CodeMirror(jsdom)에서 오른쪽 칸 바꾸기, 원문 칠하기와 카드 잇기, 받기(친 글 먼저 저장 · 잠금 · 되돌리기 기록 비움 · 잠긴 사이 끝난 그림 올리기 · 거절 · 충돌 · 끊긴 답), 미리보기에서 골라 의견 남기기, 차수 칩 · 메뉴, 얼리기 앞의 의견 보기를 fetch 스텁으로 본다.
import { EditorView } from "@codemirror/view";
import { act } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { RevisionAction, RevisionDetail, SourceView } from "@/lib/api-documents";
import type { AppliedView, ReviewOverview, ThreadView } from "@/lib/api-review";
import { MESSAGES } from "@/lib/i18n-messages";
import { PREVIEW_DELAY_MS } from "@/lib/use-preview";
import { changeValue, clickTestId, findTestId, hasTestId, installDomHarness, json, listCalls, readTestId, renderUi, settle, stubApi } from "@/test-utils/dom-harness";
import { GENERAL_ANCHOR, makeAnchor, makeOverview, makeRound, makeThread } from "@/test-utils/review-fixtures";
import { installRangeBoxes, readBody, returnToTab } from "@/test-utils/review-page";

import { SourceEditor } from "./source-editor";

installDomHarness();

const TEXT = "칭량은 ±0.5% 이내로 한다. {#b-aaaa}\n\n저울을 닦는다. {#b-bbbb}\n";
const SAVE = "PUT /api/revisions/7/sources/ko";
const PREVIEW = "POST /api/revisions/7/preview";
const REVIEW = "GET /api/revisions/7/review";
const THREADS = "GET /api/revisions/7/review/threads?lang=ko";
const NEW_THREAD = "POST /api/revisions/7/review/threads";
const ACCEPT = "POST /api/review/threads/1/accept";
const UNACCEPT = "POST /api/review/threads/1/unaccept";
const BACKGROUND_READS: ReadonlySet<string> = new Set([PREVIEW, REVIEW, THREADS]);

const HTML = '<p data-line="0" data-block-id="b-aaaa">칭량은 ±0.5% 이내로 한다.</p><p data-line="2" data-block-id="b-bbbb">저울을 닦는다.</p>';
const BLOCKS = [
  { id: "b-aaaa", kind: "paragraph", line_start: 0, line_end: 1 },
  { id: "b-bbbb", kind: "paragraph", line_start: 2, line_end: 3 },
];

/** 원문 text에서 quote를 찾아 단 의견 — 서버가 푼 자리처럼 */
function placeIn(text: string, id: number, quote: string, extra: Partial<ThreadView> = {}): ThreadView {
  const from = text.indexOf(quote);
  const line = text.slice(0, from).split("\n").length - 1;
  return makeThread(id, {
    revision_id: 7,
    quote,
    anchor: makeAnchor(0, quote.length, { block_id: line === 0 ? "b-aaaa" : "b-bbbb", block_line: line, source_from: from, source_to: from + quote.length }),
    ...extra,
  });
}

const SUGGESTION: Partial<ThreadView> = { kind: "suggestion", suggestion_text: "±0.3%", actions: ["accept", "reject", "resolve", "reply"] };

/** 서버가 가진 것 — 시험이 바꾸면 다음 읽기에 나간다 */
interface ServerState {
  version: number;
  threads: ThreadView[];
  overview: ReviewOverview;
}

interface MountOptions extends Partial<ServerState> {
  source?: Partial<SourceView>;
  revision?: Partial<RevisionDetail>;
  routes?: Parameters<typeof stubApi>[0];
  props?: Partial<Parameters<typeof SourceEditor>[0]>;
}

function makeRevision(extra: Partial<RevisionDetail> = {}): RevisionDetail {
  return {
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
    review: { round: null, open_counts: { ko: 9 } },
    ...extra,
  };
}

async function mountEditor({ source, revision, routes = {}, props, ...given }: MountOptions = {}) {
  const server: ServerState = { version: 1, threads: [], overview: makeOverview({ rounds: [makeRound()], actions: ["comment"] }), ...given };
  const fetchMock = stubApi({
    [PREVIEW]: () => json(200, { html: HTML, checks: [], blocks: BLOCKS }),
    [REVIEW]: () => json(200, server.overview),
    [THREADS]: () => json(200, { versions: { ko: server.version }, threads: server.threads }),
    [SAVE]: () => {
      server.version += 1;
      return json(200, { version: server.version, id_edits: [], saved_at: "2026-12-22T15:01:00+09:00" });
    },
    ...routes,
  });
  const handlers = { onOpenThread: vi.fn(), onReload: vi.fn() };
  await renderUi(
    <SourceEditor
      revision={makeRevision(revision)}
      header={{ crumbs: [], title: "칭량", meta: null }}
      source={{ lang: "ko", source: TEXT, version: 1, author_login: "qa.jung", author_name: "Minseo Jung", updated_at: "2026-12-22T12:00:00+09:00", can_write: true, ...source }}
      onRevisionChanged={() => {}}
      onOpenedNext={() => {}}
      onOpenSource={() => {}}
      onOpenPairs={() => {}}
      onLanguageAdded={async () => {}}
      {...handlers}
      {...props}
    />,
  );
  const content = document.querySelector<HTMLElement>(".cm-content");
  const view = content ? EditorView.findFromDOM(content) : null;
  if (!view) throw new Error("the editor was not mounted");
  return { view, server, fetchMock, handlers };
}

/** 사람이 한 일의 요청만 — 화면이 스스로 읽는 것은 뺀다 */
function listWrites(fetchMock: ReturnType<typeof stubApi>): string[] {
  return listCalls(fetchMock).filter((key) => !BACKGROUND_READS.has(key));
}

function countCalls(fetchMock: ReturnType<typeof stubApi>, key: string): number {
  return listCalls(fetchMock).filter((call) => call === key).length;
}

async function type(view: EditorView, from: number, insert: string) {
  await act(async () => view.dispatch({ changes: { from, insert }, userEvent: "input.type" }));
}

async function press(target: HTMLElement | Window, key: string) {
  await act(async () => {
    target.dispatchEvent(new KeyboardEvent("keydown", { key, code: `Key${key.toUpperCase()}`, ctrlKey: true, bubbles: true, cancelable: true }));
  });
  await settle();
}

/** 원문에 칠한 글 — "의견 id:꼴:글" */
function listMarks(): string[] {
  return [...document.querySelectorAll<HTMLElement>(".cm-content [data-review-thread]")].map(
    (mark) => `${mark.dataset.reviewThread}:${mark.classList.contains("cm-review-selected") ? "selected" : "open"}:${mark.textContent}`,
  );
}

/** 미리보기 블록의 글을 긁는다 — 누름 · 고르기 · 뗌 */
async function pickInPreview(blockId: string, start: number, end: number) {
  const node = findTestId("preview-pane").querySelector(`[data-block-id="${blockId}"]`)?.firstChild;
  if (!node) throw new Error(`${blockId} is not in the preview`);
  await act(async () => {
    node.parentElement?.dispatchEvent(new Event("pointerdown", { bubbles: true }));
    document.getSelection()?.setBaseAndExtent(node, start, node, end);
    node.parentElement?.dispatchEvent(new Event("pointerup", { bubbles: true }));
  });
  await settle();
}

beforeEach(installRangeBoxes); // CodeMirror의 굴리기와 고른 글 옆 도구의 자리가 쓴다

describe("SourceEditor — preview and comments share the right pane", () => {
  it("starts with the preview, counts the open comments and keeps both alive when switching", async () => {
    await mountEditor({ threads: [placeIn(TEXT, 1, "±0.5%", SUGGESTION), placeIn(TEXT, 2, "닦는다", { state: "resolved" })] });
    expect(findTestId("editor-side-preview").getAttribute("aria-pressed")).toBe("true");
    expect(readTestId("editor-thread-count")).toBe("1");
    expect(findTestId("review-panel").closest(".hidden")).not.toBeNull();

    await clickTestId("editor-side-threads");
    expect(findTestId("editor-side-threads").getAttribute("aria-pressed")).toBe("true");
    expect(findTestId("review-panel").closest(".hidden")).toBeNull();
    expect(findTestId("preview-pane").className).toContain("invisible"); // 자리는 지킨다 — 굴림 맞춤이 계속 잰다
    expect(findTestId("preview-pane").hidden).toBe(false);

    await clickTestId("review-card-suggestion-1");
    await changeValue("review-reply-input-1", "쓰던 답글");
    await clickTestId("editor-side-preview");
    await clickTestId("editor-side-threads");
    expect(findTestId<HTMLTextAreaElement>("review-reply-input-1").value).toBe("쓰던 답글");
  });

  it("hides the whole pane with the toggle, and the count comes from the revision until the comments arrive", async () => {
    await mountEditor({ routes: { [THREADS]: () => new Promise<Response>(() => {}) } });
    expect(readTestId("editor-thread-count")).toBe("9");
    await clickTestId("preview-toggle");
    expect(findTestId("editor-side-threads").closest(".hidden")).not.toBeNull();
  });
});

describe("SourceEditor — comments on the source", () => {
  it("paints open comments, the chosen card strongly, and picks the card of pressed text only while the comments are shown", async () => {
    await mountEditor({ threads: [placeIn(TEXT, 1, "±0.5%", SUGGESTION), placeIn(TEXT, 2, "닦는다")] });
    expect(listMarks()).toEqual(["1:open:±0.5%", "2:open:닦는다"]);
    const pressMark = async (id: number) => {
      await act(async () => document.querySelector<HTMLElement>(`.cm-content [data-review-thread="${id}"]`)?.click());
      await settle();
    };
    await pressMark(2);
    expect(listMarks()).toEqual(["1:open:±0.5%", "2:open:닦는다"]);

    await clickTestId("editor-side-threads");
    await pressMark(2);
    expect(findTestId("review-card-2").dataset.selected).toBe("true");
    expect(listMarks()).toEqual(["1:open:±0.5%", "2:selected:닦는다"]);
    await clickTestId("review-card-suggestion-1");
    expect(listMarks()).toEqual(["1:selected:±0.5%", "2:open:닦는다"]);
    await clickTestId("editor-side-preview");
    expect(listMarks()).toEqual(["1:open:±0.5%", "2:open:닦는다"]);
  });

  it("does not place comments of another text — it waits for the next save and reads them again", async () => {
    let answer: (response: Response) => void = () => {};
    const { view, server, fetchMock } = await mountEditor({ threads: [placeIn(TEXT, 1, "±0.5%")], routes: { [THREADS]: () => new Promise<Response>((resolve) => (answer = resolve)) } });
    await type(view, 0, "먼저 "); // 의견이 오기 전에 쳤다
    await act(async () => answer(json(200, { versions: { ko: 1 }, threads: server.threads })));
    await settle();
    expect(listMarks()).toEqual([]);

    await press(window, "s");
    expect(countCalls(fetchMock, THREADS)).toBe(2);
    await act(async () => answer(json(200, { versions: { ko: 2 }, threads: [placeIn(view.state.doc.toString(), 1, "±0.5%")] })));
    await settle();
    expect(listMarks()).toEqual(["1:open:±0.5%"]);
  });

  it("follows the typing until then, and says when a comment lost its place", async () => {
    const { view, server } = await mountEditor({ threads: [placeIn(TEXT, 1, "±0.5%")] });
    await clickTestId("editor-side-threads");
    await type(view, 0, "먼저 ");
    expect(listMarks()).toEqual(["1:open:±0.5%"]);

    server.threads = [placeIn(TEXT, 1, "±0.5%", { anchor: { ...GENERAL_ANCHOR, state: "stale", reason: "text_changed", block_id: "b-aaaa", block_line: 0 } })];
    await press(window, "s");
    expect(findTestId("review-card-1").dataset.anchor).toBe("stale");
    expect(listMarks()).toEqual([]);
    await clickTestId("review-card-quote-1");
    expect(document.querySelector(".cm-review-line")?.textContent).toContain("먼저 칭량은");
  });

  it("does not read the comments on every save of a revision that was never reviewed", async () => {
    const { view, fetchMock } = await mountEditor({ overview: makeOverview({ actions: ["open_round"] }) });
    await type(view, 0, "먼저 ");
    await press(window, "s");
    expect(listWrites(fetchMock)).toEqual([SAVE]);
    expect(countCalls(fetchMock, THREADS)).toBe(1);
  });

  it("opens on the comment the address asks for", async () => {
    const scrollIntoView = vi.spyOn(EditorView, "scrollIntoView");
    await mountEditor({ threads: [placeIn(TEXT, 1, "±0.5%"), placeIn(TEXT, 2, "닦는다")], props: { requestedThreadId: 2 } });
    expect(findTestId("editor-side-threads").getAttribute("aria-pressed")).toBe("true");
    expect(findTestId("review-card-2").dataset.selected).toBe("true");
    expect(listMarks()).toEqual(["1:open:±0.5%", "2:selected:닦는다"]);
    const range = scrollIntoView.mock.lastCall?.[0];
    expect(typeof range === "object" ? range.from : range).toBe(TEXT.indexOf("닦는다"));
  });
});

describe("SourceEditor — accepting a suggestion", () => {
  /** 받은 뒤의 서버 — 새 글 위의 자리로 */
  function applySuggestion(server: ServerState, text: string): AppliedView {
    const start = text.indexOf("0.5%");
    const next = text.replace("±0.5%", "±0.3%");
    server.version += 1;
    server.threads = [placeIn(next, 1, "±0.3%", { ...SUGGESTION, quote: "±0.5%", state: "accepted", actions: ["unaccept", "reply"] })];
    return { thread: server.threads[0], version: server.version, edits: [{ start: start + 2, end: start + 3, text: "3" }], saved_at: "2026-12-22T15:02:00+09:00" };
  }

  it("saves the typing first, locks the source while it waits, and puts the words in as saved text", async () => {
    let answer: (response: Response) => void = () => {};
    const { view, server, fetchMock } = await mountEditor({
      threads: [placeIn(TEXT, 1, "±0.5%", SUGGESTION)],
      routes: { [ACCEPT]: () => new Promise<Response>((resolve) => (answer = resolve)) },
    });
    await clickTestId("editor-side-threads");
    await type(view, 0, "먼저 ");
    const typed = view.state.doc.toString();
    await clickTestId("review-action-accept-1");
    expect(listWrites(fetchMock)).toEqual([SAVE, ACCEPT]);
    expect(readBody(fetchMock, SAVE)).toEqual({ source: typed, base_version: 1 });
    expect(readBody(fetchMock, ACCEPT)).toEqual({ version: 2, suggestion_text: "±0.3%" });
    expect(view.state.readOnly).toBe(true);
    expect(findTestId<HTMLButtonElement>("renumber-run").disabled).toBe(true);
    expect(view.state.doc.toString()).toBe(typed);

    await act(async () => answer(json(200, applySuggestion(server, typed))));
    await settle();
    const accepted = typed.replace("±0.5%", "±0.3%");
    expect(view.state.doc.toString()).toBe(accepted);
    expect(view.state.readOnly).toBe(false);
    expect(readTestId("editor-save-status")).toBe("Saved 15:02");
    expect(findTestId("review-card-1").dataset.state).toBe("accepted");
    expect(hasTestId("review-action-unaccept-1")).toBe(true);
    expect(listMarks()).toEqual(["1:selected:±0.3%"]);
    expect(countCalls(fetchMock, THREADS)).toBe(2); // 열 때 · 받은 뒤 — 이어지는 저장과 받기 사이에는 읽지 않는다

    await press(view.contentDOM, "z"); // 받기 앞의 타자는 되돌리지 않는다 — 받은 글과 겹쳤으면 글이 깨진다
    expect(view.state.doc.toString()).toBe(accepted);
    await type(view, 0, "더 ");
    await press(view.contentDOM, "z"); // 그 뒤에 친 것은 되돌린다
    expect(view.state.doc.toString()).toBe(accepted);
    await type(view, 0, "더 ");
    await press(window, "s");
    expect(readBody(fetchMock, SAVE)).toEqual({ source: `더 ${accepted}`, base_version: 3 });
  });

  it("undoes an accept the same way", async () => {
    const accepted = TEXT.replace("±0.5%", "±0.3%");
    const { view, server, fetchMock } = await mountEditor({
      source: { source: accepted },
      threads: [placeIn(accepted, 1, "±0.3%", { ...SUGGESTION, quote: "±0.5%", state: "accepted", actions: ["unaccept"] })],
      routes: {
        [UNACCEPT]: () => {
          server.version = 2;
          server.threads = [placeIn(TEXT, 1, "±0.5%", SUGGESTION)];
          const start = accepted.indexOf("3%");
          return json(200, { thread: server.threads[0], version: 2, edits: [{ start, end: start + 1, text: "5" }], saved_at: "2026-12-22T15:02:00+09:00" });
        },
      },
      props: { requestedThreadId: 1 },
    });
    await clickTestId("review-action-unaccept-1");
    expect(readBody(fetchMock, UNACCEPT)).toEqual({ version: 1 });
    expect(view.state.doc.toString()).toBe(TEXT);
    expect(findTestId("review-card-1").dataset.state).toBe("open");
    expect(readTestId("editor-save-status")).toBe("Saved 15:02");
  });

  it("shows the new suggestion and leaves the source alone when the reviewer changed it meanwhile", async () => {
    const { view, server, fetchMock } = await mountEditor({
      threads: [placeIn(TEXT, 1, "±0.5%", SUGGESTION)],
      routes: {
        [ACCEPT]: () => {
          server.threads = [placeIn(TEXT, 1, "±0.5%", { ...SUGGESTION, suggestion_text: "±0.2%" })];
          return json(409, { detail: { code: "review_suggestion_changed" } });
        },
      },
    });
    await clickTestId("editor-side-threads");
    await clickTestId("review-action-accept-1");
    expect(view.state.doc.toString()).toBe(TEXT);
    expect(view.state.readOnly).toBe(false);
    expect(readTestId("review-card-error-1")).toBe(MESSAGES.en["rule.review_suggestion_changed"]);
    expect(findTestId("review-card-suggestion-1").querySelector("ins")?.textContent).toBe("±0.2%");
    expect(readTestId("editor-save-status")).toContain("Saved");

    server.threads = [placeIn(TEXT, 1, "±0.5%", { ...SUGGESTION, suggestion_text: "±0.2%" })];
    await clickTestId("review-action-accept-1");
    expect(readBody(fetchMock, ACCEPT)).toEqual({ version: 1, suggestion_text: "±0.2%" });
  });

  it("does not ask for it when the typing could not be saved, and unlocks the source", async () => {
    const { view, fetchMock } = await mountEditor({
      threads: [placeIn(TEXT, 1, "±0.5%", SUGGESTION)],
      routes: { [SAVE]: () => json(422, { detail: [{ type: "string_too_long", loc: ["body", "source"], msg: "too long" }] }) },
    });
    await clickTestId("editor-side-threads");
    await type(view, 0, "먼저 ");
    await clickTestId("review-action-accept-1");
    expect(listWrites(fetchMock)).toEqual([SAVE]);
    expect(readTestId("review-card-error-1")).toBe(`Your latest typing could not be saved first — ${MESSAGES.en["status.422"]}`); // 제안이 거절된 것이 아니다
    expect(view.state.readOnly).toBe(false);
    expect(view.state.doc.toString()).toBe(`먼저 ${TEXT}`);
  });

  it("puts in a picture that finished uploading while it waited, once the source is open again", async () => {
    let answer: (response: Response) => void = () => {};
    let finishUpload: (response: Response) => void = () => {};
    const { view, server } = await mountEditor({
      threads: [placeIn(TEXT, 1, "±0.5%", SUGGESTION)],
      routes: {
        [ACCEPT]: () => new Promise<Response>((resolve) => (answer = resolve)),
        "POST /api/documents/3/assets": () => new Promise<Response>((resolve) => (finishUpload = resolve)),
      },
    });
    await clickTestId("editor-side-threads");
    const paste = new Event("paste", { bubbles: true, cancelable: true });
    Object.defineProperty(paste, "clipboardData", { value: { files: [new File(["png"], "p.png", { type: "image/png" })], getData: () => "" } });
    await act(async () => {
      view.dispatch({ selection: { anchor: TEXT.length } });
      view.contentDOM.dispatchEvent(paste);
    });
    await clickTestId("review-action-accept-1");
    await act(async () => finishUpload(json(201, { id: "a-abcd1234", media_type: "image/png", filename: "p.png", size: 3 })));
    await settle();
    expect(view.state.doc.toString()).toBe(TEXT);
    expect(hasTestId("paste-uploading")).toBe(true); // 아직 넣는 중이다 — 못 넣은 것이 아니다

    await act(async () => answer(json(200, applySuggestion(server, TEXT))));
    await settle();
    expect(view.state.doc.toString()).toBe(`${TEXT.replace("±0.5%", "±0.3%")}\n![](asset:a-abcd1234)`);
    expect(hasTestId("paste-uploading")).toBe(false);
  });

  describe("when only the answer is lost", () => {
    /** 받기의 답이 오다 끊긴다 — 서버는 이미 썼거나(isWritten) 닿지도 못했다. reread는 그 뒤 의견을 다시 읽는 답(시험이 붙들거나 끊는다) */
    async function acceptAndLoseAnswer(isWritten: boolean, reread: (answer: () => Response) => Response | Promise<Response> = (answer) => answer(), routes: MountOptions["routes"] = {}) {
      let isLost = false;
      const suggestion = placeIn(TEXT, 1, "±0.5%", SUGGESTION);
      const mounted = await mountEditor({
        threads: [suggestion],
        routes: {
          [ACCEPT]: () => {
            isLost = true;
            if (isWritten) applySuggestion(mounted.server, TEXT);
            throw new TypeError("network down");
          },
          [THREADS]: () => (isLost ? reread(() => json(200, { versions: { ko: mounted.server.version }, threads: mounted.server.threads })) : json(200, { versions: { ko: 1 }, threads: [suggestion] })),
          ...routes,
        },
      });
      await clickTestId("editor-side-threads");
      await clickTestId("review-action-accept-1");
      return mounted;
    }

    it("opens the saved text again when the server did write it", async () => {
      const { view, handlers } = await acceptAndLoseAnswer(true);
      expect(handlers.onReload).toHaveBeenCalledTimes(1);
      expect(view.state.readOnly).toBe(true); // 새 글로 열릴 때까지 — 그 사이 친 글은 덮인다
      expect(findTestId("review-card-1").dataset.state).toBe("accepted");
    });

    it("leaves the source alone when it did not, and says it may be done already", async () => {
      const { view, handlers } = await acceptAndLoseAnswer(false);
      expect(readTestId("review-card-error-1")).toBe(MESSAGES.en["review.answer-lost"]);
      expect(handlers.onReload).not.toHaveBeenCalled();
      expect(view.state.readOnly).toBe(false);
    });

    it("finds out later when the comments could not be read either", async () => {
      let isDown = true;
      const { view, handlers } = await acceptAndLoseAnswer(true, (answer) => {
        if (isDown) throw new TypeError("network down");
        return answer();
      });
      expect(handlers.onReload).not.toHaveBeenCalled();
      expect(view.state.readOnly).toBe(false);
      isDown = false;
      await returnToTab();
      expect(handlers.onReload).toHaveBeenCalledTimes(1);
    });

    it("does not throw away what was typed meanwhile — the conflict bar takes over", async () => {
      let release: () => void = () => {};
      const { view, handlers } = await acceptAndLoseAnswer(true, (answer) => new Promise<Response>((resolve) => (release = () => resolve(answer()))), {
        [SAVE]: () => json(409, { detail: { code: "version_conflict", current_version: 2 } }),
      });
      await type(view, 0, "먼저 ");
      await act(async () => release());
      await settle();
      expect(handlers.onReload).not.toHaveBeenCalled();
      await press(window, "s");
      expect(hasTestId("editor-conflict")).toBe(true);
      expect(view.state.doc.toString()).toBe(`먼저 ${TEXT}`);
    });
  });

  it("goes to the conflict bar when the source was changed elsewhere", async () => {
    const { view } = await mountEditor({
      threads: [placeIn(TEXT, 1, "±0.5%", SUGGESTION)],
      routes: { [ACCEPT]: () => json(409, { detail: { code: "version_conflict", current_version: 5 } }) },
    });
    await clickTestId("editor-side-threads");
    await clickTestId("review-action-accept-1");
    expect(readTestId("editor-conflict")).toContain("now version 5");
    expect(view.state.doc.toString()).toBe(TEXT);
  });
});

describe("SourceEditor — leaving a comment", () => {
  const ANSWER = placeIn(TEXT, 8, "±0.5%", { messages: [] });

  it("turns text picked in the preview into a comment, on the saved text", async () => {
    const { view, server, fetchMock } = await mountEditor({
      routes: {
        [NEW_THREAD]: () => {
          server.threads = [ANSWER];
          return json(201, ANSWER);
        },
      },
    });
    await type(view, TEXT.length, "끝\n");
    await pickInPreview("b-aaaa", 4, 9);
    expect(document.getSelection()?.toString()).toBe("±0.5%"); // 고른 채로 남아 복사할 수 있다
    expect(hasTestId("review-toolbar-suggest")).toBe(false); // 작성자는 원문을 바로 고친다 — 서버가 suggest를 주지 않는다

    await clickTestId("review-toolbar-comment");
    expect(findTestId("editor-side-threads").getAttribute("aria-pressed")).toBe("true");
    expect(readTestId("review-compose-quote")).toBe("±0.5%");
    await changeValue("review-compose-body", "근거를 적어 주세요");
    await clickTestId("review-compose-submit");
    expect(listWrites(fetchMock)).toEqual([SAVE, NEW_THREAD]);
    expect(readBody(fetchMock, NEW_THREAD)).toEqual({
      lang: "ko",
      kind: "comment",
      anchor: { block_id: "b-aaaa", quote: "±0.5%", prefix: "칭량은 ", suffix: " 이내로 한다.", start: 4 },
      suggestion_text: null,
      body: "근거를 적어 주세요",
    });
    expect(hasTestId("review-compose")).toBe(false);
    expect(findTestId("review-card-8").dataset.selected).toBe("true");
    expect(document.activeElement).toBe(findTestId("review-card-8")); // 쓰기 칸이 사라진 뒤에도 글쇠로 이어 갈 자리
  });

  it("starts no other comment until the answer is here, and keeps the text picked meanwhile", async () => {
    let answer: (response: Response) => void = () => {};
    await mountEditor({ threads: [placeIn(TEXT, 1, "±0.5%")], routes: { [NEW_THREAD]: () => new Promise<Response>((resolve) => (answer = resolve)) } });
    await clickTestId("editor-side-threads");
    await clickTestId("review-general-add");
    await changeValue("review-compose-body", "약어 목록");
    await clickTestId("review-compose-submit");
    expect(findTestId<HTMLButtonElement>("review-general-add").disabled).toBe(true);
    expect(findTestId<HTMLButtonElement>("review-paragraph-add").disabled).toBe(true);

    await clickTestId("review-card-1");
    await clickTestId("editor-side-preview");
    await pickInPreview("b-bbbb", 4, 7);
    expect(hasTestId("review-toolbar")).toBe(false);
    await act(async () => answer(json(201, ANSWER)));
    await settle();
    expect(findTestId("review-card-1").dataset.selected).toBe("true"); // 기다리는 사이 고른 카드를 빼앗지 않는다
    await clickTestId("review-toolbar-comment"); // 골라 둔 글은 그대로라 이제 쓸 수 있다
    expect(readTestId("review-compose-quote")).toBe("닦는다");
    expect(findTestId<HTMLTextAreaElement>("review-compose-body").value).toBe(""); // 간 글을 이어받지 않는다
  });

  it("puts the cursor in the writing box again when the same words are picked again", async () => {
    await mountEditor();
    await pickInPreview("b-aaaa", 4, 9);
    await clickTestId("review-toolbar-comment");
    await changeValue("review-compose-body", "쓰던 글");
    await clickTestId("editor-side-preview");
    await act(async () => findTestId("editor-side-preview").focus()); // 누르면 포커스가 옮겨 간다 — jsdom의 click()은 옮기지 않는다
    await pickInPreview("b-aaaa", 4, 9);
    await clickTestId("review-toolbar-comment");
    expect(document.activeElement).toBe(findTestId("review-compose-body"));
    expect(findTestId<HTMLTextAreaElement>("review-compose-body").value).toBe("쓰던 글");
  });

  it("keeps a comment that can no longer be sent, read only, when the round closes meanwhile", async () => {
    const { server } = await mountEditor({
      routes: {
        [NEW_THREAD]: () => {
          server.overview = makeOverview();
          return json(409, { detail: { code: "review_round_closed" } });
        },
      },
    });
    await clickTestId("editor-side-threads");
    await clickTestId("review-general-add");
    await changeValue("review-compose-body", "약어 목록");
    await clickTestId("review-compose-submit");
    expect(readTestId("review-compose-error")).toBe(MESSAGES.en["rule.review_round_closed"]);
    expect(readTestId("review-compose-locked")).toContain(MESSAGES.en["review.readonly.no-round"]);
    expect(findTestId<HTMLTextAreaElement>("review-compose-body").readOnly).toBe(true);
    expect(findTestId<HTMLTextAreaElement>("review-compose-body").value).toBe("약어 목록");
  });

  it("comments on the paragraph under the cursor, or on the whole document", async () => {
    const moved = BLOCKS.map((block) => ({ ...block, line_start: block.line_start + 2, line_end: block.line_end + 2 }));
    const { view, fetchMock } = await mountEditor({
      routes: {
        [NEW_THREAD]: () => json(201, ANSWER),
        [PREVIEW]: (init) => json(200, { html: HTML, checks: [], blocks: String(init?.body).includes("앞 문단") ? moved : BLOCKS }),
      },
    });
    await clickTestId("editor-side-threads");
    await act(async () => view.dispatch({ selection: { anchor: TEXT.indexOf("\n") + 1 } })); // 문단 사이 빈 줄
    expect(findTestId<HTMLButtonElement>("review-paragraph-add").disabled).toBe(true);
    await act(async () => view.dispatch({ selection: { anchor: TEXT.indexOf("닦는다") } }));
    await type(view, 0, "앞 문단\n\n"); // 미리보기는 아직 앞의 글이다 — 커서의 문단은 친 글만큼 밀린 자리에서 찾는다
    expect(findTestId<HTMLButtonElement>("review-paragraph-add").disabled).toBe(false);
    await clickTestId("review-paragraph-add");
    expect(readTestId("review-compose")).toContain("Comment on the paragraph at line 3");
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, PREVIEW_DELAY_MS + 50));
    });
    expect(readTestId("review-compose")).toContain("Comment on the paragraph at line 5"); // 미리보기가 따라오면 줄 번호도
    await changeValue("review-compose-body", "무엇으로?");
    await clickTestId("review-compose-submit");
    expect(readBody(fetchMock, NEW_THREAD)).toMatchObject({ anchor: { block_id: "b-bbbb", quote: "", prefix: "", suffix: "", start: 0 }, body: "무엇으로?" });

    await clickTestId("review-general-add");
    await changeValue("review-compose-body", "약어 목록");
    await clickTestId("review-compose-submit");
    expect(readBody(fetchMock, NEW_THREAD)).toMatchObject({ anchor: null, body: "약어 목록" });
  });

  it("filters the cards by the paragraph under the cursor", async () => {
    const { view } = await mountEditor({ threads: [placeIn(TEXT, 1, "±0.5%"), placeIn(TEXT, 2, "닦는다")] });
    await clickTestId("editor-side-threads");
    await act(async () => view.dispatch({ selection: { anchor: TEXT.indexOf("닦는다") } }));
    await clickTestId("review-filter-block");
    expect([hasTestId("review-card-1"), hasTestId("review-card-2")]).toEqual([false, true]);
    await act(async () => view.dispatch({ selection: { anchor: 2 } }));
    expect([hasTestId("review-card-1"), hasTestId("review-card-2")]).toEqual([true, false]);
  });

  it("keeps what was written when it could not be sent, and says why", async () => {
    let refusal = json(422, { detail: { code: "review_anchor_not_found" } });
    const { view, fetchMock } = await mountEditor({
      routes: { [NEW_THREAD]: () => refusal, [SAVE]: () => json(422, { detail: [{ type: "string_too_long", loc: ["body", "source"], msg: "too long" }] }) },
    });
    await clickTestId("editor-side-threads");
    await clickTestId("review-general-add");
    await changeValue("review-compose-body", "약어 목록");
    await clickTestId("review-compose-submit");
    expect(readTestId("review-compose-error")).toBe(MESSAGES.en["rule.review_anchor_not_found"]);
    expect(findTestId<HTMLTextAreaElement>("review-compose-body").value).toBe("약어 목록");

    refusal = json(201, ANSWER);
    await type(view, 0, "먼저 ");
    await clickTestId("review-compose-submit");
    expect(countCalls(fetchMock, NEW_THREAD)).toBe(1); // 저장이 안 되면 보내지 않는다
    expect(readTestId("review-compose-error")).toBe(`Your latest typing could not be saved first — ${MESSAGES.en["status.422"]}`);
  });

  it("reads the comments again when only the answer was lost, so that it is not left twice", async () => {
    const mounted = await mountEditor({
      routes: {
        [NEW_THREAD]: () => {
          mounted.server.threads = [placeIn(TEXT, 8, "±0.5%", { anchor: GENERAL_ANCHOR, quote: "" })];
          throw new TypeError("network down");
        },
      },
    });
    await clickTestId("editor-side-threads");
    await clickTestId("review-general-add");
    await changeValue("review-compose-body", "약어 목록");
    await clickTestId("review-compose-submit");
    expect(hasTestId("review-card-8")).toBe(true);
    expect(readTestId("review-compose-error")).toBe(MESSAGES.en["review.answer-lost"]);
    expect(findTestId<HTMLTextAreaElement>("review-compose-body").value).toBe("약어 목록"); // 정말 안 갔을 수도 있다 — 버릴지는 사람이
  });

  it("offers nothing to someone who may not comment", async () => {
    await mountEditor({ source: { can_write: false }, overview: makeOverview({ rounds: [makeRound()] }), threads: [placeIn(TEXT, 1, "±0.5%", { kind: "suggestion", suggestion_text: "±0.3%", actions: [] })] });
    await pickInPreview("b-aaaa", 4, 9);
    expect(hasTestId("review-toolbar")).toBe(false);
    expect(document.getSelection()?.toString()).toBe("±0.5%");
    await clickTestId("editor-side-threads");
    expect(hasTestId("review-general-add")).toBe(false);
    expect(hasTestId("review-action-accept-1")).toBe(false);
    expect(listMarks()).toEqual(["1:open:±0.5%"]); // 읽기만 하는 사람에게도 자리는 보인다
  });
});

describe("SourceEditor — review rounds", () => {
  it("opens the comments from the round chip in the header", async () => {
    await mountEditor({ revision: { review: { round: { no: 1, state: "open", due_on: "2026-12-30" }, open_counts: {} } } });
    expect(readTestId("editor-round-chip")).toContain("R1");
    await clickTestId("preview-toggle");
    await clickTestId("editor-round-chip");
    expect(findTestId("editor-side-threads").getAttribute("aria-pressed")).toBe("true");
    expect(findTestId("review-panel").closest(".hidden")).toBeNull();
  });

  it("asks for a review from the ⋯ menu and shows the new round at once", async () => {
    const { server, fetchMock } = await mountEditor({
      overview: makeOverview({ actions: ["open_round"] }),
      routes: {
        "POST /api/revisions/7/review/rounds": () => {
          server.overview = makeOverview({ rounds: [makeRound({ state: "draft", due_on: null, actions: ["edit", "send", "discard"] })] });
          return json(201, server.overview.rounds[0]);
        },
      },
    });
    expect(hasTestId("editor-round-chip")).toBe(false);
    await clickTestId("revision-more");
    await clickTestId("round-open-menu");
    expect(findTestId("round-dialog").querySelector("h2")?.textContent).toBe("Ask for a review · R1");
    await clickTestId("round-save-draft");
    expect(listWrites(fetchMock)).toEqual(["POST /api/revisions/7/review/rounds"]);
    expect(hasTestId("round-dialog")).toBe(false);
    expect(readTestId("editor-round-chip")).toBe("Review R1 draft");
    expect(hasTestId("round-send")).toBe(true);
  });

  /** 초안 차수 하나를 가진 서버 — 마감일이 없으면 보내기를 거절한다 */
  function giveDraftRound(server: () => ServerState, extra: Partial<ReviewOverview> = {}): MountOptions["routes"] {
    const change = (round: Partial<ReviewOverview["rounds"][number]>, actions: ReviewOverview["actions"] = []) => {
      server().overview = makeOverview({ rounds: [{ ...server().overview.rounds[0], ...round }], actions, ...extra });
      return json(200, server().overview.rounds[0]);
    };
    return {
      "PATCH /api/review/rounds/31": (init) => change({ due_on: (JSON.parse(String(init?.body)) as { due_on: string | null }).due_on }),
      "POST /api/review/rounds/31/send": () =>
        server().overview.rounds[0].due_on === null ? json(422, { detail: { code: "review_due_required" } }) : change({ state: "open", actions: ["edit", "close"] }, ["comment"]),
    };
  }

  it("forgets why a round could not be sent once the round window has fixed it", async () => {
    const mounted = await mountEditor({
      overview: makeOverview({ rounds: [makeRound({ state: "draft", due_on: null, actions: ["edit", "send", "discard"] })] }),
      routes: giveDraftRound(() => mounted.server),
    });
    await clickTestId("editor-side-threads");
    await clickTestId("round-send");
    expect(readTestId("round-summary-error")).toBe(MESSAGES.en["rule.review_due_required"]);
    await clickTestId("round-edit");
    await changeValue("round-due", "2099-12-30");
    await clickTestId("round-submit");
    expect(readTestId("round-summary-chip")).toContain("due 2099-12-30");
    expect(hasTestId("round-summary-error")).toBe(false);
  });

  it("shows the link to hand over before a round is sent without email", async () => {
    const mounted = await mountEditor({
      overview: makeOverview({ rounds: [makeRound({ state: "draft", actions: ["edit", "send", "discard"] })], is_mail_on: false }),
      routes: giveDraftRound(() => mounted.server, { is_mail_on: false }),
    });
    await clickTestId("editor-side-threads");
    await clickTestId("round-send");
    expect(readTestId("round-mail-off")).toContain(MESSAGES.en["review.mail-off"]);
    expect(listWrites(mounted.fetchMock)).toEqual([]);
    await clickTestId("round-submit");
    expect(listWrites(mounted.fetchMock)).toEqual(["PATCH /api/review/rounds/31", "POST /api/review/rounds/31/send"]);
    expect(hasTestId("round-close")).toBe(true);
  });

  it("shows the comments left open when freezing asks — here, or in the other language", async () => {
    const actions: RevisionAction[] = ["freeze"];
    const here = placeIn(TEXT, 2, "닦는다");
    let open: ThreadView[] = [makeThread(5, { lang: "en" }), here];
    const { server, handlers } = await mountEditor({
      revision: { actions },
      routes: { "GET /api/revisions/7/review/threads": () => json(200, { versions: { en: 1, ko: 1 }, threads: open }) },
    });
    server.threads = [here]; // 화면이 읽은 뒤에 검토자가 달았다
    await clickTestId("revision-action-freeze");
    expect(readTestId("editor-thread-count")).toBe("0");
    await clickTestId("freeze-open-threads-view");
    expect(readTestId("editor-thread-count")).toBe("1");
    expect(findTestId("review-card-2").dataset.selected).toBe("true");
    expect(handlers.onOpenThread).not.toHaveBeenCalled();

    open = [makeThread(5, { lang: "en" })];
    await clickTestId("revision-action-freeze");
    await clickTestId("freeze-open-threads-view");
    expect(handlers.onOpenThread).toHaveBeenCalledWith("en", 5);
  });
});
