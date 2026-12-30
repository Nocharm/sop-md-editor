// icons 시험 — 의존성 없이 만든 PNG · ICO가 꼴대로인지(머리 글자 · 크기 · 칸 수 · 칸마다 PNG), 저장소에 둔 파일이 지금 로고(frontend/src/app/icon.svg)로 그린 것인지.
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { inflateSync } from "node:zlib";

import { afterEach, describe, expect, it } from "vitest";

import { ICO_SIZES, PNG_SIZE, writeIcons } from "../scripts/make-icons.mjs";

const PNG_SIGNATURE = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);
const folders: string[] = [];

afterEach(() => {
  for (const folder of folders.splice(0)) rmSync(folder, { recursive: true, force: true });
});

function readPngSize(png: Buffer): { width: number; height: number } {
  expect(png.subarray(0, 8).equals(PNG_SIGNATURE)).toBe(true);
  expect(png.subarray(12, 16).toString("ascii")).toBe("IHDR");
  return { width: png.readUInt32BE(16), height: png.readUInt32BE(20) };
}

function checkIco(ico: Buffer): void {
  expect(ico.readUInt16LE(0)).toBe(0);
  expect(ico.readUInt16LE(2)).toBe(1);
  expect(ico.readUInt16LE(4)).toBe(ICO_SIZES.length);
  ICO_SIZES.forEach((size, index) => {
    const entry = 6 + index * 16;
    expect(ico[entry]).toBe(size >= 256 ? 0 : size);
    const length = ico.readUInt32LE(entry + 8);
    const offset = ico.readUInt32LE(entry + 12);
    const png = ico.subarray(offset, offset + length);
    expect(offset + length).toBeLessThanOrEqual(ico.length);
    expect(readPngSize(png)).toEqual({ width: size, height: size });
  });
}

function drawIcon(): Buffer {
  const folder = mkdtempSync(join(tmpdir(), "smde-icons-"));
  folders.push(folder);
  writeIcons(folder);
  return readFileSync(join(folder, "icon.png"));
}

/** Pixel rows of a PNG made by make-icons — the bytes of the file differ between zlib versions, these do not. */
function readRows(png: Buffer): Buffer {
  const idatLength = png.readUInt32BE(33); // single IDAT, after the signature (8) and IHDR (25): length, type, data
  return inflateSync(png.subarray(41, 41 + idatLength));
}

function readPixels(png: Buffer): (x: number, y: number) => number[] {
  const rows = readRows(png);
  return (x, y) => [...rows.subarray(y * (PNG_SIZE * 4 + 1) + 1 + x * 4).subarray(0, 4)];
}

describe("make-icons", () => {
  it("writes a 512 px PNG and an ICO with 16 · 32 · 48 · 256 PNG entries", () => {
    const folder = mkdtempSync(join(tmpdir(), "smde-icons-"));
    folders.push(folder);
    writeIcons(folder);
    const png = readFileSync(join(folder, "icon.png"));
    expect(readPngSize(png)).toEqual({ width: PNG_SIZE, height: PNG_SIZE });
    checkIco(readFileSync(join(folder, "icon.ico")));
  });

  it("draws the logo: a dark board with rounded corners, a white book and a pen", () => {
    const at = readPixels(drawIcon());
    const board = (x: number, y: number): number[] => at(Math.round((x * PNG_SIZE) / 48), Math.round((y * PNG_SIZE) / 48)); // the 48-unit board of the logo
    expect(at(0, 0)[3]).toBe(0);
    expect(board(24, 3)).toEqual([9, 9, 11, 255]);
    expect(board(10, 30)).toEqual([255, 255, 255, 255]); // left page
    expect(board(30, 18)).toEqual([255, 255, 255, 255]); // right page
    expect(board(23.3, 25)).toEqual([9, 9, 11, 255]); // between the pages
    expect(board(37.7, 18)).toEqual([165, 161, 255, 255]); // pen
    expect(board(37.7, 36)).toEqual([9, 9, 11, 255]); // slit of the nib: a hole, not a second fill
  });

  it("keeps the committed assets in step with the drawing", () => {
    const assets = join(__dirname, "..", "assets");
    const committed = readFileSync(join(assets, "icon.png"));
    expect(readPngSize(committed)).toEqual({ width: PNG_SIZE, height: PNG_SIZE });
    expect(readRows(committed).equals(readRows(drawIcon()))).toBe(true); // else: npm run icons
    checkIco(readFileSync(join(assets, "icon.ico")));
  });
});
