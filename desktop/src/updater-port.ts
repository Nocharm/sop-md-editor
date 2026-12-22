// The one place that touches electron-updater: it adapts the real updater to the UpdaterPort that updater.ts judges against. Built only when updates are on.
import { autoUpdater } from "electron-updater";

import type { UpdaterPort } from "./updater";

export function createElectronUpdaterPort(): UpdaterPort {
  autoUpdater.autoDownload = true;
  // Never on, and the port has no switch for it: electron-updater would install on quit whatever file it holds by then — the app installs only through quitAndInstall, right after hashing the file again (W10)
  autoUpdater.autoInstallOnAppQuit = false;
  autoUpdater.logger = null; // its own log lines carry feed addresses
  return {
    setFeedUrl: (url) => autoUpdater.setFeedURL({ provider: "generic", url }),
    onAvailable: (listener) => {
      autoUpdater.on("update-available", () => listener());
    },
    onDownloaded: (listener) => {
      autoUpdater.on("update-downloaded", (event) => listener({ file: event.downloadedFile, version: event.version, files: event.files, path: event.path }));
    },
    onError: (listener) => {
      autoUpdater.on("error", (error) => listener(error));
    },
    check: async () => (await autoUpdater.checkForUpdates())?.isUpdateAvailable === true,
    // Silent; the app starts again only for Restart to update — an install on quit must not bring back the window the person just closed
    quitAndInstall: (runAfter) => autoUpdater.quitAndInstall(true, runAfter),
  };
}
