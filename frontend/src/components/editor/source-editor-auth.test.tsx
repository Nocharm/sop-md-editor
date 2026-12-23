// 원문 편집 화면의 친 글 지키기 시험 — 저장이 401(조용한 갱신 뒤)이면 복사 · 다시 로그인 막대, 로그인하러 가거나 저장하지 못한 채 다른 화면으로 가면 글을 이 탭에 남기고, 같은 사람이 돌아오면 서버 글과 다를 때만 복사 · 버리기 막대(복사하지 않은 글은 묻고 버린다). 마지막 저장이 되면 지운다. 다른 사람이면 보이지 않고 지워진다.
import { EditorView } from "@codemirror/view";
import { act, useState } from "react";
import { describe, expect, it, vi } from "vitest";

import type { RevisionDetail, SourceView } from "@/lib/api-documents";
import { MESSAGES } from "@/lib/i18n-messages";
import { keepText, readKeptTexts } from "@/lib/kept-text";
import { SignInAgainContext, type SignInAgain } from "@/lib/sign-in-again";
import { LoginIdContext } from "@/lib/signed-in-user";
import { useForgetOthers } from "@/lib/use-forget-others";
import { clickTestId, findTestId, hasTestId, installDomHarness, json, readTestId, renderUi, settle, stubApi as stubRoutes } from "@/test-utils/dom-harness";
import { makeQuietReview } from "@/test-utils/review-fixtures";

import { SourceEditor } from "./source-editor";

installDomHarness();

const SOURCE: SourceView = {
  lang: "ko",
  source: "가\n",
  version: 1,
  author_login: "writer.one",
  author_name: "Writer One",
  updated_at: "2026-12-21T12:00:00+09:00",
  can_write: true,
};

const REVISION: RevisionDetail = {
  id: 7,
  document: { id: 3, doc_no: null, title: "Gloves", kind: "SOP" },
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
};

const SAVE = "PUT /api/revisions/7/sources/ko";
const PREVIEW = "POST /api/revisions/7/preview";
const KEPT_KEY = "smde.keptText.1.dev.admin.7.ko"; // 인증 층 밖(dev)의 사람은 고른 dev 사용자
const SIGNED_OUT = () => json(401, { detail: "missing bearer token" });
const SAVED = () => json(200, { version: 2, id_edits: [], saved_at: "2026-12-21T13:05:00+09:00" });

/** 편집 화면이 스스로 읽는 검토는 빈 답으로 */
function stubApi(routes: Parameters<typeof stubRoutes>[0]) {
  return stubRoutes({ ...makeQuietReview(7), ...routes });
}

const EDITOR = <SourceEditor revision={REVISION} source={SOURCE} header={{ crumbs: [], title: "Gloves", meta: null }} onReload={() => {}} onRevisionChanged={() => {}} onOpenedNext={() => {}} onOpenSource={() => {}} onOpenPairs={() => {}} onOpenReport={() => {}} onOpenThread={() => {}} onLanguageAdded={async () => {}} />;

function findEditor(): EditorView {
  const content = document.querySelector(".cm-content");
  const view = content instanceof HTMLElement ? EditorView.findFromDOM(content) : null;
  if (!view) throw new Error("the editor was not mounted");
  return view;
}

async function mountEditor(signInAgain: SignInAgain | null): Promise<EditorView> {
  await renderUi(signInAgain ? <SignInAgainContext.Provider value={signInAgain}>{EDITOR}</SignInAgainContext.Provider> : EDITOR);
  return findEditor();
}

async function typeAndSave(view: EditorView, insert = "!") {
  await act(async () => {
    view.dispatch({ changes: { from: 1, insert } });
  });
  await act(async () => {
    window.dispatchEvent(new KeyboardEvent("keydown", { key: "s", code: "KeyS", ctrlKey: true }));
  });
  await settle();
}

function stubClipboard(): string[] {
  const copied: string[] = [];
  const execCommand = vi.fn(() => {
    copied.push(document.querySelector("textarea")?.value ?? "");
    return true;
  });
  Object.defineProperty(document, "execCommand", { value: execCommand, configurable: true });
  return copied;
}

