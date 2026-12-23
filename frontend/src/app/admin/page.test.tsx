// 관리 화면 시험 — 첫 화면의 상태와 확인할 것, 칸을 떠났다 와도 하던 것이 남는다, 관리자가 아니면 한 줄만.
import { useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { AdminOverview } from "@/lib/api-admin";
import { clickTestId, findTestId, hasTestId, installDomHarness, json, readTestId, renderUi, stubApi } from "@/test-utils/dom-harness";

import AdminPage from "./page";

const navigation = vi.hoisted(() => ({ query: "", replace: vi.fn() }));
vi.mock("next/navigation", () => ({ useSearchParams: () => new URLSearchParams(navigation.query), useRouter: () => navigation }));

installDomHarness();

beforeEach(() => {
  navigation.query = "";
});

const ZERO = {
  scanned: 0, skipped: 0, duplicates: 0, managed: 0, created: 0, updated: 0, deactivated: 0, reactivated: 0,
  departments_scanned: 0, departments_skipped: 0, departments_created: 0, departments_updated: 0, departments_deleted: 0,
};
const OVERVIEW: AdminOverview = {
  at: "2026-12-23T14:40:00+09:00",
  usage: { state: "ok", people: 12, change: 3, daily: [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13] },
  icons: { state: "ok", provisional: 0, official: 9, samples: [] },
  templates: { state: "ok", kinds: [{ kind: "SOP", version: 2 }, { kind: "WI", version: 1 }] },
  backups: { state: "ok", reason: null, last_at: "2025-12-20T06:00:00+09:00", last_size: 18874368, days: [] },
  directory: { state: "off", reason: null, employees: 8, departments: 4, orphans: 0, last_success_at: null, changes: null },
  mail: { state: "ok", sent: 12, failed: 0, daily: [1, 2, 0, 3, 2, 0, 4] },
  ai: { state: "ok", reason: null, calls: 240, last_ok_at: null, model: null, median_ms: null, daily: [0, 0, 0, 0, 0, 0, 0] },
  equis: { state: "ok", reason: null, current: 4, in_progress: 1, not_found: 2, last_success_at: null },
};

function makeMe(isSysadmin: boolean) {
  return () => json(200, { login_id: "dev.admin", name: "A", korean_name: "A", department: "X", is_sysadmin: isSysadmin, auth_mode: "dev" });
}

describe("AdminPage — overview", () => {
  it("says one line about each area, and where each card leads", async () => {
    stubApi({ "GET /api/me": makeMe(true), "GET /api/admin/overview": () => json(200, OVERVIEW) });
    await renderUi(<AdminPage />);
    expect(readTestId("admin-card-backups")).toContain("2025-12-20 · 18.0 MB");
    expect(readTestId("admin-card-directory")).toContain("Not set up on this server");
    expect(findTestId("admin-open-templates-1").getAttribute("href")).toBe("/admin?area=templates&kind=WI");
    expect(hasTestId("admin-attention")).toBe(false);
  });

  it("starts with who used the app, and compares only with a week that was counted", async () => {
    stubApi({ "GET /api/me": makeMe(true), "GET /api/admin/overview": () => json(200, OVERVIEW) });
    await renderUi(<AdminPage />);
    expect(findTestId("admin-overview").firstElementChild).toBe(findTestId("admin-card-usage"));
    expect(readTestId("admin-card-usage")).toContain("People in the last 7 days: 12");
    expect(readTestId("admin-card-usage")).toContain("+3 against the 7 days before");
    expect(findTestId("admin-open-usage").getAttribute("href")).toBe("/admin?area=usage");
  });

  it.each([
    [null, "Who used the app, when, and which features."],
    [0, "Same as the 7 days before"],
    [-2, "-2 against the 7 days before"],
  ])("says one line about a change of %s", async (change, line) => {
    stubApi({ "GET /api/me": makeMe(true), "GET /api/admin/overview": () => json(200, { ...OVERVIEW, usage: { ...OVERVIEW.usage, change } }) });
    await renderUi(<AdminPage />);
    expect(readTestId("admin-card-usage")).toContain(line);
  });

  it("gathers what needs a look at the top, with the reason", async () => {
    const overview: AdminOverview = { ...OVERVIEW, icons: { ...OVERVIEW.icons, state: "attention", provisional: 3 }, equis: { ...OVERVIEW.equis, state: "attention", reason: "failed" } };
    stubApi({ "GET /api/me": makeMe(true), "GET /api/admin/overview": () => json(200, overview) });
    await renderUi(<AdminPage />);
    expect(readTestId("admin-attention")).toContain("To check: 2");
    expect(readTestId("admin-attention-icons")).toContain("become official: 3");
    expect(readTestId("admin-attention-equis")).toContain("The latest EQUIS lookup failed.");
    expect(findTestId("admin-card-equis").dataset.state).toBe("attention");
  });

  it("shows one line to a person who is not an administrator, and asks nothing", async () => {
    const fetchMock = stubApi({ "GET /api/me": makeMe(false) });
    await renderUi(<AdminPage />);
    expect(hasTestId("admin-forbidden")).toBe(true);
    expect(fetchMock.mock.calls.every(([input]) => String(input).endsWith("/api/me"))).toBe(true);
  });
});

describe("AdminPage — areas", () => {
  it("keeps the Directory sync preview when the area is left and come back to", async () => {
    stubApi({
      "GET /api/me": makeMe(true),
      "GET /api/icons": () => json(200, []),
      "GET /api/admin/hr-sync": () => json(200, { configured: true, enabled: false, next_run_at: null, last_success_at: null, last_failure: null, employees: 8, departments: 4 }),
      "GET /api/admin/hr-sync/runs?limit=20": () => json(200, []),
      "GET /api/admin/hr-sync/orphans": () => json(200, []),
      "GET /api/admin/hr-sync/preview": () => json(200, { ...ZERO, would_abort: null, create_login_ids: [], deactivate_login_ids: [], reactivate_login_ids: [], delete_dept_codes: [], orphan_documents_after: 0, created: 8 }),
    });
    navigation.query = "area=directory";
    /** 주소가 바뀌면 Next가 화면을 다시 그리는 것을 흉내 낸다 */
    function Host() {
      const [, setTurn] = useState(0);
      return (
        <>
          <button data-testid="address-changed" onClick={() => setTurn((turn) => turn + 1)} />
          <AdminPage />
        </>
      );
    }
    async function open(query: string) {
      navigation.query = query;
      await clickTestId("address-changed");
    }
    await renderUi(<Host />);
    await clickTestId("directory-preview-run");
    expect(hasTestId("directory-preview")).toBe(true);
    await open("area=icons");
    expect(hasTestId("admin-icons")).toBe(true);
    await open("area=directory");
    expect(hasTestId("directory-preview")).toBe(true);
  });

  it("opens the area of the address", async () => {
    stubApi({ "GET /api/me": makeMe(true), "GET /api/admin/mail?limit=50": () => json(200, { configured: true, missing: [], problems: [], max_attempts: 5, week: { sent: 0, failed: 0, daily: [0, 0, 0, 0, 0, 0, 0], last_sent_at: null }, mails: [] }) });
    navigation.query = "area=mail";
    await renderUi(<AdminPage />);
    expect(hasTestId("mail-state")).toBe(true);
    expect(findTestId("admin-back").getAttribute("href")).toBe("/admin");
  });
});
