// 확인 목록의 계산 시험 — 꼭 볼 것 먼저, 지금 여는 언어는 화면의 블록(저장 안 된 글까지)으로, 다른 언어는 서버가 준 줄과 상태로, 지워진 블록은 갈 곳이 없다.
import { describe, expect, it } from "vitest";

import type { ReportItem } from "./api-imports";
import type { BlockInfo } from "./api-preview";
import { countChecks, listCheckItems } from "./import-check-model";

const REPORT: ReportItem[] = [
  { code: "toc_dropped", level: "note", lang: null, block_id: null, line: null, text: "", count: 1, block_state: null },
  { code: "text_lost", level: "must", lang: "ko", block_id: "b-aaaa", line: 4, text: "잃은 글", count: 3, block_state: "same" },
  { code: "symbol_unknown", level: "must", lang: "en", block_id: "b-bbbb", line: 6, text: "", count: 1, block_state: "edited" },
  { code: "image_redrawn", level: "must", lang: "en", block_id: "b-cccc", line: null, text: "", count: 1, block_state: "gone" },
];
const BLOCKS: BlockInfo[] = [{ id: "b-aaaa", kind: "paragraph", line_start: 9, line_end: 10 }];

describe("listCheckItems", () => {
  it("puts what must be checked first and keeps the marker of each item no matter where it stands", () => {
    const items = listCheckItems(REPORT, "ko", BLOCKS);
    expect(items.map(({ item }) => item.code)).toEqual(["text_lost", "symbol_unknown", "image_redrawn", "toc_dropped"]);
    expect(items.map(({ id }) => id)).toEqual(["1.text_lost.ko.b-aaaa", "2.symbol_unknown.en.b-bbbb", "3.image_redrawn.en.b-cccc", "0.toc_dropped.-.-"]);
  });

  it("takes the line and the fate of this language from the text on the screen, and of the other one from the server", () => {
    const [here, other, gone, whole] = listCheckItems(REPORT, "ko", BLOCKS);
    expect(here).toMatchObject({ place: { lang: "ko", line: 9 }, state: "same" });
    expect(other).toMatchObject({ place: { lang: "en", line: 6 }, state: "edited" });
    expect(gone).toMatchObject({ place: null, state: "gone" });
    expect(whole).toMatchObject({ place: null, state: null });
  });

  it("says a paragraph is gone as soon as it leaves the text on the screen, saved or not", () => {
    const [here] = listCheckItems(REPORT, "ko", []);
    expect(here).toMatchObject({ place: null, state: "gone" });
  });

  it("uses the server's line until the preview has come", () => {
    const [here] = listCheckItems(REPORT, "ko", null);
    expect(here).toMatchObject({ place: { lang: "ko", line: 4 }, state: "same" });
  });
});

describe("countChecks", () => {
  it("counts what must be checked, and how many of them were seen", () => {
    const items = listCheckItems(REPORT, "ko", BLOCKS);
    expect(countChecks(items, new Set(["1.text_lost.ko.b-aaaa", "0.toc_dropped.-.-"]))).toEqual({ mustTotal: 3, mustSeen: 1, noteCount: 1 });
  });
});
