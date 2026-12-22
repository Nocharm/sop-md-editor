// IPC of the app's local pages (server address · cannot connect): only a frame showing one of those pages is answered, a saved address is tidied first, and a new address forgets the old server's sign-in before the restart. Pure: no electron import.
import { normalizeServerUrl } from "./config";
import { readErrorName } from "./error-name";
import type { AppLang, MessageKey } from "./messages";
import { readSenderFrameUrl, type SenderEvent, type SyncSenderEvent } from "./sender-frame";

/** local-preload.ts writes the same strings — a sandboxed preload cannot import this file (test/local-ipc.test.ts compares the two) */
export const LOCAL_PAGE_CHANNELS = {
  init: "smde:local:init",
  saveServer: "smde:local:save-server",
  retry: "smde:local:retry",
  openSetup: "smde:local:open-setup",
} as const;

const MAX_SERVER_URL_LENGTH = 2048; // characters — longer than any origin; stops a page from handing the parser megabytes

export interface LocalPageInit {
  lang: AppLang;
  messages: Record<MessageKey, string>;
  server: string | null;
}

export interface SaveServerResult {
  ok: boolean;
  reason?: "invalid" | "write-failed";
}

export interface LocalPageDeps {
  isLocalPage(frameUrl: string | undefined): boolean;
  readInit(): LocalPageInit;
  /** Writes the user setting; throws when it cannot */
  saveServer(origin: string): void;
  /** Revokes and clears the stored sign-in (best effort) — it belongs to the server it was made on */
  forgetSignIn(): Promise<void>;
  /** The Chromium switches are read only at start, so a new address needs a new process */
  restart(): void;
  retry(): void;
  openSetup(): void;
}

export interface LocalPageIpc {
  on(channel: string, listener: (event: SyncSenderEvent, ...args: unknown[]) => void): unknown;
  handle(channel: string, listener: (event: SenderEvent, ...args: unknown[]) => unknown): unknown;
}

export function registerLocalPageIpc(ipc: LocalPageIpc, deps: LocalPageDeps): void {
  const isTrusted = (event: SenderEvent) => deps.isLocalPage(readSenderFrameUrl(event));

  ipc.on(LOCAL_PAGE_CHANNELS.init, (event) => {
    event.returnValue = isTrusted(event) ? deps.readInit() : null;
  });

  ipc.handle(LOCAL_PAGE_CHANNELS.saveServer, async (event, value): Promise<SaveServerResult> => {
    if (!isTrusted(event)) throw new Error("untrusted sender");
    const origin = typeof value === "string" && value.length <= MAX_SERVER_URL_LENGTH ? normalizeServerUrl(value) : null;
    if (origin === null) return { ok: false, reason: "invalid" };
    try {
      deps.saveServer(origin);
    } catch (error) {
      console.warn("server address not saved", { error: readErrorName(error) });
      return { ok: false, reason: "write-failed" };
    }
    // Only once the address is saved: the next start serves the new server, whose page must not find the old server's tokens
    if (origin !== deps.readInit().server) {
      try {
        await deps.forgetSignIn();
      } catch (error) {
        // The address is saved, so the app restarts anyway — the next start does not read a store sealed for another origin
        console.warn("old sign-in not forgotten", { error: readErrorName(error) });
      }
    }
    deps.restart();
    return { ok: true };
  });

  ipc.on(LOCAL_PAGE_CHANNELS.retry, (event) => {
    if (isTrusted(event)) deps.retry();
    else console.warn("untrusted sender", { channel: LOCAL_PAGE_CHANNELS.retry });
  });

  ipc.on(LOCAL_PAGE_CHANNELS.openSetup, (event) => {
    if (isTrusted(event)) deps.openSetup();
    else console.warn("untrusted sender", { channel: LOCAL_PAGE_CHANNELS.openSetup });
  });
}
