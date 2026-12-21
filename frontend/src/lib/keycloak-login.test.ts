// keycloak-login 단위 시험 — OIDC 설정(콜백 주소 · 평문 HTTP에서 PKCE 끄기)과 로그인 뒤 돌아갈 경로 거르기.
import { afterEach, describe, expect, it, vi } from "vitest";

import type { AuthModeInfo } from "./auth-mode";
import { buildOidcSettings, sanitizeReturnPath } from "./keycloak-login";

const INFO: AuthModeInfo = {
  mode: "keycloak",
  keycloakIssuer: "http://keycloak.test/realms/test-realm",
  keycloakClientId: "sop-md-editor-frontend",
};

afterEach(() => {
  vi.unstubAllGlobals();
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
});

describe("sanitizeReturnPath", () => {
  it("keeps an in-app path with query and hash", () => {
    expect(sanitizeReturnPath("/documents/3?lang=ko#x")).toBe("/documents/3?lang=ko#x");
  });

  it("falls back to the home page for anything that could leave the app", () => {
    for (const bad of ["//evil.test/x", "/\\evil.test", "https://evil.test/x", "documents/3", "", null, undefined, 3]) {
      expect(sanitizeReturnPath(bad), String(bad)).toBe("/");
    }
  });

  it("never returns to the login page itself", () => {
    expect(sanitizeReturnPath("/login")).toBe("/");
    expect(sanitizeReturnPath("/login?code=abc&state=def")).toBe("/");
  });
});
