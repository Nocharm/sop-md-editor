// 넣기 도우미 시험 — 막대 · / 메뉴가 넣을 글과 커서 자리, 목록 항목 들여쓰기, 고른 글 감싸기, 아이콘 고르기 목록.
import { ChangeSet, Text, type ChangeSpec } from "@codemirror/state";
import { describe, expect, it } from "vitest";

import type { IconEntry } from "./api-media";
import {
  buildInsertion,
  filterInsertItems,
  findIconChoices,
  formatIconMarkdown,
  formatImageMarkdown,
  INSERT_ITEMS,
  readInsertContext,
  readListContentIndent,
  type InsertKind,
} from "./insert-model";

function applyChange(text: string, changes: ChangeSpec): string {
  return ChangeSet.of(changes, text.length).apply(Text.of(text.split("\n"))).toString();
}

/** 글과 고른 범위로 넣기 — 줄과 그 위아래 줄은 편집기처럼 readInsertContext로 */
function insert(text: string, kind: InsertKind, from: number, to = from, extra: { level?: number; payload?: string } = {}) {
  const result = buildInsertion(kind, { ...readInsertContext(Text.of(text.split("\n")), { from, to }), ...extra });
  return { text: applyChange(text, result.changes), anchor: result.selection.anchor };
}

describe("readListContentIndent", () => {
  it("reads list content indent", () => {
    expect(readListContentIndent("1. 단계")).toBe(3);
    expect(readListContentIndent("10. x")).toBe(4);
    expect(readListContentIndent("- x")).toBe(2);
    expect(readListContentIndent("x")).toBeNull();
  });

  it("counts the indent of a nested item and of an empty item, and is not fooled by numbers or rules", () => {
    expect(readListContentIndent("   - sub")).toBe(5);
    expect(readListContentIndent("1.")).toBe(3);
    expect(readListContentIndent("-")).toBe(2);
    expect(readListContentIndent("1.5 kg")).toBeNull();
    expect(readListContentIndent("---")).toBeNull();
  });
});

describe("buildInsertion", () => {
  it("puts a why box inside the list item", () => {
    const r = buildInsertion("why", { lineText: "1. 칭량한다", lineFrom: 0, selection: { from: 7, to: 7 } });
    expect(applyChange("1. 칭량한다", r.changes)).toBe("1. 칭량한다\n\n   ::: why\n   \n   :::");
    expect(r.selection.anchor).toBe("1. 칭량한다\n\n   ::: why\n   ".length);
  });

  it("puts a note box under a plain line with the cursor on its middle line", () => {
    expect(insert("Text", "note", 4)).toEqual({ text: "Text\n\n::: note\n\n:::", anchor: "Text\n\n::: note\n".length });
  });

  it("writes on an empty line in place, with a blank line on each side that has text", () => {
    expect(insert("a\n\nb", "heading", 2, 2, { level: 2 })).toEqual({ text: "a\n\n## \n\nb", anchor: 6 });
    expect(insert("\n\nb", "bullet", 1)).toEqual({ text: "\n- \n\nb", anchor: 3 });
    expect(insert("a\n\n\nb", "hr", 2).text).toBe("a\n\n---\n\nb");
  });

  it("keeps the next paragraph out of the block when the cursor line is right above it", () => {
    const text = "## h\npara";
    expect(insert(text, "table", 4, 4, { payload: "| a |\n| --- |" }).text).toBe("## h\n\n| a |\n| --- |\n\npara");
    expect(insert(text, "image", 4, 4, { payload: "![](asset:a-abcdefgh)" }).text).toBe("## h\n\n![](asset:a-abcdefgh)\n\npara");
    expect(insert(text, "numbered", 4)).toEqual({ text: "## h\n\n1. \n\npara", anchor: 9 });
    expect(insert(text, "why", 4)).toEqual({ text: "## h\n\n::: why\n\n:::\n\npara", anchor: 14 });
  });

  it("adds nothing after the block when the next line is already blank", () => {
    expect(insert("x\n\npara", "hr", 1).text).toBe("x\n\n---\n\npara");
  });

  it("goes under a line that has text, after its block marker", () => {
    const text = "Para {#b-abcd}";
    expect(insert(text, "heading", 2, 2, { level: 3 })).toEqual({ text: `${text}\n\n### `, anchor: text.length + 6 });
  });

  it("leaves a blank line before a rule so the paragraph does not turn into a heading", () => {
    expect(insert("Para", "hr", 4).text).toBe("Para\n\n---");
  });

  it("starts numbered and bulleted lists", () => {
    expect(insert("", "numbered", 0)).toEqual({ text: "1. ", anchor: 3 });
    expect(insert("", "bullet", 0)).toEqual({ text: "- ", anchor: 2 });
  });

  it("wraps the selected text in a box and puts the cursor after the box", () => {
    const result = insert("Do it now", "warning", 0, 9);
    expect(result.text).toBe("::: warning\nDo it now\n:::\n");
    expect(result.anchor).toBe("::: warning\nDo it now\n:::".length);
  });

  it("wraps a list item's own text at its indent", () => {
    expect(insert("1. x\n   more", "why", 8, 12).text).toBe("1. x\n   ::: why\n   more\n   :::\n");
  });

  it("puts an icon where the cursor is, in place of the selection", () => {
    expect(insert("a b", "icon", 2, 3, { payload: formatIconMarkdown("goggles") })).toEqual({ text: "a :icon[goggles]", anchor: 16 });
  });

  it("puts a table from the server under the line and a picture inside the list item", () => {
    expect(insert("x", "table", 1, 1, { payload: "| a |\n| --- |" }).text).toBe("x\n\n| a |\n| --- |");
    const picture = formatImageMarkdown("c", "a-abcdefgh");
    expect(insert("1. step", "image", 7, 7, { payload: picture }).text).toBe("1. step\n\n   ![c](asset:a-abcdefgh)");
  });

  it("puts every line of a flowchart from the server inside the list item, and on its own under a plain line", () => {
    const payload = "```mermaid\nflowchart TD\n    n1[\"a\"]\n```";
    expect(insert("10. step\n11. next", "flowchart", 3, 3, { payload }).text).toBe("10. step\n\n    ```mermaid\n    flowchart TD\n        n1[\"a\"]\n    ```\n\n11. next");
    expect(insert("x", "flowchart", 1, 1, { payload }).text).toBe(`x\n\n${payload}`);
  });
});

