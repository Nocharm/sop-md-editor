// 원문 편집기 이음 시험 — 진짜 React · CodeMirror(jsdom)에서 저장 단축키 · 저장 상태 · 읽기 전용 까닭 · 충돌 막대를 fetch 스텁으로 본다.
import { EditorView } from "@codemirror/view";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { SourceView } from "@/lib/api-documents";
import { I18nProvider } from "@/lib/i18n";
import { MESSAGES } from "@/lib/i18n-messages";

import { SourceEditor } from "./source-editor";

const SOURCE: SourceView = {
  lang: "ko",
  source: "가\n",
  version: 1,
  author_login: "writer.one",
  author_name: "Writer One",
  updated_at: "2026-12-21T12:00:00+09:00",
  can_write: true,
};

let root: Root | null = null;
let host: HTMLDivElement;

function stubFetch(status: number, body: unknown) {
  const fetchMock = vi.fn<typeof fetch>(async () => new Response(JSON.stringify(body), { status }));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

async function mount(source: SourceView = SOURCE, onReload: () => void = () => {}) {
  await act(async () => {
    root = createRoot(host);
    root.render(
      <I18nProvider>
        <SourceEditor revisionId={7} revisionState="draft" source={source} onReload={onReload} />
      </I18nProvider>,
    );
  });
  const content = host.querySelector(".cm-content");
  const view = content instanceof HTMLElement ? EditorView.findFromDOM(content) : null;
  if (!view) throw new Error("the editor was not mounted");
  return view;
}

async function typeAndSave(view: EditorView) {
  await act(async () => {
    view.dispatch({ changes: { from: 1, insert: "!" } });
  });
  await act(async () => {
    window.dispatchEvent(new KeyboardEvent("keydown", { key: "s", code: "KeyS", ctrlKey: true }));
  });
}

function readTestId(id: string): string | null {
  return host.querySelector(`[data-testid="${id}"]`)?.textContent ?? null;
}

beforeEach(() => {
  Reflect.set(globalThis, "IS_REACT_ACT_ENVIRONMENT", true); // React가 act 밖 갱신을 경고하게
  window.localStorage.clear();
  host = document.createElement("div");
  document.body.append(host);
  // jsdom에는 <dialog>.showModal이 없을 수 있다 — 모달은 열림만 표시한다
  HTMLDialogElement.prototype.showModal ??= function showModal(this: HTMLDialogElement) {
    this.setAttribute("open", "");
  };
});

afterEach(async () => {
  await act(async () => root?.unmount());
  root = null;
  vi.unstubAllGlobals();
  document.body.replaceChildren();
});

describe("SourceEditor", () => {
  it("saves on Ctrl+S, puts the server marker in the text and shows the saved time", async () => {
    const fetchMock = stubFetch(200, { version: 2, id_edits: [{ start: 2, end: 2, text: " {#b-aaaa}" }], saved_at: "2026-12-21T13:05:00+09:00" });
    const view = await mount();
    await act(async () => {
      view.dispatch({ changes: { from: 1, insert: "!" } });
    });
    expect(readTestId("editor-save-status")).toBe(MESSAGES.en["editor.status.unsaved"]);

    await act(async () => {
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "s", code: "KeyS", ctrlKey: true }));
    });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/revisions/7/sources/ko");
    expect(init?.method).toBe("PUT");
    expect(JSON.parse(String(init?.body))).toEqual({ source: "가!\n", base_version: 1 });
    expect(view.state.doc.toString()).toBe("가! {#b-aaaa}\n");
    expect(readTestId("editor-save-status")).toBe("Saved 13:05");
  });

  it("starts read-only for someone who is not the author and says why", async () => {
    stubFetch(200, {});
    const view = await mount({ ...SOURCE, can_write: false });
    expect(view.state.readOnly).toBe(true);
    expect(readTestId("editor-readonly-reason")).toBe("Only the author (Writer One) can edit this source.");
    expect(readTestId("editor-save-status")).toBe(MESSAGES.en["editor.status.readonly"]);
  });

  it("locks the editor when the server refuses the writer", async () => {
    stubFetch(403, { detail: { code: "not_author" } });
    const view = await mount();
    expect(view.state.readOnly).toBe(false);
    await typeAndSave(view);
    expect(view.state.readOnly).toBe(true);
    expect(readTestId("editor-readonly-reason")).toBe(MESSAGES.en["rule.not_author"]);
  });

  it("shows why a refused save was not saved", async () => {
    stubFetch(422, { detail: [{ type: "string_too_long", loc: ["body", "source"], msg: "too long" }] });
    const view = await mount();
    await typeAndSave(view);
    expect(readTestId("editor-save-status")).toBe(`Not saved — ${MESSAGES.en["status.422"]}`);
    expect(view.state.readOnly).toBe(false);
  });

  it("shows the conflict bar and reopens the saved text only after confirming", async () => {
    stubFetch(409, { detail: { code: "version_conflict", current_version: 5 } });
    const onReload = vi.fn();
    const view = await mount(SOURCE, onReload);
    await typeAndSave(view);
    expect(readTestId("editor-conflict")).toContain("now version 5");
    expect(view.state.readOnly).toBe(false);

    await act(async () => {
      host.querySelector<HTMLButtonElement>('[data-testid="editor-conflict-reload"]')?.click();
    });
    expect(onReload).not.toHaveBeenCalled();
    await act(async () => {
      document.querySelector<HTMLButtonElement>('[data-testid="editor-conflict-confirm-ok"]')?.click();
    });
    expect(onReload).toHaveBeenCalledTimes(1);
  });
});
