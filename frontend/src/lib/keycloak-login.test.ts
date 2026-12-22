// keycloak-login 단위 시험 — OIDC 설정(콜백 주소 · 평문 HTTP에서 PKCE 끄기 · 윈도우 앱 다리가 있을 때만 사용자 저장소와 오프라인 범위)과 로그인 뒤 돌아갈 경로 거르기.
import { afterEach, describe, expect, it, vi } from "vitest";

import type { AuthModeInfo } from "./auth-mode";
import type { DesktopBridge } from "./desktop-bridge";
import { buildOidcSettings, sanitizeReturnPath } from "./keycloak-login";

const INFO: AuthModeInfo = {
  mode: "keycloak",
  keycloakIssuer: "http://keycloak.test/realms/test-realm",
  keycloakClientId: "sop-md-editor-frontend",
};

function createBridge(): DesktopBridge {
  return {
    version: 1,
    authStore: {
      get: async () => null,
      set: async () => {},
      remove: async () => null,
      getAllKeys: async () => [],
    },
  };
}

afterEach(() => {
  vi.unstubAllGlobals();
  Reflect.deleteProperty(window, "smdeDesktop");
});

describe("buildOidcSettings", () => {
  it("points authority and client at the auth mode and the callback at <origin>/login", () => {
    const settings = buildOidcSettings(INFO, "http://<server-ip>:4787");
    expect(settings.authority).toBe(INFO.keycloakIssuer);
    expect(settings.client_id).toBe("sop-md-editor-frontend");
    expect(settings.redirect_uri).toBe("http://<server-ip>:4787/login");
  });

  it("turns PKCE off when crypto.subtle is missing (plain HTTP)", () => {
    vi.stubGlobal("crypto", {});
    expect(buildOidcSettings(INFO, "http://<server-ip>:4787").disablePKCE).toBe(true);
  });

  it("turns PKCE off when there is no crypto at all", () => {
    vi.stubGlobal("crypto", undefined);
    expect(buildOidcSettings(INFO, "http://<server-ip>:4787").disablePKCE).toBe(true);
  });

  it("keeps PKCE on when crypto.subtle exists (HTTPS, localhost)", () => {
    vi.stubGlobal("crypto", { subtle: {} });
    expect(buildOidcSettings(INFO, "http://localhost:3787").disablePKCE).toBe(false);
  });

  it("keeps the user in the app's store and asks for an offline token when the app bridge is there", () => {
    const bridge = createBridge();
    const settings = buildOidcSettings(INFO, "http://<server-ip>:4787", bridge);
    expect(settings.userStore).toBe(bridge.authStore);
    expect(settings.scope).toBe("openid offline_access");
  });

  it("leaves the store and the scope to the library defaults in a browser", () => {
    for (const settings of [buildOidcSettings(INFO, "http://<server-ip>:4787", null), buildOidcSettings(INFO, "http://<server-ip>:4787")]) {
      expect("userStore" in settings).toBe(false);
      expect("scope" in settings).toBe(false);
    }
  });

  it("reads the bridge from the window by default", () => {
    const bridge = createBridge();
    Reflect.set(window, "smdeDesktop", bridge);
    expect(buildOidcSettings(INFO, "http://<server-ip>:4787").userStore).toBe(bridge.authStore);
  });
});

describe("sanitizeReturnPath", () => {
  const ORIGIN = "http://localhost:3787";

  it("keeps an in-app path with query and hash", () => {
    expect(sanitizeReturnPath("/docs?x=1#h", ORIGIN)).toBe("/docs?x=1#h");
    expect(sanitizeReturnPath("/documents/3?lang=ko#x", ORIGIN)).toBe("/documents/3?lang=ko#x");
  });

  it("falls back to the home page for anything that could leave the app", () => {
    const bad = ["//evil.example", "/\\evil.example", "/\t/evil.example", "/\n/evil.example", "/\x7f/x", "https://evil.example", "javascript:alert(1)", "docs/3", "", null, undefined, 3];
    for (const value of bad) expect(sanitizeReturnPath(value, ORIGIN), JSON.stringify(value)).toBe("/");
  });

  it("keeps an encoded tab as an ordinary same-origin path", () => {
    expect(sanitizeReturnPath("/%09/evil.example", ORIGIN)).toBe("/%09/evil.example");
  });

  it("never returns to the login page itself", () => {
    expect(sanitizeReturnPath("/login", ORIGIN)).toBe("/");
    expect(sanitizeReturnPath("/login?code=abc&state=def", ORIGIN)).toBe("/");
  });
});
