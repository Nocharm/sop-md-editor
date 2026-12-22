// 원래 Word의 EMF · WMF 그리기 시험 — 그리개는 가짜다: 하나씩 차례로, 기한과 떠남에 끊기고, 떠났다 오면 남은 것부터, 못 그린 것은 다시 하지 않는다.
import { afterEach, describe, expect, it, vi } from "vitest";

import type { ConvertResult } from "./metafile";
import { DRAW_DEADLINE_MS, drawMetafiles, holdMetafile, isTicket, type Metafiles } from "./original-metafiles";

const EMF = `data:image/x-emf;base64,${btoa("emf!")}`;
const WMF = `data:image/x-wmf;base64,${btoa("wmf")}`;
const png = (text: string): ConvertResult => ({ png: new Blob([text], { type: "image/png" }) });

afterEach(() => vi.restoreAllMocks());

function hold(...urls: string[]): { metafiles: Metafiles; tickets: string[] } {
  const metafiles: Metafiles = new Map();
  return { metafiles, tickets: urls.map((url) => holdMetafile(metafiles, url) ?? "") };
}

describe("holdMetafile", () => {
  it("gives the painter a short ticket for a metafile, and leaves every other address alone", () => {
    const { metafiles, tickets } = hold(EMF, WMF);
    expect(tickets.every(isTicket)).toBe(true);
    expect(new Set(tickets).size).toBe(2);
    expect(Array.from(metafiles.values(), ({ kind }) => kind)).toEqual(["emf", "wmf"]);
    for (const url of ["data:image/png;base64,AA==", "data:application/octet-stream;base64,LQ==", "data:image/x-emf,plain", null]) expect(holdMetafile(metafiles, url)).toBe(url);
    expect(metafiles.size).toBe(2);
  });
});

describe("drawMetafiles", () => {
  it("draws them one after another from their own bytes", async () => {
    const { metafiles, tickets } = hold(EMF, WMF);
    const running: string[] = [];
    let atOnce = 0;
    const convert = vi.fn(async (bytes: ArrayBuffer, kind: string) => {
      running.push(kind);
      atOnce = Math.max(atOnce, running.length);
      const text = new TextDecoder().decode(bytes);
      await Promise.resolve();
      running.pop();
      return png(text);
    });
    const drawn: [string, string][] = [];
    await drawMetafiles(metafiles, { signal: new AbortController().signal, onDrawn: (...item) => drawn.push(item), convert });
    expect(convert.mock.calls.map(([, kind]) => kind)).toEqual(["emf", "wmf"]);
    expect(drawn).toEqual([[tickets[0], `data:image/png;base64,${btoa("emf!")}`], [tickets[1], `data:image/png;base64,${btoa("wmf")}`]]);
    expect([atOnce, metafiles.size]).toEqual([1, 0]);
  });

  it("does not try again what could not be drawn, and goes on with the next", async () => {
    const { metafiles, tickets } = hold(EMF, WMF);
    const convert = vi.fn(async (_bytes: ArrayBuffer, kind: string): Promise<ConvertResult> => (kind === "emf" ? { failure: "blank" } : png("w")));
    const onDrawn = vi.fn();
    const options = { signal: new AbortController().signal, onDrawn, convert };
    await drawMetafiles(metafiles, options);
    await drawMetafiles(metafiles, options);
    expect(convert).toHaveBeenCalledTimes(2);
    expect(onDrawn.mock.calls.map(([ticket]) => ticket)).toEqual([tickets[1]]);
  });

  it("stops when the pane is left, puts nothing in the page, and starts from the same picture later", async () => {
    const { metafiles, tickets } = hold(EMF, WMF);
    const leaving = new AbortController();
    const onDrawn = vi.fn();
    const stopped = drawMetafiles(metafiles, {
      signal: leaving.signal,
      onDrawn,
      convert: (_bytes, _kind, signal) => new Promise((resolve) => signal?.addEventListener("abort", () => resolve({ failure: "aborted" }))),
    });
    leaving.abort();
    await stopped;
    expect([onDrawn.mock.calls.length, metafiles.size]).toEqual([0, 2]);
    await drawMetafiles(metafiles, { signal: new AbortController().signal, onDrawn, convert: async () => png("x") });
    expect(onDrawn.mock.calls.map(([ticket]) => ticket)).toEqual(tickets);
  });

  it("gives up on a picture when its time is over", async () => {
    const late = new AbortController();
    const timeout = vi.spyOn(AbortSignal, "timeout").mockReturnValue(late.signal);
    const { metafiles } = hold(EMF);
    const onDrawn = vi.fn();
    const drawing = drawMetafiles(metafiles, {
      signal: new AbortController().signal,
      onDrawn,
      convert: (_bytes, _kind, signal) => new Promise((resolve) => signal?.addEventListener("abort", () => resolve({ failure: "aborted" }))),
    });
    late.abort();
    await drawing;
    expect(timeout).toHaveBeenCalledWith(DRAW_DEADLINE_MS);
    expect([onDrawn.mock.calls.length, metafiles.size]).toEqual([0, 0]); // 떠난 것이 아니라 오래 걸린 것이다 — 다시 하지 않는다
  });
});
