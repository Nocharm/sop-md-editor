// 판 편집 화면 시험 — 언어를 더하면 판을 다시 읽은 뒤에 새 언어로 옮기고(낡은 판에는 새 원문이 없다 — 늦게 온 앞 답도), 언어 탭 · 짝 보기를 주소로, ?line · ?top · ?thread를 편집기에 넘기고, 보던 오른쪽 칸이 언어를 바꿔도 남고, 얼리는 사이나 떠났다 곧바로 돌아와도 친 글을 잃지 않는다.
import { EditorView } from "@codemirror/view";
import { act, useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { DocLang, RevisionDetail, SourceMeta, SourceView } from "@/lib/api-documents";
import { LAST_SAVE_WAIT_MS } from "@/lib/autosave-model";
import { MESSAGES } from "@/lib/i18n-messages";
import { forgetUnsentWork } from "@/lib/unsent-work";
import { REREAD_RETRY_MS } from "@/lib/use-kept-resource";
import { makeAiState } from "@/test-utils/pair-fixtures";
import { AuthLayer, changeValue, clickTestId, findTestId, hasTestId, installDomHarness, isAskedOnClose, json, listCalls, readTestId, renderUi, settle, stubApi } from "@/test-utils/dom-harness";
import { makeOverview, makeQuietReview, makeRound, makeThread } from "@/test-utils/review-fixtures";
import { returnToTab } from "@/test-utils/review-page";

import RevisionEditorPage from "./page";

const navigation = vi.hoisted(() => ({ query: "lang=ko", push: vi.fn<(href: string) => void>() }));
vi.mock("next/navigation", () => ({
  useParams: () => ({ id: "9", rid: "7" }),
  useSearchParams: () => new URLSearchParams(navigation.query),
  useRouter: () => ({ push: navigation.push }),
}));

installDomHarness();

const REVISION = "GET /api/revisions/7";
const SOURCE_KO = "GET /api/revisions/7/sources/ko";
const PREVIEW = "POST /api/revisions/7/preview";
const ADD_SOURCE = "POST /api/revisions/7/sources";
const SAVE_KO = "PUT /api/revisions/7/sources/ko";
const SOURCE: SourceView = {
  lang: "ko",
  source: "a\nb\nc\nd\n",
  version: 1,
  author_login: "writer.one",
  author_name: "Writer One",
  updated_at: "2026-12-21T12:00:00+09:00",
  can_write: true,
};

function makeMeta(lang: DocLang): SourceMeta {
  return { lang, version: 1, author_login: "writer.one", author_name: "Writer One", updated_at: "2026-12-21T12:00:00+09:00", updated_by: "writer.one" };
}

function makeRevision(langs: DocLang[], addable: DocLang[]): RevisionDetail {
  return {
    id: 7,
    document: { id: 9, doc_no: "SOP-QA-001", title: "Weighing", kind: "SOP" },
    seq: 1,
    state: "draft",
    rev: "1",
    rule_set: { id: 1, version: 1 },
    frozen_at: null,
    published_at: null,
    approved_on: null,
    effective_on: null,
    sources: langs.map(makeMeta),
    actions: [],
    steps: [],
    addable_langs: addable,
    review: { round: null, open_counts: {}, closed_no: null },
    imported: null,
    previous: null,
    next_rev: null,
    reimport: null,
  };
}

const QUIET_REVIEW = { ...makeQuietReview(7), ...makeQuietReview(7, "en") }; // 검토를 연 적 없는 판
const BACKGROUND_READS: ReadonlySet<string> = new Set([PREVIEW, ...Object.keys(QUIET_REVIEW)]); // 편집 화면이 스스로 읽는 것

function stubPage(routes: Parameters<typeof stubApi>[0]) {
  return stubApi({ [SOURCE_KO]: () => json(200, SOURCE), [PREVIEW]: () => json(200, { html: "", checks: [], numbers: [], targets: [], guides: [], blocks: [] }), ...QUIET_REVIEW, ...routes });
}

beforeEach(() => {
  navigation.query = "lang=ko";
  navigation.push.mockReset(); // vi.restoreAllMocks는 vi.fn의 기록을 비우지 않는다
  // jsdom에는 글 범위의 자리 재기가 없다 — CodeMirror가 커서 줄로 굴릴 때(scrollIntoView) 다음 틀에서 잰다
  Range.prototype.getClientRects ??= () => document.createElement("span").getClientRects();
  Range.prototype.getBoundingClientRect ??= () => document.createElement("span").getBoundingClientRect();
});

afterEach(() => {
  vi.useRealTimers();
});

describe("RevisionEditorPage — languages", () => {
  it("reads the revision again before it opens the added language", async () => {
    let revisionReads = 0;
    let readsWhenMoved = 0;
    navigation.push.mockImplementation(() => {
      readsWhenMoved = revisionReads;
    });
    const fetchMock = stubPage({
      [REVISION]: () => {
        revisionReads += 1;
        return json(200, revisionReads === 1 ? makeRevision(["ko"], ["en"]) : makeRevision(["ko", "en"], []));
      },
      [ADD_SOURCE]: () => json(201, makeMeta("en")),
      "GET /api/revisions/7/pair-line?from=ko&to=en&line=0": () => json(200, { line: 0, found: true }),
    });
    await renderUi(<RevisionEditorPage />);

    await clickTestId("lang-add-en");

    // 마지막 하나는 받은 판을 얹은 뒤의 다시 읽기 — 그 앞에 나가 있던 읽기의 답을 버렸으니, 그 사이 바뀐 것을 한 번 더 읽어 맞춘다
    expect(listCalls(fetchMock).filter((key) => !BACKGROUND_READS.has(key))).toEqual([REVISION, SOURCE_KO, ADD_SOURCE, "GET /api/revisions/7/pair-line?from=ko&to=en&line=0", REVISION, REVISION]);
    expect(navigation.push).toHaveBeenCalledWith("/documents/9/revisions/7?lang=en&line=0&top=0");
    expect(readsWhenMoved).toBe(2); // 옮길 때는 이미 새 원문이 든 판이다 — 아니면 첫 원문(ko)으로 떨어진다
    expect(hasTestId("lang-tab-en")).toBe(true);
    expect(hasTestId("lang-add-en")).toBe(false);
  });

  it.each([
    ["before", [0, 1]],
    ["after", [1, 0]],
  ])("opens the added language though a read that left before it is answered %s its own — that one does not have it", async (_, order) => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    const server = { langs: ["ko"] as DocLang[], isDown: false };
    let held: (() => void)[] | null = null;
    stubPage({
      [REVISION]: () => {
        if (server.isDown) return json(502, {});
        const answer = json(200, { ...makeRevision(server.langs, server.langs.length === 1 ? ["en"] : []), actions: ["freeze"] });
        return held === null ? answer : new Promise<Response>((resolve) => held?.push(() => resolve(answer)));
      },
      "GET /api/ai/revisions/7": () => json(200, makeAiState()),
      "GET /api/revisions/7/review/threads": () => json(200, { versions: { ko: 1 }, threads: [] }),
      "POST /api/revisions/7/freeze": () => {
        server.isDown = true;
        throw new TypeError("network down");
      },
      [ADD_SOURCE]: () => {
        server.langs = ["ko", "en"];
        return json(201, makeMeta("en"));
      },
      "GET /api/revisions/7/sources/en": () => json(200, { ...SOURCE, lang: "en" }),
      "GET /api/revisions/7/pair-line?from=ko&to=en&line=0": () => json(200, { line: 0, found: true }),
    });
    await renderUi(<RoutedPage />);
    await clickTestId("revision-action-freeze"); // 답도 다시 읽기도 끊겼다 — 화면이 판을 거듭 읽는다
    server.isDown = false;
    const answers: (() => void)[] = (held = []);
    await act(async () => vi.advanceTimersByTimeAsync(REREAD_RETRY_MS));
    await clickTestId("lang-add-en");
    held = null;
    server.isDown = true; // 받은 답을 얹은 뒤의 다시 읽기는 닿지 못한다 — 얹은 것만으로 옮겨야 한다
    expect(answers).toHaveLength(2);
    for (const index of order) {
      await act(async () => answers[index]());
      await settle();
    }
    expect(findTestId("lang-tab-en").getAttribute("aria-current")).toBe("page");
    expect(["lang-tab-ko", "revision-action-freeze"].map((id) => findTestId<HTMLButtonElement>(id).disabled)).toEqual([false, false]);
  });

  it("opens the other language at the partner line and the height of the cursor line", async () => {
    stubPage({
      [REVISION]: () => json(200, makeRevision(["ko", "en"], [])),
      "GET /api/revisions/7/pair-line?from=ko&to=en&line=0": () => json(200, { line: 3, found: false }),
    });
    await renderUi(<RevisionEditorPage />);

    await clickTestId("lang-tab-en");

    expect(navigation.push).toHaveBeenCalledWith("/documents/9/revisions/7?lang=en&line=3&top=0");
  });

  it("opens the side-by-side view of the revision", async () => {
    stubPage({ [REVISION]: () => json(200, makeRevision(["ko", "en"], [])) });
    await renderUi(<RevisionEditorPage />);

    await clickTestId("lang-tab-pairs");

    expect(navigation.push).toHaveBeenCalledWith("/documents/9/revisions/7/pairs");
  });

  it("opens the draft screen at the AI draft the checks lead to", async () => {
    const draft = { code: "ai_draft", severity: "block", line: 0, args: {}, block_id: "b-x7k2", fix: [] };
    stubPage({ [REVISION]: () => json(200, makeRevision(["ko", "en"], [])), [PREVIEW]: () => json(200, { html: "", checks: [draft], blocks: [] }) });
    await renderUi(<RevisionEditorPage />);

    await clickTestId("check-pill");
    await clickTestId("check-open-drafts");

    expect(navigation.push).toHaveBeenCalledWith("/documents/9/revisions/7/drafts?block=b-x7k2");
  });

  it("opens the line of the address at the height it gives", async () => {
    navigation.query = "lang=ko&line=2&top=120";
    stubPage({ [REVISION]: () => json(200, makeRevision(["ko"], [])) });
    const scrollIntoView = vi.spyOn(EditorView, "scrollIntoView");

    await renderUi(<RevisionEditorPage />);

    expect(scrollIntoView).toHaveBeenCalledWith(4, { y: "start", yMargin: 120 });
  });

  it("puts the line in the middle when the height in the address is not a whole number of pixels", async () => {
    navigation.query = "lang=ko&line=2&top=1e3";
    stubPage({ [REVISION]: () => json(200, makeRevision(["ko"], [])) });
    const scrollIntoView = vi.spyOn(EditorView, "scrollIntoView");

    await renderUi(<RevisionEditorPage />);

    expect(scrollIntoView).toHaveBeenCalledWith(4, { y: "center" });
  });
});

