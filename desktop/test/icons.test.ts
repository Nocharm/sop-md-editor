// icons 시험 — 의존성 없이 만든 PNG · ICO가 꼴대로인지(머리 글자 · 크기 · 칸 수 · 칸마다 PNG), 저장소에 둔 파일도 같은 꼴인지.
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

describe("make-icons", () => {
  it("writes a 512 px PNG and an ICO with 16 · 32 · 48 · 256 PNG entries", () => {
    const folder = mkdtempSync(join(tmpdir(), "smde-icons-"));
    folders.push(folder);
    writeIcons(folder);
    const png = readFileSync(join(folder, "icon.png"));
    expect(readPngSize(png)).toEqual({ width: PNG_SIZE, height: PNG_SIZE });
    checkIco(readFileSync(join(folder, "icon.ico")));
  });

  it("draws the logo: a dark page with a grey fold, white letters and transparent corners", () => {
    const folder = mkdtempSync(join(tmpdir(), "smde-icons-"));
    folders.push(folder);
    writeIcons(folder);
    const png = readFileSync(join(folder, "icon.png"));
    // single IDAT: chunk after IHDR(25 bytes + 8 signature) — length, type, data
    const idatLength = png.readUInt32BE(33);
    const rows = inflateSync(png.subarray(41, 41 + idatLength));
    const at = (x: number, y: number): number[] => {
      const offset = y * (PNG_SIZE * 4 + 1) + 1 + x * 4;
      return [rows[offset] ?? -1, rows[offset + 1] ?? -1, rows[offset + 2] ?? -1, rows[offset + 3] ?? -1];
    };
    const board = (x: number, y: number): number[] => at(Math.round((x * PNG_SIZE) / 48), Math.round((y * PNG_SIZE) / 48)); // the 48-unit board of the logo
    expect(at(0, 0)[3]).toBe(0);
    expect(board(45, 3)[3]).toBe(0); // cut off by the fold
    expect(board(16, 8)).toEqual([9, 9, 11, 255]);
    expect(board(38, 10)).toEqual([142, 142, 152, 255]);
    expect(board(7.5, 30)).toEqual([255, 255, 255, 255]); // M
    expect(board(28.5, 30)).toEqual([255, 255, 255, 255]); // D
    expect(board(33, 30)).toEqual([9, 9, 11, 255]); // inside the D
  });

  it("keeps the committed assets in the same shape", () => {
    const assets = join(__dirname, "..", "assets");
    expect(readPngSize(readFileSync(join(assets, "icon.png")))).toEqual({ width: PNG_SIZE, height: PNG_SIZE });
    checkIco(readFileSync(join(assets, "icon.ico")));
  });
});
