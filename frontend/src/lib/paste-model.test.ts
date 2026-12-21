// 붙여넣기 변환 시험 — Word · 웹 서식 글(text/html)을 방언 마크다운으로: 표 · 표 안 표 · 병합 칸 · 그림 버리기 · 남는 태그.
import { describe, expect, it } from "vitest";

import { convertPastedHtml, placePastedMarkdown } from "./paste-model";

describe("convertPastedHtml", () => {
  it("converts a Word table with merged cells to rows", () => {
    const { markdown } = convertPastedHtml(
      "<table><tr><td>a</td><td>b<br>c</td></tr><tr><td><table><tr><td>x</td><td>y</td></tr></table></td><td>|</td></tr></table>",
    );
    expect(markdown).toBe("| a | b<br>c |\n| --- | --- |\n| x / y | \\| |");
  });

  it("counts dropped images", () => {
    expect(convertPastedHtml('<p>a<img src="data:x"></p>').droppedImages).toBe(1);
  });

  it("keeps the text of a merged cell only in its first cell", () => {
    const { markdown } = convertPastedHtml(
      '<table><tr><td colspan="2">a</td></tr><tr><td rowspan="2">b</td><td>c</td></tr><tr><td>d</td></tr></table>',
    );
    expect(markdown).toBe("| a |  |\n| --- | --- |\n| b | c |\n|  | d |");
  });

  it("puts the rows of a table inside a table on separate lines of the cell", () => {
    const { markdown } = convertPastedHtml(
      "<table><tr><th>h</th></tr><tr><td><table><tr><td>x</td><td>y</td></tr><tr><td>z</td><td>w</td></tr></table></td></tr></table>",
    );
    expect(markdown).toBe("| h |\n| --- |\n| x / y<br>z / w |");
  });

  it("writes ATX headings and lists with one space after the marker, and keeps only the text of other tags", () => {
    const { markdown, droppedImages } = convertPastedHtml(
      '<h2>Scope</h2><ul><li>one</li><li>two</li></ul><ol><li>first</li></ol><p><span style="color:red">red</span> <font>text</font></p>',
    );
    expect(markdown).toBe("## Scope\n\n- one\n- two\n\n1. first\n\nred text");
    expect(droppedImages).toBe(0);
  });

  it("drops style and script text", () => {
    expect(convertPastedHtml("<style>p { color: red }</style><p>a</p><script>run()</script>").markdown).toBe("a");
  });

  it("escapes a cell that would read as a merge mark and never writes an empty piece", () => {
    expect(convertPastedHtml("<table><tr><td>h</td><td></td></tr><tr><td>^^</td><td>x</td></tr></table>").markdown).toBe(
      "| h |  |\n| --- | --- |\n| \\^^ | x |",
    );
  });

  it("indents nested lists under the item text and leaves no spaces on the blank line of a loose item", () => {
    const html = "<ul><li>a<ul><li>b</li></ul></li><li><p>c</p><p>d</p></li></ul>";
    expect(convertPastedHtml(html).markdown).toBe("- a\n  - b\n- c\n\n  d");
  });
});

describe("placePastedMarkdown", () => {
  const TABLE = "| a |\n| --- |";

  it("puts a block on its own lines when the cursor is in the middle of text", () => {
    expect(placePastedMarkdown(TABLE, { before: "text", after: "" })).toEqual({ text: `\n\n${TABLE}`, cursor: TABLE.length + 2 });
    expect(placePastedMarkdown("## Scope", { before: "ab", after: "cd" })).toEqual({ text: "\n\n## Scope\n\n", cursor: 10 });
  });

  it("keeps plain inline text inline", () => {
    expect(placePastedMarkdown("**red** text", { before: "ab", after: "cd", prevLineText: "p", nextLineText: "n" })).toEqual({
      text: "**red** text",
      cursor: 12,
    });
  });

  it("separates only the end that is a block", () => {
    expect(placePastedMarkdown(`p\n\n${TABLE}`, { before: "x", after: "y" }).text).toBe(`p\n\n${TABLE}\n\n`);
    expect(placePastedMarkdown("- one\n\nq", { before: "x", after: "y" }).text).toBe("\n\n- one\n\nq");
  });

  it("adds a blank line toward a neighbouring line that has text when the cursor line is empty", () => {
    expect(placePastedMarkdown("- one", { before: "", after: "", prevLineText: "a", nextLineText: "b" })).toEqual({ text: "\n- one\n", cursor: 6 });
    expect(placePastedMarkdown("- one", { before: "", after: "", prevLineText: "", nextLineText: " " })).toEqual({ text: "- one", cursor: 5 });
  });
});
