// 매뉴얼 글과 그림 크기를 디스크에서 읽는다 — 서버 컴포넌트(빌드 때 한 번)와 내용 시험만 쓴다. node:fs라 브라우저 쪽 코드가 들이면 빌드가 깨진다.
import { readFile } from "node:fs/promises";
import { join } from "node:path";

import type { ManualImageSizes } from "./manual";

// next build · next dev · vitest 모두 frontend/에서 돈다. standalone 실행 때는 화면이 빌드 때 이미 그려져 있어 다시 읽지 않는다
const MANUAL_DIR = join(process.cwd(), "public", "manual");
export const MANUAL_IMAGE_DIR = join(MANUAL_DIR, "img");
const IMAGE_SCALE = 2; // scripts/pw-tour.mjs가 두 배로 찍는다(SCALE)

export function readManualSource(): Promise<string> {
  return readFile(join(MANUAL_DIR, "user-manual.md"), "utf8");
}

/** WebP의 화소 크기 — 크롬 canvas가 내는 두 꼴: 색 정보가 붙은 것(VP8X — 크기 - 1을 24비트로)과 그림뿐인 것(VP8) */
export function readWebpSize(bytes: Buffer): { width: number; height: number } {
  const kind = bytes.toString("latin1", 0, 4) === "RIFF" ? bytes.toString("latin1", 8, 16) : "";
  if (kind === "WEBPVP8X") return { width: bytes.readUIntLE(24, 3) + 1, height: bytes.readUIntLE(27, 3) + 1 };
  if (kind === "WEBPVP8 ") return { width: bytes.readUInt16LE(26) & 0x3fff, height: bytes.readUInt16LE(28) & 0x3fff };
  throw new Error("not a WebP file this page can measure");
}

export async function readImageSizes(names: readonly string[]): Promise<ManualImageSizes> {
  const entries = names.map(async (name) => {
    const { width, height } = readWebpSize(await readFile(join(MANUAL_IMAGE_DIR, `${name}.webp`)));
    return [name, { width: Math.round(width / IMAGE_SCALE), height: Math.round(height / IMAGE_SCALE) }] as const;
  });
  return Object.fromEntries(await Promise.all(entries));
}
