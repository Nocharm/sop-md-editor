// fetchAuthMode 단위 시험 — 읽은 값 그대로, 실패하면 keycloak(엄격한 쪽)으로.
import { afterEach, describe, expect, it, vi } from "vitest";

import { fetchAuthMode } from "./auth-mode";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("fetchAuthMode", () => {
  it("reads the backend answer", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ mode: "dev", keycloakIssuer: "", keycloakClientId: "c1" }))));
    await expect(fetchAuthMode()).resolves.toEqual({ mode: "dev", keycloakIssuer: "", keycloakClientId: "c1" });
  });

  it("falls back to keycloak on a bad answer or a network failure", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("nope", { status: 500 })));
    expect((await fetchAuthMode()).mode).toBe("keycloak");
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ mode: "open" }))));
    expect((await fetchAuthMode()).mode).toBe("keycloak");
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("down")));
    expect((await fetchAuthMode()).mode).toBe("keycloak");
  });
});