function findEditor(): EditorView {
  const content = document.querySelector<HTMLElement>(".cm-content");
  const view = content ? EditorView.findFromDOM(content) : null;
  if (!view) throw new Error("the editor is not on the screen");
  return view;
}

async function type(text: string) {
  await act(async () => findEditor().dispatch({ changes: { from: 0, insert: text }, userEvent: "input.type" }));
}

async function pressSave() {
  await act(async () => {
    window.dispatchEvent(new KeyboardEvent("keydown", { key: "s", code: "KeyS", ctrlKey: true }));
  });
  await settle();
}

function readSource(init: RequestInit | undefined): string {
  return (JSON.parse(String(init?.body)) as { source: string }).source;
}

describe("RevisionEditorPage — freezing", () => {
  it("saves what was typed while the comments were read, and takes no typing from then on", async () => {
    const server = { state: "draft" as RevisionDetail["state"], source: SOURCE.source, version: 1 };
    let answerThreads: (response: Response) => void = () => {};
    let answerFreeze: (response: Response) => void = () => {};
    let answerFrozen: (response: Response) => void = () => {};
    const revision = (): RevisionDetail => ({ ...makeRevision(["ko"], []), state: server.state, actions: server.state === "draft" ? ["freeze"] : ["unfreeze"] });
    const fetchMock = stubPage({
      [REVISION]: () => (server.state === "draft" ? json(200, revision()) : new Promise<Response>((resolve) => (answerFrozen = resolve))),
      [SOURCE_KO]: () => json(200, { ...SOURCE, source: server.source, version: server.version, can_write: server.state === "draft" }),
      [SAVE_KO]: (init) => {
        server.source = readSource(init);
        server.version += 1;
        return json(200, { version: server.version, id_edits: [], saved_at: "2026-12-22T15:00:00+09:00" });
      },
      "GET /api/ai/revisions/7": () => json(200, makeAiState()),
      "GET /api/revisions/7/review/threads": () => new Promise<Response>((resolve) => (answerThreads = resolve)),
      "POST /api/revisions/7/freeze": () => new Promise<Response>((resolve) => (answerFreeze = resolve)),
    });
    await renderUi(<RevisionEditorPage />);
    await clickTestId("revision-action-freeze"); // 친 글이 없어 곧바로 의견을 읽는다
    await type("마지막에 친 글 ");
    await act(async () => answerThreads(json(200, { versions: { ko: 1 }, threads: [] })));
    await settle();
    expect(listCalls(fetchMock).slice(-2)).toEqual([SAVE_KO, "POST /api/revisions/7/freeze"]);
    expect(server.source).toBe(`마지막에 친 글 ${SOURCE.source}`);
    expect(findEditor().state.readOnly).toBe(true);

    const before = findEditor();
    server.state = "frozen";
    await act(async () => answerFreeze(json(200, revision())));
    await settle();
    expect(before.state.readOnly).toBe(true); // 얼었지만 화면은 아직 그 편집기다 — 여기 친 글은 갈 곳이 없다
    await act(async () => answerFrozen(json(200, revision())));
    await settle();
    expect(findEditor()).not.toBe(before);
    expect(findEditor().state.doc.toString()).toBe(server.source);
  });

  /** 두 언어 판의 얼리기 — 의견 읽기 · 얼리기 · 얼린 판 읽기의 답을 시험이 쥔다 */
  function holdFreeze() {
    const held: Record<"threads" | "freeze" | "frozen", (response: Response) => void> = { threads: () => {}, freeze: () => {}, frozen: () => {} };
    const hold = (name: keyof typeof held) => new Promise<Response>((resolve) => (held[name] = resolve));
    const makeState = (state: RevisionDetail["state"]): RevisionDetail => ({ ...makeRevision(["ko", "en"], []), state, actions: state === "draft" ? ["freeze"] : ["unfreeze"] });
    let reads = 0;
    stubPage({
      [REVISION]: () => ((reads += 1) === 1 ? json(200, makeState("draft")) : hold("frozen")),
      "GET /api/ai/revisions/7": () => json(200, makeAiState()),
      "GET /api/revisions/7/review/threads": () => hold("threads"),
      "POST /api/revisions/7/freeze": () => hold("freeze"),
      "GET /api/revisions/7/sources/en": () => json(200, { ...SOURCE, lang: "en" }),
      "GET /api/revisions/7/pair-line?from=ko&to=en&line=0": () => json(200, { line: 0, found: true }),
    });
    const answer = async (name: keyof typeof held, response: Response) => {
      await act(async () => held[name](response));
      await settle();
    };
    return { answer, makeState };
  }

  /** 다른 언어로 갈 길이 모두 막혔는가 — Alt+L은 받되 아무 일도 하지 않고, 글자(¬)도 넣지 않는다 */
  async function isHeldHere(): Promise<boolean> {
    const event = new KeyboardEvent("keydown", { key: "¬", code: "KeyL", altKey: true, bubbles: true, cancelable: true });
    await act(async () => findEditor().contentDOM.dispatchEvent(event));
    await settle();
    const isDisabled = ["lang-tab-en", "lang-tab-pairs"].every((id) => findTestId<HTMLButtonElement>(id).disabled);
    return isDisabled && event.defaultPrevented && navigation.push.mock.calls.length === 0;
  }

  it("stays in this language from the press until the frozen revision is drawn — what is typed in the other one could not be saved", async () => {
    const { answer, makeState } = holdFreeze();
    await renderUi(<RoutedPage />);
    await clickTestId("revision-action-freeze");
    expect(await isHeldHere()).toBe(true); // 의견을 읽는 사이 — 아직 잠그지 않았지만 곧 얼린다
    await answer("threads", json(200, { versions: { ko: 1, en: 1 }, threads: [] }));
    expect(await isHeldHere()).toBe(true);
    await answer("freeze", json(200, makeState("frozen")));
    expect(await isHeldHere()).toBe(true); // 얼었지만 화면은 아직 초안이다
    await answer("frozen", json(200, makeState("frozen")));
    await clickTestId("lang-tab-en");
    expect(findTestId("lang-tab-en").getAttribute("aria-current")).toBe("page");
    expect(findEditor().state.doc.toString()).toBe(SOURCE.source);
  });

  /** 얼리기의 답이 오다 끊긴다 — 서버는 이미 얼렸거나(isDone) 닿지도 못했다. reread는 그 뒤 판을 다시 읽는 답 */
  async function freezeAndLoseAnswer(isDone: boolean, reread: (answer: () => Response) => Response | Promise<Response> = (answer) => answer()) {
    let isAsked = false;
    let isFrozen = false;
    const revision = () => json(200, { ...makeRevision(["ko"], []), state: isFrozen ? "frozen" : "draft", actions: isFrozen ? ["unfreeze"] : ["freeze"] });
    stubPage({
      [REVISION]: () => (isAsked ? reread(revision) : revision()),
      [SOURCE_KO]: () => json(200, { ...SOURCE, can_write: !isFrozen }),
      [SAVE_KO]: () => (isFrozen ? json(409, { detail: { code: "revision_not_draft" } }) : json(200, { version: 2, id_edits: [], saved_at: "2026-12-22T15:00:00+09:00" })),
      "GET /api/ai/revisions/7": () => json(200, makeAiState()),
      "GET /api/revisions/7/review/threads": () => json(200, { versions: { ko: 1 }, threads: [] }),
      "POST /api/revisions/7/freeze": () => {
        isAsked = true;
        isFrozen = isDone;
        throw new TypeError("network down");
      },
    });
    await renderUi(<RevisionEditorPage />);
    const before = findEditor();
    await clickTestId("revision-action-freeze");
    return before;
  }

  it("shows the frozen revision when only the answer was lost", async () => {
    await freezeAndLoseAnswer(true);
    expect(findTestId("revision-state").dataset.state).toBe("frozen");
    expect(findEditor().state.readOnly).toBe(true);
    expect(hasTestId("revision-action-freeze")).toBe(false);
  });

  it("offers what was typed before it knew", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => {}); // 떠나며 보낸 저장을 얼린 판이 거절한다
    let release: () => void = () => {};
    await freezeAndLoseAnswer(true, (answer) => new Promise<Response>((resolve) => (release = () => resolve(answer()))));
    await type("모르고 친 글 ");
    await act(async () => release());
    await settle();
    expect(findEditor().state.doc.toString()).toBe(SOURCE.source);
    expect(hasTestId("editor-kept-text")).toBe(true);
  });

  it.each<[string, (answer: () => Response) => Response]>([
    ["never got there", (answer) => answer()],
    ["got lost, and the revision cannot be read again either", () => json(502, {})],
  ])("goes on writing in the same editor when the request %s", async (_, reread) => {
    const before = await freezeAndLoseAnswer(false, reread);
    expect(findEditor()).toBe(before);
    expect(before.state.readOnly).toBe(false);
    expect(findTestId("revision-action-note").textContent).toBe(MESSAGES.en["error.network"]);
    await type("이어 친 글 ");
    await pressSave();
    expect(findTestId("editor-save-status").dataset.state).toBe("idle");
  });

  it("finds out by itself that it was frozen once the server is back", async () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    let isDown = true;
    await freezeAndLoseAnswer(true, (answer) => (isDown ? json(502, {}) : answer()));
    expect(findTestId("revision-state").dataset.state).toBe("draft");
    expect(hasTestId("editor-error")).toBe(true);
    isDown = false;
    await act(async () => vi.advanceTimersByTimeAsync(REREAD_RETRY_MS));
    await settle();
    expect(findTestId("revision-state").dataset.state).toBe("frozen");
    expect(hasTestId("editor-error")).toBe(false);
  });

  it.each<[string, boolean, () => Promise<void>]>([
    [
      "save",
      true,
      async () => {
        await type("모르고 친 글 ");
        await pressSave();
      },
    ],
    ["press of Freeze", false, () => clickTestId("revision-action-freeze")],
  ])("finds out with the next %s when the server froze it only after the page had looked again", async (_, isTyped, tryAgain) => {
    let presses = 0;
    let isFrozen = false;
    stubPage({
      [REVISION]: () => json(200, { ...makeRevision(["ko"], []), state: isFrozen ? "frozen" : "draft", actions: isFrozen ? ["unfreeze"] : ["freeze"] }),
      [SOURCE_KO]: () => json(200, { ...SOURCE, can_write: !isFrozen }),
      [SAVE_KO]: () => json(409, { detail: { code: "revision_not_draft" } }),
      "GET /api/ai/revisions/7": () => json(200, makeAiState()),
      "GET /api/revisions/7/review/threads": () => json(200, { versions: { ko: 1 }, threads: [] }),
      "POST /api/revisions/7/freeze": () => ((presses += 1) === 1 ? json(504, {}) : json(409, { detail: { code: "revision_not_draft" } })), // 프록시가 먼저 끊었다 — 서버는 조판 중이다
    });
    await renderUi(<RevisionEditorPage />);
    await clickTestId("revision-action-freeze");
    expect(findTestId("revision-state").dataset.state).toBe("draft");
    isFrozen = true;
    await tryAgain();
    expect(findTestId("revision-state").dataset.state).toBe("frozen");
    expect(findEditor().state.doc.toString()).toBe(SOURCE.source);
    expect(findEditor().state.readOnly).toBe(true);
    expect(hasTestId("editor-kept-text")).toBe(isTyped);
  });

  it("reads the frozen text again by itself when that could not be reached either", async () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    let isFrozen = false;
    let isDown = true;
    stubPage({
      [REVISION]: () => json(200, { ...makeRevision(["ko"], []), state: isFrozen ? "frozen" : "draft", actions: isFrozen ? ["unfreeze"] : ["freeze"] }),
      [SOURCE_KO]: () => (isFrozen && isDown ? json(502, {}) : json(200, { ...SOURCE, can_write: !isFrozen })),
      "GET /api/ai/revisions/7": () => json(200, makeAiState()),
      "GET /api/revisions/7/review/threads": () => json(200, { versions: { ko: 1 }, threads: [] }),
      "POST /api/revisions/7/freeze": () => {
        isFrozen = true;
        throw new TypeError("network down");
      },
    });
    await renderUi(<RevisionEditorPage />);
    await clickTestId("revision-action-freeze");
    expect(hasTestId("editor-error")).toBe(true);
    expect(hasTestId("editor-source")).toBe(false);
    isDown = false;
    await act(async () => vi.advanceTimersByTimeAsync(REREAD_RETRY_MS));
    await settle();
    expect(hasTestId("editor-error")).toBe(false);
    expect(findEditor().state.readOnly).toBe(true);
  });

  it("goes to the other language again once it asked about open comments, or was refused", async () => {
    const { answer } = holdFreeze();
    await renderUi(<RoutedPage />);
    await clickTestId("revision-action-freeze");
    await answer("threads", json(200, { versions: { ko: 1, en: 1 }, threads: [makeThread(21)] }));
    expect(findTestId<HTMLButtonElement>("lang-tab-en").disabled).toBe(false);
    await clickTestId("freeze-open-threads-confirm");
    expect(await isHeldHere()).toBe(true);
    await answer("freeze", json(409, { detail: { code: "checks_blocking", issues: [{ lang: "en", code: "freeze_rev", line: 0, args: {} }] } }));
    await clickTestId("freeze-blocked-item-0");
    expect(findTestId("lang-tab-en").getAttribute("aria-current")).toBe("page");
  });
});

