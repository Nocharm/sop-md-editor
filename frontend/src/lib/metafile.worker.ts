// emf · wmf를 PNG로 바꾸는 Web Worker — 화면이 기한이 지나면 terminate()로 끊는다. OffscreenCanvas로 그린다(라이브러리가 document 없이 그것을 쓴다).
// 글자 · 파일 이름은 받지 않는다: 그림 바이트만 오가고, 라이브러리의 경고는 상한 경고인지만 보고 버린다.
import { convertMetafileToDataUrl } from "emf-converter/lite";

import { convertMetafile, type CoreResult } from "./metafile-core";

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

self.onmessage = async (event: MessageEvent<{ bytes: ArrayBuffer }>) => {
  let result: CoreResult;
  try {
    result = await convertMetafile(event.data.bytes, { convertMetafileToDataUrl }, collectWarnings);
  } catch {
    result = { failure: "failed" };
  }
  self.postMessage(result);
};
