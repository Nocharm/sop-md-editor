// 백업 칸 시험 — 사실 넷(띠 · 서비스 · 다음 · 보관), 백업마다의 줄과 실패한 줄, 다운로드, 지금 백업이 켜지는 때와 기다리는 동안, 멈추거나 없는 서비스의 까닭.
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { BackupList, BatchRun } from "@/lib/api-admin";
import { clickTestId, findTestId, hasTestId, installDomHarness, json, listCalls, readTestId, renderUi, stubApi } from "@/test-utils/dom-harness";

import { BackupsTab } from "./backups-tab";

const saved = vi.hoisted(() => ({ files: [] as { blob: Blob; name: string }[] }));
vi.mock("@/lib/use-file-save", () => ({ useFileSave: () => (blob: Blob, name: string) => saved.files.push({ blob, name }) }));

installDomHarness();

beforeEach(() => {
  saved.files.length = 0;
});

const NAME = "sop-md-editor_20251222-060000.dump";
const OLDER = "sop-md-editor_20251220-060000.dump";
const LIST: BackupList = {
  state: "ready",
  files: [{ name: NAME, size: 20 * 1024 * 1024, modified_at: "2025-12-22T06:00:12+09:00" }, { name: OLDER, size: 10 * 1024 * 1024, modified_at: "2025-12-20T06:00:12+09:00" }],
  days: [{ day: "2025-12-20", state: "made" }, { day: "2025-12-21", state: "missing" }, { day: "2025-12-22", state: "made" }],
  next_at: "2099-01-02T06:00:00+09:00",
  pending: null,
  failed: null,
};
const FAILURE: BatchRun = { job: "db_backup", outcome: "failure", ran_at: "2025-12-21T06:00:05+09:00", detail: "pg_dump or verify failed" };

async function mount(over: Partial<BackupList> = {}, runs: BatchRun[] = [], routes: Parameters<typeof stubApi>[0] = {}) {
  const fetchMock = stubApi({ "GET /api/admin/backups": () => json(200, { ...LIST, ...over }), "GET /api/admin/batch-runs": () => json(200, runs), ...routes });
  await renderUi(<BackupsTab />);
  return fetchMock;
}

const canRun = () => !findTestId<HTMLButtonElement>("backups-run").disabled;

describe("BackupsTab facts", () => {
  it("shows the days, the service, the next backup and what is kept", async () => {
    await mount();
    expect(findTestId("backups-days").querySelector("[role=img]")?.getAttribute("aria-label")).toBe("Backed up on 2 of the last 3 days · Missed: 12-21");
    expect([readTestId("backups-state"), findTestId("backups-state").dataset.state]).toEqual(["Running", "ready"]);
    expect([readTestId("backups-next"), findTestId("backups-next").title]).toEqual(["01-02 06:00", "2099-01-02 06:00"]);
    expect(readTestId("backups-kept")).toBe("2 files · 30.0 MB");
    expect([hasTestId("backups-why"), hasTestId("backups-pending"), hasTestId("backups-failed"), canRun()]).toEqual([false, false, false, true]);
  });

  it.each([
    ["stale", "No answer", "alert", "No answer from the backup service"],
    ["no_sidecar", "Not set up", null, "not set up on this server"],
    ["off", "Not set up", null, "No backup folder is set"],
  ] as const)("says in full what is wrong while the service is %s, and cannot back up", async (state, chip, role, why) => {
    await mount({ state, next_at: null, files: [], days: [] });
    expect([readTestId("backups-state"), findTestId("backups-why").getAttribute("role"), canRun()]).toEqual([chip, role, false]);
    expect(readTestId("backups-why")).toContain(why);
    expect(hasTestId("backups-empty")).toBe(true);
  });
});

describe("BackupsTab rows", () => {
  it("draws the size against the largest, and puts the failed one where it happened with its reason", async () => {
    await mount({ failed: { at: FAILURE.ran_at, detail: FAILURE.detail } }, [FAILURE]);
    const rows = [...findTestId("backups-list").querySelectorAll("tbody tr")].map((row) => (row as HTMLElement).dataset.testid);
    expect(rows).toEqual([`backups-row-${NAME}`, "backups-row-failed", `backups-row-${OLDER}`]);
    expect(readTestId("backups-row-failed")).toContain("FailedBackup not created (pg_dump or verify failed)");
    expect([readTestId(`backups-size-${NAME}`), findTestId(`backups-time-${NAME}`).title]).toEqual(["20.0 MB", "2025-12-22 06:00"]);
    expect(findTestId(`backups-row-${OLDER}`).querySelector<HTMLElement>("[style]")?.style.width).toBe("50%");
    expect(readTestId("backups-failed")).toContain("Latest backup failed (2025-12-21 06:00)"); // 가장 최근 결과가 실패일 때만 따로 알린다
  });

  it("downloads the file of the row under the name of the server", async () => {
    await mount({}, [], { [`GET /api/admin/backups/${NAME}`]: () => new Response("dump", { headers: { "Content-Disposition": `attachment; filename="${NAME}"` } }) });
    await clickTestId(`backups-download-${NAME}`);
    expect(saved.files.map((file) => file.name)).toEqual([NAME]);
  });

  it("says why a file could not be downloaded, and keeps the rows", async () => {
    await mount({}, [], { [`GET /api/admin/backups/${NAME}`]: () => json(404, { detail: { code: "backup_not_found" } }) });
    await clickTestId(`backups-download-${NAME}`);
    expect([hasTestId("admin-backups-action-error"), hasTestId(`backups-row-${NAME}`), saved.files.length]).toEqual([true, true, 0]);
  });
});

it("asks for a backup once and says that it waits", async () => {
  let isAsked = false;
  const pending = { stage: "waiting", since: "2025-12-22T09:00:00+09:00", age_seconds: 20 } as const;
  const fetchMock = await mount({}, [], {
    "GET /api/admin/backups": () => json(200, { ...LIST, pending: isAsked ? pending : null }),
    "POST /api/admin/backups/run": () => {
      isAsked = true;
      return json(202, { requested_at: pending.since });
    },
  });
  await clickTestId("backups-run");
  expect(listCalls(fetchMock).filter((call) => call.startsWith("POST"))).toEqual(["POST /api/admin/backups/run"]);
  expect([findTestId("backups-pending").dataset.stage, readTestId("backups-pending"), canRun()]).toEqual(["waiting", "Backup requested 20 s ago - waiting for the backup service", false]);
});