describe("SourceEditor — sign-in ended", () => {
  it("shows the sign-in bar after a 401, keeps the typed text in this tab and signs in again", async () => {
    stubApi({ [SAVE]: SIGNED_OUT, [PREVIEW]: () => json(200, { html: "", checks: [], numbers: [], targets: [], guides: [], blocks: [] }) });
    const signInAgain = vi.fn<SignInAgain>(async () => {});
    const view = await mountEditor(signInAgain);
    await typeAndSave(view);

    expect(readTestId("editor-auth")).toContain(MESSAGES.en["editor.auth.message"]);
    expect(document.querySelector('[data-testid="editor-save-status"]')?.getAttribute("data-state")).toBe("auth");
    expect(readTestId("editor-save-status")).toBe(`Not saved — ${MESSAGES.en["status.401"]}`);
    expect(view.state.readOnly).toBe(false);

    await act(async () => {
      view.dispatch({ changes: { from: 2, insert: "?" } });
    });
    await clickTestId("editor-auth-signin");
    expect(readKeptTexts(KEPT_KEY)).toEqual(["가!?\n"]);
    expect(signInAgain).toHaveBeenCalledTimes(1);
  });

  it("copies the typed text from the sign-in bar", async () => {
    const copied = stubClipboard();
    stubApi({ [SAVE]: SIGNED_OUT, [PREVIEW]: () => json(200, { html: "", checks: [], numbers: [], targets: [], guides: [], blocks: [] }) });
    const view = await mountEditor(vi.fn<SignInAgain>(async () => {}));
    await typeAndSave(view);

    await clickTestId("editor-auth-copy");
    expect(copied).toEqual(["가!\n"]);
    expect(readTestId("editor-auth-copy-result")).toBe(MESSAGES.en["editor.conflict.copied"]);
  });

  it("does not leave for the sign-in when the tab cannot keep the text", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => {});
    stubApi({ [SAVE]: SIGNED_OUT, [PREVIEW]: () => json(200, { html: "", checks: [], numbers: [], targets: [], guides: [], blocks: [] }) });
    const signInAgain = vi.fn<SignInAgain>(async () => {});
    const view = await mountEditor(signInAgain);
    await typeAndSave(view);
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("full", "QuotaExceededError");
    });

    await clickTestId("editor-auth-signin");
    expect(readTestId("editor-auth-keep-failed")).toBe(MESSAGES.en["editor.auth.keep-failed"]);
    expect(signInAgain).not.toHaveBeenCalled();
    expect(hasTestId("editor-kept-text")).toBe(false); // 글은 이 편집기에 그대로 있다 — 편집기에 없는 글처럼 내놓지 않는다
    expect(readKeptTexts(KEPT_KEY)).toEqual([]);
  });

  it("goes on offering the same text left behind before, when the tab cannot keep it again", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => {});
    stubApi({ [SAVE]: SIGNED_OUT, [PREVIEW]: () => json(200, { html: "", checks: [], numbers: [], targets: [], guides: [], blocks: [] }) });
    keepText(KEPT_KEY, "가!\n");
    const view = await mountEditor(vi.fn<SignInAgain>(async () => {}));
    await typeAndSave(view);
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("full", "QuotaExceededError");
    });
    await clickTestId("editor-auth-signin");
    expect(readKeptTexts(KEPT_KEY)).toEqual(["가!\n"]);
  });

  it("offers only the copy without a sign-in (dev mode)", async () => {
    stubApi({ [SAVE]: SIGNED_OUT, [PREVIEW]: () => json(200, { html: "", checks: [], numbers: [], targets: [], guides: [], blocks: [] }) });
    const view = await mountEditor(null);
    await typeAndSave(view);

    expect(hasTestId("editor-auth")).toBe(true);
    expect(hasTestId("editor-auth-copy")).toBe(true);
    expect(hasTestId("editor-auth-signin")).toBe(false);
  });
});

