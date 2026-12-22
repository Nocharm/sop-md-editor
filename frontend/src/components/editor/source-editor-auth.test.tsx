// 원문 편집 화면의 로그인 끝 시험 — 저장이 401(조용한 갱신 뒤)이면 복사 · 다시 로그인 막대, 다시 로그인 전 글을 이 탭에 남기고, 돌아오면 서버 글과 다를 때만 복사 · 버리기 막대.
import { EditorView } from "@codemirror/view";
import { act } from "react";
import { describe, expect, it, vi } from "vitest";

import type { RevisionDetail, SourceView } from "@/lib/api-documents";
import { MESSAGES } from "@/lib/i18n-messages";
import { SignInAgainContext, type SignInAgain } from "@/lib/sign-in-again";
import { clickTestId, hasTestId, installDomHarness, json, readTestId, renderUi, settle, stubApi as stubRoutes } from "@/test-utils/dom-harness";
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
  addable_langs: [],
  review: { round: null, open_counts: {} },
};

const SAVE = "PUT /api/revisions/7/sources/ko";
const PREVIEW = "POST /api/revisions/7/preview";
const KEPT_KEY = "smde.keptText.7.ko";
const SIGNED_OUT = () => json(401, { detail: "missing bearer token" });
const SAVED = () => json(200, { version: 2, id_edits: [], saved_at: "2026-12-21T13:05:00+09:00" });

/** 편집 화면이 스스로 읽는 검토는 빈 답으로 */
function stubApi(routes: Parameters<typeof stubRoutes>[0]) {
  return stubRoutes({ ...makeQuietReview(7), ...routes });
}

async function mountEditor(signInAgain: SignInAgain | null): Promise<EditorView> {
  const editor = <SourceEditor revision={REVISION} source={SOURCE} header={{ crumbs: [], title: "Gloves", meta: null }} onReload={() => {}} onRevisionChanged={() => {}} onOpenedNext={() => {}} onOpenSource={() => {}} onOpenPairs={() => {}} onOpenThread={() => {}} onLanguageAdded={async () => {}} />;
  await renderUi(signInAgain ? <SignInAgainContext.Provider value={signInAgain}>{editor}</SignInAgainContext.Provider> : editor);
  const content = document.querySelector(".cm-content");
  const view = content instanceof HTMLElement ? EditorView.findFromDOM(content) : null;
  if (!view) throw new Error("the editor was not mounted");
  return view;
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
    stubApi({ [SAVE]: SIGNED_OUT, [PREVIEW]: () => json(200, { html: "", checks: [], blocks: [] }) });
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
    expect(window.sessionStorage.getItem(KEPT_KEY)).toBe("가!?\n");
    expect(signInAgain).toHaveBeenCalledTimes(1);
  });

  it("copies the typed text from the sign-in bar", async () => {
    const copied = stubClipboard();
    stubApi({ [SAVE]: SIGNED_OUT, [PREVIEW]: () => json(200, { html: "", checks: [], blocks: [] }) });
    const view = await mountEditor(vi.fn<SignInAgain>(async () => {}));
    await typeAndSave(view);

    await clickTestId("editor-auth-copy");
    expect(copied).toEqual(["가!\n"]);
    expect(readTestId("editor-auth-copy-result")).toBe(MESSAGES.en["editor.conflict.copied"]);
  });

  it("does not leave for the sign-in when the tab cannot keep the text", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => {});
    stubApi({ [SAVE]: SIGNED_OUT, [PREVIEW]: () => json(200, { html: "", checks: [], blocks: [] }) });
    const signInAgain = vi.fn<SignInAgain>(async () => {});
    const view = await mountEditor(signInAgain);
    await typeAndSave(view);
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("full", "QuotaExceededError");
    });

    await clickTestId("editor-auth-signin");
    expect(readTestId("editor-auth-keep-failed")).toBe(MESSAGES.en["editor.auth.keep-failed"]);
    expect(signInAgain).not.toHaveBeenCalled();
  });

  it("offers only the copy without a sign-in (dev mode)", async () => {
    stubApi({ [SAVE]: SIGNED_OUT, [PREVIEW]: () => json(200, { html: "", checks: [], blocks: [] }) });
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
    window.sessionStorage.setItem(KEPT_KEY, "가 kept\n");
    stubApi({ [PREVIEW]: () => json(200, { html: "", checks: [], blocks: [] }) });
    const view = await mountEditor(null);

    expect(readTestId("editor-kept-text")).toContain(MESSAGES.en["editor.kept.message"]);
    expect(view.state.doc.toString()).toBe("가\n");
    await clickTestId("editor-kept-text-copy");
    expect(copied).toEqual(["가 kept\n"]);

    await clickTestId("editor-kept-text-discard");
    expect(hasTestId("editor-kept-text")).toBe(false);
    expect(window.sessionStorage.getItem(KEPT_KEY)).toBeNull();
  });

  it("forgets a kept text that is already the server text", async () => {
    window.sessionStorage.setItem(KEPT_KEY, SOURCE.source);
    stubApi({ [PREVIEW]: () => json(200, { html: "", checks: [], blocks: [] }) });
    await mountEditor(null);

    expect(hasTestId("editor-kept-text")).toBe(false);
    expect(window.sessionStorage.getItem(KEPT_KEY)).toBeNull();
  });

  it("forgets the kept text once a save of the same text lands", async () => {
    window.sessionStorage.setItem(KEPT_KEY, "가!\n");
    stubApi({ [SAVE]: SAVED, [PREVIEW]: () => json(200, { html: "", checks: [], blocks: [] }) });
    const view = await mountEditor(null);
    expect(hasTestId("editor-kept-text")).toBe(true);

    await typeAndSave(view);
    expect(hasTestId("editor-kept-text")).toBe(false);
    expect(window.sessionStorage.getItem(KEPT_KEY)).toBeNull();
  });

  it("keeps offering it after a save of other text", async () => {
    window.sessionStorage.setItem(KEPT_KEY, "가 kept\n");
    stubApi({ [SAVE]: SAVED, [PREVIEW]: () => json(200, { html: "", checks: [], blocks: [] }) });
    const view = await mountEditor(null);

    await typeAndSave(view);
    expect(hasTestId("editor-kept-text")).toBe(true);
    expect(window.sessionStorage.getItem(KEPT_KEY)).toBe("가 kept\n");
  });
});
