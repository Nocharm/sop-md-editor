// 미리보기 흑백 지킴 시험 — preview.css가 문서 전용 회색 토큰만 쓰는지 본다. 미리보기는 흑백 PDF와 같아 보여야 한다(설계 V4 · 6.3).
// 확인하지 않은 AI 초안의 표시(D73)가 블록 종류마다 있고 검토에서 골라도 남는지도 본다 — 빠지면 어느 글을 확인해야 하는지 화면에서 알 수 없다.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

const HOW_TO_FIX = "use the --doc-* tokens: the preview must look like the greyscale PDF — design V4";
// 미리보기 위 편집 도움 표시(임시 아이콘 점선 · 빠진 그림 · 방언 밖 글)는 경고 · 막음 색을 그대로 쓴다 — 설계 6.3. --text-scale은 색이 아니라 글자 크기의 배율이다(S30)
const ALLOWED_OUTSIDE_DOC = new Set(["--warn-ink", "--danger-ink", "--text-scale"]);

const readCss = (name: string) => readFileSync(resolve(import.meta.dirname, name), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
const previewCss = readCss("preview.css");
const tokensCss = readFileSync(resolve(import.meta.dirname, "../styles/tokens.css"), "utf8");

describe("preview.css stays greyscale", () => {
  it("draws the flowchart no larger than the text beside it and in the document font", () => {
    const rule = previewCss.match(/\.md-doc \.md-flow \{([^}]*)\}/)?.[1] ?? "";
    expect(rule, "the figure must not grow past its own size (svg width/height) times the text size, and must follow the document font").toMatch(/max-width:\s*100%/);
    expect(rule).toMatch(/zoom:\s*var\(--text-scale\)/);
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

  it("reads only --doc-* tokens, apart from the warn and danger editing marks and the text size", () => {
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

describe("the text size of the settings (S30)", () => {
  it("scales the text and the step of indentation, from which every other length is an em", () => {
    const rule = previewCss.match(/(?:^|\})\s*\.md-doc \{([^}]*)\}/)?.[1] ?? "";
    expect(rule).toContain("font-size: calc(14px * var(--text-scale));");
    expect(rule).toContain("--doc-indent: calc(19.6px * var(--text-scale));");
    const fixed = [...previewCss.matchAll(/font-size:\s*([^;]+);/g)].map((found) => found[1]).filter((size) => !/^(?:[\d.]+em|inherit|calc\(14px \* var\(--text-scale\)\))$/.test(size));
    expect(fixed, "a fixed font size in the preview does not follow the text size of the settings").toEqual([]);
  });
});

describe("numbers and indentation", () => {
  const readRule = (selector: string) => previewCss.match(new RegExp(`(?:^|\\})\\s*${selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")} \\{([^}]*)\\}`))?.[1] ?? "";

  it("has a step of indentation for every depth the server writes", () => {
    for (const depth of [3, 4, 5, 6]) expect(readRule(`.md-doc > [data-depth="${depth}"]`)).toContain(`--doc-depth: ${depth - 1};`);
    expect(readRule('.md-doc > :is([data-depth="1"], [data-depth="2"])')).toContain("--doc-depth: 1;");
    expect(readRule(".md-doc > :is(.md-clause, h1, h2, h3, h4, h5, h6)[data-depth]")).toContain("(var(--doc-depth) - 1)"); // 제목은 번호가 없어도 제 내용보다 한 걸음 앞
  });

  it("keeps the rules of the depth after every margin they have to beat", () => {
    const depth = previewCss.indexOf(".md-doc > [data-depth] {");
    expect(depth).toBeGreaterThan(previewCss.lastIndexOf("margin: "));
  });

  it("keeps a table as wide as the text it stands in, and its columns as the server shares them", () => {
    const table = readRule(".md-doc .md-table");
    expect(table).toMatch(/(?<![-\w])width: 100%;/);
    expect(table).toContain("table-layout: fixed;"); // 자동 배치면 브라우저가 글에 맞춰 폭을 다시 정한다
    expect(readRule(".md-doc > .md-table[data-depth]")).toContain("width: calc(100% - var(--doc-depth) * var(--doc-indent));"); // 들인 만큼 뺀다 — 오른쪽 끝이 글과 같다
    expect(readRule(".md-doc .md-table th,\n.md-doc .md-table td")).toContain("overflow-wrap: anywhere;");
  });

  it("lays number and text in two columns, so a wrapped line starts under the text", () => {
    for (const selector of [".md-doc .md-clause", ".md-doc .md-steps", ".md-doc .md-steps > li"]) expect(readRule(selector)).toContain("grid-template-columns: max-content minmax(0, 1fr);");
    expect(readRule(".md-doc .md-step")).toContain("display: contents;");
  });
});

describe("the mark of an unconfirmed AI draft", () => {
  const DRAFT_TAGS = ["p", "h1", "h2", "h3", "h4", "h5", "h6", "table", "figure", "pre"]; // backend app/dialect/html.py가 data-ai-draft를 다는 요소

  /** 그 선택자를 쓰는 규칙들의 선언 — 뒤의 것이 이긴다 */
  function readRules(css: string, element: Element): string {
    const rules = [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)].filter(([, selectors]) => !selectors.includes("@") && !selectors.includes("::highlight"));
    return rules.flatMap(([, selectors, body]) => (selectors.split(/,(?![^(]*\))/).some((selector) => element.matches(selector.trim().replace(/::(?:before|after)$/, ""))) ? [body] : [])).join("");
  }

  function buildBlock(tag: string, attributes: Record<string, string>): Element {
    const doc = document.createElement("div");
    doc.className = "md-doc";
    const block = doc.appendChild(document.createElement(tag));
    Object.entries({ "data-block-id": "b-aaaa", "data-ai-draft": "true", ...attributes }).forEach(([name, value]) => block.setAttribute(name, value));
    return block;
  }

  it.each(DRAFT_TAGS)("tags a draft %s with \"AI\"", (tag) => {
    expect(readRules(previewCss, buildBlock(tag, {}))).toContain('content: "Suggested"');
  });

  it("keeps the dashed line of a draft that is picked in a review, beside the line of the pick", () => {
    const rules = readRules(previewCss + readCss("review.css"), buildBlock("p", { "data-review-current": "true" }));
    expect(rules.match(/outline: [^;]+/g)?.at(-1)).toBe("outline: 1px dashed var(--warn-ink)");
    expect(rules).toMatch(/box-shadow: [^;]*var\(--review-mark-line\)/);
  });
});
