// 자동 저장 제어기 단위 시험 — 진짜 EditorView(jsdom) 위에서 기다림 · 한 번에 하나 · 표지 얹기 · 충돌 · 읽기 전용 · 로그인 끝 · 다시 시도, 서버가 원문을 쓰는 일(받기), 떠날 때 서버에 없는 글을 남기는 것.
import { EditorState, Transaction, type Extension } from "@codemirror/state";
import { EditorView } from "@codemirror/view";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "./api";
import type { SaveSourceResult } from "./api-documents";
import { AUTOSAVE_DELAY_MS, AUTOSAVE_RETRY_MS } from "./autosave-model";
import { editorSetup } from "./cm-history";
import { serverEditAnnotation } from "./editor-sync";
import { startAutosave, type AutosaveStatus, type ServerWriteAnswer } from "./use-autosave";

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
  const kept: string[] = []; // 떠나며 남긴 글 — 서버에 들어갔다고 하면 뺀다
  const accepted: number[] = [];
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
    onLeave: (source) => {
      kept.push(source);
      return () => kept.splice(kept.indexOf(source), 1);
    },
    onAccepted: (version) => accepted.push(version),
  });
  return {
    accepted,
    view,
    calls,
    saved,
    kept,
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

describe("startAutosave — the server writes the source", () => {
  /** 받기 하나 — 요청에 실린 version과 답할 손잡이 */
  function startWrite(editor: ReturnType<typeof setUp>) {
    const versions: number[] = [];
    const reply = defer<ServerWriteAnswer>();
    const result = editor.controller.applyServerWrite((version) => {
      versions.push(version);
      return reply.promise;
    });
    return { versions, reply, result };
  }

  function wrote(version: number, edits: ServerWriteAnswer["edits"]): ServerWriteAnswer {
    return { version, edits, saved_at: `2026-12-22T15:0${version}:00+09:00` };
  }

  it("saves the typing first, sends nothing while it waits, and puts the server's text in as saved text", async () => {
    const editor = setUp("0.5% 이내\n");
    editor.type(7, "로");
    const { versions, reply, result } = startWrite(editor);
    await vi.advanceTimersByTimeAsync(0);
    expect(editor.calls).toEqual([{ source: "0.5% 이내로\n", base_version: 1 }]);
    expect(versions).toEqual([]); // 저장 답이 오기 전에는 묻지 않는다

    editor.answers[0].resolve(answer(2));
    await vi.advanceTimersByTimeAsync(0);
    expect(versions).toEqual([2]);
    expect(editor.status()?.state).toBe("saving");
    editor.controller.saveNow();
    await vi.advanceTimersByTimeAsync(AUTOSAVE_RETRY_MS * 2);
    expect(editor.calls).toHaveLength(1);

    const applied = wrote(3, [{ start: 2, end: 3, text: "3" }]);
    reply.resolve(applied);
    await expect(result).resolves.toBe(applied);
    expect(editor.view.state.doc.toString()).toBe("0.3% 이내로\n");
    expect(editor.status()).toMatchObject({ state: "idle", version: 3, savedAt: applied.saved_at, failure: null });
    await vi.advanceTimersByTimeAsync(AUTOSAVE_RETRY_MS * 2);
    expect(editor.calls).toHaveLength(1);

    editor.type(0, "±");
    await vi.advanceTimersByTimeAsync(AUTOSAVE_DELAY_MS);
    expect(editor.calls[1]).toEqual({ source: "±0.3% 이내로\n", base_version: 3 });
  });

  it("leaves nothing to undo under it — undoing the typing it cut into would break the text", async () => {
    const editor = setUp("칭량은 이내로\n", [editorSetup]);
    editor.type(4, "0.7% ");
    const { reply, result } = startWrite(editor);
    editor.answers[0].resolve(answer(2));
    await vi.advanceTimersByTimeAsync(0);
    reply.resolve(wrote(3, [{ start: 6, end: 7, text: "3" }]));
    await result;
    editor.view.contentDOM.dispatchEvent(new KeyboardEvent("keydown", { key: "z", code: "KeyZ", ctrlKey: true, bubbles: true, cancelable: true }));
    expect(editor.view.state.doc.toString()).toBe("칭량은 0.3% 이내로\n"); // 기록이 남아 있으면 "칭량은 3이내로"
  });

  it("does not ask the server when the typing could not be saved", async () => {
    const editor = setUp();
    editor.type(1, "!");
    const { versions, result } = startWrite(editor);
    const refusal = new ApiError(422, null, {}, "x");
    editor.answers[0].reject(refusal);
    await expect(result).rejects.toMatchObject({ name: "UnsavedTypingError", failure: refusal });
    expect(versions).toEqual([]);
    expect(editor.view.state.doc.toString()).toBe("가!\n");
    expect(editor.status()?.state).toBe("error");
  });

  it.each([
    ["a rule", new ApiError(409, "review_suggestion_changed", {}, "x")],
    ["no answer", new ApiError(0, null, {}, "x")],
    ["a sign-in that ended", new ApiError(401, null, {}, "x")],
  ])("keeps the text and the version when the server refuses: %s", async (_, refusal) => {
    const editor = setUp();
    const { reply, result } = startWrite(editor);
    reply.reject(refusal);
    await expect(result).rejects.toBe(refusal);
    expect(editor.view.state.doc.toString()).toBe("가\n");
    expect(editor.status()).toMatchObject({ state: "idle", version: 1, failure: null });

    editor.type(1, "!");
    await vi.advanceTimersByTimeAsync(AUTOSAVE_DELAY_MS);
    expect(editor.calls).toEqual([{ source: "가!\n", base_version: 1 }]);
  });

  it("becomes a conflict when someone else saved a newer text, and read-only when I may no longer write", async () => {
    const other = setUp();
    const conflict = new ApiError(409, "version_conflict", { current_version: 5 }, "x");
    const first = startWrite(other);
    first.reply.reject(conflict);
    await expect(first.result).rejects.toBe(conflict);
    expect(other.status()).toMatchObject({ state: "conflict", currentVersion: 5, failure: conflict });

    const frozen = setUp();
    const refusal = new ApiError(409, "revision_not_draft", {}, "x");
    const second = startWrite(frozen);
    second.reply.reject(refusal);
    await expect(second.result).rejects.toBe(refusal);
    expect(frozen.status()).toMatchObject({ state: "readonly", failure: refusal });
  });

  it("keeps text that got in while waiting and saves it on the new version", async () => {
    const editor = setUp("0.5% 이내\n");
    const { reply, result } = startWrite(editor);
    await vi.advanceTimersByTimeAsync(0);
    editor.type(7, "로"); // 잠긴 편집기에도 프로그램이 넣는 글은 들어올 수 있다
    reply.resolve(wrote(2, [{ start: 2, end: 3, text: "3" }]));
    await result;
    expect(editor.view.state.doc.toString()).toBe("0.3% 이내로\n");
    expect(editor.status()?.state).toBe("dirty");
    await vi.advanceTimersByTimeAsync(AUTOSAVE_DELAY_MS);
    expect(editor.calls).toEqual([{ source: "0.3% 이내로\n", base_version: 2 }]);
  });

  it("saves text that got in while waiting even when the server refuses", async () => {
    const editor = setUp("0.5% 이내\n");
    const { reply, result } = startWrite(editor);
    await vi.advanceTimersByTimeAsync(0);
    editor.type(7, "로");
    reply.reject(new ApiError(409, "review_suggestion_changed", {}, "x"));
    await expect(result).rejects.toBeInstanceOf(ApiError);
    expect(editor.status()?.state).toBe("dirty");
    await vi.advanceTimersByTimeAsync(AUTOSAVE_DELAY_MS);
    expect(editor.calls).toEqual([{ source: "0.5% 이내로\n", base_version: 1 }]);
  });

  it.each<[string, (reply: Deferred<ServerWriteAnswer>) => void, { source: string; base_version: number }]>([
    ["written", (reply) => reply.resolve(wrote(2, [{ start: 2, end: 3, text: "3" }])), { source: "0.3% 이내로\n", base_version: 2 }],
    ["refused", (reply) => reply.reject(new ApiError(409, "review_suggestion_changed", {}, "x")), { source: "0.5% 이내로\n", base_version: 1 }],
  ])("saves text that got in even when the editor closed meanwhile: %s", async (_, settleReply, saved) => {
    const editor = setUp("0.5% 이내\n");
    const { reply, result } = startWrite(editor);
    await vi.advanceTimersByTimeAsync(0);
    editor.type(7, "로");
    editor.controller.stop();
    settleReply(reply);
    await result.catch(() => undefined);
    await vi.advanceTimersByTimeAsync(0);
    expect(editor.calls).toEqual([saved]);
  });

  it.each([
    ["text changed at the same place meanwhile", (editor: ReturnType<typeof setUp>) => editor.type(3, "0"), [{ start: 2, end: 3, text: "3" }]],
    ["a place outside the text", () => undefined, [{ start: 90, end: 91, text: "3" }]],
  ])("stops saving instead of overwriting what the server wrote: %s", async (_, change, edits) => {
    vi.spyOn(console, "warn").mockImplementation(() => {});
    const editor = setUp("0.5% 이내\n");
    const { reply, result } = startWrite(editor);
    await vi.advanceTimersByTimeAsync(0);
    change(editor);
    const before = editor.view.state.doc.toString();
    reply.resolve(wrote(2, edits));
    await result;
    expect(editor.status()).toMatchObject({ state: "conflict", currentVersion: 2 }); // 충돌 막대가 저장된 글로 다시 열게 한다
    expect(editor.view.state.doc.toString()).toBe(before);

    editor.type(0, "앞");
    editor.controller.saveNow();
    await vi.advanceTimersByTimeAsync(AUTOSAVE_RETRY_MS * 2);
    expect(editor.calls).toEqual([]);
  });

  it("runs one after another — the second asks on the version the first made", async () => {
    const editor = setUp("0.5% 5분\n");
    const first = startWrite(editor);
    const second = startWrite(editor);
    await vi.advanceTimersByTimeAsync(0);
    expect([first.versions, second.versions]).toEqual([[1], []]);

    first.reply.resolve(wrote(2, [{ start: 2, end: 3, text: "3" }]));
    await first.result;
    await vi.advanceTimersByTimeAsync(0);
    expect(second.versions).toEqual([2]);

    second.reply.resolve(wrote(3, [{ start: 5, end: 6, text: "9" }]));
    await second.result;
    expect(editor.view.state.doc.toString()).toBe("0.3% 9분\n");
    expect(editor.status()).toMatchObject({ state: "idle", version: 3 });
  });

  it("makes flush wait for its answer — freezing or switching the language must not run past it", async () => {
    const editor = setUp("0.5% 이내\n");
    const { reply, result } = startWrite(editor);
    await vi.advanceTimersByTimeAsync(0);
    let flushed: unknown = null;
    const pending = editor.controller.flush().then((value) => (flushed = value));
    await vi.advanceTimersByTimeAsync(0);
    expect(flushed).toBeNull();

    reply.resolve(wrote(2, [{ start: 2, end: 3, text: "3" }]));
    await result;
    await pending;
    expect(flushed).toEqual({ ok: true });
  });

  it("sends nothing over the server's text when the editor closes while it waits", async () => {
    const editor = setUp("0.5% 이내\n");
    const { reply, result } = startWrite(editor);
    await vi.advanceTimersByTimeAsync(0);
    editor.controller.stop();
    reply.resolve(wrote(2, [{ start: 2, end: 3, text: "3" }]));
    await result;
    expect(editor.calls).toEqual([]);
  });

  it("ends the wait when the editor closes before the typing was saved", async () => {
    const editor = setUp();
    editor.type(1, "!");
    const { versions, result } = startWrite(editor);
    editor.controller.stop();
    await expect(result).rejects.toMatchObject({ name: "UnsavedTypingError", failure: null });
    expect(versions).toEqual([]);
  });
});

describe("startAutosave — the version the server has this text as", () => {
  it("is told for every save and every text the server wrote, and for the save that is answered after leaving", async () => {
    const editor = setUp();
    editor.type(1, "!");
    await vi.advanceTimersByTimeAsync(AUTOSAVE_DELAY_MS);
    editor.answers[0].resolve(answer(2));
    await vi.advanceTimersByTimeAsync(0);
    const written = editor.controller.applyServerWrite(async () => ({ version: 3, edits: [], saved_at: "2026-12-21T13:03:00+09:00" }));
    await vi.advanceTimersByTimeAsync(0);
    await written;
    editor.type(0, "앞");
    void editor.controller.stop();
    editor.answers[1].resolve(answer(4));
    await vi.advanceTimersByTimeAsync(0);
    expect(editor.accepted).toEqual([2, 3, 4]);
  });

  it("is not told when the server refused, or when what it wrote could not be placed", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => {});
    const refused = setUp();
    refused.type(1, "!");
    await vi.advanceTimersByTimeAsync(AUTOSAVE_DELAY_MS);
    refused.answers[0].reject(new ApiError(409, "version_conflict", { current_version: 5 }, "x"));
    await vi.advanceTimersByTimeAsync(0);
    const misplaced = setUp();
    const written = misplaced.controller.applyServerWrite(async () => ({ version: 2, edits: [{ start: 50, end: 60, text: "x" }], saved_at: "2026-12-21T13:02:00+09:00" }));
    await vi.advanceTimersByTimeAsync(0);
    await written;
    expect([refused.accepted, misplaced.accepted]).toEqual([[], []]);
  });
});

