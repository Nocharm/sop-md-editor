// 자동 저장 모델 단위 시험 — 저장 상태 차례 · 떠날 때 경고 · 저장 실패 가르기(로그인 끝 포함) · 저장 단축키.
import { describe, expect, it } from "vitest";

import { ApiError } from "./api";
import {
  classifySaveFailure,
  isSaveShortcut,
  nextSaveState,
  shouldRetrySave,
  shouldWarnOnLeave,
  type SaveEvent,
  type SaveState,
} from "./autosave-model";

const ALL_STATES: SaveState[] = ["idle", "dirty", "saving", "saving-dirty", "conflict", "readonly", "error", "auth"];
const ALL_EVENTS: SaveEvent[] = [
  { type: "edit" },
  { type: "send" },
  { type: "server-write" },
  { type: "server-write-refused" },
  { type: "saved", version: 3 },
  { type: "conflict", currentVersion: 4 },
  { type: "failed" },
  { type: "readonly" },
  { type: "auth" },
];

describe("nextSaveState", () => {
  it("walks the save states", () => {
    expect(nextSaveState("idle", { type: "edit" })).toBe("dirty");
    expect(nextSaveState("saving", { type: "edit" })).toBe("saving-dirty");
    expect(nextSaveState("saving-dirty", { type: "saved", version: 3 })).toBe("dirty");
    expect(nextSaveState("saving", { type: "conflict", currentVersion: 4 })).toBe("conflict");
    expect(nextSaveState("conflict", { type: "edit" })).toBe("conflict");
    expect(shouldWarnOnLeave("saving-dirty")).toBe(true);
  });

  it("sends only unsaved text", () => {
    expect(nextSaveState("dirty", { type: "send" })).toBe("saving");
    expect(nextSaveState("error", { type: "send" })).toBe("saving");
    expect(nextSaveState("idle", { type: "send" })).toBe("idle");
    expect(nextSaveState("saving", { type: "send" })).toBe("saving");
  });

  it("lands a save answer only while saving", () => {
    expect(nextSaveState("saving", { type: "saved", version: 3 })).toBe("idle");
    expect(nextSaveState("saving", { type: "failed" })).toBe("error");
    expect(nextSaveState("saving-dirty", { type: "failed" })).toBe("error");
    expect(nextSaveState("saving-dirty", { type: "readonly" })).toBe("readonly");
    expect(nextSaveState("dirty", { type: "saved", version: 3 })).toBe("dirty");
    expect(nextSaveState("idle", { type: "failed" })).toBe("idle");
    expect(nextSaveState("dirty", { type: "conflict", currentVersion: 4 })).toBe("dirty");
    expect(nextSaveState("idle", { type: "readonly" })).toBe("idle");
  });

  it("waits like a save while the server writes the saved text, and goes back when it refuses", () => {
    expect(nextSaveState("idle", { type: "server-write" })).toBe("saving");
    expect(nextSaveState("dirty", { type: "server-write" })).toBe("dirty"); // 저장 안 된 글이 있으면 시작하지 않는다
    expect(nextSaveState("saving", { type: "server-write-refused" })).toBe("idle");
    expect(nextSaveState("saving-dirty", { type: "server-write-refused" })).toBe("dirty");
  });

  it("keeps retrying after a failure while the user types", () => {
    expect(nextSaveState("error", { type: "edit" })).toBe("error");
    expect(nextSaveState("dirty", { type: "edit" })).toBe("dirty");
  });

  it("waits in auth after the sign-in ended — typing stays there, an explicit send tries again", () => {
    expect(nextSaveState("saving", { type: "auth" })).toBe("auth");
    expect(nextSaveState("saving-dirty", { type: "auth" })).toBe("auth");
    expect(nextSaveState("auth", { type: "edit" })).toBe("auth");
    expect(nextSaveState("auth", { type: "send" })).toBe("saving");
    expect(nextSaveState("dirty", { type: "auth" })).toBe("dirty");
  });

  it("never leaves conflict or read-only", () => {
    for (const event of ALL_EVENTS) {
      expect(nextSaveState("conflict", event), event.type).toBe("conflict");
      expect(nextSaveState("readonly", event), event.type).toBe("readonly");
    }
  });
});

