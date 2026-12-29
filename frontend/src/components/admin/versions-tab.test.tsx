// 버전 기록 칸 시험 — 지금 버전은 펼쳐 시작하고, 버전마다 이 서버에 올라온 때나 함께 올라온 버전을 말한다.
import { describe, expect, it } from "vitest";

import type { AppVersions } from "@/lib/api-admin";
import { clickTestId, findTestId, hasTestId, installDomHarness, json, readTestId, renderUi, stubApi } from "@/test-utils/dom-harness";

import { VersionsTab } from "./versions-tab";

installDomHarness();

const VERSIONS: AppVersions = {
  current: "0.3.0",
  versions: [
    { version: "0.3.0", date: "2020-03-01", title: "Third", title_ko: "셋째", changes: [{ kind: "new", text: "A thing", text_ko: "새것" }, { kind: "fixed", text: "A fix", text_ko: "고침" }], started_at: "2020-03-02T09:00:00+09:00", shipped_with: null },
    { version: "0.2.0", date: "2020-02-01", title: "Second", title_ko: "둘째", changes: [{ kind: "better", text: "Smoother", text_ko: "나아짐" }], started_at: "2020-02-02T09:00:00+09:00", shipped_with: null },
    { version: "0.1.0", date: "2020-01-01", title: "First", title_ko: "첫째", changes: [{ kind: "new", text: "Start", text_ko: "시작" }], started_at: null, shipped_with: "0.2.0" },
  ],
};

describe("VersionsTab", () => {
  it("opens the current version and says how each one reached this server", async () => {
    stubApi({ "GET /api/admin/versions": () => json(200, VERSIONS) });
    await renderUi(<VersionsTab />);
    expect([readTestId("versions-current"), readTestId("versions-started")]).toEqual(["v0.3.0", "2020-03-02"]);
    expect(readTestId("versions-row-0.3.0")).toBe("v0.3.02020-03-01ThirdCurrent versionNewA thingFixedA fix");
    expect(readTestId("versions-row-0.2.0")).toBe("v0.2.02020-02-01SecondOn server 2020-02-02");
    expect(readTestId("versions-row-0.1.0")).toBe("v0.1.02020-01-01FirstDeployed with v0.2.0");
  });

  it("opens and folds one version at a time without touching the others", async () => {
    stubApi({ "GET /api/admin/versions": () => json(200, VERSIONS) });
    await renderUi(<VersionsTab />);
    await clickTestId("versions-toggle-0.1.0");
    expect(readTestId("versions-row-0.1.0")).toContain("NewStart");
    await clickTestId("versions-toggle-0.3.0");
    expect(["0.3.0", "0.2.0", "0.1.0"].map((version) => findTestId(`versions-toggle-${version}`).getAttribute("aria-expanded"))).toEqual(["false", "false", "true"]);
  });

  it("says why when it cannot be read", async () => {
    stubApi({ "GET /api/admin/versions": () => json(500, {}) });
    await renderUi(<VersionsTab />);
    expect([hasTestId("versions-error"), hasTestId("versions-list")]).toEqual([true, false]);
  });
});
