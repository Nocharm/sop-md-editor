// 관리 화면 시험 — 탭을 옮겨도 Directory sync 탭의 상태(미리 보기)가 남고, Mail 탭이 열린다.
import { describe, expect, it } from "vitest";

import { clickTestId, hasTestId, installDomHarness, json, renderUi, stubApi } from "@/test-utils/dom-harness";

import AdminPage from "./page";

installDomHarness();

const ZERO = {
  scanned: 0, skipped: 0, duplicates: 0, managed: 0, created: 0, updated: 0, deactivated: 0, reactivated: 0,
  departments_scanned: 0, departments_skipped: 0, departments_created: 0, departments_updated: 0, departments_deleted: 0,
};

describe("AdminPage", () => {
  it("keeps the Directory sync preview when the tab is left and come back to", async () => {
    stubApi({
      "GET /api/me": () => json(200, { login_id: "dev.admin", name: "A", korean_name: "A", department: "X", is_sysadmin: true, auth_mode: "dev" }),
      "GET /api/admin/templates": () => json(200, []),
      "GET /api/icons": () => json(200, []),
      "GET /api/admin/backups": () => json(200, { dir_configured: false, state: "off", files: [], pending: null }),
      "GET /api/admin/batch-runs": () => json(200, []),
      "GET /api/admin/hr-sync": () => json(200, { configured: true, enabled: false, next_run_at: null, last_success_at: null, last_failure: null }),
      "GET /api/admin/hr-sync/runs?limit=20": () => json(200, []),
      "GET /api/admin/hr-sync/orphans": () => json(200, []),
      "GET /api/admin/hr-sync/preview": () => json(200, { ...ZERO, would_abort: null, create_login_ids: [], deactivate_login_ids: [], reactivate_login_ids: [], delete_dept_codes: [], orphan_documents_after: 0, created: 8 }),
    });
    await renderUi(<AdminPage />);
    expect(hasTestId("admin-directory")).toBe(false); // 안 가 본 탭은 그리지 않는다
    await clickTestId("admin-tab-directory");
    await clickTestId("directory-preview-run");
    expect(hasTestId("directory-preview")).toBe(true);
    await clickTestId("admin-tab-icons");
    await clickTestId("admin-tab-directory");
    expect(hasTestId("directory-preview")).toBe(true);
  });

  it("opens the Mail tab", async () => {
    stubApi({
      "GET /api/me": () => json(200, { login_id: "dev.admin", name: "A", korean_name: "A", department: "X", is_sysadmin: true, auth_mode: "dev" }),
      "GET /api/admin/templates": () => json(200, []),
      "GET /api/admin/mail?limit=50": () => json(200, { configured: true, missing: [], problems: [], mails: [] }),
    });
    await renderUi(<AdminPage />);
    await clickTestId("admin-tab-mail");
    expect(hasTestId("mail-state")).toBe(true);
  });
});
