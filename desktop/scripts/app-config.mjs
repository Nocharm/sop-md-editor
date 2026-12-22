// Build config (resources/app-config.json): reads the build environment into { serverUrl, updatePublicKey, updateUrl }. The server address goes through the same normalizer the app uses (dist/config.js — run the build first); a wrong value throws instead of shipping a broken installer.
import { createPublicKey } from "node:crypto";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);

/** @returns {(value: unknown) => string | null} */
function loadNormalizeServerUrl() {
  return require("../dist/config.js").normalizeServerUrl;
}

/**
 * The key arrives as PEM text (a CI variable often has literal \n) or as the path of a PEM file. A private key is refused: it would be
 * accepted by createPublicKey and then ship inside every installer.
 * @param {string} value
 * @param {(path: string) => string} readText
 */
function readPublicKey(value, readText) {
  const text = value.includes("-----BEGIN") ? value.replaceAll("\\n", "\n") : readText(value);
  if (text.includes("PRIVATE KEY")) throw new Error("SMDE_UPDATE_PUBLIC_KEY holds a private key — give the public key");
  let key;
  try {
    key = createPublicKey(text);
  } catch {
    throw new Error("SMDE_UPDATE_PUBLIC_KEY is not a PEM public key");
  }
  if (key.asymmetricKeyType !== "ed25519") throw new Error("SMDE_UPDATE_PUBLIC_KEY must be an Ed25519 key");
  return key.export({ type: "spki", format: "pem" }).toString();
}

/** @param {string} value */
function readFeedUrl(value) {
  let url;
  try {
    url = new URL(value);
  } catch {
    throw new Error("SMDE_UPDATE_URL is not an address");
  }
  if ((url.protocol !== "http:" && url.protocol !== "https:") || url.username !== "" || url.password !== "" || url.search !== "" || url.hash !== "") {
    throw new Error("SMDE_UPDATE_URL must be an http(s) address without user info, query or fragment");
  }
  return url.pathname.endsWith("/") ? url.href : `${url.href}/`;
}

/**
 * @param {Record<string, string | undefined>} env
 * @param {{ readText?: (path: string) => string }} [io]
 * @returns {{ serverUrl: string | null, updatePublicKey: string | null, updateUrl: string | null }}
 */
export function buildAppConfig(env, io = {}) {
  const readText = io.readText ?? ((path) => readFileSync(path, "utf8"));
  const rawServer = env.SMDE_SERVER_URL?.trim() ?? "";
  const serverUrl = rawServer === "" ? null : loadNormalizeServerUrl()(rawServer);
  if (rawServer !== "" && serverUrl === null) throw new Error("SMDE_SERVER_URL must be an http(s) origin such as http://10.0.0.5:8080 (no path)");
  const rawKey = env.SMDE_UPDATE_PUBLIC_KEY?.trim() ?? "";
  const updatePublicKey = rawKey === "" ? null : readPublicKey(rawKey, readText);
  const rawUpdateUrl = env.SMDE_UPDATE_URL?.trim() ?? "";
  // Without its own feed address the installer files sit under the server's /desktop/ (W10)
  const updateUrl = rawUpdateUrl !== "" ? readFeedUrl(rawUpdateUrl) : serverUrl === null ? null : `${serverUrl}/desktop/`;
  return { serverUrl, updatePublicKey, updateUrl };
}