describe("SourceEditor — text kept before signing in again", () => {
  it("offers the kept text without putting it in the editor, and Discard forgets it", async () => {
    const copied = stubClipboard();
    keepText(KEPT_KEY, "가 kept\n");
    stubApi({ [PREVIEW]: () => json(200, { html: "", checks: [], numbers: [], targets: [], guides: [], blocks: [] }) });
    const view = await mountEditor(null);

    expect(readTestId("editor-kept-text")).toContain(MESSAGES.en["editor.kept.message"]);
    expect(view.state.doc.toString()).toBe("가\n");
    await clickTestId("editor-kept-text-copy");
    expect(copied).toEqual(["가 kept\n"]);

    await clickTestId("editor-kept-text-discard");
    expect(hasTestId("editor-kept-text")).toBe(false);
    expect(window.sessionStorage.getItem(KEPT_KEY)).toBeNull();
  });

  /** 마우스로 — 몇 번째 누름인지까지. 두 번 누르면 둘째는 그 자리에 새로 온 것을 누른다 */
  async function press(id: string, count: number) {
    await act(async () => findTestId(id).dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true, detail: count })));
    await settle();
  }

  it("asks before it throws away a text that was not copied, and takes a double click for one", async () => {
    for (const text of ["앞의 글\n", "새 글\n"]) keepText(KEPT_KEY, text);
    stubApi({ [PREVIEW]: () => json(200, { html: "", checks: [], numbers: [], targets: [], guides: [], blocks: [] }) });
    await mountEditor(null);

    await press("editor-kept-text-discard", 1);
    expect(readTestId("editor-kept-text")).toContain(MESSAGES.en["editor.kept.discard-confirm"]);
    for (const id of ["editor-kept-text-discard-confirm", "editor-kept-text-discard-cancel"]) await press(id, 2);
    expect(hasTestId("editor-kept-text-discard-confirm")).toBe(true);
    expect(document.activeElement).toBe(findTestId("editor-kept-text-discard-cancel")); // 글쇠로 두 번 눌러도 버리지 않는다
    await press("editor-kept-text-discard-cancel", 0);
    expect(readKeptTexts(KEPT_KEY)).toEqual(["새 글\n", "앞의 글\n"]);

    await press("editor-kept-text-discard", 1);
    await press("editor-kept-text-discard-confirm", 1);
    await press("editor-kept-text-discard", 2);
    expect(readKeptTexts(KEPT_KEY)).toEqual(["앞의 글\n"]);
    expect(readTestId("editor-kept-text")).toContain(MESSAGES.en["editor.kept.message"]); // 앞의 글은 아직 묻지도 않았다
  });

  it("no longer asks once the text was copied, but does when the copy failed", async () => {
    const copied = stubClipboard();
    keepText(KEPT_KEY, "가 kept\n");
    stubApi({ [PREVIEW]: () => json(200, { html: "", checks: [], numbers: [], targets: [], guides: [], blocks: [] }) });
    await mountEditor(null);
    await clickTestId("editor-kept-text-discard");
    await clickTestId("editor-kept-text-copy");
    expect(copied).toEqual(["가 kept\n"]);
    expect(hasTestId("editor-kept-text-discard-confirm")).toBe(false);

    keepText(KEPT_KEY, "가 kept 2\n");
    await settle();
    Object.defineProperty(document, "execCommand", { value: () => false, configurable: true });
    await clickTestId("editor-kept-text-copy");
    await clickTestId("editor-kept-text-discard");
    expect(hasTestId("editor-kept-text-discard-confirm")).toBe(true);
  });

  it("forgets a kept text that is already the server text", async () => {
    keepText(KEPT_KEY, SOURCE.source);
    stubApi({ [PREVIEW]: () => json(200, { html: "", checks: [], numbers: [], targets: [], guides: [], blocks: [] }) });
    await mountEditor(null);

    expect(hasTestId("editor-kept-text")).toBe(false);
    expect(window.sessionStorage.getItem(KEPT_KEY)).toBeNull();
  });

  it("forgets the kept text once a save of the same text lands", async () => {
    keepText(KEPT_KEY, "가!\n");
    stubApi({ [SAVE]: SAVED, [PREVIEW]: () => json(200, { html: "", checks: [], numbers: [], targets: [], guides: [], blocks: [] }) });
    const view = await mountEditor(null);
    expect(hasTestId("editor-kept-text")).toBe(true);

    await typeAndSave(view);
    expect(hasTestId("editor-kept-text")).toBe(false);
    expect(window.sessionStorage.getItem(KEPT_KEY)).toBeNull();
  });

  it("keeps offering it after a save of other text", async () => {
    keepText(KEPT_KEY, "가 kept\n");
    stubApi({ [SAVE]: SAVED, [PREVIEW]: () => json(200, { html: "", checks: [], numbers: [], targets: [], guides: [], blocks: [] }) });
    const view = await mountEditor(null);

    await typeAndSave(view);
    expect(hasTestId("editor-kept-text")).toBe(true);
    expect(readKeptTexts(KEPT_KEY)).toEqual(["가 kept\n"]);
  });
});

