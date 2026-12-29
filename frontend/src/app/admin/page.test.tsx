// 관리 화면 시험 — 첫 화면의 칩 · 그림 · 확인할 것과 카드에서 바로 하는 일, 칸을 떠났다 와도 하던 것이 남는다, 관리자가 아니면 한 줄만.
import { useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { AdminOverview } from "@/lib/api-admin";
import { clickTestId, findTestId, hasTestId, installDomHarness, json, listCalls, readTestId, renderUi, stubApi } from "@/test-utils/dom-harness";

import AdminPage from "./page";

const navigation = vi.hoisted(() => ({ query: "", replace: vi.fn(), push: vi.fn() }));
vi.mock("next/navigation", () => ({ useSearchParams: () => new URLSearchParams(navigation.query), useRouter: () => navigation }));

installDomHarness();

beforeEach(() => {
  navigation.query = "";
  navigation.push.mockClear();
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
  /** 카드 안의 그림(막대 · 띠 · 아이콘)이 낭독에 말하는 글 */
  const readPicture = (area: string) => findTestId(`admin-card-${area}`).querySelector("[role=img]")?.getAttribute("aria-label");

  async function mount(over: Partial<AdminOverview> = {}, routes: Parameters<typeof stubApi>[0] = {}) {
    const fetchMock = stubApi({ "GET /api/me": makeMe(true), "GET /api/admin/overview": () => json(200, { ...OVERVIEW, ...over }), ...routes });
    await renderUi(<AdminPage />);
    return fetchMock;
  }

  it("leads from the whole card to its area, and from a sheet to its kind", async () => {
    await mount();
    expect(findTestId("admin-overview").firstElementChild).toBe(findTestId("admin-card-usage"));
    for (const area of ["usage", "icons", "templates", "backups", "directory", "mail", "ai", "equis"]) expect(findTestId(`admin-open-${area}`).getAttribute("href")).toBe(`/admin?area=${area}`);
    expect(findTestId("admin-open-versions").getAttribute("href")).toBe("/admin?area=versions");
    expect(findTestId("admin-open-templates-1").getAttribute("href")).toBe("/admin?area=templates&kind=WI");
    expect(readTestId("admin-card-templates")).toContain("v2v1");
    expect(hasTestId("admin-attention")).toBe(false);
  });

  it("says the numbers of its bars to those who cannot see them", async () => {
    const days = ["2026-12-20", "2026-12-21", "2026-12-22", "2026-12-23"].map((day, index) => ({ day, state: (["none", "made", "missing", "made"] as const)[index] }));
    await mount({
      backups: { ...OVERVIEW.backups, days },
      directory: { ...OVERVIEW.directory, state: "ok", employees: 248, departments: 37, changes: { added: 2, updated: 5, left: 0 } },
      ai: { ...OVERVIEW.ai, model: "in-house", median_ms: 420, daily: [1, 0, 0, 0, 0, 0, 3] },
    });
    expect(readTestId("admin-card-usage")).toContain("12 people");
    expect(readPicture("usage")).toBe("Daily users, last 14 days: 0 · 1 · 2 · 3 · 4 · 5 · 6 · 7 · 8 · 9 · 10 · 11 · 12 · 13");
    expect(readPicture("backups")).toBe("Backed up on 2 of the last 4 days · Missed: 12-22");
    expect([...findTestId("admin-card-backups").querySelectorAll("[data-state][title]")].map((day) => (day as HTMLElement).title)).toEqual(["12-20 Sun · not counted", "12-21 Mon · backed up", "12-22 Tue · no backup", "12-23 Wed · backed up"]);
    expect(readTestId("admin-card-backups")).toContain("2025-12-2018.0 MB");
    expect(readTestId("admin-card-directory")).toContain("248 people37 departments");
    expect(readTestId("admin-card-directory")).toContain("+2New or reactivated: 2Updated 5"); // 떠난 사람이 없으면 그 칩도 없다
    expect(readTestId("admin-card-mail")).toContain("12 mails");
    expect(readPicture("mail")).toBe("Mails sent daily, last 7 days: 1 · 2 · 0 · 3 · 2 · 0 · 4");
    expect(readTestId("admin-card-ai")).toContain("0.4 s response");
    expect(readTestId("admin-card-ai")).toContain("in-house");
    expect(readTestId("admin-card-equis")).toContain("In use 4In progress 1Not found 2");
  });

  it("shows no picture of what is not set up, but still the people of a server without the sync", async () => {
    await mount({ mail: { ...OVERVIEW.mail, state: "off" }, backups: { ...OVERVIEW.backups, state: "off" } });
    expect(readTestId("admin-card-mail")).toBe("MailOffNot set up on this server");
    expect([hasTestId("admin-quick-mail"), hasTestId("admin-quick-backups")]).toEqual([false, false]);
    expect(readTestId("admin-card-directory")).toContain("Off8 people4 departments");
  });

  it.each([
    [3, "+3", "ok", "+3 compared with the previous 7 days"],
    [0, "±0", "off", "Same as the previous 7 days"],
    [-2, "-2", "plain", "-2 compared with the previous 7 days"],
  ])("shows a change of %s as a chip and says what it is compared with", async (change, chip, tone, line) => {
    await mount({ usage: { ...OVERVIEW.usage, change } });
    expect(readTestId("admin-usage-change")).toBe(`${chip} (${line})`);
    expect(findTestId("admin-usage-change").dataset.tone).toBe(tone);
  });

  it("has no change chip while there is no week to compare with", async () => {
    await mount({ usage: { ...OVERVIEW.usage, change: null } });
    expect(hasTestId("admin-usage-change")).toBe(false);
  });

  it("gathers what needs a look at the top, and tells what stopped from what waits", async () => {
    const icon = { key: "lockout", name_ko: "잠금 표지", name_en: "Lockout", status: "provisional" as const };
    await mount(
      { icons: { state: "attention", provisional: 3, official: 9, samples: [icon] }, equis: { ...OVERVIEW.equis, state: "attention", reason: "failed" } },
      { "GET /api/icons/lockout/image": () => new Response(new Blob(["x"], { type: "image/png" })) },
    );
    expect(readTestId("admin-attention")).toContain("Needs attention: 2");
    expect([readTestId("admin-attention-icons"), findTestId("admin-attention-icons").getAttribute("href")]).toEqual(["Provisional icons: 3", "/admin?area=icons"]);
    expect(readTestId("admin-attention-equis")).toBe("No answer from EQUIS");
    const readChip = (area: string) => {
      const chip = findTestId(`admin-card-${area}`).querySelector<HTMLElement>("header [data-tone]");
      return [chip?.textContent, chip?.dataset.tone];
    };
    expect([readChip("icons"), readChip("equis"), readChip("mail")]).toEqual([["Provisional 3", "warn"], ["No answer", "bad"], ["Normal", "ok"]]);
    expect(readPicture("icons")).toBe("Lockout");
    expect(readTestId("admin-card-icons")).toContain("+11"); // 보이는 하나를 뺀 나머지
  });

  it("starts the thing on the card and goes to where its outcome shows", async () => {
    const fetchMock = await mount({}, { "POST /api/admin/mail/test": () => json(202, { id: 7, state: "queued" }) });
    await clickTestId("admin-quick-mail");
    expect(listCalls(fetchMock)).toContain("POST /api/admin/mail/test");
    expect(navigation.push).toHaveBeenCalledExactlyOnceWith("/admin?area=mail");
  });

  it("stays and says why when it could not be started, and offers no backup while the service is stopped", async () => {
    await mount({ backups: { ...OVERVIEW.backups, state: "attention", reason: "stale" } }, { "POST /api/admin/mail/test": () => json(409, { detail: { code: "mail_not_configured" } }) });
    expect(hasTestId("admin-quick-backups")).toBe(false);
    await clickTestId("admin-quick-mail");
    expect(readTestId("admin-overview-error")).toContain("Mail is not set up");
    expect(navigation.push).not.toHaveBeenCalled();
    expect(hasTestId("admin-overview")).toBe(true);
  });

  it("keeps the cards when reading them again fails", async () => {
    let reads = 0;
    await mount({}, { "GET /api/admin/overview": () => (++reads === 1 ? json(200, OVERVIEW) : json(503, { detail: "down" })) });
    await clickTestId("admin-overview-reload");
    expect([reads, hasTestId("admin-overview-error"), hasTestId("admin-overview")]).toEqual([2, true, true]);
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
