// 매뉴얼 모델 시험 — 묶음 · 절 · 덩이 나누기, 찾기, 관리 절 가리기, 화면마다 여는 절.
import { describe, expect, it } from "vitest";

import { findSections, getManualHref, listVisibleSections, parseBlocks, parseManual } from "./manual";

const SOURCE = `# 시작

## 한눈에 보기 {#overview}

첫 문단입니다.

# 찾아보기

## 관리 {#admin}

**백업**은 [여기](#overview)를 봅니다.
`;

describe("parseManual", () => {
  it("puts each section under its group and searches titles and text without the marks", () => {
    const sections = parseManual(SOURCE);
    expect(sections.map(({ id, title, group }) => [id, title, group])).toEqual([
      ["overview", "한눈에 보기", "시작"],
      ["admin", "관리", "찾아보기"],
    ]);
    expect(sections[1].searchText).toContain("백업은 여기를 봅니다.");
  });

  it("reads Windows line ends the same", () => {
    expect(parseManual(SOURCE.replaceAll("\n", "\r\n"))).toEqual(parseManual(SOURCE));
  });
});

describe("parseBlocks", () => {
  it("joins the lines of one list or table and starts a new one after an empty line", () => {
    expect(parseBlocks(["1. a", "2. b", "", "- c", "", "- d", "", "| h | i |", "|---|---|", "| j | k |", "", "> n", "", "### t", "", "p"])).toEqual([
      { kind: "list", isOrdered: true, items: ["a", "b"] },
      { kind: "list", isOrdered: false, items: ["c"] },
      { kind: "list", isOrdered: false, items: ["d"] },
      { kind: "table", head: ["h", "i"], rows: [["j", "k"]] },
      { kind: "note", text: "n" },
      { kind: "heading", text: "t" },
      { kind: "text", text: "p" },
    ]);
  });
});

describe("findSections", () => {
  const sections = parseManual("# g\n## 표 {#tables}\n폭\n## 흐름도 {#flow}\n표와 폭\n");

  it("needs every word, and puts a match in the title first", () => {
    expect(findSections([...sections].reverse(), "표").map(({ id }) => id)).toEqual(["tables", "flow"]);
    expect(findSections(sections, "표와 폭").map(({ id }) => id)).toEqual(["flow"]);
    expect(findSections(sections, "없는말")).toEqual([]);
    expect(findSections(sections, "  ")).toHaveLength(2);
  });
});

describe("listVisibleSections", () => {
  it("shows the admin section to an administrator only", () => {
    const sections = parseManual(SOURCE);
    expect(listVisibleSections(sections, false).map(({ id }) => id)).toEqual(["overview"]);
    expect(listVisibleSections(sections, true)).toHaveLength(2);
  });
});

describe("getManualHref", () => {
  it.each([
    ["/", "/manual#list"],
    ["/documents/new", "/manual#new"],
    ["/import/7", "/manual#word"],
    ["/documents/3", "/manual#publish"],
    ["/documents/3/compare", "/manual#next"],
    ["/documents/3/revisions/5", "/manual#write"],
    ["/documents/3/revisions/5/pairs", "/manual#pairs"],
    ["/documents/3/revisions/5/drafts", "/manual#drafts"],
    ["/documents/3/revisions/5/report", "/manual#report"],
    ["/documents/3/revisions/5/review", "/manual#comment"],
    ["/settings", "/manual#settings"],
    ["/admin", "/manual#admin"],
    ["/manual", "/manual"],
  ])("opens the section that explains %s", (pathname, href) => {
    expect(getManualHref(pathname)).toBe(href);
  });
});
