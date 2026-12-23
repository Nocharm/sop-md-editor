// 사용량 화면 시험 — 견줄 것이 있을 때만 칩, 그래프마다 표, 사람 찾기와 접기, 기간 · 부서를 바꾸는 동안 앞의 그림, 읽지 못한 기간, 막 세기 시작한 서버.
import { describe, expect, it } from "vitest";

import type { Usage, UsagePerson } from "@/lib/api-usage";
import { listDaysUntil } from "@/lib/usage-model";
import { changeSelect, changeValue, clickTestId, findTestId, hasTestId, installDomHarness, json, listCalls, readTestId, renderUi, settle, stubApi } from "@/test-utils/dom-harness";

import { UsageTab } from "./usage-tab";

installDomHarness();

const READ = "GET /api/admin/usage?days=30";
const DEPARTMENTS = "GET /api/directory/departments";

function makePerson(login_id: string, over: Partial<UsagePerson> = {}): UsagePerson {
  return {
    person: { login_id, name: `Name ${login_id}`, korean_name: `이름 ${login_id}`, department: "QA Team 1", korean_dept: "품질보증1팀" },
    last_at: "2026-12-18T09:05:00+09:00",
    documents: 6,
    writes: 1142,
    comments: 8,
    activity: [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 2, 3, 0],
    ...over,
  };
}

function makeUsage(over: Partial<Usage> = {}): Usage {
  const days = over.days ?? 30;
  return {
    days,
    dept_code: null,
    start: listDaysUntil("2026-12-24", days)[0],
    end: "2026-12-24",
    since: "2026-08-01",
    series_days: 7,
    series_step: 3,
    tiles: {
      people: { count: 23, before: 18, series: [4, 9, 12] },
      documents: { count: 14, before: 14, series: [1, 0, 2] },
      confirmed: { count: 9, before: 11, series: [0, 1, 1] },
      pdfs: { count: 61, before: null, series: [6, 7, 8] },
    },
    daily: listDaysUntil("2026-12-24", days).map((day, index) => ({ day, people: index % 7 })),
    features: [
      { key: "write", uses: 412, people: 12 },
      { key: "translate", uses: 186, people: 5 },
      { key: "word", uses: 0, people: 0 },
    ],
    departments: [
      { dept_code: "TEAM-QA1", name: "QA Team 1", name_ko: "품질보증1팀", people: 11 },
      { dept_code: null, name: "", name_ko: "", people: 2 },
    ],
    persons: [makePerson("qa.member"), makePerson("prod.member", { writes: 0, last_at: "2025-11-02T09:05:00+09:00" })],
    stuck: { count: 12, documents: [{ document: { id: 7, doc_no: "SOP-PR-0058", title: "청정구역 출입", kind: "SOP" }, revision_id: 9, touched_at: "2026-11-20T10:00:00+09:00", days: 34 }] },
    ...over,
  };
}

function stub(routes: Parameters<typeof stubApi>[0] = {}) {
  return stubApi({ [DEPARTMENTS]: () => json(200, [{ dept_code: "TEAM-QA1", name: "QA Team 1", name_ko: "품질보증1팀" }]), [READ]: () => json(200, makeUsage()), ...routes });
}

describe("UsageTab numbers", () => {
  it("shows a change only where the period before was counted, and says what it is compared with", async () => {
    stub();
    await renderUi(<UsageTab />);
    expect(readTestId("usage-tile-people")).toContain("23");
    expect(["people", "documents", "confirmed"].map((name) => [readTestId(`usage-change-${name}`)?.split(" ")[0], findTestId(`usage-change-${name}`).dataset.tone])).toEqual([["+5", "ok"], ["±0", "off"], ["-2", "plain"]]);
    expect(readTestId("usage-change-people")).toContain("Previous 30 days: 18");
    expect(hasTestId("usage-change-pdfs")).toBe(false);
    expect(findTestId("usage-tile-people").querySelector("svg[role=img]")?.getAttribute("aria-label")).toBe("Over 7 days, every 3 days: 4 · 9 · 12");
  });

  it("counts people in the words of the screen's language", async () => {
    window.localStorage.setItem("smde.lang", "ko");
    stub();
    await renderUi(<UsageTab />);
    expect(readTestId("usage-tile-people")).toContain("23명");
    expect(readTestId("usage-department-TEAM-QA1")).toBe("품질보증1팀11명");
    expect(readTestId("usage-department-none")).toBe("부서 없음2명");
    expect(findTestId("usage-day-2026-12-22").getAttribute("aria-label")).toBe("12-22 화 · 6명");
    expect(readTestId("usage-features")).toContain("10분 안에 이어 쓴 것은 한 번으로 셉니다.");
    expect(readTestId("usage-person-qa.member")).toContain("이름 qa.member품질보증1팀");
  });

  it("gives every chart as a table too", async () => {
    stub();
    await renderUi(<UsageTab />);
    expect(hasTestId("usage-day-2026-12-24")).toBe(true);
    await clickTestId("usage-daily-as-table");
    expect(hasTestId("usage-day-2026-12-24")).toBe(false);
    const rows = [...findTestId("usage-daily-table").querySelectorAll("tbody tr")].map((row) => row.textContent);
    expect([rows.length, rows[0], rows[29]]).toEqual([30, "12-24 Thu1", "11-25 Wed0"]); // 최근 날부터, 아무도 안 쓴 날도
    await clickTestId("usage-features-as-table");
    expect([...findTestId("usage-features-table").querySelectorAll("tbody tr")].map((row) => row.textContent)).toEqual(["Writing41212", "Suggested translations1865", "Import from Word00"]);
    await clickTestId("usage-daily-as-table");
    expect(hasTestId("usage-day-2026-12-24")).toBe(true);
  });

  it("says since when it counts if the period began earlier", async () => {
    stub({ [READ]: () => json(200, makeUsage({ since: "2026-12-20" })) });
    await renderUi(<UsageTab />);
    expect(readTestId("usage-daily")).toContain("Counted since 12-20 · Weekends are lighter");
  });

  it("names the documents that stopped, with the way to them and how many more there are", async () => {
    stub();
    await renderUi(<UsageTab />);
    expect(readTestId("usage-stuck-count")).toBe("12");
    expect(findTestId("usage-stuck-7").getAttribute("href")).toBe("/documents/7");
    expect(readTestId("usage-stuck")).toContain("SOP-PR-005834 days");
    expect(readTestId("usage-stuck")).toContain("And 11 more");
  });
});

