// Draws the app icon (the DocuMD logo) with no dependencies: assets/icon.png (512) and assets/icon.ico (16, 32, 48, 256 as PNG entries).
import { mkdirSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { deflateSync } from "node:zlib";

export const PNG_SIZE = 512;
export const ICO_SIZES = [16, 32, 48, 256];
const SMALL_SIZE = 48; // up to here an edge is a large part of the letters, so it gets more samples

const BLACK = [9, 9, 11, 255];
const WHITE = [255, 255, 255, 255];
const GREY = [142, 142, 152, 255];
const CLEAR = [0, 0, 0, 0];

// The logo on a 48-unit board, the same shapes as BRAND_PATHS in frontend/src/components/brand.tsx: a page with a folded corner, and the letters MD.
const BOARD = 48;
const CORNER = 5.3;
const FOLD_X = 33; // the fold runs from (33, 0) to (48, 15)
const FOLD_Y = 15;
const FOLD_CORNER = 3.5;
const LETTER_M = [[5.4, 39], [5.4, 21], [10, 21], [14.4, 28.6], [18.8, 21], [23.4, 21], [23.4, 39], [19.2, 39], [19.2, 28], [15.9, 33.6], [12.9, 33.6], [9.6, 28], [9.6, 39]];

/** @param {number} x @param {number} y @param {number[][]} points */
function isInPolygon(x, y, points) {
  let isInside = false;
  points.forEach(([ax, ay], index) => {
    const [bx, by] = points[(index + 1) % points.length];
    if (ay > y !== by > y && x < ((bx - ax) * (y - ay)) / (by - ay) + ax) isInside = !isInside;
  });
  return isInside;
}

/** A bowl of the D: a bar from `left` to `turn`, then half a circle around (turn, 30). @param {number} x @param {number} y @param {number} left @param {number} turn @param {number} radius */
function isInBowl(x, y, left, turn, radius) {
  return x <= turn ? x >= left && Math.abs(y - 30) <= radius : Math.hypot(x - turn, y - 30) <= radius;
}

/** @param {number} px @param {number} py colour at a point of the unit square */
function colorAt(px, py) {
  const x = px * BOARD;
  const y = py * BOARD;
  const dx = Math.max(Math.abs(x - BOARD / 2) - (BOARD / 2 - CORNER), 0);
  const dy = Math.max(Math.abs(y - BOARD / 2) - (BOARD / 2 - CORNER), 0);
  if (dx * dx + dy * dy > CORNER * CORNER || x - FOLD_X > y) return CLEAR; // outside the page, or cut off by the fold
  if (x >= FOLD_X && y <= FOLD_Y) {
    const isPastCorner = x < FOLD_X + FOLD_CORNER && y > FOLD_Y - FOLD_CORNER && Math.hypot(x - FOLD_X - FOLD_CORNER, y - FOLD_Y + FOLD_CORNER) > FOLD_CORNER;
    return isPastCorner ? BLACK : GREY;
  }
  if (y < 21 || y > 39) return BLACK; // above and below the letters
  const isLetter = isInPolygon(x, y, LETTER_M) || (isInBowl(x, y, 26.4, 32.8, 9) && !isInBowl(x, y, 30.6, 32.6, 5));
  return isLetter ? WHITE : BLACK;
}

/** @param {number} size @returns {Uint8Array} RGBA, row by row */
export function renderIconRgba(size) {
  const samples = size <= SMALL_SIZE ? 6 : 3; // per axis — smooth edges without a graphics library
  const pixels = new Uint8Array(size * size * 4);
  for (let py = 0; py < size; py += 1) {
    for (let px = 0; px < size; px += 1) {
      const sum = [0, 0, 0, 0];
      for (let sy = 0; sy < samples; sy += 1) {
        for (let sx = 0; sx < samples; sx += 1) {
          const [r, g, b, a] = colorAt((px + (sx + 0.5) / samples) / size, (py + (sy + 0.5) / samples) / size);
          sum[0] += r * a; // premultiplied, so a transparent sample does not darken the edge
          sum[1] += g * a;
          sum[2] += b * a;
          sum[3] += a;
        }
      }
      const total = samples * samples;
      const offset = (py * size + px) * 4;
      const alpha = sum[3] / total;
      pixels[offset] = sum[3] === 0 ? 0 : Math.round(sum[0] / sum[3]);
      pixels[offset + 1] = sum[3] === 0 ? 0 : Math.round(sum[1] / sum[3]);
      pixels[offset + 2] = sum[3] === 0 ? 0 : Math.round(sum[2] / sum[3]);
      pixels[offset + 3] = Math.round(alpha);
    }
  }
  return pixels;
}

const CRC_TABLE = Array.from({ length: 256 }, (_, n) => {
  let c = n;
  for (let k = 0; k < 8; k += 1) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
  return c >>> 0;
});

/** @param {Uint8Array} bytes */
function crc32(bytes) {
  let c = 0xffffffff;
  for (const byte of bytes) c = CRC_TABLE[(c ^ byte) & 0xff] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}

/** @param {string} type @param {Uint8Array} data */
function pngChunk(type, data) {
  const body = Buffer.concat([Buffer.from(type, "ascii"), data]);
  const length = Buffer.alloc(4);
  length.writeUInt32BE(data.length);
  const crc = Buffer.alloc(4);
  crc.writeUInt32BE(crc32(body));
  return Buffer.concat([length, body, crc]);
}

/** @param {number} size @param {Uint8Array} rgba @returns {Buffer} */
export function encodePng(size, rgba) {
  const header = Buffer.alloc(13);
  header.writeUInt32BE(size, 0);
  header.writeUInt32BE(size, 4);
  header.set([8, 6, 0, 0, 0], 8); // 8 bit, RGBA, deflate, no filter method variants, no interlace
  const rows = Buffer.alloc(size * (size * 4 + 1));
  for (let y = 0; y < size; y += 1) {
    const row = y * (size * 4 + 1);
    rows[row] = 0; // filter: none
    rows.set(rgba.subarray(y * size * 4, (y + 1) * size * 4), row + 1);
  }
  return Buffer.concat([Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]), pngChunk("IHDR", header), pngChunk("IDAT", deflateSync(rows, { level: 9 })), pngChunk("IEND", Buffer.alloc(0))]);
}

