// IPC of the window's bridge (window.smdeDesktop.authStore): only a page of the server's own origin is answered, and keys · values are checked for shape and size before the store sees them. Pure: no electron import.
import { isStorableKey, isStorableValue, type AuthStore } from "./auth-store";
import { parseHttpUrl } from "./navigation";
import { readSenderFrameUrl, type SenderEvent } from "./sender-frame";

/** preload.ts writes the same strings — a sandboxed preload cannot import this file (test/ipc.test.ts compares the two) */
export const AUTH_STORE_CHANNELS = {
  get: "smde:auth-store:get",
  set: "smde:auth-store:set",
  remove: "smde:auth-store:remove",
  keys: "smde:auth-store:keys",
} as const;

/** What the bridge reaches of the store — clear and entries stay with main (sign-out) */
export type BridgeStore = Pick<AuthStore, "get" | "set" | "remove" | "getAllKeys">;

export interface AuthStoreIpc {
  handle(channel: string, listener: (event: SenderEvent, ...args: unknown[]) => unknown): unknown;
}

/** A page of the server origin — not Keycloak (it may open in the window, but gets no bridge), not a local file: page */
export function isServerFrame(frameUrl: string | undefined, serverOrigin: string): boolean {
  if (frameUrl === undefined || serverOrigin === "") return false;
  const url = parseHttpUrl(frameUrl);
  return url !== null && url.origin === serverOrigin;
}

export function registerAuthStoreIpc(ipc: AuthStoreIpc, store: BridgeStore, isTrustedSender: (frameUrl: string | undefined) => boolean): void {
  // The preload already exposes the bridge only on the server origin; this is the second check, on the frame that really sent the message
  function ensureTrusted(event: SenderEvent, channel: string): void {
    if (isTrustedSender(readSenderFrameUrl(event))) return;
    console.warn("untrusted sender", { channel }); // not the frame URL: a Keycloak address carries codes
    throw new Error("untrusted sender");
  }

  function ensureKey(key: unknown): string {
    if (!isStorableKey(key)) throw new TypeError("auth store key must be a non-empty string within the size limit");
    return key;
  }

  ipc.handle(AUTH_STORE_CHANNELS.get, (event, key) => {
    ensureTrusted(event, AUTH_STORE_CHANNELS.get);
    return store.get(ensureKey(key));
  });

  ipc.handle(AUTH_STORE_CHANNELS.set, (event, key, value) => {
    ensureTrusted(event, AUTH_STORE_CHANNELS.set);
    const checkedKey = ensureKey(key);
    if (!isStorableValue(value)) throw new TypeError("auth store value must be a string within the size limit");
    return store.set(checkedKey, value);
  });

  ipc.handle(AUTH_STORE_CHANNELS.remove, (event, key) => {
    ensureTrusted(event, AUTH_STORE_CHANNELS.remove);
    return store.remove(ensureKey(key));
  });

  ipc.handle(AUTH_STORE_CHANNELS.keys, (event) => {
    ensureTrusted(event, AUTH_STORE_CHANNELS.keys);
    return store.getAllKeys();
  });
}
