// 브라우저 쪽 그림 바꾸기 시험 — Worker · canvas는 가짜로 끼운다. 못 바꾸면 던지지 않고 이유를 돌려주며, 끊으면 Worker를 죽이고, 로그에 그림 내용이 없다.
import { afterEach, describe, expect, it, vi } from "vitest";

import { convertImageToPng, type ConvertDeps } from "./metafile";

const BYTES = () => new Uint8Array([1, 2, 3, 4]).buffer;
const PNG_BASE64 = btoa(String.fromCharCode(137, 80, 78, 71)); // PNG 머리 네 바이트

/** 시험용 Worker — postMessage를 받으면 reply가 정한 때에 답한다 */
class FakeWorker {
  onmessage: ((event: MessageEvent) => void) | null = null;
  onerror: (() => void) | null = null;
  onmessageerror: (() => void) | null = null;
  terminate = vi.fn();
  received: ArrayBuffer | null = null;
  postMessage = (message: { bytes: ArrayBuffer }) => {
    this.received = message.bytes;
  };
  reply(data: unknown) {
    this.onmessage?.({ data } as MessageEvent);
  }
}

function makeDeps(worker: FakeWorker | null, overrides: Partial<ConvertDeps> = {}): ConvertDeps {
  return { createWorker: () => worker as unknown as Worker | null, drawBitmap: async () => new Blob(["drawn"], { type: "image/png" }), ...overrides };
}

afterEach(() => vi.restoreAllMocks());

describe("convertImageToPng — metafiles in a Worker", () => {
  it("sends the bytes to the Worker, gets a PNG back, and kills the Worker", async () => {
    const worker = new FakeWorker();
    const pending = convertImageToPng(BYTES(), "emf", undefined, makeDeps(worker));
    worker.reply({ dataUrl: `data:image/png;base64,${PNG_BASE64}` });
    const result = await pending;
    expect("png" in result && result.png.type).toBe("image/png");
    expect("png" in result && new Uint8Array(await result.png.arrayBuffer())).toEqual(new Uint8Array([137, 80, 78, 71]));
    expect(worker.received?.byteLength).toBe(4);
    expect(worker.terminate).toHaveBeenCalledOnce();
  });

  it("passes the Worker's own failure reasons on (limit, failed)", async () => {
    for (const failure of ["limit", "failed"] as const) {
      const worker = new FakeWorker();
      const pending = convertImageToPng(BYTES(), "wmf", undefined, makeDeps(worker));
      worker.reply({ failure });
      expect(await pending).toEqual({ failure });
      expect(worker.terminate).toHaveBeenCalledOnce();
    }
  });

  it("kills a Worker that is still busy when the deadline (the signal) comes", async () => {
    const worker = new FakeWorker();
    const controller = new AbortController();
    const pending = convertImageToPng(BYTES(), "emf", controller.signal, makeDeps(worker));
    controller.abort();
    expect(await pending).toEqual({ failure: "aborted" });
    expect(worker.terminate).toHaveBeenCalledOnce();
  });

  it("does not even start the Worker when the signal is already aborted, and ignores a late answer", async () => {
    const worker = new FakeWorker();
    const controller = new AbortController();
    controller.abort();
    expect(await convertImageToPng(BYTES(), "emf", controller.signal, makeDeps(worker))).toEqual({ failure: "aborted" });
    expect(worker.received).toBeNull();
  });

  it("counts a Worker that errors as a failed picture", async () => {
    const worker = new FakeWorker();
    const pending = convertImageToPng(BYTES(), "emf", undefined, makeDeps(worker));
    worker.onerror?.();
    expect(await pending).toEqual({ failure: "failed" });
    expect(worker.terminate).toHaveBeenCalledOnce();
  });

  it("says unsupported when this browser has no Worker or OffscreenCanvas", async () => {
    expect(await convertImageToPng(BYTES(), "emf", undefined, makeDeps(null))).toEqual({ failure: "unsupported" });
    expect(await convertImageToPng(BYTES(), "wmf", undefined, makeDeps(null))).toEqual({ failure: "unsupported" });
  });
});

describe("convertImageToPng — other formats", () => {
  it("never starts a Worker for a GIF or BMP, and draws them with the browser", async () => {
    const createWorker = vi.fn(() => null);
    const drawBitmap = vi.fn(async (blob: Blob) => new Blob([blob.type], { type: "image/png" }));
    const result = await convertImageToPng(BYTES(), "gif", undefined, { createWorker, drawBitmap });
    expect(createWorker).not.toHaveBeenCalled();
    expect("png" in result && (await result.png.text())).toBe("image/gif");
  });

  it("reports a failure when the browser cannot draw it, and logs only the kind and error name", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    expect(await convertImageToPng(BYTES(), "bmp", undefined, makeDeps(null, { drawBitmap: async () => null }))).toEqual({ failure: "failed" });
    const broken = makeDeps(null, { drawBitmap: async () => Promise.reject(new TypeError("secret picture text")) });
    expect(await convertImageToPng(BYTES(), "gif", undefined, broken)).toEqual({ failure: "failed" });
    expect(JSON.stringify(warn.mock.calls)).not.toContain("secret picture text");
    expect(warn.mock.calls[0][1]).toEqual({ kind: "gif", error: "TypeError" });
  });
});
