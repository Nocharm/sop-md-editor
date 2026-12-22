// Preload of the window (sandboxed: only "electron" can be required): window.smdeDesktop for the server's own pages — nothing for Keycloak, the local pages or any other origin (W8).
import { contextBridge, ipcRenderer } from "electron";

/** ipc.ts AUTH_STORE_CHANNELS, written again — a sandboxed preload cannot load a second file (test/ipc.test.ts compares the two) */
const CHANNELS = {
  get: "smde:auth-store:get",
  set: "smde:auth-store:set",
  remove: "smde:auth-store:remove",
  keys: "smde:auth-store:keys",
} as const;

const SERVER_ORIGIN_ARGUMENT = "--smde-server-origin="; // main passes it in webPreferences.additionalArguments

function readServerOrigin(argv: readonly string[]): string | null {
  const origin = argv.find((argument) => argument.startsWith(SERVER_ORIGIN_ARGUMENT))?.slice(SERVER_ORIGIN_ARGUMENT.length) ?? "";
  return origin === "" || origin === "null" ? null : origin; // "null" is the origin file: pages report
}

// This preload runs on every page the main frame opens, Keycloak's too — so the page origin decides, and main checks the sender again
if (readServerOrigin(process.argv) === location.origin) {
  contextBridge.exposeInMainWorld("smdeDesktop", {
    version: 1,
    // The arguments go as given: main checks their shape and size
    authStore: {
      get: (key: unknown) => ipcRenderer.invoke(CHANNELS.get, key),
      set: (key: unknown, value: unknown) => ipcRenderer.invoke(CHANNELS.set, key, value),
      remove: (key: unknown) => ipcRenderer.invoke(CHANNELS.remove, key),
      getAllKeys: () => ipcRenderer.invoke(CHANNELS.keys),
    },
  });
}