describe("RevisionEditorPage — leaving with text that is not saved yet", () => {
  /** 앱 안의 다른 화면에 다녀온다 — 그동안 이 화면은 내려간다 */
  function App() {
    const [isAway, setIsAway] = useState(false);
    return (
      <>
        <button type="button" data-testid="go" onClick={() => setIsAway((away) => !away)} />
        {isAway ? null : <RevisionEditorPage />}
      </>
    );
  }

  it("shows what was typed when it comes straight back — it reads only after the save sent on leaving was answered", async () => {
    const server = { source: SOURCE.source, version: 1 };
    let answerSave: () => void = () => {};
    const fetchMock = stubPage({
      [REVISION]: () => json(200, makeRevision(["ko"], [])),
      [SOURCE_KO]: () => json(200, { ...SOURCE, ...server }),
      [SAVE_KO]: (init) =>
        new Promise<Response>((resolve) => {
          answerSave = () => {
            server.source = readSource(init);
            server.version += 1;
            resolve(json(200, { version: server.version, id_edits: [], saved_at: "2026-12-22T15:00:00+09:00" }));
          };
        }),
    });
    await renderUi(<App />);
    await type("친 글 ");
    await clickTestId("go");
    await clickTestId("go");
    expect(listCalls(fetchMock).filter((key) => key === REVISION)).toHaveLength(1);
    await act(async () => answerSave());
    await settle();
    expect(findEditor().state.doc.toString()).toBe(`친 글 ${SOURCE.source}`);
    expect(hasTestId("editor-kept-text")).toBe(false);
  });

  it("waits for it on the way back from the other language too, when that was opened over unsaved typing", async () => {
    let answerThreads: (response: Response) => void = () => {};
    let answerSave: () => void = () => {};
    const server = { source: SOURCE.source, version: 1 };
    stubPage({
      [REVISION]: () => json(200, { ...makeRevision(["ko", "en"], []), actions: ["freeze"] }),
      [SOURCE_KO]: () => json(200, { ...SOURCE, ...server }),
      "GET /api/revisions/7/sources/en": () => json(200, { ...SOURCE, lang: "en" }),
      "GET /api/revisions/7/pair-line?from=en&to=ko&line=0": () => json(200, { line: 0, found: true }),
      "GET /api/ai/revisions/7": () => json(200, makeAiState()),
      "GET /api/revisions/7/review/threads": () => new Promise<Response>((resolve) => (answerThreads = resolve)),
      [SAVE_KO]: (init) =>
        new Promise<Response>((resolve) => {
          answerSave = () => {
            Object.assign(server, { source: readSource(init), version: 2 });
            resolve(json(200, { version: 2, id_edits: [], saved_at: "2026-12-22T15:00:00+09:00" }));
          };
        }),
    });
    await renderUi(<RoutedPage />);
    await clickTestId("revision-action-freeze");
    await type("친 글 "); // 의견을 읽는 사이 — "의견 보기"는 친 글을 기다리지 않고 옮긴다
    await act(async () => answerThreads(json(200, { versions: { ko: 1, en: 1 }, threads: [makeThread(21, { lang: "en" })] })));
    await settle();
    await clickTestId("freeze-open-threads-view");
    await clickTestId("lang-tab-ko");
    expect(hasTestId("editor-source")).toBe(false);
    await act(async () => answerSave());
    await settle();
    expect(findEditor().state.doc.toString()).toBe(`친 글 ${SOURCE.source}`);
    expect(hasTestId("editor-kept-text")).toBe(false);
  });

  it("stops waiting for a save that is never answered, and offers what was typed", async () => {
    stubPage({ [REVISION]: () => json(200, makeRevision(["ko"], [])), [SAVE_KO]: () => new Promise<Response>(() => {}) });
    await renderUi(<App />);
    await type("친 글 ");
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    const go = () => act(async () => findTestId("go").click());
    const wait = (ms: number) => act(async () => vi.advanceTimersByTimeAsync(ms));
    await go();
    await go();
    await wait(LAST_SAVE_WAIT_MS - 1);
    expect(hasTestId("editor-loading")).toBe(true);
    await wait(1);
    vi.useRealTimers();
    await settle();
    expect(findEditor().state.doc.toString()).toBe(SOURCE.source);
    expect(hasTestId("editor-kept-text")).toBe(true);
  });

  it("keeps the editor when the saved text cannot be read again, and opens that text once the server is back", async () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    let answerSource = () => json(200, SOURCE);
    stubPage({
      [REVISION]: () => json(200, makeRevision(["ko"], [])),
      [SAVE_KO]: () => json(409, { detail: { code: "version_conflict", current_version: 5 } }),
      [SOURCE_KO]: () => answerSource(),
    });
    await renderUi(<App />);
    await type("버릴 글 ");
    await pressSave();
    answerSource = () => json(502, {});
    await clickTestId("editor-conflict-reload");
    await clickTestId("editor-conflict-confirm-ok");
    expect(hasTestId("editor-error")).toBe(true);
    expect(findEditor().state.doc.toString()).toBe(`버릴 글 ${SOURCE.source}`);

    answerSource = () => json(200, { ...SOURCE, source: "남이 고친 글\n", version: 5 });
    await act(async () => vi.advanceTimersByTimeAsync(REREAD_RETRY_MS));
    await settle();
    expect(hasTestId("editor-error")).toBe(false);
    expect(findEditor().state.doc.toString()).toBe("남이 고친 글\n");
  });

  it("offers it after all when more was typed once it was thrown away, while the saved text was on its way", async () => {
    let answerSource: (() => void) | null = null;
    stubPage({
      [REVISION]: () => json(200, makeRevision(["ko"], [])),
      [SAVE_KO]: () => json(409, { detail: { code: "version_conflict", current_version: 5 } }),
      [SOURCE_KO]: () =>
        answerSource === null ? json(200, SOURCE) : new Promise<Response>((resolve) => (answerSource = () => resolve(json(200, { ...SOURCE, version: 5 })))),
    });
    await renderUi(<App />);
    await type("버릴 글 ");
    await pressSave();
    answerSource = () => {};
    await clickTestId("editor-conflict-reload");
    await clickTestId("editor-conflict-confirm-ok");
    await type("더 친 글 ");
    await act(async () => answerSource?.());
    await settle();
    expect(findEditor().state.doc.toString()).toBe(SOURCE.source);
    expect(hasTestId("editor-kept-text")).toBe(true);
  });
});

