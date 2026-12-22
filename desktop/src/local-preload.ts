// Preload of the app's local pages (server address · cannot connect): exposes window.smdeLocal on file: pages only. Sandboxed — it can require electron and nothing else, so the channel strings are written here again (test/local-ipc.test.ts compares them with local-ipc.ts).
import { contextBridge, ipcRenderer } from "electron";

const CHANNELS = {
  init: "smde:local:init",
  saveServer: "smde:local:save-server",
  retry: "smde:local:retry",
  openSetup: "smde:local:open-setup",
} as const;

interface LocalPageInit {
  lang: string;
  messages: Record<string, string>;
  server: string | null;
}

function isLocalPageInit(value: unknown): value is LocalPageInit {
  return (
    typeof value === "object" &&
    value !== null &&
    "lang" in value &&
    typeof value.lang === "string" &&
    "messages" in value &&
    typeof value.messages === "object" &&
    value.messages !== null &&
    "server" in value &&
    (value.server === null || typeof value.server === "string")
  );
}

// The server and Keycloak pages run in this window too — they never see smdeLocal (the main process checks the frame again)
if (location.protocol === "file:") {
  // Synchronous so the page script finds its language and text on first run; main answers null to anything but its own pages
  const init: unknown = ipcRenderer.sendSync(CHANNELS.init);
  if (isLocalPageInit(init)) {
    contextBridge.exposeInMainWorld("smdeLocal", {
      lang: init.lang,
      messages: init.messages,
      server: init.server,
      saveServer: (url: string): Promise<unknown> => ipcRenderer.invoke(CHANNELS.saveServer, String(url)),
      retry: (): void => ipcRenderer.send(CHANNELS.retry),
      openSetup: (): void => ipcRenderer.send(CHANNELS.openSetup),
    });
  }
}
