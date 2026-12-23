// 문서 안 링크의 모양 시험 — 번호의 앞부분 · 낱말로 거르는 차례, 원문에 쓰는 글(고른 글이 이름표), 어디로 가는지 부르는 말.
import { describe, expect, it } from "vitest";

import type { LinkTarget } from "./api-preview";
import { buildLinkPlaces, describePlace, filterLinkTargets, formatLinkMarkdown, NO_PLACES } from "./link-model";

const t = (key: string) => `<${key}>`;

function makeTarget(id: string, label: string, text: string, kind: LinkTarget["kind"] = "step"): LinkTarget {
  return { id, label, text, kind, line: 0 };
}

const TARGETS = [
  makeTarget("b-0001", "4", "준비", "heading"),
  makeTarget("b-0002", "4.1", "5분 동안 둔다"),
  makeTarget("b-0003", "5", "절차", "heading"),
  makeTarget("b-0004", "5.3", "세척", "heading"),
  makeTarget("b-0005", "5.3.1", "세척액 순환"),
  makeTarget("b-0006", "", "표 1. 세척 조건", "table"),
  makeTarget("b-0007", "15.3", "기록"),
];

const find = (query: string) => filterLinkTargets(TARGETS, query).map(({ id }) => id.slice(-1)).join("");

describe("filterLinkTargets", () => {
  it("puts the clause that was typed first, then those below it, then texts that mention it", () => {
    expect(find("5")).toBe("3" + "45" + "2");
    expect(find("5.3")).toBe("45"); // 15.3은 그 번호로 시작하지 않는다
    expect(find("4.")).toBe("2");
  });

  it("finds words anywhere, and needs every one of them", () => {
    expect(find("세척")).toBe("456");
    expect(find(" 5.3  순환 ")).toBe("5");
    expect(find("세척 기록")).toBe("");
    expect(filterLinkTargets([makeTarget("b-0008", "", "Wash Cycle", "table")], "wash cy")).toHaveLength(1);
  });

  it("shows the document as it is while nothing is typed", () => {
    expect(find("  ")).toBe("1234567");
  });
});

describe("formatLinkMarkdown", () => {
  const [, , , wash, , table] = TARGETS;

  it("uses the number, or the text of a place without one", () => {
    expect(formatLinkMarkdown(wash, "", t)).toBe("[5.3](#b-0004)");
    expect(formatLinkMarkdown(table, "", t)).toBe("[표 1. 세척 조건](#b-0006)");
    expect(formatLinkMarkdown(makeTarget("b-0009", "", "", "figure"), "", t)).toBe("[\\<doc-link.kind.figure>](#b-0009)");
  });

  it("cuts a long text at forty characters and keeps its marks from becoming markup", () => {
    expect(formatLinkMarkdown(makeTarget("b-0009", "", "가".repeat(41), "table"), "", t)).toBe(`[${"가".repeat(40)}…](#b-0009)`);
    expect(formatLinkMarkdown(makeTarget("b-0009", "", "a [b] | *c* `d`", "table"), "", t)).toBe("[a \\[b\\] \\| \\*c\\* \\`d\\`](#b-0009)");
  });

  it("makes the picked text the label and leaves the spaces around it outside", () => {
    expect(formatLinkMarkdown(wash, "**세척** 단계 ", t)).toBe("[**세척** 단계](#b-0004) ");
    expect(formatLinkMarkdown(wash, "  ", t)).toBe("  [5.3](#b-0004)");
  });

  it("refuses a text that would break the link", () => {
    for (const picked of ["두\n줄", "[딴 링크](https://a.example)", "그림 :icon[goggles]"]) expect(formatLinkMarkdown(wash, picked, t), picked).toBeNull();
  });
});

describe("describePlace", () => {
  const places = buildLinkPlaces({ targets: TARGETS, blocks: [...TARGETS.map(({ id }) => id), "b-para", null].map((id) => ({ id, kind: "paragraph", line_start: 0, line_end: 1 })) });

  it("names the place, tells an ordinary paragraph from one that is gone", () => {
    expect(describePlace(places, "b-0005", t)).toEqual({ text: "5.3.1 세척액 순환", isMissing: false });
    expect(describePlace(places, "b-para", t)).toEqual({ text: "<doc-link.paragraph>", isMissing: false });
    expect(describePlace(places, "b-gone", t)).toEqual({ text: "<doc-link.missing>", isMissing: true });
  });

  it("does not call a place missing before the first preview has come", () => {
    expect(describePlace(NO_PLACES, "b-0005", t).isMissing).toBe(false);
    expect(buildLinkPlaces(null)).toBe(NO_PLACES);
  });
});