describe("UsageTab people", () => {
  it("shows what each did, the date they last used it, and how many of the days", async () => {
    stub();
    await renderUi(<UsageTab />);
    const row = findTestId("usage-person-qa.member");
    expect([...row.querySelectorAll("td")].map((cell) => cell.textContent)).toEqual([expect.stringMatching(/12-18$/), "6", "1,142", "8", ""]);
    const strip = row.querySelector("[role=img]");
    expect(strip?.getAttribute("aria-label")).toBe("Used on 3 of the last 14 days");
    expect([...(strip?.children ?? [])].map((cell) => (cell as HTMLElement).dataset.step).join("")).toBe("00000000001230");
    expect((strip?.children[12] as HTMLElement).title).toBe("12-23 Wed · a lot");
  });

  it("folds a long list, finds a name in it, and says when nobody has that name", async () => {
    stub({ [READ]: () => json(200, makeUsage({ persons: Array.from({ length: 13 }, (_, index) => makePerson(`p${index}`)) })) });
    await renderUi(<UsageTab />);
    const count = () => findTestId("usage-persons-table").querySelectorAll("tbody tr").length;
    expect([readTestId("usage-persons-count"), count(), readTestId("usage-persons-more")]).toEqual(["13", 10, "Show 3 more"]);
    await clickTestId("usage-persons-more");
    expect(count()).toBe(13);
    await changeValue("usage-persons-search", "이름 p12");
    expect([readTestId("usage-persons-count"), count(), hasTestId("usage-persons-more")]).toEqual(["1", 1, false]);
    await changeValue("usage-persons-search", "nobody");
    expect(hasTestId("usage-persons-none")).toBe(true);
  });
});

describe("UsageTab period and department", () => {
  it("keeps the picture while the newly picked period is read, then replaces all of it", async () => {
    let answer: (value: Response) => void = () => undefined;
    const fetchMock = stub({ "GET /api/admin/usage?days=7": () => new Promise<Response>((resolve) => (answer = resolve)) });
    await renderUi(<UsageTab />);
    await clickTestId("usage-days-7");
    expect(findTestId("usage-days-7").getAttribute("aria-pressed")).toBe("true");
    expect([findTestId("usage-content").getAttribute("aria-busy"), hasTestId("usage-day-2026-11-30")]).toEqual(["true", true]);
    answer(json(200, makeUsage({ days: 7 })));
    await settle();
    expect([findTestId("usage-content").getAttribute("aria-busy"), hasTestId("usage-day-2026-11-30"), hasTestId("usage-day-2026-12-18")]).toEqual(["false", false, true]);
    expect(listCalls(fetchMock).filter((call) => call.includes("/usage"))).toEqual([READ, "GET /api/admin/usage?days=7"]);
  });

  it("asks for the department by its code, together with the period", async () => {
    const fetchMock = stub({ [`${READ}&dept=TEAM-QA1`]: () => json(200, makeUsage({ dept_code: "TEAM-QA1", persons: [], departments: [] })) });
    await renderUi(<UsageTab />);
    await changeSelect("usage-dept", "TEAM-QA1");
    expect(listCalls(fetchMock).at(-1)).toBe(`${READ}&dept=TEAM-QA1`);
    expect(readTestId("usage-empty")).toContain("Nobody used the app in this period");
    expect([hasTestId("usage-daily"), hasTestId("usage-tile-people"), hasTestId("usage-stuck")]).toEqual([false, true, true]);
  });

  it("does not leave the numbers of another period under the one that could not be read", async () => {
    stub({ "GET /api/admin/usage?days=90": () => json(503, { detail: "down" }) });
    await renderUi(<UsageTab />);
    await clickTestId("usage-days-90");
    expect([findTestId("usage-error").getAttribute("role"), hasTestId("usage-content")]).toEqual(["alert", false]);
    await clickTestId("usage-days-30");
    expect([hasTestId("usage-error"), hasTestId("usage-content")]).toEqual([false, true]);
  });
});

it("greets a server that has just begun to count with one friendly line and no empty charts", async () => {
  const zero = { count: 0, before: null, series: [0, 0, 0] };
  stub({ [READ]: () => json(200, makeUsage({ since: null, persons: [], departments: [], tiles: { people: zero, documents: { count: 3, before: null, series: [1, 1, 1] }, confirmed: zero, pdfs: zero }, stuck: { count: 0, documents: [] } })) });
  await renderUi(<UsageTab />);
  expect(findTestId("usage-empty").dataset.new).toBe("true");
  expect(readTestId("usage-empty")).toContain("Counting has just begun");
  expect(["usage-daily", "usage-features", "usage-persons", "usage-departments"].filter(hasTestId)).toEqual([]);
  expect(readTestId("usage-tile-documents")).toContain("3"); // 문서는 세기 전부터 있다
  expect(hasTestId("usage-stuck-none")).toBe(true);
});
