// Draws the placeholder app icon (a black and white document) with no dependencies: assets/icon.png (512) and assets/icon.ico (16, 32, 48, 256 as PNG entries). Replace once the product has its name.
import { mkdirSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { deflateSync } from "node:zlib";

export const PNG_SIZE = 512;
export const ICO_SIZES = [16, 32, 48, 256];
const SAMPLES = 3; // per axis — smooth edges without a graphics library

const BLACK = [17, 17, 17, 255];
const WHITE = [250, 250, 250, 255];
const CLEAR = [0, 0, 0, 0];

/** @param {number} x @param {number} y colour at a point of the unit square */
function colorAt(x, y) {
  const radius = 0.18;
  const dx = Math.max(Math.abs(x - 0.5) - (0.5 - radius), 0);
  const dy = Math.max(Math.abs(y - 0.5) - (0.5 - radius), 0);
  if (dx * dx + dy * dy > radius * radius) return CLEAR; // outside the rounded square
  const inPage = x >= 0.25 && x <= 0.75 && y >= 0.14 && y <= 0.86;
  const foldSize = 0.16;
  const inCutCorner = x > 0.75 - foldSize && y < 0.14 + foldSize && x - (0.75 - foldSize) > y - 0.14; // the folded top-right corner
  if (!inPage || inCutCorner) return BLACK;
  const isTextLine = [0.42, 0.54, 0.66].some((line) => Math.abs(y - line) <= 0.02) && x >= 0.33 && x <= 0.67;
  return isTextLine ? BLACK : WHITE;
}

/** @param {number} size @returns {Uint8Array} RGBA, row by row */
export function renderIconRgba(size) {
  const pixels = new Uint8Array(size * size * 4);
  for (let py = 0; py < size; py += 1) {
    for (let px = 0; px < size; px += 1) {
      const sum = [0, 0, 0, 0];
      for (let sy = 0; sy < SAMPLES; sy += 1) {
        for (let sx = 0; sx < SAMPLES; sx += 1) {
          const [r, g, b, a] = colorAt((px + (sx + 0.5) / SAMPLES) / size, (py + (sy + 0.5) / SAMPLES) / size);
          sum[0] += r * a; // premultiplied, so a transparent sample does not darken the edge
          sum[1] += g * a;
          sum[2] += b * a;
          sum[3] += a;
        }
      }
      const total = SAMPLES * SAMPLES;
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