describe("startAutosave — leaving with text the server does not have", () => {
  /** stop()이 끝났는지 — 돌아온 화면이 이것을 기다린다 */
  function leave(editor: ReturnType<typeof setUp>) {
    const leaving = { isOver: false };
    void editor.controller.stop().then(() => (leaving.isOver = true));
    return leaving;
  }

  it("keeps it before it is sent, and lets go of it once all of it is in", async () => {
    const editor = setUp();
    editor.type(1, "!");
    editor.controller.saveNow();
    editor.type(0, "앞 ");
    const leaving = leave(editor);
    expect(editor.kept).toEqual(["앞 가!\n"]);

    editor.answers[0].resolve(answer(2, [{ start: 2, end: 2, text: " {#b-aaaa}" }]));
    await vi.advanceTimersByTimeAsync(0);
    expect(editor.kept).toEqual(["앞 가!\n"]); // "앞"은 아직 서버에 없다
    expect(leaving.isOver).toBe(false);
    editor.answers[1].resolve(answer(3));
    await vi.advanceTimersByTimeAsync(0);
    expect(editor.kept).toEqual([]);
    expect(leaving.isOver).toBe(true);
  });

  it("keeps it when that last save does not get in", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => {});
    const editor = setUp();
    editor.type(1, "!");
    const leaving = leave(editor);
    editor.answers[0].reject(new ApiError(401, null, {}, "x"));
    await vi.advanceTimersByTimeAsync(0);
    expect(editor.kept).toEqual(["가!\n"]);
    expect(leaving.isOver).toBe(true);
  });

  it.each([
    ["all of it is in, so it lets go", "", []],
    ["what was typed after that save stays kept", "?", ["가!?\n"]],
  ])("is over even when the markers of that save cannot be placed any more — %s", async (_, later, kept) => {
    vi.spyOn(console, "warn").mockImplementation(() => {});
    const editor = setUp();
    editor.type(1, "!");
    editor.controller.saveNow();
    if (later) editor.type(2, later);
    const leaving = leave(editor);
    editor.answers[0].resolve(answer(2, [{ start: 99, end: 99, text: " {#b-aaaa}" }]));
    await vi.advanceTimersByTimeAsync(0);
    expect(editor.kept).toEqual(kept);
    expect(editor.calls).toHaveLength(1);
    expect(leaving.isOver).toBe(true);
  });

  it.each([
    ["changed elsewhere", new ApiError(409, "version_conflict", { current_version: 5 }, "x")],
    ["frozen by someone else", new ApiError(409, "revision_not_draft", {}, "x")],
  ])("keeps it, and sends nothing, when the source was %s", async (_, refusal) => {
    const editor = setUp();
    editor.type(1, "!");
    editor.controller.saveNow();
    editor.answers[0].reject(refusal);
    await vi.advanceTimersByTimeAsync(0);
    const leaving = leave(editor);
    await vi.advanceTimersByTimeAsync(0);
    expect(editor.calls).toHaveLength(1);
    expect(editor.kept).toEqual(["가!\n"]);
    expect(leaving.isOver).toBe(true);
  });

  it("keeps nothing that was thrown away on purpose — only what was typed after that", async () => {
    for (const later of ["", "?"]) {
      const editor = setUp();
      editor.type(1, "!");
      editor.controller.saveNow();
      editor.answers[0].reject(new ApiError(409, "version_conflict", { current_version: 5 }, "x"));
      await vi.advanceTimersByTimeAsync(0);
      editor.controller.discard();
      if (later) editor.type(2, later);
      leave(editor);
      expect(editor.kept).toEqual(later ? ["가!?\n"] : []);
    }
  });

  it("knows what the server has not got, whatever became of the save", async () => {
    const editor = setUp();
    expect(editor.controller.hasUnsaved()).toBe(false);
    editor.type(1, "!");
    expect(editor.controller.hasUnsaved()).toBe(true);
    editor.controller.saveNow();
    editor.type(2, "?");
    editor.answers[0].resolve(answer(2));
    await vi.advanceTimersByTimeAsync(0);
    expect(editor.controller.hasUnsaved()).toBe(true); // 보내는 사이 친 "?"
    editor.controller.saveNow();
    expect(editor.controller.hasUnsaved()).toBe(true);
    editor.answers[1].resolve(answer(3, [{ start: 3, end: 3, text: " {#b-aaaa}" }]));
    await vi.advanceTimersByTimeAsync(0);
    expect(editor.controller.hasUnsaved()).toBe(false); // 서버가 단 표지는 친 글이 아니다

    for (const [status, code] of [[0, null], [401, null], [422, null], [403, "not_author"], [409, "version_conflict"]] as const) {
      const refused = setUp();
      refused.type(1, "!");
      refused.controller.saveNow();
      refused.answers[0].reject(new ApiError(status, code, { current_version: 5 }, "x"));
      await vi.advanceTimersByTimeAsync(0);
      expect(refused.controller.hasUnsaved(), String(status)).toBe(true);
    }
  });

  describe("while the server writes the source", () => {
    function startWrite(editor: ReturnType<typeof setUp>) {
      const reply = defer<ServerWriteAnswer>();
      const result = editor.controller.applyServerWrite(() => reply.promise);
      result.catch(() => undefined); // 거절은 부른 화면이 보인다
      return reply;
    }

    it("keeps nothing — the server has the text already — and is over when the answer is here", async () => {
      const editor = setUp("0.5% 이내\n");
      const reply = startWrite(editor);
      await vi.advanceTimersByTimeAsync(0);
      const leaving = leave(editor);
      expect(editor.kept).toEqual([]);
      await vi.advanceTimersByTimeAsync(0);
      expect(leaving.isOver).toBe(false);
      reply.resolve({ version: 2, edits: [{ start: 2, end: 3, text: "3" }], saved_at: "2026-12-22T15:02:00+09:00" });
      await vi.advanceTimersByTimeAsync(0);
      expect(leaving.isOver).toBe(true);
      expect(editor.calls).toEqual([]);
    });

    it("keeps nothing in a conflict it only ran into by accepting", async () => {
      const editor = setUp("0.5% 이내\n");
      startWrite(editor).reject(new ApiError(409, "version_conflict", { current_version: 5 }, "x"));
      await vi.advanceTimersByTimeAsync(0);
      expect(editor.status()?.state).toBe("conflict");
      expect(editor.controller.hasUnsaved()).toBe(false);
      leave(editor);
      expect(editor.kept).toEqual([]);
    });

    it("keeps what got in at the very place the server changed — it cannot be sent", async () => {
      const editor = setUp("0.5% 이내\n");
      const reply = startWrite(editor);
      await vi.advanceTimersByTimeAsync(0);
      editor.type(3, "0");
      const leaving = leave(editor);
      reply.resolve({ version: 2, edits: [{ start: 2, end: 3, text: "3" }], saved_at: "2026-12-22T15:02:00+09:00" });
      await vi.advanceTimersByTimeAsync(0);
      expect(editor.kept).toEqual(["0.50% 이내\n"]);
      expect(leaving.isOver).toBe(true);
    });
  });
});
