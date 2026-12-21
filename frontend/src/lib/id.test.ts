// genId 단위 시험 — randomUUID가 없는 평문 HTTP 환경에서도 id가 나온다.
import { webcrypto } from "node:crypto";

import { afterEach, describe, expect, it, vi } from "vitest";

import { genId } from "./id";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("genId", () => {
  it("uses randomUUID when available", () => {
    vi.stubGlobal("crypto", { randomUUID: () => "fixed-uuid", getRandomValues: webcrypto.getRandomValues.bind(webcrypto) });
    expect(genId()).toBe("fixed-uuid");
  });

  it("falls back without randomUUID", () => {
    vi.stubGlobal("crypto", { getRandomValues: webcrypto.getRandomValues.bind(webcrypto) });
    expect(genId()).toMatch(/^[0-9a-f]{32}$/);
  });

  it("does not repeat", () => {
    vi.stubGlobal("crypto", { getRandomValues: webcrypto.getRandomValues.bind(webcrypto) });
    expect(genId()).not.toBe(genId());
  });
});
