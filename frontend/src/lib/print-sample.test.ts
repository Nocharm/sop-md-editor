// 출력물과 원본 Word 맞추기 시험(진짜 문서) — 합성 SOP의 보기용 사본과 그 PDF를 진짜 그리개의 읽기와 pdf.js로 읽어, 글이 있는 문단이 모두 제 글 위에 놓이는지 본다. 작은 경우는 print-match.test.ts.
// 표본은 backend가 만든다(tests/imports/print_sample.py) — 표 스물 남짓, 두 언어가 앞뒤로, 쪽마다 머리말 표와 꼬리말.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import { readOriginalText, type OriginalText } from "./original-text";
import { foldText, matchPrint, measureFit, type PaperBox, type PaperPage, type PaperPlaces } from "./print-match";
import { openPrint, UnreadablePrintError, type PrintDocument } from "./print-render";

const sample = JSON.parse(readFileSync(resolve(import.meta.dirname, "../../../backend/tests/imports/print_sample.json"), "utf8")) as { view: string; pdf: string };
const unpack = (packed: string) => Uint8Array.from(atob(packed), (char) => char.charCodeAt(0));
const openBytes = (bytes: Uint8Array<ArrayBuffer>) => openPrint(new Blob([bytes]));

let print: PrintDocument;
let pages: PaperPage[];
let word: OriginalText;
let places: PaperPlaces;

beforeAll(async () => {
  print = await openBytes(unpack(sample.pdf));
  [pages, word] = await Promise.all([print.readPages(), readOriginalText(new Blob([unpack(sample.view)]))]);
  places = matchPrint(word.paragraphs, pages, word.margins);
}, 30_000);
afterEach(() => vi.restoreAllMocks());

/** 상자에 든 글 — 맞추기와 상관없이 자리만으로 종이에서 다시 읽는다 */
function readInside(boxes: readonly PaperBox[]): string {
  return boxes
    .map((box) =>
      pages[box.page].items
        .filter(({ left, top, width, height }) => left + width / 2 > box.left && left + width / 2 < box.left + box.width && top + height / 2 > box.top && top + height / 2 < box.top + box.height)
        .map(({ text }) => text)
        .join(""),
    )
    .join("");
}

const find = (text: string) => word.paragraphs.filter((paragraph) => paragraph.text.replace(/\s/g, "") === text.replace(/\s/g, "")).map(({ number }) => places.get(number)?.[0].page);

describe("the paper of the synthetic SOP", () => {
  it("opens as six A4 pages, with the header table and the footer known to Word", () => {
    expect(print.pages.map(({ width, height }) => [Math.round(width), Math.round(height)])).toEqual(Array(6).fill([595, 842]));
    expect(word.margins.filter((text) => text !== "")).toEqual(["Standard Operating Procedure", "Page # of 6", "SOP-IMP-0101", "합성 탱크 운전 / Operation of Synthetic Tank", "Ver. 4.0", "SYNTHETIC - CONFIDENTIAL"]);
  });

  it("finds every paragraph that has text, on top of its own words", () => {
    const written = word.paragraphs.filter(({ text }) => foldText(text).text !== "");
    expect(written.length).toBeGreaterThan(150);
    const wrong = written.filter(({ number, text }) => foldText(readInside(places.get(number) ?? [])).text !== foldText(text).text);
    expect(wrong.map(({ text }) => text)).toEqual([]);
    expect(measureFit(places, word.paragraphs)).toBe(1);
  });

  it("keeps the same words of the two languages apart — the numbers are the same in both", () => {
    expect([find("120-PV-0001"), find("USP2")]).toEqual([[1, 4], [0, 0, 3, 3]]);
  });
});

describe("a PDF that cannot be opened", () => {
  it("says so without the name or the words of the file", async () => {
    const cut = unpack(sample.pdf).slice(0, 2_000);
    const error = await openBytes(cut).catch((caught: unknown) => caught);
    expect(error).toBeInstanceOf(UnreadablePrintError);
    expect([(error as UnreadablePrintError).problem, (error as Error).message]).toEqual(["broken", "the PDF could not be opened: broken"]);
  });

  it("tells one that is locked with a password", async () => {
    const locked = "%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[]/Count 0>>endobj\n3 0 obj<</Filter/Standard/V 2/R 3/Length 128/P -44/O<" + "1a".repeat(32) + ">/U<" + "2b".repeat(32) + ">>>endobj\ntrailer<</Root 1 0 R/Encrypt 3 0 R/ID[<00><00>]/Size 4>>\n%%EOF";
    const error = await openBytes(new TextEncoder().encode(locked)).catch((caught: unknown) => caught);
    expect((error as UnreadablePrintError).problem).toBe("locked");
  });
});
