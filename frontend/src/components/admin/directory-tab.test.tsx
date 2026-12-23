// 직원 동기화 칸 시험 — 설정 없음(단추 꺼짐 · 까닭)과 연결의 네 상태, 부서가 없어진 문서 · 빈 상태, 미리 보기와 결과의 수(+ · −)와 이름 칩, 확인 창 판정(비활성이 있으면 묻고 없으면 바로), 지키는 문 경고, 지난 회차의 칩.
import { describe, expect, it } from "vitest";

import type { HrSyncPreview, HrSyncRun, HrSyncStatus, OrphanDepartment } from "@/lib/api-admin";
import { clickTestId, findTestId, hasTestId, installDomHarness, json, listCalls, readTestId, renderUi, stubApi } from "@/test-utils/dom-harness";

import { DirectoryTab } from "./directory-tab";

installDomHarness();

const ZERO = {
  scanned: 0, skipped: 0, duplicates: 0, managed: 0, created: 0, updated: 0, deactivated: 0, reactivated: 0,
  departments_scanned: 0, departments_skipped: 0, departments_created: 0, departments_updated: 0, departments_deleted: 0,
};
const NO_NAMES = { create_login_ids: [], deactivate_login_ids: [], reactivate_login_ids: [], delete_dept_codes: [] };
const STATUS_OK: HrSyncStatus = { configured: true, enabled: false, next_run_at: null, last_success_at: null, last_failure: null, employees: 248, departments: 37 };
const STATUS_NONE: HrSyncStatus = { ...STATUS_OK, configured: false };
const ORPHANS: OrphanDepartment[] = [{ dept_code: "GONE-QA", documents: [{ id: 41, title: "Gloving SOP", doc_no: "SOP-001" }, { id: 42, title: "No number", doc_no: null }] }];
const RUN: HrSyncRun = { ...ZERO, id: 7, ran_at: "2026-12-22T06:30:00+09:00", trigger: "manual", outcome: "failure", detail: "source_failed: HTTP 502", created: 3 };

function makePreview(over: Partial<HrSyncPreview> = {}): HrSyncPreview {
  return { ...ZERO, ...NO_NAMES, would_abort: null, create_login_ids: ["hr.alpha"], orphan_documents_after: 0, created: 8, departments_created: 4, ...over };
}

function routes(status: HrSyncStatus, orphans: OrphanDepartment[], runs: HrSyncRun[] = []) {
  return {
    "GET /api/admin/hr-sync": () => json(200, status),
    "GET /api/admin/hr-sync/runs?limit=20": () => json(200, runs),
    "GET /api/admin/hr-sync/orphans": () => json(200, orphans),
  };
}

