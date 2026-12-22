// 브라우저 쪽 그림 바꾸기 시험 — 그리개는 가짜로 끼운다. 못 바꾸면 던지지 않고 null, 로그에 그림 내용이 없다.
import { afterEach, describe, expect, it, vi } from "vitest";

import { convertImageToPng, type ConvertDeps } from "./metafile";

const BYTES = new Uint8Array([1, 2, 3, 4]).buffer;
const PNG_BASE64 = btoa(String.fromCharCode(137, 80, 78, 71)); // PNG 머리 네 바이트

function makeDeps(overrides: Partial<ConvertDeps> = {}): ConvertDeps {
  return {
    loadMetafileLibrary: async () => ({ convertMetafileToDataUrl: async () => `data:image/png;base64,${PNG_BASE64}` }),
    drawBitmap: async () => new Blob(["drawn"], { type: "image/png" }),
    ...overrides,
  };
}

afterEach(() => vi.restoreAllMocks());

describe("convertImageToPng", () => {
  it("turns an EMF or WMF into PNG bytes through the metafile library", async () => {
    const png = await convertImageToPng(BYTES, "emf", makeDeps());
    expect(png?.type).toBe("image/png");
    expect(new Uint8Array(await png!.arrayBuffer())).toEqual(new Uint8Array([137, 80, 78, 71]));
    expect(await convertImageToPng(BYTES, "wmf", makeDeps())).not.toBeNull();
  });

  it("asks the metafile library only when a metafile comes (it is loaded lazily)", async () => {
    const loadMetafileLibrary = vi.fn(makeDeps().loadMetafileLibrary);
    await convertImageToPng(BYTES, "gif", makeDeps({ loadMetafileLibrary }));
    await convertImageToPng(BYTES, "bmp", makeDeps({ loadMetafileLibrary }));
    expect(loadMetafileLibrary).not.toHaveBeenCalled();
    await convertImageToPng(BYTES, "emf", makeDeps({ loadMetafileLibrary }));
    expect(loadMetafileLibrary).toHaveBeenCalledOnce();
  });

  it("draws a GIF or BMP with the browser and returns its PNG", async () => {
    const drawBitmap = vi.fn(async (blob: Blob) => new Blob([blob.type], { type: "image/png" }));
    const png = await convertImageToPng(BYTES, "gif", makeDeps({ drawBitmap }));
    expect(drawBitmap).toHaveBeenCalledOnce();
    expect(await png!.text()).toBe("image/gif");
  });

  it("returns null when the library gives nothing or something that is not a PNG", async () => {
    const none = makeDeps({ loadMetafileLibrary: async () => ({ convertMetafileToDataUrl: async () => null }) });
    expect(await convertImageToPng(BYTES, "emf", none)).toBeNull();
    const jpeg = makeDeps({ loadMetafileLibrary: async () => ({ convertMetafileToDataUrl: async () => "data:image/jpeg;base64,AAAA" }) });
    expect(await convertImageToPng(BYTES, "emf", jpeg)).toBeNull();
  });

  it("returns null instead of throwing, and logs only the kind and the error name", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    const broken = makeDeps({ loadMetafileLibrary: async () => Promise.reject(new TypeError("secret picture text")) });
    expect(await convertImageToPng(BYTES, "emf", broken)).toBeNull();
    expect(JSON.stringify(warn.mock.calls)).not.toContain("secret picture text");
    expect(warn.mock.calls[0][1]).toEqual({ kind: "emf", error: "TypeError" });
  });

  it("returns null when drawing is not possible in this browser", async () => {
    expect(await convertImageToPng(BYTES, "bmp", makeDeps({ drawBitmap: async () => null }))).toBeNull();
  });
});
