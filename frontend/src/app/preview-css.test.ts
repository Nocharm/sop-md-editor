// 미리보기 흑백 지킴 시험 — preview.css가 문서 전용 회색 토큰만 쓰는지 본다. 미리보기는 흑백 PDF와 같아 보여야 한다(설계 V4 · 6.3).
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

const HOW_TO_FIX = "use the --doc-* tokens: the preview must look like the greyscale PDF — design V4";
// 미리보기 위 편집 도움 표시(임시 아이콘 점선 · 빠진 그림 · 방언 밖 글)는 경고 · 막음 색을 그대로 쓴다 — 설계 6.3
const ALLOWED_OUTSIDE_DOC = new Set(["--warn-ink", "--danger-ink"]);

const previewCss = readFileSync(resolve(import.meta.dirname, "preview.css"), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
const tokensCss = readFileSync(resolve(import.meta.dirname, "../styles/tokens.css"), "utf8");

describe("preview.css stays greyscale", () => {
  it("draws the flowchart without growing it and in the document font", () => {
    const rule = previewCss.match(/\.md-doc \.md-flow \{([^}]*)\}/)?.[1] ?? "";
    expect(rule, "the figure must not grow past its own size (svg width/height) and must follow the document font").toMatch(/max-width:\s*100%/);
    expect(rule).toMatch(/height:\s*auto/);
    expect(rule).toMatch(/font-family:\s*inherit/);
    expect(rule).not.toMatch(/(?<![-\w])width:/);
  });

  it("does not use the accent colour", () => {
    expect(previewCss.includes("var(--accent"), HOW_TO_FIX).toBe(false);
  });

  it("does not use the source pane font", () => {
    expect(previewCss.includes("var(--font-mono)"), HOW_TO_FIX + " (code uses --font-doc-mono)").toBe(false);
  });

  it("does not use the status colours", () => {
    expect(previewCss.includes("--status-"), HOW_TO_FIX).toBe(false);
  });

  it("reads only --doc-* tokens, apart from the warn and danger editing marks", () => {
    const used = [...previewCss.matchAll(/var\((--[\w-]+)/g)].map((found) => found[1]);
    const outside = used.filter((name) => !name.startsWith("--doc-") && name !== "--font-doc-mono" && !ALLOWED_OUTSIDE_DOC.has(name));
    expect(outside, HOW_TO_FIX).toEqual([]);
  });

  it("defines every --doc-* colour token as a neutral grey", () => {
    const docColours = [...tokensCss.matchAll(/(--doc-[\w-]+)\s*:\s*([^;]+);/g)].map((found) => [found[1], found[2].trim()] as const);
    expect(docColours.length).toBeGreaterThan(0);
    const tinted = docColours.filter(([, value]) => !/^#([0-9a-f]{2})\1\1$/i.test(value));
    expect(tinted, "--doc-* colours must be greys (#rrggbb with r = g = b) — design V4").toEqual([]);
  });
});