describe("SourceEditor — leaving with text the server does not have", () => {
  /** 앱 안의 다른 화면에 다녀온다 — 그동안 편집 화면은 내려간다 */
  function App() {
    const [isAway, setIsAway] = useState(false);
    return (
      <>
        <button type="button" data-testid="go" onClick={() => setIsAway((away) => !away)} />
        {isAway ? null : EDITOR}
      </>
    );
  }

  async function mountApp(save: () => Response | Promise<Response>) {
    vi.spyOn(console, "warn").mockImplementation(() => {}); // 떠나며 한 번 더 보낸 저장이 안 되면 상태 코드를 남긴다
    stubApi({ [SAVE]: save, [PREVIEW]: () => json(200, { html: "", checks: [], numbers: [], targets: [], guides: [], blocks: [] }) });
    await renderUi(<App />);
  }

  async function type(insert: string) {
    await act(async () => {
      findEditor().dispatch({ changes: { from: 1, insert } });
    });
  }

  it.each<[string, () => Response]>([
    ["the sign-in ended", SIGNED_OUT],
    ["the server broke", () => json(500, {})],
    ["the text was refused", () => json(422, { detail: [{ type: "string_too_long", loc: ["body", "source"], msg: "too long" }] })],
    ["it was changed elsewhere", () => json(409, { detail: { code: "version_conflict", current_version: 9 } })],
    ["someone froze the revision", () => json(409, { detail: { code: "revision_not_draft" } })],
  ])("keeps it in this tab and offers it on the way back, without putting it in the editor: %s", async (_, answer) => {
    const copied = stubClipboard();
    await mountApp(answer);
    await typeAndSave(findEditor());
    await type("?");
    await clickTestId("go");
    await clickTestId("go");
    expect(findEditor().state.doc.toString()).toBe(SOURCE.source);
    expect(readTestId("editor-kept-text")).toBe(`${MESSAGES.en["editor.kept.message"]}${MESSAGES.en["editor.conflict.copy"]}${MESSAGES.en["editor.kept.discard"]}`);
    await clickTestId("editor-kept-text-copy");
    expect(copied).toEqual(["가?!\n"]);
  });

  it("keeps it until the save sent on leaving lands, whatever was typed while the one before was on its way", async () => {
    const answers: ((response: Response) => void)[] = [];
    await mountApp(() => new Promise<Response>((resolve) => answers.push(resolve)));
    await typeAndSave(findEditor());
    await type("?");
    await clickTestId("go");
    expect(readKeptTexts(KEPT_KEY)).toEqual(["가?!\n"]);
    await act(async () => answers[0](SAVED()));
    await settle();
    expect(readKeptTexts(KEPT_KEY)).toEqual(["가?!\n"]); // 앞의 저장에는 "?"가 없다
    await act(async () => answers[1](SAVED()));
    await settle();
    expect(readKeptTexts(KEPT_KEY)).toEqual([]);
    await clickTestId("go");
    expect(hasTestId("editor-kept-text")).toBe(false);
  });

  it("leaves nothing when everything was saved", async () => {
    await mountApp(SAVED);
    await typeAndSave(findEditor());
    await clickTestId("go");
    expect(Object.keys(window.sessionStorage)).toEqual([]);
  });

  it("does not lose a text that was not copied yet — to a save that lands, or to a newer one that does not", async () => {
    const copied = stubClipboard();
    let answer = SAVED;
    keepText(KEPT_KEY, "앞의 글\n");
    await mountApp(() => answer());
    await type("!");
    await clickTestId("go");
    await clickTestId("go");
    await clickTestId("editor-kept-text-copy");

    answer = () => json(500, {});
    await type("!");
    await clickTestId("go");
    await clickTestId("go");
    expect(readTestId("editor-kept-text")).toContain("More from before: 1.");
    await clickTestId("editor-kept-text-copy");
    await clickTestId("editor-kept-text-discard");
    expect(readTestId("editor-kept-text")).not.toContain("More from before");
    expect(hasTestId("editor-kept-text-copy-result")).toBe(false); // 복사한 것은 버린 글이다
    await clickTestId("editor-kept-text-copy");
    await clickTestId("editor-kept-text-discard");
    expect(hasTestId("editor-kept-text")).toBe(false);
    expect(copied).toEqual(["앞의 글\n", "가!\n", "앞의 글\n"]);
  });
});

