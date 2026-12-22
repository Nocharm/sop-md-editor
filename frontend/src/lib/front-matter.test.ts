// 머리 칸 자리 시험 — 닫는 줄까지만 보고(본문만 고치면 같은 글), 닫히지 않은 것은 머리 칸이 아니다. 서버 파서(mdit-py-plugins front_matter)의 여닫는 규칙과 같다.
import { describe, expect, it } from "vitest";

import { readFrontMatterText } from "./front-matter";

const HEAD = '---\ndoc_no: "SOP-QA-001"\nrev: "1"';

describe("readFrontMatterText", () => {
  it.each<[string, string, string]>([
    ["up to the closing line", `${HEAD}\n---\n\n# 1 목적\n`, HEAD],
    ["not a rule in the body", `${HEAD}\n---\n\n가\n\n---\n\n나\n`, HEAD],
    ["a closing line that is indented, longer or has spaces after it", `${HEAD}\n  -----  \n가`, HEAD],
    ["the end mark of YAML", `${HEAD}\n...\n가`, HEAD],
    ["a closing line at the very end", `${HEAD}\n---`, HEAD],
    ["nothing between", "---\n---\n가", "---"],
    ["a line shorter than the opening one does not close", "----\na: 1\n---\nb: 2\n----\n", "----\na: 1\n---\nb: 2"],
    ["dashes with more on the line do not close", `${HEAD}\n--- x\n\n---\n`, `${HEAD}\n--- x\n`],
    ["never closed", `${HEAD}\n\n# 1 목적\n`, ""],
    ["a rule that is not on the first line", "가\n---\nb: 1\n---\n", ""],
    ["too few dashes", "--\na: 1\n--\n", ""],
    ["empty", "", ""],
  ])("%s", (_, source, expected) => {
    expect(readFrontMatterText(source)).toBe(expected);
  });

  it("does not slow down on a long text without an end", () => {
    const long = `---\n${"a: 1\n".repeat(100_000)}${"-".repeat(50_000)}x`;
    const started = performance.now();
    expect(readFrontMatterText(long)).toBe("");
    expect(performance.now() - started).toBeLessThan(500); // 줄마다 한 번 — 수 ms
  });
});
