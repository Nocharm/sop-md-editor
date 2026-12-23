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

  it("says names instead of login ids when the server knows them, the dates of a publish, and links to the revision before", async () => {
    const at = "2026-12-22T10:00:00+09:00";
    stubHistory({
      [SNAPSHOTS]: () => json(200, [{ id: 16, version: 4, reason: "autosave", saved_by: "writer.one", saved_by_name: "김작성", saved_at: at }]),
      [EVENTS]: () => json(200, [{ kind: "publish", actor: "writer.one", actor_name: "김작성", at, payload: { approved_on: "2026-12-23", effective_on: "2027-01-04" } }]),
    });
    await mountPanel({ previous: { rev: "5.0", href: "/documents/3/compare?lang=ko&old=rev-6&new=rev-7" } });
    expect(readTestId("history-snapshot-16")).toContain("김작성");
    expect(findTestId("history-snapshot-16").querySelector("time")?.title).toBe("2026-12-22 10:00");
    expect(readTestId("history-event-0")).toContain("Approved 2026-12-23 · Effective 2027-01-04");
    expect(readTestId("history-event-0")).not.toContain("writer.one");
    expect(findTestId("history-compare-previous").getAttribute("href")).toContain("old=rev-6");
  });

  it("lists the events with who did it, and the reason of an unfreeze", async () => {
    stubHistory();
    await mountPanel();
    expect(readTestId("history-event-0")).toContain(MESSAGES.en["history.event.created"]);
    expect(readTestId("history-event-1")).toContain(MESSAGES.en["history.event.unfreeze"]);
    expect(readTestId("history-event-1")).toContain("dev.admin");
    expect(readTestId("history-event-1")).toContain("fix a typo");
  });

  it("tells an import in words: the first one, one that replaced the text, one that opened this revision, and the finished check", async () => {
    const at = "2026-12-22T10:00:00+09:00";
    stubHistory({
      [SNAPSHOTS]: () => json(200, [{ id: 16, version: 4, reason: "import", saved_by: "writer.one", saved_at: at }]),
      [EVENTS]: () =>
        json(200, [
          { kind: "import", actor: "writer.one", at, payload: { import_id: 1, layout: "sets_ko_en", langs: ["en", "ko"] } },
          { kind: "import", actor: "writer.one", at, payload: { import_id: 2, layout: "sets_ko_en", langs: ["en", "ko"], kept_langs: [], mode: "replace" } },
          { kind: "import", actor: "writer.one", at, payload: { import_id: 3, layout: "ko_only", langs: ["ko"], kept_langs: ["en"], mode: "next" } },
          { kind: "import_confirm", actor: "writer.one", at, payload: { import_id: 2 } },
          { kind: "restore", actor: "writer.one", at, payload: { snapshot_id: 9 } },
          { kind: "restore", actor: "writer.one", at, payload: { snapshot_id: 8, import_id: 1, versions: { ko: 7 } } },
          { kind: "restore", actor: "writer.one", at, payload: { snapshot_id: 7, import_id: null, versions: { ko: 8 } } },
        ]),
    });
    await mountPanel();
    expect(readTestId("history-snapshot-16")).toContain(MESSAGES.en["history.reason.import"]);
    expect(readTestId("history-event-0")).toContain(MESSAGES.en["history.event.import"]);
    expect(readTestId("history-event-0")).not.toContain(MESSAGES.en["history.event.import.replace"]);
    expect(readTestId("history-event-1")).toContain(`${MESSAGES.en["history.event.import"]} · ${MESSAGES.en["history.event.import.replace"]}`);
    expect(readTestId("history-event-2")).toContain(MESSAGES.en["history.event.import.next"]);
    expect(readTestId("history-event-3")).toContain(MESSAGES.en["history.event.import_confirm"]);
    // 같은 Word 안에서 되돌린 것은 말할 것이 없다 — 다른 Word의 글로 갔으면 다시 대조해야 한다
    expect(readTestId("history-event-4")).not.toContain("compare it again");
    expect(readTestId("history-event-5")).toContain(MESSAGES.en["history.event.restore.import"]);
    expect(readTestId("history-event-6")).toContain(MESSAGES.en["history.event.restore.before-import"]);
  });

  it("tells the review in words: which round and what happened to it, whose text a suggestion went into, comments left open", async () => {
    const at = "2026-12-22T10:00:00+09:00";
    stubHistory({
      [SNAPSHOTS]: () => json(200, [{ id: 15, version: 8, reason: "review", saved_by: "writer.one", saved_at: at }]),
      [EVENTS]: () =>
        json(200, [
          { kind: "review_round", actor: "writer.one", at, payload: { round_no: 2, action: "sent" } },
          { kind: "review_accept", actor: "writer.one", at, payload: { thread_id: 31, lang: "en", version: 9 } },
          { kind: "review_unaccept", actor: "writer.one", at, payload: { thread_id: 31, lang: "en", version: 10 } },
          { kind: "freeze", actor: "writer.one", at, payload: { pdf_sha256: "9f2c", open_thread_ids: [31, 32] } },
          { kind: "review_round", actor: "writer.one", at, payload: { round_no: 3, action: "mystery" } },
        ]),
    });
    await mountPanel();
    expect(readTestId("history-snapshot-15")).toContain(MESSAGES.en["history.reason.review"]);
    expect(readTestId("history-event-0")).toContain("Review round · R2 sent");
    expect(readTestId("history-event-1")).toContain("Accepted a suggested change · English");
    expect(findTestId("history-event-comment-1").getAttribute("href")).toBe("/documents/3/revisions/7/review?lang=en&thread=31");
    expect(readTestId("history-event-2")).toContain("Undid an accepted change · English");
    expect(readTestId("history-event-3")).toContain("Revision confirmed · Comments left open: 2");
    expect(readTestId("history-event-4")).toContain("Review round · R3writer.one"); // 모르는 일은 번호만 — 내부 이름을 보이지 않는다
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
