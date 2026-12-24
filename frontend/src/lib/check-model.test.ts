// 검사 칸 모양 시험 — 막음 먼저 · 경고 다음(서버 차례는 그대로), 검사 코드는 check.<code> 문구로.
import { describe, expect, it } from "vitest";

import type { Issue } from "./api-preview";
import { describeCheck, groupChecks } from "./check-model";
import { interpolateMessage } from "./i18n";
import { MESSAGES, type Translate } from "./i18n-messages";

const t: Translate = (key, args) => interpolateMessage(MESSAGES.en[key] ?? key, args);

function makeIssue(code: string, severity: Issue["severity"], line: number, args: Issue["args"] = {}): Issue {
  return { code, severity, line, args, block_id: null, fix: [] };
}

describe("groupChecks", () => {
  it("groups block before warn", () => {
    const checks = [
      makeIssue("why_outside_list", "warn", 1),
      makeIssue("raw_html", "block", 2),
      makeIssue("icon_provisional", "warn", 3, { key: "a" }),
      makeIssue("code_fence", "block", 4, { lang: "py" }),
    ];
    const { block, warn } = groupChecks(checks);
    expect(block.map((issue) => issue.line)).toEqual([2, 4]);
    expect(warn.map((issue) => issue.line)).toEqual([1, 3]);
  });

  it("gives three empty groups for no checks", () => {
    expect(groupChecks([])).toEqual({ block: [], warn: [], suspect: [] });
  });
});

describe("describeCheck", () => {
  it("fills the check message with its args", () => {
    expect(describeCheck(makeIssue("icon_merged", "warn", 0, { key: "old-key", into: "new-key" }), t)).toBe(
      "Merged icon (old-key → new-key) - use new-key",
    );
    expect(describeCheck(makeIssue("heading_skip_level", "block", 0, { level: 4, expected: 3 }), t)).toBe("Heading skips a level (level 4) - change it to level 3");
  });

  it("says names the server sends as codes in the language of the screen, and leaves texts alone", () => {
    const ko: Translate = (key, args) => interpolateMessage(MESSAGES.ko[key] ?? key, args);
    expect(describeCheck(makeIssue("pair_missing", "block", 0, { lang: "ko", text: "title" }), ko)).toBe("한국어에만 있는 문단: “title”");
    expect(describeCheck(makeIssue("pair_box", "block", 0, { mine: "—", other: "note, why" }), ko)).toContain("이 언어: 없음, 다른 언어: 참고 상자, Why 상자");
    expect(describeCheck(makeIssue("pair_front_matter", "block", 0, { field: "rev", mine: "why", other: "5" }), ko)).toContain("Rev. 불일치(이 언어: why, 다른 언어: 5)");
    expect(describeCheck(makeIssue("pair_heading_number", "block", 0, { mine: "unnumbered", other: "numbered" }), ko)).toContain("이 언어: 번호 없음, 다른 언어: 번호 있음");
    expect(describeCheck(makeIssue("code_fence", "block", 0, { lang: "en" }), t)).toBe("Code block not allowed - only mermaid flowcharts"); // 울타리의 언어 이름은 글에 없다
  });

  it("keeps a box text that looks like a {variable}", () => {
    const text = describeCheck(makeIssue("pair_flowchart_boxes", "block", 0, { mine: "{other}", other: "{mine}", lost: "" }), t);
    expect(text).toContain("{other} here, {mine} in the other language");
  });

  it("names the code of a check this screen has no message for", () => {
    expect(describeCheck(makeIssue("brand_new_check", "block", 0), t)).toBe(t("check-panel.unknown", { code: "brand_new_check" }));
    expect(t("check-panel.unknown", { code: "x" })).not.toBe("check-panel.unknown");
  });
});

describe("groupChecks — the third weight", () => {
  it("keeps AI suspicions apart from warnings, in the server's order", () => {
    const checks = [makeIssue("ai_suspect", "suspect", 1, { mine: "a", other: "b" }), makeIssue("why_outside_list", "warn", 2), makeIssue("raw_html", "block", 3), makeIssue("ai_suspect", "suspect", 4)];
    const { block, warn, suspect } = groupChecks(checks);
    expect(block.map((issue) => issue.line)).toEqual([3]);
    expect(warn.map((issue) => issue.line)).toEqual([2]);
    expect(suspect.map((issue) => issue.line)).toEqual([1, 4]);
  });

  it("words the suspicion in both languages", () => {
    const issue = makeIssue("ai_suspect", "suspect", 1, { mine: "Do not", other: "한다" });
    expect(describeCheck(issue, t)).toContain("Do not / 한다");
  });
});
