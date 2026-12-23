// 사용량 셈 시험 — 날의 이름과 가로축, 사람 찾기, 부서 이름, 늘고 준 수.
import { describe, expect, it } from "vitest";

import type { UsagePerson } from "./api-usage";
import type { Translate } from "./i18n-messages";
import { buildDayColumns, describeDay, displayDepartment, filterPersons, formatChange, getChange, listDaysUntil, pickTickDays } from "./usage-model";

const t: Translate = (key, args) => `${key}:${args?.n ?? ""}`;

function makePerson(login_id: string, name: string, korean_name: string): UsagePerson {
  return { person: { login_id, name, korean_name, department: "", korean_dept: "" }, last_at: "2026-12-24T09:00:00+09:00", documents: 0, writes: 0, comments: 0, activity: [] };
}

describe("days", () => {
  it("names a day in the language of the screen, whatever the time zone of the browser", () => {
    expect(describeDay("2026-12-22", "ko")).toBe("12-22 화");
    expect(describeDay("2026-12-22", "en")).toBe("12-22 Tue");
  });

  it("lists the days up to the last one, over the end of a month and a year", () => {
    expect(listDaysUntil("2027-01-02", 4)).toEqual(["2026-12-30", "2026-12-31", "2027-01-01", "2027-01-02"]);
    expect(listDaysUntil("2026-12-24", 0)).toEqual([]);
  });

  it("writes every day of a week, the Mondays of a month and every other Monday of three months", () => {
    const end = "2026-12-24"; // 목요일
    expect(pickTickDays(listDaysUntil(end, 7)).size).toBe(7);
    expect([...pickTickDays(listDaysUntil(end, 30))]).toEqual(["2026-11-30", "2026-12-07", "2026-12-14", "2026-12-21"]);
    expect([...pickTickDays(listDaysUntil(end, 90))]).toEqual(["2026-09-28", "2026-10-12", "2026-10-26", "2026-11-09", "2026-11-23", "2026-12-07", "2026-12-21"]);
  });

  it("makes a column of each day, the weekend faint", () => {
    const columns = buildDayColumns([{ day: "2026-12-19", people: 2 }, { day: "2026-12-20", people: 0 }, { day: "2026-12-21", people: 13 }], "ko", t);
    expect(columns.map(({ isFaint }) => isFaint)).toEqual([true, true, false]);
    expect(columns[2]).toEqual({ key: "2026-12-21", value: 13, name: "12-21 월", text: "usage.n.people:13", tick: "12-21", isFaint: false });
  });
});

describe("people and departments", () => {
  const persons = [makePerson("qa.member", "QA Member", "품질담당"), makePerson("prod.member", "Production Member", "생산담당")];

  it("finds a person by either name or the login id", () => {
    expect(filterPersons(persons, " 품질 ").map(({ person }) => person.login_id)).toEqual(["qa.member"]);
    expect(filterPersons(persons, "production").map(({ person }) => person.login_id)).toEqual(["prod.member"]);
    expect(filterPersons(persons, "MEMBER")).toHaveLength(2);
    expect(filterPersons(persons, "")).toHaveLength(2);
    expect(filterPersons(persons, "없는 사람")).toEqual([]);
  });

  it("falls back from one name to the other, to the code, and to nothing", () => {
    expect(displayDepartment({ dept_code: "D1", name: "QA Team", name_ko: "품질팀" }, "ko")).toBe("품질팀");
    expect(displayDepartment({ dept_code: "D1", name: "QA Team", name_ko: "" }, "ko")).toBe("QA Team");
    expect(displayDepartment({ dept_code: "D1", name: "", name_ko: "" }, "en")).toBe("D1");
    expect(displayDepartment({ dept_code: null, name: "", name_ko: "" }, "en")).toBeNull();
  });
});

it("compares only when there is something to compare with", () => {
  expect(getChange({ count: 5, before: null, series: [] })).toBeNull();
  expect([getChange({ count: 5, before: 2, series: [] }), getChange({ count: 2, before: 5, series: [] })].map((change) => formatChange(change ?? 0))).toEqual(["+3", "-3"]);
  expect(formatChange(0)).toBe("±0"); // 숫자 0만 있으면 무엇이 없다는 것인지 모른다
});
