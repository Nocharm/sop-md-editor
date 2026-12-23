// EQUIS 조회 칸 시험 — 꺼졌으면 빠진 설정, 켜졌으면 칩마다의 수와 마지막 실패, 번호 하나로 조회해 보기.
import { describe, expect, it } from "vitest";

import type { EquisAdmin } from "@/lib/api-admin";
import { changeValue, clickTestId, findTestId, hasTestId, installDomHarness, json, readTestId, renderUi, stubApi } from "@/test-utils/dom-harness";

import { EquisTab } from "./equis-tab";

installDomHarness();

const STATE = "GET /api/admin/equis";
const TEST = "POST /api/admin/equis/test";
const ON: EquisAdmin = { is_enabled: true, missing: [], problems: [], last_success_at: "2026-12-23T09:00:00+09:00", last_failure: null, counts: { found: 4, not_found: 2, unavailable: 0, pending: 1, current: 4, in_progress: 1, retired: 0 } };

describe("EquisTab", () => {
  it("names what is missing while it is off, and cannot be tried", async () => {
    stubApi({ [STATE]: () => json(200, { ...ON, is_enabled: false, missing: ["N8N_QUERY_URL"], problems: ["bad_table"] }) });
    await renderUi(<EquisTab />);
    expect(findTestId("equis-state").dataset.on).toBe("false");
    expect(readTestId("equis-missing")).toContain("N8N_QUERY_URL");
    expect(readTestId("equis-problem-bad_table")).toContain("schema.table");
    expect(findTestId<HTMLButtonElement>("equis-test-run").disabled).toBe(true);
  });

  it("looks one number up and says what came back", async () => {
    const fetchMock = stubApi({ [STATE]: () => json(200, ON), [TEST]: () => json(200, { ok: true, reason: null, ms: 120, state: "not_found" }) });
    await renderUi(<EquisTab />);
    expect(["current", "in_progress", "not_found", "pending"].map((name) => readTestId(`equis-count-${name}`))).toEqual(["In use 4", "On its way 1", "Not in EQUIS 2", "Not asked yet 1"]);
    expect([hasTestId("equis-count-retired"), hasTestId("equis-count-unavailable"), hasTestId("equis-last-failure")]).toEqual([false, false, false]); // 드문 것은 있을 때만
    await changeValue("equis-test-number", " SOP-QA-0001 ");
    await clickTestId("equis-test-run");
    expect(JSON.parse(String(fetchMock.mock.calls.find(([, init]) => init?.method === "POST")?.[1]?.body))).toEqual({ number: "SOP-QA-0001" });
    expect(readTestId("equis-test-result")).toContain("no such document");
    expect(fetchMock.mock.calls.filter(([, init]) => init?.method !== "POST")).toHaveLength(2); // 마지막 응답이 바뀐다
  });

  it("gives the reason when there was no answer", async () => {
    stubApi({ [STATE]: () => json(200, { ...ON, last_failure: { at: "2026-12-23T10:00:00+09:00", reason: "TimeoutError" } }), [TEST]: () => json(200, { ok: false, reason: "TimeoutError", ms: 10000, state: "unavailable" }) });
    await renderUi(<EquisTab />);
    expect(readTestId("equis-last-failure")).toBe("The latest lookup failed at 2026-12-23 10:00 (TimeoutError).");
    await clickTestId("equis-test-run");
    expect(readTestId("equis-test-result")).toBe("No answer (TimeoutError)");
  });
});
