// IPC of the app's local pages (server address · cannot connect): only a frame showing one of those pages is answered, and a saved address is tidied first. Pure: no electron import.
import { normalizeServerUrl } from "./config";
import { readErrorName } from "./error-name";
import type { AppLang, MessageKey } from "./messages";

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
  /** The Chromium switches are read only at start, so a new address needs a new process */
  restart(): void;
  retry(): void;
  openSetup(): void;
}

/** What is read of IpcMainEvent · IpcMainInvokeEvent — electron's ipcMain fits these, and so does a fake in the tests */
interface SenderEvent {
  readonly senderFrame: { readonly url: string } | null;
}

interface SyncSenderEvent extends SenderEvent {
  returnValue: unknown;
}

export interface LocalPageIpc {
  on(channel: string, listener: (event: SyncSenderEvent, ...args: unknown[]) => void): unknown;
  handle(channel: string, listener: (event: SenderEvent, ...args: unknown[]) => unknown): unknown;
}

function readFrameUrl(event: SenderEvent): string | undefined {
  return event.senderFrame?.url; // null once the frame navigated away or closed — not trusted
}

export function registerLocalPageIpc(ipc: LocalPageIpc, deps: LocalPageDeps): void {
  const isTrusted = (event: SenderEvent) => deps.isLocalPage(readFrameUrl(event));

  ipc.on(LOCAL_PAGE_CHANNELS.init, (event) => {
    event.returnValue = isTrusted(event) ? deps.readInit() : null;
  });

  ipc.handle(LOCAL_PAGE_CHANNELS.saveServer, (event, value): SaveServerResult => {
    if (!isTrusted(event)) throw new Error("untrusted sender");
    const origin = typeof value === "string" && value.length <= MAX_SERVER_URL_LENGTH ? normalizeServerUrl(value) : null;
    if (origin === null) return { ok: false, reason: "invalid" };
    try {
      deps.saveServer(origin);
    } catch (error) {
      console.warn("server address not saved", { error: readErrorName(error) });
      return { ok: false, reason: "write-failed" };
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
