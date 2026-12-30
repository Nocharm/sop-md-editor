// Draws the app icon (the logo in frontend/src/app/icon.svg) with no dependencies: assets/icon.png (512) and assets/icon.ico (16, 32, 48, 256 as PNG entries).
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { deflateSync } from "node:zlib";

export const PNG_SIZE = 512;
export const ICO_SIZES = [16, 32, 48, 256];
const SMALL_SIZE = 48; // up to here an edge is a large part of the drawing, so it gets more samples

const CLEAR = [0, 0, 0, 0];
const CURVE_STEPS = 24; // straight pieces per curve — at 256 px each is about a pixel long

// The browser tab icon is the one drawing of the logo; frontend/src/components/brand.test.tsx holds it against the logo on screen.
const LOGO_FILE = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "frontend", "src", "app", "icon.svg");

/** One closed outline per M…z. Only the absolute commands the logo uses. @param {string} d @returns {number[][][]} */
function parseOutlines(d) {
  const outlines = [];
  let points = [];
  let x = 0;
  let y = 0;
  for (const [, command, rest] of d.matchAll(/([a-zA-Z])([^a-zA-Z]*)/g)) {
    const values = (rest.match(/-?\d*\.?\d+/g) ?? []).map(Number);
    if (command === "M") {
      points = [];
      outlines.push(points);
    }
    if (command === "M" || command === "L") {
      for (let i = 0; i < values.length; i += 2) points.push(([x, y] = [values[i], values[i + 1]]));
    } else if (command === "H") {
      points.push(([x, y] = [values[0], y]));
    } else if (command === "V") {
      points.push(([x, y] = [x, values[0]]));
    } else if (command === "C") {
      for (let i = 0; i < values.length; i += 6) {
        const [x1, y1, x2, y2, x3, y3] = values.slice(i, i + 6);
        for (let step = 1; step <= CURVE_STEPS; step += 1) {
          const t = step / CURVE_STEPS;
          const u = 1 - t;
          points.push([u ** 3 * x + 3 * u * u * t * x1 + 3 * u * t * t * x2 + t ** 3 * x3, u ** 3 * y + 3 * u * u * t * y1 + 3 * u * t * t * y2 + t ** 3 * y3]);
        }
        [x, y] = [x3, y3];
      }
    } else if (command !== "z") {
      throw new Error(`icon.svg uses the path command ${command}, which this script does not draw`);
    }
  }
  return outlines;
}

/** @param {string} svg the drawing, back to front @returns {{ board: number, shapes: Array<{ color: number[], outlines: number[][][] }> }} */
function readLogo(svg) {
  const board = Number(/viewBox="0 0 (\d+) \1"/.exec(svg)?.[1]);
  const shapes = [...svg.matchAll(/<path fill="#([0-9a-f]{6})"[^>]* d="([^"]+)"/g)].map(([, hex, d]) => ({
    color: [...[0, 2, 4].map((at) => parseInt(hex.slice(at, at + 2), 16)), 255],
    outlines: parseOutlines(d),
  }));
  if (!(board > 0) || shapes.length === 0) throw new Error("icon.svg has no square viewBox or no filled paths");
  return { board, shapes };
}

const LOGO = readLogo(readFileSync(LOGO_FILE, "utf8"));

/** Where a level line crosses the outlines, left to right — a point is inside after an odd number of them, so an outline inside another is a hole. @param {number} y @param {number[][][]} outlines */
function findCrossings(y, outlines) {
  const crossings = [];
  for (const points of outlines) {
    points.forEach(([ax, ay], index) => {
      const [bx, by] = points[(index + 1) % points.length];
      if (ay > y !== by > y) crossings.push(((bx - ax) * (y - ay)) / (by - ay) + ax);
    });
  }
  return crossings.sort((a, b) => a - b);
}

/** Colours along one level line of the unit square. @param {number} py @param {number} count samples from left to right @returns {number[][]} */
function readRowColors(py, count) {
  const colors = new Array(count).fill(CLEAR);
  for (const { color, outlines } of LOGO.shapes) {
    const crossings = findCrossings(py * LOGO.board, outlines);
    for (let i = 0; i + 1 < crossings.length; i += 2) {
      const from = Math.ceil((crossings[i] / LOGO.board) * count - 0.5); // sample k sits at (k + 0.5) / count
      const to = Math.ceil((crossings[i + 1] / LOGO.board) * count - 0.5);
      colors.fill(color, Math.max(from, 0), Math.min(to, count));
    }
  }
  return colors;
}

/** @param {number} size @returns {Uint8Array} RGBA, row by row */
export function renderIconRgba(size) {
  const samples = size <= SMALL_SIZE ? 6 : 3; // per axis — smooth edges without a graphics library
  const pixels = new Uint8Array(size * size * 4);
  for (let py = 0; py < size; py += 1) {
    const rows = Array.from({ length: samples }, (_, sy) => readRowColors((py + (sy + 0.5) / samples) / size, size * samples));
    for (let px = 0; px < size; px += 1) {
      const sum = [0, 0, 0, 0];
      for (const row of rows) {
        for (let sx = 0; sx < samples; sx += 1) {
          const [r, g, b, a] = row[px * samples + sx];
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
