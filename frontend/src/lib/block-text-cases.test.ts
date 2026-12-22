// 블록 글이 서버와 같은가 — backend 시험이 만드는 견본(원문 · 미리보기 HTML · 서버가 센 블록 글)을 화면과 같은 길(정화 → DOM → readBlockText)로 읽어 견준다.
// 어긋나면 고른 글을 서버가 못 찾거나(422) 다른 자리에 붙는다. 견본이 없으면 읽다가 실패한다 — 조용히 건너뛰지 않는다. 규칙을 바꿀 때는 두 쪽과 견본을 같은 커밋에서.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { afterEach, describe, expect, it } from "vitest";

import { buildAnchorFromRange, findBlock, findBlockRange, readBlockText } from "./block-text";
import { sanitizePreviewHtml } from "./preview-html";

interface BlockTextCase {
  name: string;
  html: string;
  blocks: { id: string; text: string }[]; // 표지마다 하나 — 같은 표지가 둘이면 먼저 나온 것
}

const CASES_PATH = resolve(import.meta.dirname, "../../../backend/tests/review/block_text_cases.json");
const cases = JSON.parse(readFileSync(CASES_PATH, "utf8")) as BlockTextCase[];

function mount(html: string): HTMLElement {
  const root = document.createElement("div");
  root.innerHTML = sanitizePreviewHtml(html);
  document.body.append(root);
  return root;
}

afterEach(() => {
  document.body.replaceChildren();
});

describe("the server's block texts", () => {
  it("has cases to compare", () => {
    expect(cases.length).toBeGreaterThan(0);
  });

  it.each(cases)("reads the same text — $name", ({ html, blocks }) => {
    const root = mount(html);
    const ids = new Set(Array.from(root.querySelectorAll<HTMLElement>("[data-block-id]"), (block) => block.dataset.blockId ?? ""));
    const read = Array.from(ids, (id) => ({ id, text: readBlockText(findBlock(root, id) as HTMLElement) }));
    expect(read).toEqual(blocks);
  });

  it.each(cases)("anchors any text the server knows at the same place — $name", ({ html, blocks }) => {
    const root = mount(html);
    for (const { id, text } of blocks) {
      if (text.trim() === "") continue; // 그림 · 아이콘뿐인 블록에는 고를 글이 없다
      const range = findBlockRange(root, id, 0, text.length);
      const anchor = range && buildAnchorFromRange(root, range);
      expect(anchor).toMatchObject({ block_id: id, quote: text.trim(), start: text.length - text.trimStart().length });
    }
  });
});
