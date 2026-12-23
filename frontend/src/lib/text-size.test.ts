// 글자 크기 시험 — 쓰는 칸의 글자가 모두 설정의 배율을 따르는지 본다. 편집기의 꼴에 px를 그냥 적으면 그 글자만 그대로 남는다(미리보기는 app/preview-css.test.ts가 본다).
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import { scaleText } from "./text-size";

const FLOATING: ReadonlySet<string> = new Set(["cm-slash-menu.ts"]); // 글 위에 뜨는 메뉴 — 문서가 아니라 앱의 부품이라 따르지 않는다

describe("the text size of the writing pane", () => {
  it("multiplies a length by the scale of the settings", () => {
    expect(scaleText("13px")).toBe("calc(13px * var(--text-scale))");
  });

  it("is followed by every text the editor draws", () => {
    const files = readdirSync(import.meta.dirname).filter((name) => /^cm-.*(?<!\.test)\.ts$/.test(name) && !FLOATING.has(name));
    const fixed = files.flatMap((name) => Array.from(readFileSync(join(import.meta.dirname, name), "utf8").matchAll(/fontSize: "[\d.]+(?:px|rem|pt)"/g), ([found]) => `${name} ${found}`));
    expect(files.length).toBeGreaterThan(5);
    expect(fixed, 'write it as scaleText("13px") from ./text-size, or this text stays as it is when the person picks another size').toEqual([]);
  });
});
