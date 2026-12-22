// The one place that touches electron-updater: it adapts the real updater to the UpdaterPort that updater.ts judges against. Built only when updates are on.
import { autoUpdater } from "electron-updater";

import type { UpdaterPort } from "./updater";

export function createElectronUpdaterPort(): UpdaterPort {
  autoUpdater.autoDownload = true;
  autoUpdater.autoInstallOnAppQuit = false;
  autoUpdater.logger = null; // its own log lines carry feed addresses
  return {
    setFeedUrl: (url) => autoUpdater.setFeedURL({ provider: "generic", url }),
    setAutoInstallOnQuit: (isEnabled) => {
      autoUpdater.autoInstallOnAppQuit = isEnabled;
    },
    onDownloaded: (listener) => {
      autoUpdater.on("update-downloaded", (event) => listener({ file: event.downloadedFile, files: event.files, path: event.path }));
    },
    onError: (listener) => {
      autoUpdater.on("error", (error) => listener(error));
    },
    check: async () => (await autoUpdater.checkForUpdates())?.isUpdateAvailable === true,
    // Silent, and run the app again afterwards: a per-user NSIS update should look like a restart
    quitAndInstall: () => autoUpdater.quitAndInstall(true, true),
  };
}
