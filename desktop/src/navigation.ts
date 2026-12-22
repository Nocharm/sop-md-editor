// What the window may open or do (W8): in the window, the default browser or blocked; the Keycloak origin from /api/auth/mode; the app's own pages; permissions. Pure: no electron import.
import { isAbsolute, relative, sep } from "node:path";
import { fileURLToPath } from "node:url";

export type NavigationVerdict = "allow" | "external" | "deny";

export interface AllowedOrigins {
  serverOrigin: string;
  authOrigin: string | null;
}

const ALLOWED_PERMISSIONS = new Set(["clipboard-sanitized-write"]); // copy buttons (navigator.clipboard.writeText) — nothing else is granted

function parseUrl(value: string): URL | null {
  try {
    return new URL(value);
  } catch {
    return null;
  }
}

function isHttpUrl(url: URL): boolean {
  return url.protocol === "http:" || url.protocol === "https:";
}

/** An http(s) address, or null for anything else (no scheme, file:, javascript:, …) */
export function parseHttpUrl(value: string): URL | null {
  const parsed = parseUrl(value);
  return parsed !== null && isHttpUrl(parsed) ? parsed : null;
}

/** The address of a frame whose text the page writes itself (<iframe srcdoc>) — the original Word pane, which brings its own sandbox and CSP */
const INLINE_FRAME_URL = "about:srcdoc";

/** One verdict for every way out of the window — will-navigate, will-redirect, window.open, subframes */
export function decideNavigation(url: string, allowed: AllowedOrigins, isMainFrame = true): NavigationVerdict {
  if (!isMainFrame && url === INLINE_FRAME_URL) return "allow";
  const parsed = parseUrl(url);
  if (parsed === null || !isHttpUrl(parsed)) return "deny"; // file: data: javascript: blob: about: mailto: …
  if (parsed.origin === allowed.serverOrigin) return "allow";
  if (allowed.authOrigin !== null && parsed.origin === allowed.authOrigin) return "allow";
  return "external";
}

/** The Keycloak origin from the server's /api/auth/mode body, or null (dev mode, no or a non-http issuer) */
export function readAuthOrigin(body: unknown): string | null {
  if (typeof body !== "object" || body === null || !("mode" in body) || body.mode !== "keycloak") return null;
  if (!("keycloakIssuer" in body) || typeof body.keycloakIssuer !== "string") return null;
  const issuer = parseUrl(body.keycloakIssuer);
  return issuer !== null && isHttpUrl(issuer) ? issuer.origin : null;
}

/** Whether a frame address is one of the app's own pages (a file under pagesDir) — the local pages' IPC trusts only these */
export function isLocalPageUrl(frameUrl: string | undefined, pagesDir: string): boolean {
  if (frameUrl === undefined) return false;
  const url = parseUrl(frameUrl);
  if (url === null || url.protocol !== "file:" || url.host !== "") return false; // file://host/… is a network share, not the app
  let filePath: string;
  try {
    filePath = fileURLToPath(url);
  } catch {
    return false;
  }
  // relative() compares case-insensitively on Windows, where Chromium writes the drive letter in upper case
  const inside = relative(pagesDir, filePath);
  return inside !== "" && inside !== ".." && !inside.startsWith(`..${sep}`) && !isAbsolute(inside);
}

/** Permission requests and checks: only the clipboard write, only from the server */
/** A service worker script fetch (Chromium sends `Service-Worker: script`) — the web app has none; the secure-origin switch would let a plain-HTTP origin register one (W7) */
export function isServiceWorkerScriptRequest(headers: Record<string, string>): boolean {
  return Object.entries(headers).some(([name, value]) => name.toLowerCase() === "service-worker" && value === "script");
}

export function isPermissionAllowed(permission: string, requestingUrl: string, serverOrigin: string | null): boolean {
  if (serverOrigin === null || !ALLOWED_PERMISSIONS.has(permission)) return false;
  const url = parseUrl(requestingUrl);
  return url !== null && isHttpUrl(url) && url.origin === serverOrigin;
}