function followAddress(show: (address: string) => void) {
  navigation.push.mockImplementation((href) => {
    navigation.query = href.split("?")[1] ?? "";
    show(href);
  });
}

/** 주소가 바뀌면 화면이 다시 그려진다 — 진짜 라우터처럼. 짝 보기로 가면 이 화면은 내려간다 */
function RoutedPage() {
  const [address, setAddress] = useState("");
  followAddress(setAddress);
  if (address.endsWith("/pairs")) return <button type="button" data-testid="pairs-back" onClick={() => navigation.push("/documents/9/revisions/7?lang=ko")} />;
  return <RevisionEditorPage />;
}

describe("RevisionEditorPage — comments", () => {
  const SELECTED = "GET /api/revisions/7/review/threads?lang=ko";

  it("opens on the comment of the address, with the comments shown", async () => {
    navigation.query = "lang=ko&thread=12";
    stubPage({ [REVISION]: () => json(200, makeRevision(["ko"], [])), [SELECTED]: () => json(200, { versions: { ko: 1 }, threads: [makeThread(11), makeThread(12)] }) });
    await renderUi(<RevisionEditorPage />);
    expect(findTestId("editor-side-threads").getAttribute("aria-pressed")).toBe("true");
    expect(findTestId("review-card-12").dataset.selected).toBe("true");
    expect(findTestId("review-card-11").dataset.selected).toBe("false");
  });

  it.each(["", "&thread=", "&thread=abc"])("starts with the preview when the address names no comment (%s)", async (query) => {
    navigation.query = `lang=ko${query}`;
    stubPage({ [REVISION]: () => json(200, makeRevision(["ko"], [])) });
    await renderUi(<RevisionEditorPage />);
    expect(findTestId("editor-side-preview").getAttribute("aria-pressed")).toBe("true");
  });

  /** 두 언어 판, 차수가 열려 작성자가 의견 · 답글을 달 수 있다 */
  function stubReviewed(routes: Parameters<typeof stubApi>[0] = {}) {
    return stubPage({
      [REVISION]: () => json(200, makeRevision(["ko", "en"], [])),
      "GET /api/revisions/7/review": () => json(200, makeOverview({ rounds: [makeRound()], actions: ["comment"] })),
      [SELECTED]: () => json(200, { versions: { ko: 1 }, threads: [makeThread(12)] }),
      "GET /api/revisions/7/sources/en": () => json(200, { ...SOURCE, lang: "en" }),
      "GET /api/revisions/7/pair-line?from=ko&to=en&line=0": () => json(200, { line: 0, found: true }),
      "GET /api/revisions/7/pair-line?from=en&to=ko&line=0": () => json(200, { line: 0, found: true }),
      ...routes,
    });
  }

  async function writeBoth() {
    await clickTestId("editor-side-threads");
    await clickTestId("review-general-add");
    await changeValue("review-compose-body", "쓰던 의견");
    await clickTestId("review-card-12");
    await changeValue("review-reply-input-12", "쓰던 답글");
  }

  function readWritten(): string[] {
    return ["review-compose-body", "review-reply-input-12"].map((id) => findTestId<HTMLTextAreaElement>(id).value);
  }

  it("opens the other language on the comment still open there, when freezing asks", async () => {
    const english = [makeThread(20, { lang: "en" }), makeThread(21, { lang: "en" })];
    stubReviewed({
      [REVISION]: () => json(200, { ...makeRevision(["ko", "en"], []), actions: ["freeze"] }),
      "GET /api/ai/revisions/7": () => json(200, makeAiState()),
      "GET /api/revisions/7/review/threads": () => json(200, { versions: { ko: 1, en: 1 }, threads: [english[1]] }),
      "GET /api/revisions/7/review/threads?lang=en": () => json(200, { versions: { en: 1 }, threads: english }),
    });
    await renderUi(<RoutedPage />);
    await clickTestId("revision-action-freeze");
    await clickTestId("freeze-open-threads-view");
    expect(navigation.push).toHaveBeenLastCalledWith("/documents/9/revisions/7?lang=en&thread=21");
    expect(findTestId("lang-tab-en").getAttribute("aria-current")).toBe("page");
    expect(findTestId("editor-side-threads").getAttribute("aria-pressed")).toBe("true");
    expect(findTestId("review-card-21").dataset.selected).toBe("true");
  });

  it("keeps showing the comments, and what was being written, across the languages", async () => {
    stubReviewed();
    await renderUi(<RoutedPage />);
    await writeBoth();
    await clickTestId("lang-tab-en");
    expect(findTestId("lang-tab-en").getAttribute("aria-current")).toBe("page");
    expect(findTestId("editor-side-threads").getAttribute("aria-pressed")).toBe("true");
    expect(hasTestId("review-compose")).toBe(false); // 한국어 원문에 쓰던 의견이다
    await clickTestId("lang-tab-ko");
    expect(readWritten()).toEqual(["쓰던 의견", "쓰던 답글"]);
  });

  it("shows a comment that was answered only after looking at the other language and coming straight back", async () => {
    let answer: (response: Response) => void = () => {};
    const threads = [makeThread(12)];
    stubReviewed({
      [SELECTED]: () => json(200, { versions: { ko: 1 }, threads }),
      "GET /api/revisions/7/review/threads?lang=en": () => json(200, { versions: { en: 1 }, threads: [] }),
      "POST /api/revisions/7/review/threads": () => new Promise<Response>((resolve) => (answer = resolve)),
    });
    await renderUi(<RoutedPage />);
    await clickTestId("editor-side-threads");
    await clickTestId("review-general-add");
    await changeValue("review-compose-body", "쓰던 의견");
    await clickTestId("review-compose-submit");
    await clickTestId("lang-tab-en");
    await clickTestId("lang-tab-ko");
    expect(findTestId("review-compose").getAttribute("aria-busy")).toBe("true");
    threads.push(makeThread(13));
    await act(async () => answer(json(201, threads[1])));
    await settle();
    expect(hasTestId("review-compose")).toBe(false);
    expect(hasTestId("review-card-13")).toBe(true);
  });

  it("finds it again, in sight, after the side-by-side view — and after the page was loaded again", async () => {
    stubReviewed();
    await renderUi(<RoutedPage />);
    await writeBoth();
    await clickTestId("lang-tab-pairs");
    expect(hasTestId("editor-source")).toBe(false);
    await clickTestId("pairs-back");
    expect(findTestId("editor-side-threads").getAttribute("aria-pressed")).toBe("true");
    expect(readWritten()).toEqual(["쓰던 의견", "쓰던 답글"]);

    await clickTestId("lang-tab-pairs");
    forgetUnsentWork(); // 새로 고쳤다 — 탭의 저장소만 남는다
    await clickTestId("pairs-back");
    expect(readWritten()).toEqual(["쓰던 의견", "쓰던 답글"]);

    await clickTestId("review-compose-cancel");
    await changeValue("review-reply-input-12", "");
    await clickTestId("lang-tab-pairs");
    await clickTestId("pairs-back");
    expect(findTestId("editor-side-preview").getAttribute("aria-pressed")).toBe("true"); // 되살릴 것이 없으면 미리보기부터
    expect(hasTestId("review-compose")).toBe(false);
  });

  it("keeps what was being written when the editor starts over on the saved text", async () => {
    let version = 1;
    stubReviewed({
      [SOURCE_KO]: () => json(200, { ...SOURCE, version }),
      [SAVE_KO]: () => {
        version = 5; // 다른 창에서 먼저 저장했다
        return json(409, { detail: { code: "version_conflict", current_version: 5 } });
      },
    });
    await renderUi(<RoutedPage />);
    await writeBoth();
    const before = findEditor();
    await type("!");
    await pressSave();
    await clickTestId("editor-conflict-reload");
    await clickTestId("editor-conflict-confirm-ok");
    expect(hasTestId("editor-conflict")).toBe(false);
    expect(hasTestId("editor-kept-text")).toBe(false); // 버리겠다고 확인한 글이다
    expect(findEditor()).not.toBe(before); // 편집기는 새로 떴다
    expect(readWritten()).toEqual(["쓰던 의견", "쓰던 답글"]);
  });

  it("shows the accepted text when only the answer of the accept was lost", async () => {
    let isWritten = false;
    const suggestion = makeThread(12, { kind: "suggestion", quote: "b", suggestion_text: "B", actions: ["accept", "reply"] });
    stubReviewed({
      [SOURCE_KO]: () => json(200, { ...SOURCE, source: isWritten ? "a\nB\nc\nd\n" : SOURCE.source, version: isWritten ? 2 : 1 }),
      [SELECTED]: () => json(200, isWritten ? { versions: { ko: 2 }, threads: [{ ...suggestion, state: "accepted", actions: ["unaccept"] }] } : { versions: { ko: 1 }, threads: [suggestion] }),
      "POST /api/review/threads/12/accept": () => {
        isWritten = true;
        throw new TypeError("network down");
      },
    });
    await renderUi(<RoutedPage />);
    await clickTestId("editor-side-threads");
    const before = findEditor();
    await clickTestId("review-action-accept-12");
    expect(findEditor()).not.toBe(before);
    expect(findEditor().state.doc.toString()).toBe("a\nB\nc\nd\n");
    expect(findEditor().state.readOnly).toBe(false);

    const filter = findTestId<HTMLSelectElement>("review-filter-state");
    await act(async () => {
      filter.value = "all";
      filter.dispatchEvent(new Event("change", { bubbles: true }));
    });
    expect(findTestId("review-card-12").dataset.state).toBe("accepted");
    expect(hasTestId("review-card-error-12")).toBe(false); // 다 된 일이다
  });

  it("asks before the window closes over an unsent comment, whichever language is open", async () => {
    stubReviewed();
    await renderUi(
      <AuthLayer>
        <RoutedPage />
      </AuthLayer>,
    );
    await clickTestId("editor-side-threads");
    await clickTestId("review-general-add");
    expect(isAskedOnClose()).toBe(false); // 칸을 열기만 했다
    await changeValue("review-compose-body", "쓰던 의견");
    await clickTestId("lang-tab-en");
    expect(isAskedOnClose()).toBe(true);
    await clickTestId("lang-tab-ko");
    await clickTestId("review-compose-cancel");
    expect(isAskedOnClose()).toBe(false);
  });
});