describe("formatImageMarkdown", () => {
  it("escapes brackets and folds the caption onto one line", () => {
    expect(formatImageMarkdown(" a [b]\nc ", "a-abcdefgh")).toBe("![a \\[b\\] c](asset:a-abcdefgh)");
  });
});

describe("filterInsertItems", () => {
  it("filters by id and by the English or Korean label", () => {
    expect(filterInsertItems(INSERT_ITEMS, "")).toHaveLength(INSERT_ITEMS.length);
    expect(filterInsertItems(INSERT_ITEMS, "h2").map((item) => item.id)).toEqual(["h2"]);
    expect(filterInsertItems(INSERT_ITEMS, "WARN").map((item) => item.id)).toEqual(["warning"]);
    expect(filterInsertItems(INSERT_ITEMS, "표").map((item) => item.id)).toEqual(["table"]);
    expect(filterInsertItems(INSERT_ITEMS, "흐름").map((item) => item.id)).toEqual(["flowchart"]);
    expect(filterInsertItems(INSERT_ITEMS, "zzz")).toEqual([]);
  });
});

describe("findIconChoices", () => {
  const icon = (key: string, status: IconEntry["status"], names: [string, string], mergedInto: string | null = null): IconEntry => ({
    key,
    name_ko: names[0],
    name_en: names[1],
    status,
    merged_into: mergedInto,
    created_by: "writer.one",
  created_by_name: "",
  });
  const icons = [
    icon("gloves", "provisional", ["장갑", "Gloves"]),
    icon("goggles", "official", ["보안경", "Goggles"]),
    icon("old-goggles", "merged", ["옛 보안경", "Old goggles"], "goggles"),
  ];

  it("leaves merged icons out of the list", () => {
    expect(findIconChoices(icons, "").map(({ icon: found, via }) => [found.key, via])).toEqual([
      ["gloves", null],
      ["goggles", null],
    ]);
  });

  it("finds by key and by either name, and leads a merged key to the icon it was merged into", () => {
    expect(findIconChoices(icons, "보안").map(({ icon: found }) => found.key)).toEqual(["goggles"]);
    expect(findIconChoices(icons, "GLO").map(({ icon: found }) => found.key)).toEqual(["gloves"]);
    expect(findIconChoices(icons, "old").map(({ icon: found, via }) => [found.key, via])).toEqual([["goggles", "old-goggles"]]);
  });
});