describe("shouldWarnOnLeave", () => {
  it("warns while text is not on the server", () => {
    const warned = ALL_STATES.filter((state) => shouldWarnOnLeave(state));
    expect(warned).toEqual(["dirty", "saving", "saving-dirty", "conflict", "error", "auth"]);
  });
});

describe("classifySaveFailure", () => {
  it("reads a version conflict with the server's version", () => {
    const error = new ApiError(409, "version_conflict", { current_version: 4 }, "x");
    expect(classifySaveFailure(error)).toEqual({ type: "conflict", currentVersion: 4 });
  });

  it("turns read-only when the server refuses the writer or the revision", () => {
    expect(classifySaveFailure(new ApiError(403, "not_author", {}, "x"))).toEqual({ type: "readonly" });
    expect(classifySaveFailure(new ApiError(403, null, {}, "x"))).toEqual({ type: "readonly" });
    expect(classifySaveFailure(new ApiError(409, "revision_not_draft", {}, "x"))).toEqual({ type: "readonly" });
  });

  it("tells a 401 apart — the silent renewal already failed, so only signing in again helps", () => {
    expect(classifySaveFailure(new ApiError(401, null, {}, "x"))).toEqual({ type: "auth" });
  });

  it("fails anything else", () => {
    expect(classifySaveFailure(new ApiError(0, null, {}, "x"))).toEqual({ type: "failed" });
    expect(classifySaveFailure(new ApiError(500, null, {}, "x"))).toEqual({ type: "failed" });
    expect(classifySaveFailure(new ApiError(422, null, {}, "x"))).toEqual({ type: "failed" });
    expect(classifySaveFailure(new Error("boom"))).toEqual({ type: "failed" });
  });
});

describe("shouldRetrySave", () => {
  it("retries when the server was not reached or broke", () => {
    expect(shouldRetrySave(new ApiError(0, null, {}, "x"))).toBe(true);
    expect(shouldRetrySave(new ApiError(500, null, {}, "x"))).toBe(true);
    expect(shouldRetrySave(new ApiError(503, null, {}, "x"))).toBe(true);
  });

  it("does not retry what the server refused — the same text would be refused again", () => {
    expect(shouldRetrySave(new ApiError(422, null, {}, "x"))).toBe(false);
    expect(shouldRetrySave(new ApiError(413, null, {}, "x"))).toBe(false);
    expect(shouldRetrySave(new ApiError(401, null, {}, "x"))).toBe(false);
    expect(shouldRetrySave(new Error("boom"))).toBe(false);
  });
});

describe("isSaveShortcut", () => {
  const base = { key: "s", code: "KeyS", ctrlKey: false, metaKey: false, altKey: false };

  it("takes Ctrl+S and Cmd+S", () => {
    expect(isSaveShortcut({ ...base, ctrlKey: true })).toBe(true);
    expect(isSaveShortcut({ ...base, metaKey: true })).toBe(true);
    expect(isSaveShortcut({ ...base, key: "S", ctrlKey: true })).toBe(true);
  });

  it("ignores S alone and Alt combinations", () => {
    expect(isSaveShortcut(base)).toBe(false);
    expect(isSaveShortcut({ ...base, ctrlKey: true, altKey: true })).toBe(false);
  });

  it("reads the key position when a Korean input gives a Hangul key", () => {
    expect(isSaveShortcut({ ...base, key: "ㄴ", ctrlKey: true })).toBe(true);
    expect(isSaveShortcut({ ...base, key: "o", metaKey: true })).toBe(false); // 다른 자판 배열의 o 자리
  });
});
