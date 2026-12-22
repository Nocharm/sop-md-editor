// Worker 안의 바꾸기 시험 — 한 변 6000으로 비율을 지키고(서버 50 MP 안), 기록 상한에 걸려 뒤가 빠진 그림은 성공이 아니다.
import { describe, expect, it, vi } from "vitest";

import { convertMetafile, MAX_OUTPUT_PIXELS_SIDE, type MetafileLibrary } from "./metafile-core";

const PNG_URL = "data:image/png;base64,AAAA";

function collect(warnings: string[]) {
  return async (run: () => Promise<string | null>) => ({ url: await run(), warnings });
}

describe("convertMetafile", () => {
  it("asks the library for both sides capped at 6000, which keeps the ratio and stays inside the server's 50 MP", async () => {
    const convertMetafileToDataUrl = vi.fn(async () => PNG_URL);
    const library: MetafileLibrary = { convertMetafileToDataUrl };
    expect(await convertMetafile(new ArrayBuffer(4), library, collect([]))).toEqual({ dataUrl: PNG_URL });
    const options = (convertMetafileToDataUrl.mock.calls[0] as unknown as [ArrayBuffer, Record<string, number>])[1];
    expect(options.maxWidth).toBe(6000);
    expect(options.maxHeight).toBe(6000);
    expect(MAX_OUTPUT_PIXELS_SIDE ** 2).toBeLessThanOrEqual(50_000_000);
  });

  it("is a failure when the library stopped at its record limit, even though it still gave a PNG", async () => {
    const library: MetafileLibrary = { convertMetafileToDataUrl: async () => PNG_URL };
    const result = await convertMetafile(new ArrayBuffer(4), library, collect(["[emf-converter] EMF record limit reached (200000). Output may be incomplete."]));
    expect(result).toEqual({ failure: "limit" });
  });

  it("is a failure when the library gives nothing or something that is not a PNG", async () => {
    expect(await convertMetafile(new ArrayBuffer(4), { convertMetafileToDataUrl: async () => null }, collect([]))).toEqual({ failure: "failed" });
    expect(await convertMetafile(new ArrayBuffer(4), { convertMetafileToDataUrl: async () => "data:image/jpeg;base64,AA" }, collect([]))).toEqual({ failure: "failed" });
  });

  it("does not mistake the other warnings (clamped canvas, unhandled records) for a failure", async () => {
    const library: MetafileLibrary = { convertMetafileToDataUrl: async () => PNG_URL };
    expect(await convertMetafile(new ArrayBuffer(4), library, collect(["[emf-converter] Unhandled EMR record type: 99"]))).toEqual({ dataUrl: PNG_URL });
  });
});
