// emf · wmf를 PNG data URL로 바꾸는 일 — Web Worker 안에서 돈다(metafile.worker.ts). 라이브러리는 부르는 쪽이 넘겨 시험이 가짜로 끼운다.
// 한 파일이 탭을 멈추지 못하게 메인 스레드에서 돌리지 않는다: 복잡한 선 수만 개 · 큰 점선은 라이브러리의 시간 한도(timeoutMs)도 지키지 못하고 몇 초씩 막는다.

export const MAX_OUTPUT_PIXELS_SIDE = 6000; // 한 변 한도 — 서버 그림 한도(50 MP) 안이다(6000 × 6000 = 36 MP). 라이브러리 기본 8192 한계에 걸려 비율이 깨지는 것도 막는다: 한쪽 변에서 잘리지 않게 두 변 모두 이 값
export const METAFILE_DPI_SCALE = 2; // 쪽에 찍는 그림이라 또렷하게 — 크게 그려 둔다

export type CoreResult = { dataUrl: string } | { failure: "failed" | "limit" | "blank" };

export interface MetafileLibrary {
  convertMetafileToDataUrl: (
    input: ArrayBuffer,
    options?: { dpiScale?: number; timeoutMs?: number; maxWidth?: number; maxHeight?: number },
  ) => Promise<string | null>;
}

const PNG_PREFIX = "data:image/png;base64,";
const LIMIT_WARNING = /record limit reached/i;

/** 모든 화소가 같은가 — 넘기는 조각들은 한 그림의 RGBA를 차례로 자른 것 */
export function isOneColor(chunks: Iterable<Uint8ClampedArray>): boolean {
  let first: number | null = null;
  for (const chunk of chunks) {
    const pixels = new Uint32Array(chunk.buffer, chunk.byteOffset, chunk.byteLength >> 2);
    first ??= pixels.length > 0 ? pixels[0] : null;
    for (const pixel of pixels) if (pixel !== first) return false;
  }
  return true;
}

/** 기록 상한에 걸려 뒤가 빠진 그림과 아무것도 그려지지 않은 그림은 성공이 아니라 실패다 — 라이브러리는 그래도 PNG를 준다(읽지 못하는 기록만 든 파일은 빈 PNG가 나왔다) */
export async function convertMetafile(
  bytes: ArrayBuffer,
  library: MetafileLibrary,
  collectWarnings: (run: () => Promise<string | null>) => Promise<{ url: string | null; warnings: string[] }>,
  isBlank: (dataUrl: string) => Promise<boolean>,
): Promise<CoreResult> {
  const { url, warnings } = await collectWarnings(() =>
    library.convertMetafileToDataUrl(bytes, { dpiScale: METAFILE_DPI_SCALE, timeoutMs: 8000, maxWidth: MAX_OUTPUT_PIXELS_SIDE, maxHeight: MAX_OUTPUT_PIXELS_SIDE }),
  );
  if (warnings.some((warning) => LIMIT_WARNING.test(warning))) return { failure: "limit" };
  if (url === null || !url.startsWith(PNG_PREFIX)) return { failure: "failed" };
  if (await isBlank(url)) return { failure: "blank" };
  return { dataUrl: url };
}
