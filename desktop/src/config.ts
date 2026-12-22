// Server address: tidy a typed address into an origin, pick it (user setting > env in development > build config), and read or write the two files. Pure: no electron import.
import { readFileSync } from "node:fs";

import { writeFileAtomic } from "./atomic-file";
import { readErrorName } from "./error-name";

/** Windows AppUserModelID — electron-builder `appId` must be the same string; never change it after the first release (the installer GUID comes from it) */
export const APP_ID = "com.sop-md-editor.desktop";

export interface AppConfig {
  serverUrl: string | null;
  updatePublicKey: string | null;
  updateUrl: string | null;
}

export interface UserSettings {
  serverUrl?: string;
}

export interface ServerOriginSources {
  settings: UserSettings;
  config: AppConfig;
  env: string | undefined;
  isPackaged: boolean;
}

const EMPTY_CONFIG: AppConfig = { serverUrl: null, updatePublicKey: null, updateUrl: null };
const LOOPBACK_HOSTS = new Set(["localhost", "127.0.0.1", "[::1]"]);

/** A bare http(s) origin (`http://host:port`, no trailing slash) or null — user info, a path, a query or a fragment is refused, not dropped */
export function normalizeServerUrl(value: unknown): string | null {
  if (typeof value !== "string") return null;
  const text = value.trim();
  // The parser would quietly drop an empty "?" or "#" and fold "\\" into "/" — refuse what the person typed instead of guessing
  if (text === "" || /[?#@\\]/.test(text)) return null;
  let url: URL;
  try {
    url = new URL(text);
  } catch {
    return null;
  }
  if (url.protocol !== "http:" && url.protocol !== "https:") return null;
  if (url.username !== "" || url.password !== "" || url.pathname !== "/" || url.search !== "" || url.hash !== "") return null;
  return url.origin;
}

export function resolveServerOrigin({ settings, config, env, isPackaged }: ServerOriginSources): string | null {
  // The env is a development and test hook — a packaged app must not be pointed elsewhere by an inherited variable
  const candidates = [settings.serverUrl, isPackaged ? undefined : env, config.serverUrl];
  for (const candidate of candidates) {
    const origin = normalizeServerUrl(candidate);
    if (origin !== null) return origin;
  }
  return null;
}

/** Plain HTTP to a non-loopback host: Chromium must be told to treat it as a secure context (W7) — loopback already is one */
export function shouldTreatAsSecure(origin: string): boolean {
  let url: URL;
  try {
    url = new URL(origin);
  } catch {
    return false;
  }
  return url.protocol === "http:" && !LOOPBACK_HOSTS.has(url.hostname);
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function readJsonFile(file: string, label: string): unknown {
  let text: string;
  try {
    text = readFileSync(file, "utf8");
  } catch (error) {
    if (!(isRecord(error) && error.code === "ENOENT")) console.warn(`${label} unreadable`, { error: readErrorName(error) });
    return undefined;
  }
  try {
    return JSON.parse(text);
  } catch (error) {
    console.warn(`${label} unreadable`, { error: readErrorName(error) });
    return undefined;
  }
}

function readOptionalString(record: Record<string, unknown>, key: string): string | null | undefined {
  const value = record[key];
  if (value === undefined || value === null) return null;
  return typeof value === "string" ? value : undefined;
}

/** Build config (`resources/app-config.json`, written by the build): a missing, broken or wrongly shaped file gives all null */
export function readAppConfig(file: string): AppConfig {
  const body = readJsonFile(file, "app config");
  if (body === undefined) return { ...EMPTY_CONFIG };
  if (!isRecord(body)) {
    console.warn("app config unreadable", { error: "shape" });
    return { ...EMPTY_CONFIG };
  }
  const serverUrl = readOptionalString(body, "serverUrl");
  const updatePublicKey = readOptionalString(body, "updatePublicKey");
  const updateUrl = readOptionalString(body, "updateUrl");
  if (serverUrl === undefined || updatePublicKey === undefined || updateUrl === undefined) {
    console.warn("app config unreadable", { error: "shape" });
    return { ...EMPTY_CONFIG };
  }
  return { serverUrl, updatePublicKey, updateUrl };
}

/** User settings (`userData/settings.json`): a missing, broken or wrongly shaped file starts empty */
export function readUserSettings(file: string): UserSettings {
  const body = readJsonFile(file, "user settings");
  if (!isRecord(body) || (body.serverUrl !== undefined && typeof body.serverUrl !== "string")) return {};
  return typeof body.serverUrl === "string" ? { serverUrl: body.serverUrl } : {};
}

export function writeUserSettings(file: string, settings: UserSettings): void {
  writeFileAtomic(file, `${JSON.stringify(settings, null, 2)}\n`);
}
