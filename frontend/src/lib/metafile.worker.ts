// emf · wmf를 PNG로 바꾸는 Web Worker — 화면이 기한이 지나면 terminate()로 끊는다. OffscreenCanvas로 그린다(라이브러리가 document 없이 그것을 쓴다).
// 글자 · 파일 이름은 받지 않는다: 그림 바이트만 오가고, 라이브러리의 경고는 상한 경고인지만 보고 버린다.
import { convertMetafileToDataUrl } from "emf-converter/lite";

import { convertMetafile, type CoreResult, isOneColor } from "./metafile-core";

const STRIP_ROWS = 256; // 화소를 읽는 띠의 높이 — 36 MP를 한 번에 꺼내면 144 MB다

async function collectWarnings(run: () => Promise<string | null>): Promise<{ url: string | null; warnings: string[] }> {
  const warnings: string[] = [];
  const original = console.warn;
  console.warn = (...args: unknown[]) => warnings.push(String(args[0]));
  try {
    return { url: await run(), warnings };
  } finally {
    console.warn = original;
  }
}

async function isBlank(dataUrl: string): Promise<boolean> {
  const bitmap = await createImageBitmap(await (await fetch(dataUrl)).blob());
  try {
    const { width, height } = bitmap;
    const context = new OffscreenCanvas(width, STRIP_ROWS).getContext("2d", { willReadFrequently: true });
    if (!context) return false; // 읽지 못하면 빈 그림이라고 하지 않는다 — 사람이 원래와 견준다
    const canvas = context;
    function* readStrips() {
      for (let top = 0; top < height; top += STRIP_ROWS) {
        const rows = Math.min(STRIP_ROWS, height - top);
        canvas.clearRect(0, 0, width, STRIP_ROWS);
        canvas.drawImage(bitmap, 0, top, width, rows, 0, 0, width, rows);
        yield canvas.getImageData(0, 0, width, rows).data;
      }
    }
    return isOneColor(readStrips());
  } finally {
    bitmap.close();
  }
}

self.onmessage = async (event: MessageEvent<{ bytes: ArrayBuffer }>) => {
  let result: CoreResult;
  try {
    result = await convertMetafile(event.data.bytes, { convertMetafileToDataUrl }, collectWarnings, isBlank);
  } catch {
    result = { failure: "failed" };
  }
  self.postMessage(result);
};
