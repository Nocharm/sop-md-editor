// 매뉴얼 글(public/manual/user-manual.md)이 화면과 어긋나지 않는지 — 굵은 글씨는 한국어 화면의 라벨 그대로, 링크와 화면이 여는 절은 있는 절, 읽지 못하는 꼴 없음, 바깥 주소 없음. 라벨을 바꾸고 매뉴얼을 두면 여기서 걸린다.
import { readdirSync } from "node:fs";

import { describe, expect, it } from "vitest";

import { MESSAGES } from "./i18n-messages";
import { listImageNames, parseManual, SCREEN_SECTION_IDS, type ManualBlock } from "./manual";
import { MANUAL_IMAGE_DIR, readImageSizes, readManualSource } from "./manual-files";

const source = await readManualSource();
const sections = parseManual(source);
const ids = sections.map(({ id }) => id);

function listTexts(block: ManualBlock): string[] {
  if (block.kind === "list") return block.items;
  if (block.kind === "table") return [...block.head, ...block.rows.flat()];
  if (block.kind === "image") return [block.alt];
  return [block.text];
}

describe("user manual", () => {
  it("names every section once, under a group", () => {
    expect(sections).toHaveLength(source.match(/^## /gm)?.length ?? 0);
    expect(ids.filter((id, index) => ids.indexOf(id) !== index)).toEqual([]);
    expect(sections.filter(({ group, blocks }) => group === "" || blocks.length === 0)).toEqual([]);
  });

  it("writes every button and field in bold exactly as the Korean screen shows it", () => {
    const labels = new Set(Object.values(MESSAGES.ko));
    const bold = Array.from(source.matchAll(/\*\*([^*\n]+)\*\*/g), ([, label]) => label);
    expect(bold.length).toBeGreaterThan(0);
    expect([...new Set(bold.filter((label) => !labels.has(label)))]).toEqual([]);
  });

  it("has the section each screen opens and each link points to", () => {
    const linked = Array.from(source.matchAll(/(?<!!\[[^\]]*)\]\(([^)]*)\)/g), ([, href]) => href);
    expect([...SCREEN_SECTION_IDS.map((id) => `#${id}`), ...linked].filter((href) => !ids.includes(href.slice(1)) || !href.startsWith("#"))).toEqual([]);
  });

  it("has every picture it shows and no picture it does not", async () => {
    const names = listImageNames(sections);
    expect(readdirSync(MANUAL_IMAGE_DIR).sort()).toEqual(names.map((name) => `${name}.webp`).sort());
    const sizes = Object.values(await readImageSizes(names));
    expect(sizes.filter(({ width, height }) => width < 100 || width > 1360 || height < 100 || height > 900)).toEqual([]);
  });

  it("leaves no syntax the screen would show as plain characters", () => {
    for (const { id, blocks } of sections) {
      for (const text of blocks.flatMap(listTexts)) {
        const shown = text.replace(/\*\*[^*]+\*\*/g, "").replace(/\[[^\]]+\]\(#[a-z0-9-]+\)/g, "");
        expect(shown, id).not.toMatch(/\*\*|`|\]\(|\{#|^\||^#{1,6} [^하]|^\d+\. |^[-*] |<[a-z]/);
      }
      for (const block of blocks) if (block.kind === "table") expect(block.rows.every((row) => row.length === block.head.length), id).toBe(true);
    }
  });

  it("carries no address, long dash, or word the screens avoid", () => {
    expect(source).not.toMatch(/https?:|\b\d{1,3}(?:\.\d{1,3}){3}\b(?!\.?\d*입니다)|—|(?<![A-Z])AI(?![A-Z])|초안/);
  });
});
