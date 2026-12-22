// navigation 시험 — 창 안 · 기본 브라우저 · 막음 판정, /api/auth/mode에서 Keycloak origin, 로컬 페이지 보낸 쪽, 권한.
import { pathToFileURL } from "node:url";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import { decideNavigation, isLocalPageUrl, isPermissionAllowed, isServiceWorkerScriptRequest, readAuthOrigin } from "../src/navigation";

const allowed = { serverOrigin: "http://10.0.0.5:8080", authOrigin: "http://10.0.0.6:8080" };

describe("decideNavigation", () => {
  it("opens the server and Keycloak in the window", () => {
    expect(decideNavigation("http://10.0.0.5:8080/documents/1", allowed)).toBe("allow");
    expect(decideNavigation("http://10.0.0.5:8080/login?code=a&state=b", allowed)).toBe("allow");
    expect(decideNavigation("http://10.0.0.6:8080/realms/ai-portal/protocol/openid-connect/auth?x", allowed)).toBe("allow");
  });

  it("sends other http(s) pages to the default browser", () => {
    expect(decideNavigation("https://example.com/", allowed)).toBe("external");
    expect(decideNavigation("http://10.0.0.5:9090/", allowed)).toBe("external");
    expect(decideNavigation("https://10.0.0.5:8080/", allowed)).toBe("external");
  });

  it("blocks every other scheme and unreadable addresses", () => {
    for (const url of ["file:///C:/x", "data:text/html,x", "javascript:alert(1)", "blob:http://10.0.0.5:8080/1", "about:blank", "mailto:a@example.com", "not a url", ""]) {
      expect(decideNavigation(url, allowed), url).toBe("deny");
    }
  });

  it("lets a page write a frame of its own, and nothing else in a frame", () => {
    // Chromium commits srcdoc frames without asking (will-frame-navigate comes only before a network request) — if that ever changes, the original Word pane must not go blank
    expect(decideNavigation("about:srcdoc", allowed, false)).toBe("allow");
    expect(decideNavigation("about:srcdoc", allowed)).toBe("deny");
    for (const url of ["about:blank", "about:srcdoc#x", "data:text/html,x", "blob:http://10.0.0.5:8080/1", "javascript:alert(1)"]) expect(decideNavigation(url, allowed, false), url).toBe("deny");
    expect(decideNavigation("https://example.com/", allowed, false)).toBe("external"); // main stops it without opening a browser
  });

  it("opens nothing in the window when there is no Keycloak origin", () => {
    expect(decideNavigation("http://10.0.0.6:8080/realms/ai-portal", { serverOrigin: "http://10.0.0.5:8080", authOrigin: null })).toBe("external");
  });
});

describe("readAuthOrigin", () => {
  it("reads the Keycloak origin from the issuer", () => {
    expect(readAuthOrigin({ mode: "keycloak", keycloakIssuer: "http://10.0.0.6:8080/realms/ai-portal" })).toBe("http://10.0.0.6:8080");
    expect(readAuthOrigin({ mode: "keycloak", keycloakIssuer: "https://sso.example/realms/ai-portal", keycloakClientId: "sop-md-editor-frontend" })).toBe("https://sso.example");
  });

  it("gives null for dev mode, an empty or non-http issuer and other shapes", () => {
    const bodies = [
      { mode: "dev", keycloakIssuer: "" },
      { mode: "dev", keycloakIssuer: "http://10.0.0.6:8080/realms/ai-portal" },
      { mode: "keycloak", keycloakIssuer: "" },
      { mode: "keycloak", keycloakIssuer: "javascript:alert(1)" },
      { mode: "keycloak", keycloakIssuer: 42 },
      { mode: "keycloak" },
      null,
      "keycloak",
      [],
    ];
    for (const body of bodies) expect(readAuthOrigin(body), JSON.stringify(body)).toBeNull();
  });
});

describe("isLocalPageUrl", () => {
  const pagesDir = join("/", "opt", "app", "pages");
  const pageUrl = (name: string) => pathToFileURL(join(pagesDir, name)).href;

  it("accepts the app's own pages", () => {
    expect(isLocalPageUrl(pageUrl("setup.html"), pagesDir)).toBe(true);
    expect(isLocalPageUrl(pageUrl("offline.html") + "?server=x", pagesDir)).toBe(true);
  });

  it("refuses other files, other hosts and the server", () => {
    expect(isLocalPageUrl(pathToFileURL(join("/", "opt", "app", "secret.html")).href, pagesDir)).toBe(false);
    expect(isLocalPageUrl(pathToFileURL(join("/", "opt", "app", "pagesX", "setup.html")).href, pagesDir)).toBe(false);
    expect(isLocalPageUrl("file:///opt/app/pages/../secret.html", pagesDir)).toBe(false);
    expect(isLocalPageUrl("file://other-host/opt/app/pages/setup.html", pagesDir)).toBe(false);
    expect(isLocalPageUrl(pathToFileURL(pagesDir).href, pagesDir)).toBe(false);
    expect(isLocalPageUrl("http://10.0.0.5:8080/pages/setup.html", pagesDir)).toBe(false);
    expect(isLocalPageUrl(undefined, pagesDir)).toBe(false);
    expect(isLocalPageUrl("not a url", pagesDir)).toBe(false);
  });
});

describe("isPermissionAllowed", () => {
  it("allows only clipboard writes from the server", () => {
    expect(isPermissionAllowed("clipboard-sanitized-write", "http://10.0.0.5:8080/documents/1", "http://10.0.0.5:8080")).toBe(true);
    expect(isPermissionAllowed("clipboard-sanitized-write", "http://10.0.0.5:8080/", "http://10.0.0.5:8080")).toBe(true);
  });

  it("refuses other permissions, other origins and the time before a server is set", () => {
    expect(isPermissionAllowed("clipboard-read", "http://10.0.0.5:8080/", "http://10.0.0.5:8080")).toBe(false);
    expect(isPermissionAllowed("notifications", "http://10.0.0.5:8080/", "http://10.0.0.5:8080")).toBe(false);
    expect(isPermissionAllowed("clipboard-sanitized-write", "http://10.0.0.6:8080/realms/ai-portal", "http://10.0.0.5:8080")).toBe(false);
    expect(isPermissionAllowed("clipboard-sanitized-write", "file:///opt/app/pages/setup.html", "http://10.0.0.5:8080")).toBe(false);
    expect(isPermissionAllowed("clipboard-sanitized-write", "not a url", "http://10.0.0.5:8080")).toBe(false);
    expect(isPermissionAllowed("clipboard-sanitized-write", "http://10.0.0.5:8080/", null)).toBe(false);
  });
});

describe("isServiceWorkerScriptRequest", () => {
  // The secure-origin switch lets the plain-HTTP server register service workers; the web app has none, so their scripts are refused (W7)
  it("refuses a service worker script request, whatever the header case", () => {
    expect(isServiceWorkerScriptRequest({ "Service-Worker": "script" })).toBe(true);
    expect(isServiceWorkerScriptRequest({ "service-worker": "script" })).toBe(true);
  });

  it("lets every other request through", () => {
    expect(isServiceWorkerScriptRequest({ Accept: "text/html" })).toBe(false);
    expect(isServiceWorkerScriptRequest({})).toBe(false);
    expect(isServiceWorkerScriptRequest({ "Service-Worker-Navigation-Preload": "true" })).toBe(false);
  });
});
