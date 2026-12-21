// 자동 저장 제어기 단위 시험 — 진짜 EditorView(jsdom) 위에서 기다림 · 한 번에 하나 · 표지 얹기 · 충돌 · 읽기 전용 · 로그인 끝 · 다시 시도 · 떠날 때.
import { EditorState, Transaction, type Extension } from "@codemirror/state";
import { EditorView } from "@codemirror/view";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "./api";
import type { SaveSourceResult } from "./api-documents";
import { AUTOSAVE_DELAY_MS, AUTOSAVE_RETRY_MS } from "./autosave-model";
import { serverEditAnnotation } from "./editor-sync";
import { startAutosave, type AutosaveStatus } from "./use-autosave";

interface Deferred<T> {
  promise: Promise<T>;
  resolve: (value: T) => void;
  reject: (reason: unknown) => void;
}

function defer<T>(): Deferred<T> {
  let resolve!: (value: T) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<T>((onResolve, onReject) => {
    resolve = onResolve;
    reject = onReject;
  });
  return { promise, resolve, reject };
}

function answer(version: number, idEdits: SaveSourceResult["id_edits"] = []): SaveSourceResult {
  return { version, id_edits: idEdits, saved_at: `2026-12-21T13:0${version}:00+09:00` };
}

function setUp(doc = "가\n", extensions: Extension[] = []) {
  const parent = document.createElement("div");
  document.body.append(parent);
  const view = new EditorView({ parent, state: EditorState.create({ doc, extensions }) });
  const calls: { source: string; base_version: number }[] = [];
  const answers: Deferred<SaveSourceResult>[] = [];
  const statuses: AutosaveStatus[] = [];
  const saved: string[] = [];
  const controller = startAutosave({
    view,
    baseVersion: 1,
    save: (body) => {
      calls.push(body);
      const deferred = defer<SaveSourceResult>();
      answers.push(deferred);
      return deferred.promise;
    },
    onStatus: (status) => statuses.push(status),
    onSaved: (source) => saved.push(source),
  });
  return {
    view,
    calls,
    saved,
    answers,
    controller,
    type: (from: number, insert: string) => view.dispatch({ changes: { from, insert } }),
    status: () => statuses.at(-1),
    statusCount: () => statuses.length,
  };
}

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.useRealTimers();
  document.body.replaceChildren();
});

