// Directory sync 탭 시험 — 설정 없음(단추 꺼짐 · 까닭), 고아 부서 목록(문서 링크) · 빈 상태, 미리 보기 수 · 표본, 확인 창 판정(비활성이 있으면 묻고 없으면 바로), 지키는 문 경고.
import { describe, expect, it } from "vitest";

import type { HrSyncPreview, HrSyncRun, HrSyncStatus, OrphanDepartment } from "@/lib/api-admin";
import { clickTestId, findTestId, hasTestId, installDomHarness, json, listCalls, readTestId, renderUi, stubApi } from "@/test-utils/dom-harness";

import { DirectoryTab } from "./directory-tab";

installDomHarness();

const ZERO = {
  scanned: 0, skipped: 0, duplicates: 0, managed: 0, created: 0, updated: 0, deactivated: 0, reactivated: 0,
  departments_scanned: 0, departments_skipped: 0, departments_created: 0, departments_updated: 0, departments_deleted: 0,
};
const STATUS_OK: HrSyncStatus = { configured: true, enabled: false, next_run_at: null, last_success_at: null, last_failure: null };
const STATUS_NONE: HrSyncStatus = { configured: false, enabled: false, next_run_at: null, last_success_at: null, last_failure: null };
const ORPHANS: OrphanDepartment[] = [{ dept_code: "GONE-QA", documents: [{ id: 41, title: "Gloving SOP", doc_no: "SOP-001" }, { id: 42, title: "No number", doc_no: null }] }];
const RUN: HrSyncRun = { ...ZERO, id: 7, ran_at: "2026-12-22T06:30:00+09:00", trigger: "manual", outcome: "failure", detail: "source_failed: HTTP 502", created: 3 };

function makePreview(over: Partial<HrSyncPreview> = {}): HrSyncPreview {
  return { ...ZERO, would_abort: null, create_login_ids: ["hr.alpha"], deactivate_login_ids: [], reactivate_login_ids: [], delete_dept_codes: [], orphan_documents_after: 0, created: 8, departments_created: 4, ...over };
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
    expect(readTestId("directory-configured")).toContain("N8N_HR_URL");
    expect(readTestId("directory-configured")).toContain("N8N_HR_TOKEN");
    expect(findTestId<HTMLButtonElement>("directory-preview-run").disabled).toBe(true);
    expect(findTestId<HTMLButtonElement>("directory-sync-run").disabled).toBe(true);
    expect(hasTestId("directory-run-0")).toBe(true);
    expect(hasTestId("directory-orphans")).toBe(true);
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
    expect(readTestId("directory-orphans-empty")).toBe("No orphan departments.");
    expect(readTestId("directory-runs-empty")).toBe("No syncs yet.");
    expect(readTestId("directory-enabled")).toContain("HR_SYNC_ENABLED");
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
    expect(row.textContent).toContain("3 new");
  });

  it("previews counts and samples, and syncs without a confirm when nothing is deactivated or deleted", async () => {
    const result = { ...ZERO, created: 8, departments_created: 4, trigger: "manual", ran_at: "2026-12-22T10:00:00+09:00", aborted_reason: null };
    const fetchMock = stubApi({
      ...routes(STATUS_OK, []),
      "GET /api/admin/hr-sync/preview": () => json(200, makePreview()),
      "POST /api/admin/hr-sync": () => json(200, result),
    });
    await renderUi(<DirectoryTab />);
    await clickTestId("directory-preview-run");
    expect(readTestId("directory-preview-created")).toBe("8");
    expect(readTestId("directory-preview-departments_created")).toBe("4");
    expect(readTestId("directory-sample-create")).toContain("hr.alpha");
    await clickTestId("directory-sync-run");
    expect(hasTestId("directory-confirm")).toBe(false);
    expect(listCalls(fetchMock)).toContain("POST /api/admin/hr-sync");
    expect(readTestId("directory-result-created")).toBe("8");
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
});
