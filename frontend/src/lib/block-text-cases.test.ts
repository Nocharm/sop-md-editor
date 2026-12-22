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
  blocks: { id: string; text: string; labels?: string[] }[]; // 표지마다 하나 — 같은 표지가 둘이면 먼저 나온 것. labels는 그린 흐름도의 상자 · 화살표 글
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
    expect(read).toEqual(blocks.map(({ id, text }) => ({ id, text })));
  });

  it.each(cases)("anchors any text the server knows at the same place — $name", ({ html, blocks }) => {
    const root = mount(html);
    for (const { id, text, labels } of blocks) {
      let at = 0;
      for (const part of labels ?? [text]) {
        const start = at + part.length - part.trimStart().length;
        const range = findBlockRange(root, id, at, at + part.length);
        const anchor = range && buildAnchorFromRange(root, range);
        if (part.trim() !== "") expect(anchor).toMatchObject({ block_id: id, quote: part.trim(), start }); // 그림 · 아이콘뿐인 블록, 글 없는 상자에는 고를 글이 없다
        at += part.length + 1; // 상자 글 사이의 줄바꿈
      }
    }
  });

  it("never anchors across two boxes of a flowchart — the server refuses that", () => {
    const { html, blocks } = cases.find(({ name }) => name === "flowchart") as BlockTextCase;
    const [{ id, text, labels = [] }] = blocks;
    const root = mount(html);
    const starts = labels.map((_, index) => labels.slice(0, index).join("\n").length + (index && 1));
    for (let first = 0; first < labels.length; first += 1) {
      const range = findBlockRange(root, id, starts[first] + 1, text.length); // 한 글자 뒤에서 흐름도 끝까지 끌었다
      const anchor = range && buildAnchorFromRange(root, range);
      const rest = labels[first].slice(1);
      expect(anchor).toMatchObject(rest ? { quote: rest, start: starts[first] + 1 } : { quote: labels[first + 1], start: starts[first + 1] });
    }
  });
});