/** @param {Array<{ size: number, png: Buffer }>} images @returns {Buffer} an ICO whose entries are PNGs */
export function buildIco(images) {
  const header = Buffer.alloc(6);
  header.writeUInt16LE(1, 2); // type: icon
  header.writeUInt16LE(images.length, 4);
  const entries = Buffer.alloc(16 * images.length);
  let offset = header.length + entries.length;
  images.forEach(({ size, png }, index) => {
    const at = index * 16;
    entries[at] = size >= 256 ? 0 : size; // 0 means 256
    entries[at + 1] = size >= 256 ? 0 : size;
    entries.writeUInt16LE(1, at + 4); // colour planes
    entries.writeUInt16LE(32, at + 6); // bits per pixel
    entries.writeUInt32LE(png.length, at + 8);
    entries.writeUInt32LE(offset, at + 12);
    offset += png.length;
  });
  return Buffer.concat([header, entries, ...images.map(({ png }) => png)]);
}

/** @param {string} folder */
export function writeIcons(folder) {
  mkdirSync(folder, { recursive: true });
  writeFileSync(join(folder, "icon.png"), encodePng(PNG_SIZE, renderIconRgba(PNG_SIZE)));
  const images = ICO_SIZES.map((size) => ({ size, png: encodePng(size, renderIconRgba(size)) }));
  writeFileSync(join(folder, "icon.ico"), buildIco(images));
}

if (process.argv[1] !== undefined && import.meta.url === pathToFileURL(process.argv[1]).href) {
  writeIcons(join(dirname(fileURLToPath(import.meta.url)), "..", "assets"));
  console.log("assets/icon.png and assets/icon.ico written");
}
