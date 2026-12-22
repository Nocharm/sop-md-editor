// Worker 안의 바꾸기 시험 — 한 변 6000으로 비율을 지키고(서버 50 MP 안), 기록 상한에 걸려 뒤가 빠진 그림은 성공이 아니다.
import { describe, expect, it, vi } from "vitest";

import { convertMetafile, isOneColor, MAX_OUTPUT_PIXELS_SIDE, type MetafileLibrary } from "./metafile-core";

const PNG_URL = "data:image/png;base64,AAAA";

function collect(warnings: string[]) {
  return async (run: () => Promise<string | null>) => ({ url: await run(), warnings });
}

const notBlank = async () => false;

describe("convertMetafile", () => {
  it("asks the library for both sides capped at 6000, which keeps the ratio and stays inside the server's 50 MP", async () => {
    const convertMetafileToDataUrl = vi.fn(async () => PNG_URL);
    const library: MetafileLibrary = { convertMetafileToDataUrl };
    expect(await convertMetafile(new ArrayBuffer(4), library, collect([]), notBlank)).toEqual({ dataUrl: PNG_URL });
    const options = (convertMetafileToDataUrl.mock.calls[0] as unknown as [ArrayBuffer, Record<string, number>])[1];
    expect(options.maxWidth).toBe(6000);
    expect(options.maxHeight).toBe(6000);
    expect(MAX_OUTPUT_PIXELS_SIDE ** 2).toBeLessThanOrEqual(50_000_000);
  });

  it("is a failure when the library stopped at its record limit, even though it still gave a PNG", async () => {
    const library: MetafileLibrary = { convertMetafileToDataUrl: async () => PNG_URL };
    const result = await convertMetafile(new ArrayBuffer(4), library, collect(["[emf-converter] EMF record limit reached (200000). Output may be incomplete."]), notBlank);
    expect(result).toEqual({ failure: "limit" });
  });

  it("is a failure when the library gives nothing or something that is not a PNG", async () => {
    expect(await convertMetafile(new ArrayBuffer(4), { convertMetafileToDataUrl: async () => null }, collect([]), notBlank)).toEqual({ failure: "failed" });
    expect(await convertMetafile(new ArrayBuffer(4), { convertMetafileToDataUrl: async () => "data:image/jpeg;base64,AA" }, collect([]), notBlank)).toEqual({ failure: "failed" });
  });

  it("does not mistake the other warnings (clamped canvas, unhandled records) for a failure", async () => {
    const library: MetafileLibrary = { convertMetafileToDataUrl: async () => PNG_URL };
    expect(await convertMetafile(new ArrayBuffer(4), library, collect(["[emf-converter] Unhandled EMR record type: 99"]), notBlank)).toEqual({ dataUrl: PNG_URL });
  });
});

describe("a picture that came out empty", () => {
  it("is a failure: the document would show nothing where Word shows a picture", async () => {
    const library: MetafileLibrary = { convertMetafileToDataUrl: async () => PNG_URL };
    expect(await convertMetafile(new ArrayBuffer(4), library, collect([]), async (url) => url === PNG_URL)).toEqual({ failure: "blank" });
  });

  it("is one whose pixels are all the same, wherever the picture was cut", () => {
    const white = () => new Uint8ClampedArray(16).fill(255);
    const oneDot = white();
    oneDot[13] = 0;
    expect(isOneColor([white(), white()])).toBe(true);
    expect(isOneColor([new Uint8ClampedArray(16), new Uint8ClampedArray(8)])).toBe(true); // 모두 투명
    expect(isOneColor([white(), oneDot])).toBe(false);
    expect(isOneColor([white(), new Uint8ClampedArray(16)])).toBe(false);
  });
});