describe("RevisionEditorPage — the header after a save", () => {
  const BODY = "\n\n# 목적\n";
  const makeText = (docNo: string, title = "칭량", rev = "") => `---\ndoc_no: ${docNo}\ntitle: ${title}\nrev: ${rev}\n---${BODY}`;

  /** 서버처럼 — 문서 번호 · 제목 · Rev.를 저장된 글의 머리 칸에서 읽는다. reread가 있으면 판을 다시 읽는 답은 시험이 정한다 */
  function stubSaving(options: { reread?: (answer: () => Response) => Response | Promise<Response>; routes?: Parameters<typeof stubApi>[0]; langs?: DocLang[] } = {}) {
    const server = { source: makeText(""), version: 1, reads: 0, langs: options.langs ?? (["ko"] as DocLang[]) };
    const readField = (name: string) => new RegExp(`^${name}: (.+)$`, "m").exec(server.source)?.[1] ?? null;
    const answer = () => {
      const base = makeRevision(server.langs, server.langs.length === 1 ? ["en"] : []);
      return json(200, { ...base, rev: readField("rev"), document: { ...base.document, doc_no: readField("doc_no"), title: readField("title") } });
    };
    stubPage({
      [REVISION]: () => {
        server.reads += 1;
        return server.reads > 1 && options.reread ? options.reread(answer) : answer();
      },
      [SOURCE_KO]: () => json(200, { ...SOURCE, source: server.source, version: server.version }),
      [SAVE_KO]: (init) => {
        server.source = readSource(init);
        server.version += 1;
        return json(200, { version: server.version, id_edits: [], saved_at: "2026-12-22T15:00:00+09:00" });
      },
      ...options.routes,
    });
    return server;
  }

  /** 원문의 from을 to로 고쳐 저장한다 */
  async function replaceAndSave(from: string, to: string) {
    const at = findEditor().state.doc.toString().indexOf(from);
    if (at === -1) throw new Error(`"${from}" is not in the source`);
    await act(async () => findEditor().dispatch({ changes: { from: at, to: at + from.length, insert: to }, selection: { anchor: at }, userEvent: "input.type" }));
    await pressSave();
  }

  const readHeader = () => findTestId("editor-header").textContent;

  it("shows the number, the title and the Rev. that were saved — in the same editor, with its cursor and its undo", async () => {
    const server = stubSaving();
    await renderUi(<RevisionEditorPage />);
    const before = findEditor();
    expect(readHeader()).toContain(MESSAGES.en["docs.no-number"]);
    await replaceAndSave("doc_no: \ntitle: 칭량\nrev: \n", "doc_no: SOP-QA-002\ntitle: 원료 칭량\nrev: 4\n");
    expect(readHeader()).toContain("SOP-QA-002");
    expect(readHeader()).toContain("원료 칭량");
    expect(readHeader()).toContain("Rev. 4");
    expect(readHeader()).not.toContain(MESSAGES.en["docs.no-number"]);

    expect(findEditor()).toBe(before);
    expect(before.state.selection.main.head).toBe(4);
    await act(async () => {
      before.contentDOM.dispatchEvent(new KeyboardEvent("keydown", { key: "z", code: "KeyZ", ctrlKey: true, bubbles: true, cancelable: true }));
    });
    expect(before.state.doc.toString()).toBe(makeText(""));
    await pressSave();
    expect(readHeader()).toContain(MESSAGES.en["docs.no-number"]);
    expect(server.reads).toBe(5); // 처음 한 번, 머리 칸이 바뀐 저장마다 두 번 — 받아서 얹고, 그 앞에 나간 읽기를 버린 몫으로 한 번 더
  });

  it("does not read the revision for a save that left the front matter alone", async () => {
    const server = stubSaving();
    await renderUi(<RevisionEditorPage />);
    await replaceAndSave("# 목적", "# 범위\n\n---\n\ndoc_no: 본문의 글");
    expect(server.version).toBe(2);
    expect(server.reads).toBe(1);
  });

  it("keeps the old header when it cannot be read, says nothing over the editor, and tries again with the next save", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    let isDown = true;
    const server = stubSaving({ reread: (answer) => (isDown ? json(503, {}) : answer()) });
    await renderUi(<RevisionEditorPage />);
    const before = findEditor();
    await replaceAndSave("doc_no: ", "doc_no: SOP-QA-002");
    expect(readHeader()).toContain(MESSAGES.en["docs.no-number"]);
    expect(hasTestId("editor-error")).toBe(false);
    expect(warn).toHaveBeenCalledWith(expect.stringContaining("editor header"), { status: 503 });

    isDown = false;
    await replaceAndSave("# 목적", "# 범위");
    expect(readHeader()).toContain("SOP-QA-002");
    expect(findEditor()).toBe(before);
    expect(server.reads).toBe(4); // 처음 · 못 받은 것 · 받은 것 · 얹은 뒤 한 번 더
  });

  it("stays in the language it opened when the address names none — by now another one may come first", async () => {
    navigation.query = "";
    const server = stubSaving({ routes: { "GET /api/revisions/7/sources/en": () => json(200, { ...SOURCE, lang: "en" }) } });
    await renderUi(<RevisionEditorPage />);
    const before = findEditor();
    server.langs = ["en", "ko"]; // 다른 창에서 영어를 더했다
    await replaceAndSave("doc_no: ", "doc_no: SOP-QA-002");
    expect(readHeader()).toContain("SOP-QA-002");
    expect(findTestId("lang-tab-ko").getAttribute("aria-current")).toBe("page");
    expect(findEditor()).toBe(before);
  });

  it("follows the saved text that was opened again too — someone else changed the number", async () => {
    const server = stubSaving({ routes: { [SAVE_KO]: () => json(409, { detail: { code: "version_conflict", current_version: 5 } }) } });
    await renderUi(<RevisionEditorPage />);
    await type("!");
    await pressSave();
    Object.assign(server, { source: makeText("SOP-QA-009"), version: 5 });
    await clickTestId("editor-conflict-reload");
    await clickTestId("editor-conflict-confirm-ok");
    expect(readHeader()).toContain("SOP-QA-009");
  });

  it("does not go back to an answer that comes late — the language added meanwhile would be gone", async () => {
    let answerFirst: () => void = () => {};
    const server = stubSaving({
      reread: (answer) => {
        const early = answer(); // 언어를 더하기 전의 판
        return server.reads === 2 ? new Promise<Response>((resolve) => (answerFirst = () => resolve(early))) : answer();
      },
      routes: {
        [ADD_SOURCE]: () => {
          server.langs = ["ko", "en"];
          return json(201, makeMeta("en"));
        },
        "GET /api/revisions/7/sources/en": () => json(200, { ...SOURCE, lang: "en", source: makeText("SOP-QA-002") }),
        "GET /api/revisions/7/pair-line?from=ko&to=en&line=1": () => json(200, { line: 0, found: true }),
      },
    });
    await renderUi(<RoutedPage />);
    await replaceAndSave("doc_no: ", "doc_no: SOP-QA-002");
    await clickTestId("lang-add-en");
    expect(findTestId("lang-tab-en").getAttribute("aria-current")).toBe("page");
    const english = findEditor();
    await act(async () => answerFirst());
    await settle();
    expect(findTestId("lang-tab-en").getAttribute("aria-current")).toBe("page");
    expect(findEditor()).toBe(english); // 잠깐이라도 첫 원문으로 떨어지면 편집기가 새로 뜬다
    expect(readHeader()).toContain("SOP-QA-002");
  });
});