describe("startAutosave", () => {
  it("saves after a quiet delay and sends the next save on the new version", async () => {
    const editor = setUp();
    editor.type(1, "!");
    expect(editor.status()?.state).toBe("dirty");
    await vi.advanceTimersByTimeAsync(AUTOSAVE_DELAY_MS - 1);
    editor.type(2, "!");
    await vi.advanceTimersByTimeAsync(AUTOSAVE_DELAY_MS - 1);
    expect(editor.calls).toEqual([]);
    await vi.advanceTimersByTimeAsync(1);
    expect(editor.calls).toEqual([{ source: "가!!\n", base_version: 1 }]);
    expect(editor.status()?.state).toBe("saving");

    editor.answers[0].resolve(answer(2, [{ start: 3, end: 3, text: " {#b-aaaa}" }]));
    await vi.advanceTimersByTimeAsync(0);
    expect(editor.view.state.doc.toString()).toBe("가!! {#b-aaaa}\n");
    expect(editor.status()).toMatchObject({ state: "idle", savedAt: "2026-12-21T13:02:00+09:00", failure: null });

    editor.type(0, "앞");
    await vi.advanceTimersByTimeAsync(AUTOSAVE_DELAY_MS);
    expect(editor.calls[1]).toEqual({ source: "앞가!! {#b-aaaa}\n", base_version: 2 });
  });

  it("puts the server markers around text typed while saving and saves again", async () => {
    const editor = setUp();
    editor.type(1, "!");
    await vi.advanceTimersByTimeAsync(AUTOSAVE_DELAY_MS);
    editor.type(0, "앞 ");
    expect(editor.status()?.state).toBe("saving-dirty");

    editor.answers[0].resolve(answer(2, [{ start: 2, end: 2, text: " {#b-aaaa}" }]));
    await vi.advanceTimersByTimeAsync(0);
    expect(editor.view.state.doc.toString()).toBe("앞 가! {#b-aaaa}\n");
    expect(editor.status()?.state).toBe("dirty");

    await vi.advanceTimersByTimeAsync(AUTOSAVE_DELAY_MS);
    expect(editor.calls[1]).toEqual({ source: "앞 가! {#b-aaaa}\n", base_version: 2 });
  });

  it("applies server markers outside the undo history without making the text unsaved", async () => {
    const transactions: Transaction[] = [];
    const editor = setUp("가\n", [EditorView.updateListener.of((update) => transactions.push(...update.transactions))]);
    editor.type(1, "!");
    editor.controller.saveNow();
    editor.answers[0].resolve(answer(2, [{ start: 2, end: 2, text: " {#b-aaaa}" }]));
    await vi.advanceTimersByTimeAsync(0);

    const serverEdit = transactions.find((tr) => tr.annotation(serverEditAnnotation));
    expect(serverEdit?.annotation(Transaction.addToHistory)).toBe(false);
    expect(editor.status()?.state).toBe("idle");
    await vi.advanceTimersByTimeAsync(AUTOSAVE_DELAY_MS * 2);
    expect(editor.calls).toHaveLength(1);
  });

  it("sends one request at a time and sends the rest at once when asked during a save", async () => {
    const editor = setUp();
    editor.type(1, "!");
    editor.controller.saveNow();
    expect(editor.calls).toHaveLength(1);
    editor.type(2, "?");
    editor.controller.saveNow();
    expect(editor.calls).toHaveLength(1);

    editor.answers[0].resolve(answer(2));
    await vi.advanceTimersByTimeAsync(0);
    expect(editor.calls[1]).toEqual({ source: "가!?\n", base_version: 2 });
    expect(editor.status()?.state).toBe("saving");
  });

  it("does not send when nothing changed", async () => {
    const editor = setUp();
    editor.controller.saveNow();
    await vi.advanceTimersByTimeAsync(AUTOSAVE_RETRY_MS);
    expect(editor.calls).toEqual([]);
  });

  it("stops saving on a version conflict", async () => {
    const editor = setUp();
    editor.type(1, "!");
    editor.controller.saveNow();
    const conflict = new ApiError(409, "version_conflict", { current_version: 5 }, "x");
    editor.answers[0].reject(conflict);
    await vi.advanceTimersByTimeAsync(0);
    expect(editor.status()).toMatchObject({ state: "conflict", currentVersion: 5, failure: conflict });

    editor.type(0, "앞");
    editor.controller.saveNow();
    await vi.advanceTimersByTimeAsync(AUTOSAVE_RETRY_MS * 3);
    expect(editor.calls).toHaveLength(1);
    expect(editor.status()?.state).toBe("conflict");
  });

  it("turns read-only when the server refuses the writer", async () => {
    const editor = setUp();
    editor.type(1, "!");
    editor.controller.saveNow();
    const refusal = new ApiError(403, "not_author", {}, "x");
    editor.answers[0].reject(refusal);
    await vi.advanceTimersByTimeAsync(0);
    expect(editor.status()).toMatchObject({ state: "readonly", failure: refusal });
    await vi.advanceTimersByTimeAsync(AUTOSAVE_RETRY_MS * 3);
    expect(editor.calls).toHaveLength(1);
  });

  it("retries after a failure with the latest text", async () => {
    const editor = setUp();
    editor.type(1, "!");
    editor.controller.saveNow();
    editor.answers[0].reject(new ApiError(0, null, {}, "x"));
    await vi.advanceTimersByTimeAsync(0);
    expect(editor.status()?.state).toBe("error");

    editor.type(2, "?");
    expect(editor.status()?.state).toBe("error");
    await vi.advanceTimersByTimeAsync(AUTOSAVE_RETRY_MS - 1);
    expect(editor.calls).toHaveLength(1);
    await vi.advanceTimersByTimeAsync(1);
    expect(editor.calls[1]).toEqual({ source: "가!?\n", base_version: 1 });

    editor.answers[1].resolve(answer(2));
    await vi.advanceTimersByTimeAsync(0);
    expect(editor.status()).toMatchObject({ state: "idle", failure: null });
  });

  it("does not retry a refused save but tries again on the next edit or save", async () => {
    const editor = setUp();
    editor.type(1, "!");
    editor.controller.saveNow();
    const refusal = new ApiError(422, null, {}, "x");
    editor.answers[0].reject(refusal);
    await vi.advanceTimersByTimeAsync(0);
    expect(editor.status()).toMatchObject({ state: "error", failure: refusal });
    await vi.advanceTimersByTimeAsync(AUTOSAVE_RETRY_MS * 3);
    expect(editor.calls).toHaveLength(1);

    editor.type(2, "?");
    expect(editor.status()?.state).toBe("error");
    await vi.advanceTimersByTimeAsync(AUTOSAVE_DELAY_MS);
    expect(editor.calls[1]).toEqual({ source: "가!?\n", base_version: 1 });

    editor.answers[1].reject(refusal);
    await vi.advanceTimersByTimeAsync(0);
    editor.controller.saveNow();
    expect(editor.calls).toHaveLength(3);
  });

  it("tells which sent text the server saved, and not a failed one", async () => {
    const editor = setUp();
    editor.type(1, "!");
    editor.controller.saveNow();
    editor.type(2, "?");
    editor.answers[0].resolve(answer(2));
    await vi.advanceTimersByTimeAsync(0);
    expect(editor.saved).toEqual(["가!\n"]);

    editor.controller.saveNow();
    editor.answers[1].reject(new ApiError(0, null, {}, "x"));
    await vi.advanceTimersByTimeAsync(0);
    expect(editor.saved).toEqual(["가!\n"]);
  });

  it("stops sending on each edit once the sign-in has ended, but tries again on Ctrl+S and flush", async () => {
    const editor = setUp();
    editor.type(1, "!");
    editor.controller.saveNow();
    const signedOut = new ApiError(401, null, {}, "x");
    editor.answers[0].reject(signedOut);
    await vi.advanceTimersByTimeAsync(0);
    expect(editor.status()).toMatchObject({ state: "auth", failure: signedOut });

    editor.type(2, "?");
    await vi.advanceTimersByTimeAsync(AUTOSAVE_RETRY_MS * 3);
    expect(editor.calls).toHaveLength(1);
    expect(editor.status()?.state).toBe("auth");
    expect(editor.view.state.doc.toString()).toBe("가!?\n");

    editor.controller.saveNow();
    expect(editor.calls[1]).toEqual({ source: "가!?\n", base_version: 1 });
    editor.answers[1].reject(signedOut);
    await vi.advanceTimersByTimeAsync(0);

    const pending = editor.controller.flush();
    expect(editor.calls).toHaveLength(3);
    editor.answers[2].reject(signedOut);
    await expect(pending).resolves.toEqual({ ok: false, failure: signedOut });
    expect(editor.status()?.state).toBe("auth");
  });

  it("does not stay saving when placing the server markers throws — moves to error and keeps the text", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    const editor = setUp();
    editor.type(1, "!");
    editor.controller.saveNow();
    editor.answers[0].resolve(answer(2, [{ start: 99, end: 99, text: " {#b-aaaa}" }]));
    await vi.advanceTimersByTimeAsync(0);

    expect(editor.status()?.state).toBe("error");
    expect(editor.status()?.failure).toBeInstanceOf(RangeError);
    expect(editor.view.state.doc.toString()).toBe("가!\n");
    expect(warn).toHaveBeenCalledWith(expect.stringContaining("autosave"), { error: "RangeError" });

    editor.type(2, "?");
    await vi.advanceTimersByTimeAsync(AUTOSAVE_DELAY_MS);
    expect(editor.calls[1]).toEqual({ source: "가!?\n", base_version: 2 });
  });

  it("sends unsaved text once when stopped and only logs a late failure", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    const editor = setUp();
    editor.type(1, "!");
    const before = editor.statusCount();
    editor.controller.stop();
    expect(editor.calls).toEqual([{ source: "가!\n", base_version: 1 }]);

    editor.answers[0].reject(new ApiError(0, null, {}, "x"));
    editor.type(0, "앞");
    await vi.advanceTimersByTimeAsync(AUTOSAVE_RETRY_MS * 3);
    expect(editor.calls).toHaveLength(1);
    expect(editor.statusCount()).toBe(before);
    expect(warn).toHaveBeenCalledWith(expect.stringContaining("autosave"), { status: 0 });
  });

  it("sends the rest after the answer in flight when stopped while saving", async () => {
    const editor = setUp();
    editor.type(1, "!");
    editor.controller.saveNow();
    editor.type(0, "앞 ");
    editor.controller.stop();
    expect(editor.calls).toHaveLength(1);

    editor.answers[0].resolve(answer(2, [{ start: 2, end: 2, text: " {#b-aaaa}" }]));
    await vi.advanceTimersByTimeAsync(0);
    expect(editor.calls[1]).toEqual({ source: "앞 가! {#b-aaaa}\n", base_version: 2 });
  });

  it("does not send on stop when everything is saved", () => {
    const editor = setUp();
    editor.controller.stop();
    expect(editor.calls).toEqual([]);
  });
});

