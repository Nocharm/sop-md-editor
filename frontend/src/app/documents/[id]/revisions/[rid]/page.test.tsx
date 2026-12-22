// 판 편집 화면 시험 — 언어를 더하면 판을 다시 읽은 뒤에 새 언어로 옮기고(낡은 판에는 새 원문이 없다), 언어 탭 · 짝 보기를 주소로, ?line · ?top · ?thread를 편집기에 넘기고, 보던 오른쪽 칸이 언어를 바꿔도 남는다.
import { EditorView } from "@codemirror/view";
import { act, useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { DocLang, RevisionDetail, SourceMeta, SourceView } from "@/lib/api-documents";
import { forgetUnsentWork } from "@/lib/unsent-work";
import { changeValue, clickTestId, findTestId, hasTestId, installDomHarness, isAskedOnClose, json, listCalls, renderUi, settle, stubApi } from "@/test-utils/dom-harness";
import { makeOverview, makeQuietReview, makeRound, makeThread } from "@/test-utils/review-fixtures";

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
    addable_langs: addable,
    review: { round: null, open_counts: {} },
  };
}

const QUIET_REVIEW = { ...makeQuietReview(7), ...makeQuietReview(7, "en") }; // 검토를 연 적 없는 판
const BACKGROUND_READS: ReadonlySet<string> = new Set([PREVIEW, ...Object.keys(QUIET_REVIEW)]); // 편집 화면이 스스로 읽는 것

function stubPage(routes: Parameters<typeof stubApi>[0]) {
  return stubApi({ [SOURCE_KO]: () => json(200, SOURCE), [PREVIEW]: () => json(200, { html: "", checks: [], blocks: [] }), ...QUIET_REVIEW, ...routes });
}

beforeEach(() => {
  navigation.query = "lang=ko";
  navigation.push.mockReset(); // vi.restoreAllMocks는 vi.fn의 기록을 비우지 않는다
  // jsdom에는 글 범위의 자리 재기가 없다 — CodeMirror가 커서 줄로 굴릴 때(scrollIntoView) 다음 틀에서 잰다
  Range.prototype.getClientRects ??= () => document.createElement("span").getClientRects();
  Range.prototype.getBoundingClientRect ??= () => document.createElement("span").getBoundingClientRect();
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

    expect(listCalls(fetchMock).filter((key) => !BACKGROUND_READS.has(key))).toEqual([REVISION, SOURCE_KO, ADD_SOURCE, "GET /api/revisions/7/pair-line?from=ko&to=en&line=0", REVISION]);
    expect(navigation.push).toHaveBeenCalledWith("/documents/9/revisions/7?lang=en&line=0&top=0");
    expect(readsWhenMoved).toBe(2); // 옮길 때는 이미 새 원문이 든 판이다 — 아니면 첫 원문(ko)으로 떨어진다
    expect(hasTestId("lang-tab-en")).toBe(true);
    expect(hasTestId("lang-add-en")).toBe(false);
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
      "PUT /api/revisions/7/sources/ko": (init) => {
        server.source = (JSON.parse(String(init?.body)) as { source: string }).source;
        server.version += 1;
        return json(200, { version: server.version, id_edits: [], saved_at: "2026-12-22T15:00:00+09:00" });
      },
      "GET /api/revisions/7/review/threads": () => new Promise<Response>((resolve) => (answerThreads = resolve)),
      "POST /api/revisions/7/freeze": () => new Promise<Response>((resolve) => (answerFreeze = resolve)),
    });
    await renderUi(<RevisionEditorPage />);
    await clickTestId("revision-action-freeze"); // 친 글이 없어 곧바로 의견을 읽는다
    await act(async () => findEditor().dispatch({ changes: { from: 0, insert: "마지막에 친 글 " }, userEvent: "input.type" }));
    await act(async () => answerThreads(json(200, { versions: { ko: 1 }, threads: [] })));
    await settle();
    expect(listCalls(fetchMock).slice(-2)).toEqual(["PUT /api/revisions/7/sources/ko", "POST /api/revisions/7/freeze"]);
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
});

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

  /** 주소가 바뀌면 화면이 다시 그려진다 — 진짜 라우터처럼. 짝 보기로 가면 이 화면은 내려간다 */
  function RoutedPage() {
    const [address, setAddress] = useState("");
    navigation.push.mockImplementation((href) => {
      navigation.query = href.split("?")[1] ?? "";
      setAddress(href);
    });
    if (address.endsWith("/pairs")) return <button type="button" data-testid="pairs-back" onClick={() => navigation.push("/documents/9/revisions/7?lang=ko")} />;
    return <RevisionEditorPage />;
  }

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
      "PUT /api/revisions/7/sources/ko": () => {
        version = 5; // 다른 창에서 먼저 저장했다
        return json(409, { detail: { code: "version_conflict", current_version: 5 } });
      },
    });
    await renderUi(<RoutedPage />);
    await writeBoth();
    const before = findEditor();
    await act(async () => before.dispatch({ changes: { from: 0, insert: "!" } }));
    await act(async () => {
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "s", code: "KeyS", ctrlKey: true }));
    });
    await settle();
    await clickTestId("editor-conflict-reload");
    await clickTestId("editor-conflict-confirm-ok");
    expect(hasTestId("editor-conflict")).toBe(false);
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
    await renderUi(<RoutedPage />);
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
