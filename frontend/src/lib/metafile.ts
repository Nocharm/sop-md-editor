// 브라우저가 서버 대신 PNG로 바꾸는 그림 — emf · wmf는 Web Worker(metafile.worker.ts, emf-converter lite · OffscreenCanvas), gif · bmp는 브라우저가 읽어 canvas로.
// 서버에는 그리개가 없다(계획 D61). 못 바꾸면 이유와 함께 실패를 돌려준다 — 화면이 그 자리에 무엇이 들어갈지 알리고 계속하게 한다. 평문 HTTP에서 막힌 API(crypto · clipboard)는 쓰지 않는다.
// 기한은 부르는 쪽이 signal로 준다(타이머는 use-*.ts에만 둔다). signal이 끊으면 Worker를 terminate()해 도는 일을 죽인다.
import type { ImportImageKind } from "./api-imports";
import type { CoreResult } from "./metafile-core";

export const MAX_CONVERT_PIXELS = 40_000_000; // gif · bmp — 이보다 큰 그림은 canvas가 메모리를 먹는다

export type ConvertFailure = "unsupported" | "timeout" | "limit" | "blank" | "failed" | "aborted";
export type ConvertResult = { png: Blob } | { failure: ConvertFailure };

/** 시험이 바꿔 끼우는 바깥 부품 — 기본은 진짜 Worker와 canvas */
export interface ConvertDeps {
  createWorker: () => Worker | null; // Worker나 OffscreenCanvas가 없는 브라우저면 null
  drawBitmap: (blob: Blob) => Promise<Blob | null>;
}

export function decodeBase64(base64: string): Uint8Array<ArrayBuffer> {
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

function createDefaultWorker(): Worker | null {
  if (typeof Worker === "undefined" || typeof OffscreenCanvas === "undefined") return null;
  return new Worker(new URL("./metafile.worker.ts", import.meta.url), { type: "module" });
}

const DEFAULT_DEPS: ConvertDeps = { createWorker: createDefaultWorker, drawBitmap: drawWithCanvas };

// Worker 하나에 그림 하나 — 끝나거나 끊기면 바로 죽인다
function runInWorker(worker: Worker, bytes: ArrayBuffer, signal: AbortSignal | undefined): Promise<ConvertResult> {
  return new Promise<ConvertResult>((resolve) => {
    function finish(result: ConvertResult) {
      signal?.removeEventListener("abort", handleAbort);
      worker.terminate();
      resolve(result);
    }
    function handleAbort() {
      finish({ failure: "aborted" });
    }
    if (signal?.aborted) return handleAbort();
    signal?.addEventListener("abort", handleAbort);
    worker.onmessage = (event: MessageEvent<CoreResult>) => {
      const data = event.data;
      if ("dataUrl" in data) finish({ png: new Blob([decodeBase64(data.dataUrl.slice(data.dataUrl.indexOf(",") + 1))], { type: "image/png" }) });
      else finish({ failure: data.failure });
    };
    worker.onerror = () => finish({ failure: "failed" });
    worker.onmessageerror = () => finish({ failure: "failed" });
    worker.postMessage({ bytes }, [bytes]);
  });
}

/** 그림 바이트를 PNG로 — 던지지 않는다. 던진 오류는 이름만 남긴다: 그림 내용은 대외비라 로그에 싣지 않는다 */
export async function convertImageToPng(bytes: ArrayBuffer, kind: ImportImageKind, signal?: AbortSignal, deps: ConvertDeps = DEFAULT_DEPS): Promise<ConvertResult> {
  try {
    if (kind === "png") return { png: new Blob([bytes], { type: "image/png" }) };
    if (kind === "emf" || kind === "wmf") {
      const worker = deps.createWorker();
      if (worker === null) return { failure: "unsupported" };
      return await runInWorker(worker, bytes, signal);
    }
    if (kind === "gif" || kind === "bmp") {
      const png = await deps.drawBitmap(new Blob([bytes], { type: kind === "gif" ? "image/gif" : "image/bmp" }));
      return png === null ? { failure: "failed" } : { png };
    }
    return { failure: "unsupported" }; // jpeg는 서버가 그대로 쓴다(needs_png가 아니다)
  } catch (error) {
    console.warn("import: a picture could not be converted", { kind, error: error instanceof Error ? error.name : typeof error });
    return { failure: "failed" };
  }
}