describe("RevisionEditorPage — a draft from Word (D66)", () => {
  const IMPORTED = { import_id: 41, is_confirmed: false, confirmed_by: null, confirmed_at: null, must_count: 0, has_file: true, print: null, actions: ["confirm" as const] };
  const REPORT = [{ code: "toc_dropped", level: "note" as const, lang: null, block_id: null, line: null, text: "", count: 1, block_state: null }];

  it("says so in the header, and opens what to check when the address asks for it", async () => {
    navigation.query = "import=check";
    stubPage({ [REVISION]: () => json(200, { ...makeRevision(["ko"], []), imported: IMPORTED }), "GET /api/imports/41": () => json(200, { report: REPORT }) });
    await renderUi(<RevisionEditorPage />);
    expect(findTestId("editor-header").querySelector('[data-testid="imported-chip"]')).not.toBeNull();
    expect(hasTestId("import-check-list")).toBe(true);
  });

  it("says nothing in the header once the check is finished", async () => {
    stubPage({ [REVISION]: () => json(200, { ...makeRevision(["ko"], []), imported: { ...IMPORTED, is_confirmed: true, actions: [] } }) });
    await renderUi(<RevisionEditorPage />);
    expect(hasTestId("imported-chip")).toBe(false);
    expect(hasTestId("import-check")).toBe(false);
  });

  it("takes the mark away on coming back to the tab when someone else finished the check meanwhile", async () => {
    let isConfirmed = false;
    stubPage({
      [REVISION]: () => json(200, { ...makeRevision(["ko"], []), imported: { ...IMPORTED, is_confirmed: isConfirmed } }),
      "GET /api/imports/41": () => json(200, { report: REPORT }),
    });
    await renderUi(<RevisionEditorPage />);
    const editor = findEditor();
    isConfirmed = true;
    await returnToTab();
    expect(hasTestId("import-check")).toBe(false);
    expect(hasTestId("imported-chip")).toBe(false);
    expect(findEditor()).toBe(editor); // 치던 편집기는 그대로다
  });

  const SEEN = "smde.importChecks.1.dev.admin.41";

  /** 두 언어가 저마다 version을 가진 서버 — 확정은 보낸 version이 모두 지금 것일 때만 된다 */
  function stubVersions(initial: Partial<Record<DocLang, number>>) {
    const server = { versions: { ...initial }, sent: [] as unknown[], isConfirmed: false };
    const langs = () => (["ko", "en"] as const).filter((lang) => server.versions[lang] !== undefined);
    stubPage({
      [REVISION]: () => {
        const revision = makeRevision(langs(), []);
        return json(200, { ...revision, sources: revision.sources.map((source) => ({ ...source, version: server.versions[source.lang] })), imported: { ...IMPORTED, is_confirmed: server.isConfirmed } });
      },
      [SOURCE_KO]: () => json(200, { ...SOURCE, version: server.versions.ko }),
      [SAVE_KO]: () => {
        server.versions.ko = (server.versions.ko ?? 0) + 1;
        return json(200, { version: server.versions.ko, id_edits: [], saved_at: "2026-12-22T15:00:00+09:00" });
      },
      "GET /api/revisions/7/sources/en": () => json(200, { ...SOURCE, lang: "en", version: server.versions.en }),
      "GET /api/revisions/7/pair-line?from=ko&to=en&line=0": () => json(200, { line: 0, found: true }),
      "GET /api/revisions/7/pair-line?from=en&to=ko&line=0": () => json(200, { line: 0, found: true }),
      "GET /api/imports/41": () => json(200, { report: REPORT }),
      "POST /api/imports/41/confirm": (init) => {
        const { versions } = JSON.parse(String(init?.body)) as { versions: Partial<Record<DocLang, number>> };
        server.sent.push(versions);
        const unseen = (["en", "ko"] as const).find((lang) => server.versions[lang] !== versions[lang]);
        if (unseen) return json(409, { detail: { code: "version_conflict", current_version: server.versions[unseen] ?? 0, lang: unseen } });
        server.isConfirmed = true;
        return json(200, {});
      },
    });
    return server;
  }

  it("does not finish over a language nobody opened here, however often it is asked", async () => {
    const server = stubVersions({ ko: 1, en: 3 });
    await renderUi(<RoutedPage />);
    await clickTestId("import-check-toggle");
    await clickTestId("import-check-finish");
    await clickTestId("import-check-finish"); // 판을 다시 읽은 것은 본 것이 아니다
    expect(readTestId("import-check-failure")).toContain("The English text has not been opened - check it, then finish again");
    await clickTestId("import-check-open-unseen");
    expect(findTestId("lang-tab-en").getAttribute("aria-current")).toBe("page");
    expect(hasTestId("import-check")).toBe(true);
    await clickTestId("import-check-finish");
    expect(server.sent).toEqual([{ ko: 1, en: 0 }, { ko: 1, en: 0 }, { ko: 1, en: 3 }]);
    expect(hasTestId("import-check")).toBe(false);
  });

  it("does not finish over a language somebody added while this page was open — not after coming back to the tab either", async () => {
    const server = stubVersions({ ko: 1 });
    await renderUi(<RoutedPage />);
    await clickTestId("import-check-toggle");
    server.versions.en = 1; // 다른 사람이 영문을 더했다
    await clickTestId("import-check-finish");
    await clickTestId("import-check-finish");
    await returnToTab();
    await clickTestId("import-check-finish");
    expect(server.isConfirmed).toBe(false);
    await clickTestId("import-check-open-unseen");
    await clickTestId("import-check-finish");
    expect(server.sent).toEqual([{ ko: 1 }, { ko: 1, en: 0 }, { ko: 1, en: 0 }, { ko: 1, en: 1 }]);
    expect(server.isConfirmed).toBe(true);
  });

  it("counts what was looked at yesterday while it is still the same text, and not after somebody edited it", async () => {
    window.localStorage.setItem(SEEN, '{"marks":[],"versions":{"en":3}}');
    const server = stubVersions({ ko: 1, en: 4 }); // 어제 본 뒤 영문 작성자가 고쳤다
    await renderUi(<RoutedPage />);
    await clickTestId("import-check-toggle");
    await clickTestId("import-check-finish");
    expect(readTestId("import-check-failure")).toContain("The English text changed");
    window.localStorage.setItem(SEEN, '{"marks":[],"versions":{"en":4}}'); // 어제 본 것이 지금 것이면
    await clickTestId("import-check-finish");
    expect(server.sent).toEqual([{ ko: 1, en: 3 }, { ko: 1, en: 4 }]);
    expect(server.isConfirmed).toBe(true);
    expect(window.localStorage.getItem(SEEN)).toBeNull(); // 끝난 것은 잊는다 — 되돌려 다시 대조하면 처음부터 본다
  });

  it("counts the text this person saved last, also when the answer came after leaving the page", async () => {
    stubVersions({ ko: 1 });
    await renderUi(<RoutedPage />);
    await act(async () => findEditor().dispatch({ changes: { from: 0, insert: "가" }, userEvent: "input.type" }));
    await act(async () => navigation.push("/documents/9/revisions/7/pairs")); // 저장을 기다리지 않고 떠났다
    await settle();
    expect(hasTestId("pairs-back")).toBe(true);
    expect(JSON.parse(window.localStorage.getItem(SEEN) ?? "{}")).toEqual({ marks: [], versions: { ko: 2 } });
  });

  it("goes on from the item pressed when it leads to the other language", async () => {
    Element.prototype.scrollIntoView = vi.fn();
    const report = [
      { code: "text_lost", level: "must" as const, lang: "ko" as const, block_id: "b-aaaa", line: 0, text: "", count: 1, block_state: "same" },
      { code: "symbol_unknown", level: "must" as const, lang: "en" as const, block_id: "b-bbbb", line: 2, text: "", count: 1, block_state: "same" },
    ];
    stubPage({
      [REVISION]: () => json(200, { ...makeRevision(["ko", "en"], []), imported: { ...IMPORTED, must_count: 2 } }),
      [PREVIEW]: () => json(200, { html: "", checks: [], numbers: [], targets: [], guides: [], blocks: [{ id: "b-aaaa", kind: "paragraph", line_start: 0, line_end: 1 }, { id: "b-bbbb", kind: "paragraph", line_start: 2, line_end: 3 }] }),
      "GET /api/revisions/7/sources/en": () => json(200, { ...SOURCE, lang: "en" }),
      "GET /api/imports/41": () => json(200, { report }),
    });
    await renderUi(<RoutedPage />);
    await clickTestId("import-check-toggle");
    await clickTestId("import-check-go-1");
    expect(findTestId("lang-tab-en").getAttribute("aria-current")).toBe("page");
    expect(findTestId("import-check-item-1").getAttribute("aria-current")).toBe("true");
    expect(findTestId("import-check-item-0").getAttribute("aria-current")).toBeNull();
  });

  it("finishes with the texts looked at here in both languages, and keeps the list open across them", async () => {
    let version = 1;
    let confirmed: unknown = null;
    const fetchMock = stubPage({
      [REVISION]: () => json(200, { ...makeRevision(["ko", "en"], []), imported: IMPORTED }),
      [SAVE_KO]: () => json(200, { version: (version += 1), id_edits: [], saved_at: "2026-12-22T15:00:00+09:00" }),
      "GET /api/revisions/7/sources/en": () => json(200, { ...SOURCE, lang: "en", version: 4 }), // 판을 읽은 뒤 영어가 고쳐졌고, 지금 그 글을 본다
      "GET /api/revisions/7/pair-line?from=ko&to=en&line=0": () => json(200, { line: 0, found: true }),
      "GET /api/imports/41": () => json(200, { report: REPORT }),
      "POST /api/imports/41/confirm": (init) => {
        confirmed = JSON.parse(String(init?.body));
        return json(200, { ...makeRevision(["ko", "en"], []), imported: { ...IMPORTED, is_confirmed: true } });
      },
    });
    await renderUi(<RoutedPage />);
    await clickTestId("import-check-toggle");
    await act(async () => findEditor().dispatch({ changes: { from: 0, insert: "가" }, userEvent: "input.type" }));
    await clickTestId("lang-tab-en"); // 친 글을 저장하고 옮긴다
    expect(findTestId("lang-tab-en").getAttribute("aria-current")).toBe("page");
    expect(hasTestId("import-check-list")).toBe(true);
    await clickTestId("import-check-finish");
    expect(confirmed).toEqual({ versions: { ko: 2, en: 4 } });
    expect(listCalls(fetchMock)).toContain("POST /api/imports/41/confirm");
  });
});