describe("startAutosave — flush", () => {
  it("resolves at once when everything is saved", async () => {
    const editor = setUp();
    await expect(editor.controller.flush()).resolves.toEqual({ ok: true });
    expect(editor.calls).toEqual([]);
  });

  it("sends the unsaved text now and resolves only after the server answered", async () => {
    const editor = setUp();
    editor.type(1, "!");
    let result: unknown = null;
    const pending = editor.controller.flush().then((value) => (result = value));
    expect(editor.calls).toEqual([{ source: "가!\n", base_version: 1 }]);
    await vi.advanceTimersByTimeAsync(0);
    expect(result).toBeNull();

    editor.answers[0].resolve(answer(2));
    await pending;
    expect(result).toEqual({ ok: true });
    expect(editor.status()?.state).toBe("idle");
  });

  it("waits for the text typed while a save was in flight too", async () => {
    const editor = setUp();
    editor.type(1, "!");
    editor.controller.saveNow();
    editor.type(2, "?");
    let result: unknown = null;
    const pending = editor.controller.flush().then((value) => (result = value));

    editor.answers[0].resolve(answer(2));
    await vi.advanceTimersByTimeAsync(0);
    expect(result).toBeNull();
    expect(editor.calls[1]).toEqual({ source: "가!?\n", base_version: 2 });

    editor.answers[1].resolve(answer(3));
    await pending;
    expect(result).toEqual({ ok: true });
  });

  it("gives the reason instead when the save is refused or the text conflicts", async () => {
    const editor = setUp();
    editor.type(1, "!");
    const pending = editor.controller.flush();
    const conflict = new ApiError(409, "version_conflict", { current_version: 5 }, "x");
    editor.answers[0].reject(conflict);
    await expect(pending).resolves.toEqual({ ok: false, failure: conflict });

    await expect(editor.controller.flush()).resolves.toEqual({ ok: false, failure: conflict });
  });

  it("gives the reason when the server cannot be reached", async () => {
    const editor = setUp();
    editor.type(1, "!");
    const pending = editor.controller.flush();
    const offline = new ApiError(0, null, {}, "x");
    editor.answers[0].reject(offline);
    await expect(pending).resolves.toEqual({ ok: false, failure: offline });
  });

  it("does not leave a waiting caller hanging when the editor is closed", async () => {
    const editor = setUp();
    editor.type(1, "!");
    const pending = editor.controller.flush();
    editor.controller.stop();
    await expect(pending).resolves.toEqual({ ok: false, failure: null });
  });

  it("tells the version the server holds now", async () => {
    const editor = setUp();
    expect(editor.controller.readVersion()).toBe(1);
    editor.type(1, "!");
    const pending = editor.controller.flush();
    editor.answers[0].resolve(answer(4));
    await pending;
    expect(editor.controller.readVersion()).toBe(4);
  });
});
