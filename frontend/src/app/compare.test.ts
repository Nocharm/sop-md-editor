// 비교 화면의 흐름도 표시 CSS 시험 — 세 표시가 색만으로 갈리지 않고, 색은 화면 토큰이며, preview.css(흑백 PDF와 같은 모양)에는 들어가지 않는다.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

const strip = (css: string) => css.replace(/\/\*[\s\S]*?\*\//g, "");
const compareCss = strip(readFileSync(resolve(import.meta.dirname, "compare.css"), "utf8"));
const previewCss = strip(readFileSync(resolve(import.meta.dirname, "preview.css"), "utf8"));
const swatch = (kind: string) => compareCss.match(new RegExp(`\\.md-flow-box\\.md-flow-${kind} > :first-child[^{]*\\{([^}]*)\\}`))?.[1] ?? "";

describe("compare.css flowchart marks", () => {
  it("styles every mark kind the server sends, on boxes, lines, heads and the legend swatch", () => {
    for (const kind of ["added", "removed", "changed"]) {
      for (const target of [`.md-doc .md-flow-box.md-flow-${kind} > :first-child`, `.md-doc .md-flow-line.md-flow-${kind}`, `.md-doc .md-flow-head.md-flow-${kind}`, `.compare-flow-swatch[data-kind="${kind}"]`]) {
        expect(compareCss, `${target} is missing`).toContain(target);
      }
    }
  });

  it("does not tell the marks apart by colour alone", () => {
    const [added, removed, changed] = ["added", "removed", "changed"].map(swatch);
    expect(added).toMatch(/stroke-width:\s*2\.4/);
    expect(added).not.toMatch(/dasharray/);
    expect(removed).toMatch(/stroke-dasharray:\s*4 3/);
    expect(changed).toMatch(/stroke-width:\s*2\.4/);
    expect(changed).toMatch(/stroke-dasharray:\s*6 2 1 2/);
    expect(new Set([added, removed, changed].map((rule) => rule.replace(/stroke:[^;]*;/, ""))).size).toBe(3);
  });

  it("takes its colours from the screen's added and removed tokens", () => {
    expect(swatch("added")).toContain("var(--status-published-ink)");
    expect(swatch("removed")).toContain("var(--danger-ink)");
    expect(swatch("changed")).toContain("var(--warn-ink)");
  });

  it("fills the arrowhead with the mark colour but never fills the line or the box shape", () => {
    for (const [kind, token] of [["added", "status-published-ink"], ["removed", "danger-ink"], ["changed", "warn-ink"]]) {
      expect(compareCss).toMatch(new RegExp(`\\.md-flow-head\\.md-flow-${kind} \\{\\s*fill: var\\(--${token}\\);`));
    }
    expect(swatch("added") + swatch("removed") + swatch("changed")).not.toMatch(/(?<![-\w])fill:/);
  });

  it("stays out of preview.css, which keeps the greyscale PDF look", () => {
    expect(previewCss.includes("md-flow-added") || previewCss.includes("md-flow-removed") || previewCss.includes("md-flow-changed")).toBe(false);
  });
});