describe("SourceEditor — signing in again in the same tab", () => {
  /** 인증 층처럼 — 로그인하지 않은 동안은 화면이 없고, 로그인한 사람을 알면 다른 사람의 글을 지운다 */
  function App() {
    const [loginId, setLoginId] = useState<string | null>("writer.one");
    useForgetOthers(loginId);
    if (loginId === null) return ["writer.one", "one"].map((id) => <button key={id} type="button" data-testid={`sign-in-${id}`} onClick={() => setLoginId(id)} />);
    return (
      <SignInAgainContext.Provider value={async () => setLoginId(null)}>
        <button type="button" data-testid="sign-out" onClick={() => setLoginId(null)} />
        <LoginIdContext.Provider value={loginId}>{EDITOR}</LoginIdContext.Provider>
      </SignInAgainContext.Provider>
    );
  }

  /** writer.one이 치다가 세션이 끝나 로그인 화면으로 */
  async function typeAndLeaveForSignIn() {
    vi.spyOn(console, "warn").mockImplementation(() => {}); // 떠나며 한 번 더 보내는 저장도 401이다
    stubApi({ [SAVE]: SIGNED_OUT, [PREVIEW]: () => json(200, { html: "", checks: [], numbers: [], targets: [], guides: [], blocks: [] }) });
    await renderUi(<App />);
    await typeAndSave(findEditor());
    await clickTestId("editor-auth-signin");
    expect(document.querySelector(".cm-content")).toBeNull();
  }

  it("gives the typed text back to the same person", async () => {
    const copied = stubClipboard();
    await typeAndLeaveForSignIn();
    await clickTestId("sign-in-writer.one");
    await clickTestId("editor-kept-text-copy");
    expect(copied).toEqual(["가!\n"]);
  });

  it("shows nothing of it to someone else, and leaves nothing of it in the tab", async () => {
    window.sessionStorage.setItem("smde.keptText.7.ko", "주인을 모르는 옛 꼴");
    await typeAndLeaveForSignIn();
    await clickTestId("sign-in-one"); // 앞사람의 아이디 끝과 같은 아이디
    expect(hasTestId("editor-kept-text")).toBe(false);
    expect(Object.keys(window.sessionStorage)).toEqual([]);
    await clickTestId("sign-out");
    await clickTestId("sign-in-writer.one"); // 그 뒤에 앞사람이 돌아와도 이미 없다
    expect(hasTestId("editor-kept-text")).toBe(false);
  });
});
