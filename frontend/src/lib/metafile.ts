// 브라우저가 서버 대신 PNG로 바꾸는 그림 — emf · wmf는 emf-converter(lite, 쓸 때 import()로 받는다 — 처음 묶음에 안 들어간다), gif · bmp는 브라우저가 읽어 canvas로.
// 서버에는 그리개가 없다(계획 D61). 못 바꾸면 null — 화면이 그 자리에 무엇이 들어갈지 알리고 계속하게 한다. 평문 HTTP에서 막힌 API(crypto · clipboard)는 쓰지 않는다.
import type { ImportImageKind } from "./api-imports";

export const METAFILE_DPI_SCALE = 2; // 쪽에 찍는 그림이라 또렷하게 — 크게 그려 둔다
export const METAFILE_TIMEOUT_MS = 8000; // 깨진 메타파일이 화면을 붙잡지 않게
export const MAX_CONVERT_PIXELS = 40_000_000; // 이보다 큰 그림은 canvas가 메모리를 먹는다 — 못 바꾼 것으로 둔다

interface MetafileLibrary {
  convertMetafileToDataUrl: (input: ArrayBuffer, options?: { dpiScale?: number; timeoutMs?: number }) => Promise<string | null>;
}

/** 시험이 바꿔 끼우는 바깥 부품 — 기본은 진짜 그리개와 canvas */
export interface ConvertDeps {
  loadMetafileLibrary: () => Promise<MetafileLibrary>;
  drawBitmap: (blob: Blob) => Promise<Blob | null>;
}

const PNG_DATA_URL_PREFIX = "data:image/png;base64,";

function decodeBase64(base64: string): Uint8Array<ArrayBuffer> {
  const binary = atob(base64);
  const bytes = new Uint8Array(binary.length);
  for (let index = 0; index < binary.length; index += 1) bytes[index] = binary.charCodeAt(index);
  return bytes;
}

async function drawWithCanvas(blob: Blob): Promise<Blob | null> {
  if (typeof createImageBitmap !== "function") return null;
  const bitmap = await createImageBitmap(blob);
  try {
    if (bitmap.width <= 0 || bitmap.height <= 0 || bitmap.width * bitmap.height > MAX_CONVERT_PIXELS) return null;
    const canvas = document.createElement("canvas");
    canvas.width = bitmap.width;
    canvas.height = bitmap.height;
    const context = canvas.getContext("2d");
    if (!context) return null;
    context.drawImage(bitmap, 0, 0);
    return await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/png"));
  } finally {
    bitmap.close();
  }
}

const DEFAULT_DEPS: ConvertDeps = {
  loadMetafileLibrary: () => import("emf-converter/lite"),
  drawBitmap: drawWithCanvas,
};

/** 그림 바이트를 PNG로 — 못 바꾸면 null(던지지 않는다). 던진 오류는 이름만 남기고 null로 삼킨다: 그림 내용은 대외비라 로그에 싣지 않는다 */
export async function convertImageToPng(bytes: ArrayBuffer, kind: ImportImageKind, deps: ConvertDeps = DEFAULT_DEPS): Promise<Blob | null> {
  try {
    if (kind === "png") return new Blob([bytes], { type: "image/png" });
    if (kind === "emf" || kind === "wmf") {
      const library = await deps.loadMetafileLibrary();
      const url = await library.convertMetafileToDataUrl(bytes, { dpiScale: METAFILE_DPI_SCALE, timeoutMs: METAFILE_TIMEOUT_MS });
      if (url === null || !url.startsWith(PNG_DATA_URL_PREFIX)) return null;
      return new Blob([decodeBase64(url.slice(PNG_DATA_URL_PREFIX.length))], { type: "image/png" });
    }
    if (kind === "gif" || kind === "bmp") return await deps.drawBitmap(new Blob([bytes], { type: kind === "gif" ? "image/gif" : "image/bmp" }));
    return null; // jpeg는 서버가 그대로 쓴다(needs_png가 아니다)
  } catch (error) {
    console.warn("import: a picture could not be converted", { kind, error: error instanceof Error ? error.name : typeof error });
    return null;
  }
}
