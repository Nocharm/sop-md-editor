// 기록 칸 시험 — 저장 기록 · 사건 목록, 지금과 비교 주소, 작성자만 되돌리기(확인 창 · 먼저 저장).
import { describe, expect, it, vi } from "vitest";

import { MESSAGES } from "@/lib/i18n-messages";
import { clickTestId, findTestId, hasTestId, json, listCalls, readTestId, renderUi, stubApi, installDomHarness } from "@/test-utils/dom-harness";

import { HistoryPanel } from "./history-panel";

const SNAPSHOTS = "GET /api/revisions/7/sources/ko/snapshots";
const EVENTS = "GET /api/revisions/7/events";
const RESTORE = "POST /api/revisions/7/sources/ko/restore";

installDomHarness();

const SNAPSHOT_ROWS = [
  { id: 12, version: 4, reason: "freeze", saved_by: "writer.one", saved_at: "2026-12-21T12:30:00+09:00" },
  { id: 9, version: 3, reason: "autosave", saved_by: "writer.one", saved_at: "2026-12-21T11:00:00+09:00" },
];
const EVENT_ROWS = [
  { kind: "created", actor: "writer.one", at: "2026-12-21T10:00:00+09:00", payload: {} },
  { kind: "unfreeze", actor: "dev.admin", at: "2026-12-21T13:00:00+09:00", payload: { reason: "fix a typo", pdf_sha256: "9f2c".repeat(16) } }, // 지운 보관본 하나의 sha256(없었으면 null)
];

function stubHistory(extra: Parameters<typeof stubApi>[0] = {}) {
  return stubApi({ [SNAPSHOTS]: () => json(200, SNAPSHOT_ROWS), [EVENTS]: () => json(200, EVENT_ROWS), ...extra });
}

async function mountPanel(props: Partial<Parameters<typeof HistoryPanel>[0]> = {}) {
  const handlers = { prepareRestore: vi.fn(async () => ({ ok: true as const, version: 5 })), onRestored: vi.fn() };
  await renderUi(<HistoryPanel documentId={3} revisionId={7} lang="ko" canRestore={true} refreshKey="1" {...handlers} {...props} />);
  return handlers;
}

describe("HistoryPanel — lists", () => {
  it("lists the saved records with their reason and links each to a compare with the text now", async () => {
    stubHistory();
    await mountPanel();
    expect(readTestId("history-snapshot-12")).toContain(MESSAGES.en["history.reason.freeze"]);
    expect(readTestId("history-snapshot-12")).toContain("v4");
    expect(readTestId("history-snapshot-9")).toContain(MESSAGES.en["history.reason.autosave"]);
    expect(findTestId("history-compare-12").getAttribute("href")).toBe("/documents/3/compare?lang=ko&old=snap-12&new=rev-7");
  });

  it("lists the events with who did it, and the reason of an unfreeze", async () => {
    stubHistory();
    await mountPanel();
    expect(readTestId("history-event-0")).toContain(MESSAGES.en["history.event.created"]);
    expect(readTestId("history-event-1")).toContain(MESSAGES.en["history.event.unfreeze"]);
    expect(readTestId("history-event-1")).toContain("dev.admin");
    expect(readTestId("history-event-1")).toContain("fix a typo");
  });

  it("falls back to the raw name for an event the screen does not know", async () => {
    stubHistory({ [EVENTS]: () => json(200, [{ kind: "mystery", actor: "x", at: "2026-12-21T10:00:00+09:00", payload: {} }]) });
    await mountPanel();
    expect(readTestId("history-event-0")).toContain("mystery");
  });
});

describe("HistoryPanel — restore", () => {
  it("offers no restore button to anyone but the author", async () => {
    stubHistory();
    await mountPanel({ canRestore: false });
    expect(hasTestId("history-snapshot-12")).toBe(true);
    expect(hasTestId("history-restore-12")).toBe(false);
  });

  it("restores only after a confirmation, on the version saved just now", async () => {
    const fetchMock = stubHistory({ [RESTORE]: () => json(200, { version: 6, id_edits: [], saved_at: "2026-12-21T14:00:00+09:00" }) });
    const handlers = await mountPanel();
    await clickTestId("history-restore-12");
    expect(listCalls(fetchMock)).not.toContain(RESTORE);
    expect(handlers.prepareRestore).not.toHaveBeenCalled();

    await clickTestId("history-restore-confirm");
    expect(handlers.prepareRestore).toHaveBeenCalledTimes(1);
    const call = fetchMock.mock.calls.find(([, init]) => init?.method === "POST");
    expect(JSON.parse(String(call?.[1]?.body))).toEqual({ snapshot_id: 12, base_version: 5 });
    expect(handlers.onRestored).toHaveBeenCalledTimes(1);
    expect(hasTestId("history-restore-dialog")).toBe(false);
  });

  it("does not restore and says why when the typed text could not be saved first", async () => {
    const fetchMock = stubHistory();
    const handlers = await mountPanel({ prepareRestore: vi.fn(async () => ({ ok: false as const, failure: new Error("offline") })) });
    await clickTestId("history-restore-12");
    await clickTestId("history-restore-confirm");
    expect(listCalls(fetchMock)).not.toContain(RESTORE);
    expect(handlers.onRestored).not.toHaveBeenCalled();
    expect(readTestId("history-restore-error")).toContain(MESSAGES.en["error.network"]);
  });

  it("closes without asking the server when cancelled", async () => {
    const fetchMock = stubHistory();
    await mountPanel();
    await clickTestId("history-restore-12");
    await clickTestId("history-restore-cancel");
    expect(hasTestId("history-restore-dialog")).toBe(false);
    expect(listCalls(fetchMock)).not.toContain(RESTORE);
  });
});