describe("DirectoryTab", () => {
  it("says what is missing and turns Preview and Sync now off when HR is not set up, while runs and orphans still show", async () => {
    stubApi(routes(STATUS_NONE, ORPHANS, [RUN]));
    await renderUi(<DirectoryTab />);
    expect(findTestId("directory-configured").getAttribute("data-configured")).toBe("false");
    expect(readTestId("directory-configured")).toBe("Not set up");
    expect(readTestId("directory-missing")).toContain("N8N_HR_URL and N8N_HR_TOKEN");
    expect(findTestId<HTMLButtonElement>("directory-preview-run").disabled).toBe(true);
    expect(findTestId<HTMLButtonElement>("directory-sync-run").disabled).toBe(true);
    expect(hasTestId("directory-run-0")).toBe(true);
    expect(hasTestId("directory-orphans")).toBe(true);
  });

  it.each([
    [{}, "Set up", "plain"], // 설정만 있고 아직 받은 적이 없다
    [{ last_success_at: "2026-12-22T06:30:00+09:00" }, "Connected", "ok"],
    [{ last_success_at: "2026-12-22T06:30:00+09:00", last_failure: { at: "2026-12-23T06:30:00+09:00", detail: "source_failed: HTTP 502" } }, "No answer", "bad"],
    [{ last_success_at: "2026-12-22T06:30:00+09:00", last_failure: { at: "2026-12-23T06:30:00+09:00", detail: "employees_empty" } }, "Connected", "ok"], // 답은 왔고 문이 막았다
  ])("tells the connection from what the last sync met: %o", async (over, text, tone) => {
    stubApi(routes({ ...STATUS_OK, ...over }, []));
    await renderUi(<DirectoryTab />);
    expect([readTestId("directory-configured"), findTestId("directory-configured").dataset.tone]).toEqual([text, tone]);
    expect(readTestId("directory-now")).toBe("248 people · 37 departments");
  });

  it("says in full why the latest sync failed, and when the next one is", async () => {
    stubApi(routes({ ...STATUS_OK, enabled: true, next_run_at: "2099-01-02T06:30:00+09:00", last_failure: { at: "2026-12-23T06:30:00+09:00", detail: "source_failed: HTTP 502" } }, []));
    await renderUi(<DirectoryTab />);
    expect(readTestId("directory-last-failure")).toBe("The latest sync failed at 2026-12-23 06:30. The HR source could not be read. (HTTP 502)");
    expect([readTestId("directory-enabled"), readTestId("directory-next-run")]).toEqual(["On", "01-02 06:30"]);
  });

  it("lists orphan departments with their documents linked to the document page", async () => {
    stubApi(routes(STATUS_OK, ORPHANS));
    await renderUi(<DirectoryTab />);
    expect(readTestId("directory-orphan-GONE-QA")).toContain("GONE-QA");
    const link = findTestId<HTMLAnchorElement>("directory-orphan-doc-41");
    expect(link.getAttribute("href")).toBe("/documents/41");
    expect(link.textContent).toBe("Gloving SOP");
    expect(readTestId("directory-orphan-GONE-QA")).toContain("SOP-001");
    expect(findTestId<HTMLAnchorElement>("directory-orphan-doc-42").getAttribute("href")).toBe("/documents/42");
    expect(hasTestId("directory-orphans-empty")).toBe(false);
  });

  it("shows the empty states for no orphans and no runs, and the off hint", async () => {
    stubApi(routes(STATUS_OK, []));
    await renderUi(<DirectoryTab />);
    expect(readTestId("directory-orphans-empty")).toBe("None");
    expect(readTestId("directory-runs-empty")).toBe("No syncs yet");
    expect(findTestId("directory-enabled").querySelector<HTMLElement>("[title]")?.title).toContain("change only when someone presses Sync now");
    expect(findTestId("directory-enabled").getAttribute("data-enabled")).toBe("false");
  });

  it("shows a run row with its trigger, outcome and the failure code message with its detail", async () => {
    stubApi(routes(STATUS_OK, [], [RUN]));
    await renderUi(<DirectoryTab />);
    const row = findTestId("directory-run-0");
    expect(row.getAttribute("data-trigger")).toBe("manual");
    expect(row.getAttribute("data-outcome")).toBe("failure");
    expect(row.textContent).toContain("The HR source could not be read.");
    expect(row.textContent).toContain("(HTTP 502)");
    expect(row.textContent).toContain("+3"); // 칩
    expect(row.textContent).toContain("3 new"); // 칩을 못 보는 사람에게
  });

  it("shows only what a run changed, and folds the older runs", async () => {
    const runs = Array.from({ length: 7 }, (_, index): HrSyncRun => ({ ...ZERO, id: 20 - index, ran_at: "2026-12-22T06:30:00+09:00", trigger: "schedule", outcome: "success", detail: null }));
    runs[0] = { ...runs[0], created: 2, reactivated: 1, updated: 5, deactivated: 1, departments_deleted: 1 };
    stubApi(routes(STATUS_OK, [], runs));
    await renderUi(<DirectoryTab />);
    expect([...findTestId("directory-run-0").querySelectorAll("[data-tone]")].map((chip) => chip.textContent)).toEqual(["Applied", "+3", "−1", "Updated 5", "Departments −1"]);
    expect(readTestId("directory-run-1")).toContain("No changes");
    expect([hasTestId("directory-run-5"), readTestId("directory-runs-more")]).toEqual([false, "Show 2 more"]);
    await clickTestId("directory-runs-more");
    expect(hasTestId("directory-run-6")).toBe(true);
  });

  it("previews counts and samples, and syncs without a confirm when nothing is deactivated or deleted", async () => {
    const result = { ...ZERO, ...NO_NAMES, create_login_ids: ["hr.alpha"], created: 8, departments_created: 4, trigger: "manual", ran_at: "2026-12-22T10:00:00+09:00", aborted_reason: null };
    const fetchMock = stubApi({
      ...routes(STATUS_OK, []),
      "GET /api/admin/hr-sync/preview": () => json(200, makePreview()),
      "POST /api/admin/hr-sync": () => json(200, result),
    });
    await renderUi(<DirectoryTab />);
    await clickTestId("directory-preview-run");
    expect(readTestId("directory-preview-created")).toBe("+8");
    expect(readTestId("directory-preview-departments_created")).toBe("+4");
    expect(readTestId("directory-preview-updated")).toBe("0");
    expect(readTestId("directory-preview-names-create")).toContain("hr.alpha");
    await clickTestId("directory-sync-run");
    expect(hasTestId("directory-confirm")).toBe(false);
    expect(listCalls(fetchMock)).toContain("POST /api/admin/hr-sync");
    expect(readTestId("directory-result-created")).toBe("+8");
    expect(readTestId("directory-result-names-create")).toContain("hr.alpha"); // 미리 보기는 사라졌지만 누구인지는 남는다
    expect(hasTestId("directory-preview")).toBe(false);
  });

  it("asks first when there is no preview, with the no-preview words, and does not sync on cancel", async () => {
    const fetchMock = stubApi(routes(STATUS_OK, []));
    await renderUi(<DirectoryTab />);
    await clickTestId("directory-sync-run");
    expect(readTestId("directory-confirm-text")).toContain("No preview has been run yet");
    await clickTestId("directory-confirm-cancel");
    expect(hasTestId("directory-confirm")).toBe(false);
    expect(listCalls(fetchMock).some((call) => call.startsWith("POST"))).toBe(false);
  });

  it("asks with the numbers when the preview shows deactivations, and warns on a guard stop", async () => {
    stubApi({
      ...routes(STATUS_OK, []),
      "GET /api/admin/hr-sync/preview": () => json(200, makePreview({ deactivated: 3, departments_deleted: 1, would_abort: "employees_deactivate_cap: 3 of 10" })),
    });
    await renderUi(<DirectoryTab />);
    await clickTestId("directory-preview-run");
    expect(readTestId("directory-preview-abort")).toContain("Too many people would be deactivated");
    expect(readTestId("directory-preview-abort")).toContain("(3 of 10)");
    expect([readTestId("directory-preview-deactivated"), readTestId("directory-preview-departments_deleted")]).toEqual(["−3", "−1"]);
    await clickTestId("directory-sync-run");
    expect(readTestId("directory-confirm-text")).toContain("3 people to deactivate and 1 departments to delete");
  });

  it("shows the rule message when the sync is refused as too soon", async () => {
    stubApi({
      ...routes(STATUS_OK, []),
      "GET /api/admin/hr-sync/preview": () => json(200, makePreview()),
      "POST /api/admin/hr-sync": () => json(409, { detail: { code: "hr_sync_too_soon", seconds: 120 } }),
    });
    await renderUi(<DirectoryTab />);
    await clickTestId("directory-preview-run");
    await clickTestId("directory-sync-run");
    expect(readTestId("directory-action-error")).toContain("120 seconds");
  });

  it("drops the old preview when a new preview fails, so Sync now asks with the no-preview words", async () => {
    let previews = 0;
    const fetchMock = stubApi({
      ...routes(STATUS_OK, []),
      "GET /api/admin/hr-sync/preview": () => (++previews === 1 ? json(200, makePreview()) : json(502, { detail: { code: "hr_source_failed", reason: "TimeoutError" } })),
      "POST /api/admin/hr-sync": () => json(200, { ...ZERO, ...NO_NAMES, trigger: "manual", ran_at: "2026-12-22T10:00:00+09:00", aborted_reason: null }),
    });
    await renderUi(<DirectoryTab />);
    await clickTestId("directory-preview-run");
    expect(hasTestId("directory-preview")).toBe(true);
    await clickTestId("directory-preview-run");
    expect(hasTestId("directory-action-error")).toBe(true);
    expect(hasTestId("directory-preview")).toBe(false);
    await clickTestId("directory-sync-run");
    expect(readTestId("directory-confirm-text")).toContain("No preview has been run yet");
    expect(listCalls(fetchMock).some((call) => call.startsWith("POST"))).toBe(false);
  });

  it("drops the preview when the sync fails, so the next Sync now asks again", async () => {
    stubApi({
      ...routes(STATUS_OK, []),
      "GET /api/admin/hr-sync/preview": () => json(200, makePreview()),
      "POST /api/admin/hr-sync": () => json(409, { detail: { code: "hr_sync_running" } }),
    });
    await renderUi(<DirectoryTab />);
    await clickTestId("directory-preview-run");
    await clickTestId("directory-sync-run");
    expect(hasTestId("directory-action-error")).toBe(true);
    expect(hasTestId("directory-preview")).toBe(false);
    await clickTestId("directory-sync-run");
    expect(readTestId("directory-confirm-text")).toContain("No preview has been run yet");
  });

  it("treats a preview older than the newest run as no preview", async () => {
    const newerRun: HrSyncRun = { ...RUN, ran_at: "2999-01-01T00:00:00+09:00", outcome: "success", detail: null };
    stubApi({
      ...routes(STATUS_OK, [], [newerRun]),
      "GET /api/admin/hr-sync/preview": () => json(200, makePreview()),
    });
    await renderUi(<DirectoryTab />);
    await clickTestId("directory-preview-run");
    expect(findTestId("directory-preview-at").title).toMatch(/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$/);
    await clickTestId("directory-sync-run");
    expect(readTestId("directory-confirm-text")).toContain("No preview has been run yet");
  });

  it("clears the first result when a second sync starts and fails, and shows when a result ran", async () => {
    let posts = 0;
    stubApi({
      ...routes(STATUS_OK, []),
      "POST /api/admin/hr-sync": () => (++posts === 1
        ? json(200, { ...ZERO, ...NO_NAMES, created: 8, trigger: "manual", ran_at: "2026-12-22T10:00:00+09:00", aborted_reason: null })
        : json(409, { detail: { code: "hr_sync_too_soon", seconds: 240 } })),
    });
    await renderUi(<DirectoryTab />);
    const said = findTestId("admin-directory").querySelector('[role="status"]'); // 답이 오기 전부터 있는 자리라야 읽어 준다
    expect(said?.textContent).toBe("");
    await clickTestId("directory-sync-run");
    await clickTestId("directory-confirm-run");
    expect(readTestId("directory-result-created")).toBe("+8");
    expect(findTestId("directory-result-at").title).toBe("2026-12-22 10:00");
    expect(said?.textContent).toBe("Applied");
    await clickTestId("directory-sync-run");
    await clickTestId("directory-confirm-run");
    expect(readTestId("directory-action-error")).toContain("240 seconds");
    expect([hasTestId("directory-result"), said?.textContent]).toEqual([false, ""]);
  });

  it("says the sample is capped only when the total is more than the list", async () => {
    const fifty = Array.from({ length: 50 }, (_, index) => `hr.p${index}`);
    const previews = [makePreview({ created: 50, create_login_ids: fifty }), makePreview({ created: 51, create_login_ids: fifty })];
    let next = 0;
    stubApi({ ...routes(STATUS_OK, []), "GET /api/admin/hr-sync/preview": () => json(200, previews[next++]) });
    await renderUi(<DirectoryTab />);
    await clickTestId("directory-preview-run");
    expect(readTestId("directory-preview-names-create")).not.toContain("Only the first 50");
    expect(readTestId("directory-preview-names-create-more")).toBe("Show 38 more");
    await clickTestId("directory-preview-names-create-more");
    expect(readTestId("directory-preview-names-create")).toContain("hr.p49");
    await clickTestId("directory-preview-run");
    expect(readTestId("directory-preview-names-create")).toContain("Only the first 50");
  });

  it("announces working text in a status region", async () => {
    let release: (value: Response) => void = () => undefined;
    stubApi({
      ...routes(STATUS_OK, []),
      "GET /api/admin/hr-sync/preview": () => new Promise<Response>((resolve) => { release = resolve; }),
    });
    await renderUi(<DirectoryTab />);
    await clickTestId("directory-preview-run");
    const busy = findTestId("directory-busy");
    expect(busy.parentElement?.getAttribute("role")).toBe("status");
    release(json(200, makePreview()));
  });
});
