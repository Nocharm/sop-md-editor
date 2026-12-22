// Main process: one window that opens the company server — single instance, the plain-HTTP secure-context switch, navigation and permission guards (W8), menu and right-click edit menu, the local pages, the window state, the sign-in store behind the bridge (W5, bound to the server origin), sign-out (W13) and the signed self-update (W10). Verdicts live in the pure modules; this file only wires them.
import { mkdirSync } from "node:fs";
import { readFile, rm } from "node:fs/promises";
import { join } from "node:path";

import { app, BrowserWindow, dialog, ipcMain, Menu, net, safeStorage, screen, session, shell, type ContextMenuParams, type MenuItemConstructorOptions, type MessageBoxOptions, type WebContents } from "electron";

import { createSafeStorageEncryptor, openAuthStore, type AuthStore } from "./auth-store";
import { APP_ID, readAppConfig, type AppConfig, readUserSettings, resolveServerOrigin, shouldTreatAsSecure, writeUserSettings } from "./config";
import { buildContextMenuTemplate } from "./context-menu";
import { readErrorName } from "./error-name";
import { isServerFrame, registerAuthStoreIpc, type BridgeStore } from "./ipc";
import { registerLocalPageIpc } from "./local-ipc";
import { formatMessage, MESSAGES, pickLang, type AppLang, type MessageKey } from "./messages";
import { decideNavigation, isLocalPageUrl, isPermissionAllowed, isServiceWorkerScriptRequest, readAuthOrigin, type AllowedOrigins } from "./navigation";
import { forgetStoredSignIn, runSignOut, type FetchLike } from "./sign-out";
import { buildUnloadPrompt, shouldLeavePage } from "./unload-prompt";
import { startUpdater, type CheckOutcome, type UpdaterHandle } from "./updater";
import { createElectronUpdaterPort } from "./updater-port";
import { fitWindowState, MIN_WINDOW_SIZE, readWindowState, writeWindowState } from "./window-state";

const AUTH_MODE_TIMEOUT_MS = 5000; // ms — a server that has not answered /api/auth/mode by then is shown as unreachable
const ERR_ABORTED = -3; // Chromium net error: the load was replaced or cancelled (a newer load, a blocked redirect) — not a failure to show
const NO_ORIGIN = ""; // before a server is set: matches no http(s) origin, so nothing opens in the window
const LOCAL_PRELOAD_ID = "smde-local-pages";
const SERVER_ORIGIN_ARGUMENT = "--smde-server-origin="; // read by preload.ts — the bridge appears only on this origin

type LocalPage = "setup" | "offline";

interface AppState {
  serverOrigin: string | null;
  authOrigin: string | null;
  lang: AppLang;
  window: BrowserWindow | null;
  shown: "server" | LocalPage;
  /** Bumped by every load the app starts — a slow /api/auth/mode answer must not replace a page opened after it was asked */
  loadId: number;
  authStore: AuthStore | null;
  /** From the sign-out click until the server page is open again (from a saved new address until the relaunch): writes from the old page are dropped */
  isSigningOut: boolean;
  /** Sign-out is waiting for the page to let go (it may ask about unsaved edits) */
  isLeavingForSignOut: boolean;
  /** null when this build does not update itself (no key, not packaged, not Windows) */
  updater: UpdaterHandle | null;
  isUpdateReady: boolean;
  config: AppConfig;
}

const state: AppState = { serverOrigin: null, authOrigin: null, lang: "en", window: null, shown: "setup", loadId: 0, authStore: null, isSigningOut: false, isLeavingForSignOut: false, updater: null, isUpdateReady: false, config: { serverUrl: null, updatePublicKey: null, updateUrl: null } };

function t(key: MessageKey, vars?: Record<string, string>): string {
  return formatMessage(state.lang, key, vars);
}

function getSettingsPath(): string {
  return join(app.getPath("userData"), "settings.json");
}

function getWindowStatePath(): string {
  return join(app.getPath("userData"), "window-state.json");
}

function getAuthStorePath(): string {
  return join(app.getPath("userData"), "auth-store.bin");
}

function getAppConfigPath(): string {
  // The build writes desktop/build/app-config.json and the installer copies it to resources/ (extraResources)
  return app.isPackaged ? join(process.resourcesPath, "app-config.json") : join(app.getAppPath(), "build", "app-config.json");
}

function getPagesDir(): string {
  return join(app.getAppPath(), "pages");
}

function getAllowedOrigins(): AllowedOrigins {
  return { serverOrigin: state.serverOrigin ?? NO_ORIGIN, authOrigin: state.authOrigin };
}

function applyTestHooks(): void {
  if (app.isPackaged) return; // an installed app ignores these variables
  const userData = process.env.SMDE_DESKTOP_USER_DATA;
  if (!userData) return;
  mkdirSync(userData, { recursive: true }); // setPath throws for a folder that does not exist
  app.setPath("userData", userData);
  app.setPath("sessionData", userData); // cookies and caches too — a test run must not share the person's Keycloak session
}

function openInBrowser(url: string): void {
  shell.openExternal(url).catch((error: unknown) => {
    console.warn("default browser did not open", { error: readErrorName(error) });
  });
}

function guardNavigation(event: { preventDefault(): void }, url: string, isMainFrame: boolean): void {
  const verdict = decideNavigation(url, getAllowedOrigins(), isMainFrame);
  if (verdict === "allow") return;
  event.preventDefault();
  // Only a top-level navigation is something the person asked for; a frame going elsewhere is just stopped
  if (verdict === "external" && isMainFrame) openInBrowser(url);
}

/** Every web contents (the window, dev tools) gets the same verdict on every way out */
function guardWebContents(contents: WebContents): void {
  contents.on("will-attach-webview", (event) => {
    event.preventDefault(); // the web app has no <webview>; one would be a second page without these guards
  });
  contents.setWindowOpenHandler(({ url }) => {
    if (decideNavigation(url, getAllowedOrigins()) === "external") openInBrowser(url);
    return { action: "deny" }; // one window only — an allowed address is not opened in a second one either
  });
  contents.on("will-navigate", (event) => guardNavigation(event, event.url, true));
  contents.on("will-frame-navigate", (event) => {
    if (!event.isMainFrame) guardNavigation(event, event.url, false); // the main frame is will-navigate's
  });
  contents.on("will-redirect", (event) => guardNavigation(event, event.url, event.isMainFrame));
}

async function showLocalPage(page: LocalPage): Promise<void> {
  const win = state.window;
  if (win === null) return;
  state.loadId += 1;
  try {
    await win.loadFile(join(getPagesDir(), `${page}.html`));
    state.shown = page; // only once it is there: a page with unsaved edits may have kept the window (the person stayed)
  } catch (error) {
    console.error("local page did not load", { page, error: readErrorName(error) });
  }
}

type AuthModeResult = { isReachable: true; authOrigin: string | null } | { isReachable: false };

async function fetchAuthOrigin(origin: string): Promise<AuthModeResult> {
  try {
    const response = await net.fetch(`${origin}/api/auth/mode`, { signal: AbortSignal.timeout(AUTH_MODE_TIMEOUT_MS), cache: "no-store", redirect: "error" });
    if (!response.ok) {
      console.warn("auth mode unavailable", { status: response.status });
      return { isReachable: false };
    }
    return { isReachable: true, authOrigin: readAuthOrigin(await response.json()) };
  } catch (error) {
    console.warn("auth mode unavailable", { error: readErrorName(error) });
    return { isReachable: false };
  }
}

/** The Keycloak origin first (it decides what may open in the window), then the server's home page */
async function openServer(): Promise<void> {
  const win = state.window;
  const origin = state.serverOrigin;
  if (win === null) return;
  if (origin === null) {
    await showLocalPage("setup");
    return;
  }
  const loadId = ++state.loadId;
  const mode = await fetchAuthOrigin(origin);
  if (loadId !== state.loadId) return; // the address page or another try was opened meanwhile
  if (!mode.isReachable) {
    await showLocalPage("offline");
    return;
  }
  state.authOrigin = mode.authOrigin;
  state.shown = "server";
  try {
    await win.loadURL(`${origin}/`);
  } catch (error) {
    console.warn("server page did not load", { error: readErrorName(error) }); // did-fail-load shows the offline page
  }
}

/** Lets the page go first — with unsaved edits it asks (will-prevent-unload) — false when the person stays */
async function leaveCurrentPage(): Promise<boolean> {
  const win = state.window;
  if (win === null || win.isDestroyed()) return true;
  state.loadId += 1; // a slow /api/auth/mode answer must not reopen the server over this
  try {
    await win.webContents.loadURL("about:blank");
    return true;
  } catch (error) {
    console.info("page kept", { error: readErrorName(error) }); // Electron fails the load when the unload was refused
    return false;
  }
}

function reloadWindow(): void {
  const win = state.window;
  if (win === null) return;
  if (state.shown === "offline") void openServer();
  else win.webContents.reload();
}

/** Modal to the window when there is one */
async function showMessageBox(options: MessageBoxOptions): Promise<void> {
  const win = state.window;
  await (win === null ? dialog.showMessageBox(options) : dialog.showMessageBox(win, options));
}

async function showAbout(): Promise<void> {
  const detail = t("about.detail", { version: app.getVersion(), server: state.serverOrigin ?? t("about.no-server") });
  const isMemoryOnly = state.authStore !== null && !state.authStore.persistent;
  const options: MessageBoxOptions = {
    type: "info",
    title: t("menu.about"),
    message: t("app.name"),
    detail: isMemoryOnly ? `${detail}\n\n${t("about.memory-only")}` : detail,
    buttons: [t("about.ok")],
  };
  await showMessageBox(options);
}

function buildMenu(): Menu {
  // macOS is for development only: its first menu is the app menu, and copy · paste shortcuts need an Edit menu there
  const macMenus: MenuItemConstructorOptions[] = process.platform === "darwin" ? [{ role: "appMenu" }, { role: "editMenu", label: t("menu.edit") }] : [];
  const devTools: MenuItemConstructorOptions[] = app.isPackaged ? [] : [{ role: "toggleDevTools", label: t("menu.dev-tools") }];
  return Menu.buildFromTemplate([
    ...macMenus,
    {
      label: t("menu.file"),
      submenu: [
        { id: "server-address", label: t("menu.server-address"), click: () => void showLocalPage("setup") },
        { id: "sign-out", label: t("menu.sign-out"), click: () => void signOut() },
        { type: "separator" },
        { role: "quit", label: t("menu.quit") },
      ],
    },
    {
      label: t("menu.view"),
      submenu: [
        { id: "reload", label: t("menu.reload"), accelerator: "CmdOrCtrl+R", click: reloadWindow },
        { type: "separator" },
        { role: "zoomIn", label: t("menu.zoom-in") },
        { role: "zoomOut", label: t("menu.zoom-out") },
        { role: "resetZoom", label: t("menu.zoom-reset") },
        { type: "separator" },
        { role: "togglefullscreen", label: t("menu.full-screen") },
        ...devTools,
      ],
    },
    {
      label: t("menu.help"),
      submenu: [
        // Without a key (or outside a packaged Windows app) there is no updater, so there is nothing to check or restart for
        { id: "check-updates", label: t("menu.check-updates"), visible: state.updater !== null, click: () => void checkForUpdates() },
        { id: "restart-to-update", label: t("menu.restart-to-update"), visible: state.isUpdateReady, click: () => void restartToUpdate() },
        { type: "separator" },
        { id: "about", label: t("menu.about"), click: () => void showAbout() },
      ],
    },
  ]);
}

const UPDATE_OUTCOME_MESSAGES: Record<CheckOutcome, MessageKey> = {
  "up-to-date": "update.up-to-date",
  available: "update.available",
  ready: "update.ready",
  failed: "update.failed",
};

async function restartToUpdate(): Promise<void> {
  const updater = state.updater;
  if (updater === null) return;
  const isInstalling = await updater.quitAndInstall();
  // The page was let go but no installer started (the file changed after its check): bring the server back
  if (!isInstalling && state.window !== null && state.window.webContents.getURL() === "about:blank") await openServer();
}

async function checkForUpdates(): Promise<void> {
  if (state.updater === null) return;
  const outcome = await state.updater.checkNow();
  await showMessageBox({ type: outcome === "failed" ? "warning" : "info", title: t("menu.check-updates"), message: t(UPDATE_OUTCOME_MESSAGES[outcome]), buttons: [t("about.ok")] });
}

function startSelfUpdate(config: AppConfig): void {
  state.updater = startUpdater({
    isPackaged: app.isPackaged,
    platform: process.platform,
    currentVersion: app.getVersion(),
    settings: { updatePublicKey: config.updatePublicKey, updateUrl: config.updateUrl },
    createPort: createElectronUpdaterPort,
    // The signed manifest is a few hundred bytes next to the installer — no cache, no redirect, and the app's own network stack
    fetchFn: (url, init) => net.fetch(url, init),
    readFile: (file) => readFile(file),
    removeFile: (file) => rm(file, { force: true }),
    onReadyChange: (isReady) => {
      state.isUpdateReady = isReady;
      Menu.setApplicationMenu(buildMenu()); // the restart item shows only while an update is ready
    },
    quitApp: () => app.quit(),
    leavePage: leaveCurrentPage,
    log: { info: (message, fields) => console.info(message, fields ?? {}), warn: (message, fields) => console.warn(message, fields ?? {}) },
  });
}

/** Keycloak is reached the way the window reaches it — the app's own network stack and its proxy settings */
const fetchWithNet: FetchLike = (url, init) => net.fetch(url, init);

/** W13: revoke the offline tokens, forget the stored sign-in and the Keycloak cookies, then open the server again (its login card) — and say so when this PC may still keep the sign-in */
async function signOut(): Promise<void> {
  const store = state.authStore;
  if (store === null || state.isSigningOut || state.isLeavingForSignOut) return;
  // The page answers first: with unsaved edits the person may stay, and then nothing is revoked or cleared.
  // Its own flag, not isSigningOut: that one drops the page's sign-in writes, and the person may stay
  state.isLeavingForSignOut = true; // a second click meanwhile must not start a second sign-out
  let isLeft = false;
  try {
    isLeft = await leaveCurrentPage();
  } finally {
    state.isLeavingForSignOut = false;
  }
  if (!isLeft) return;
  state.isSigningOut = true;
  let isComplete = false;
  try {
    const result = await runSignOut({
      store,
      fetchFn: fetchWithNet,
      authOrigin: state.authOrigin,
      serverOrigin: state.serverOrigin,
      clearStorageData: (options) => session.defaultSession.clearStorageData(options),
      clearCache: () => session.defaultSession.clearCache(),
    });
    isComplete = result.isComplete;
    console.info("signed out", { revocation: result.revocation, isComplete });
  } catch (error) {
    console.error("sign-out incomplete", { error: readErrorName(error) }); // runSignOut does not throw — this keeps the reopen and the warning below
  }
  try {
    await openServer();
  } finally {
    state.isSigningOut = false;
  }
  if (!isComplete) await showMessageBox({ type: "warning", title: t("menu.sign-out"), message: t("sign-out.incomplete"), buttons: [t("about.ok")] });
}

/** A new server address: the stored sign-in is the old server's — revoked and cleared on sign-out's path before the relaunch */
async function forgetOldServerSignIn(): Promise<void> {
  const store = state.authStore;
  if (store === null) return;
  state.isSigningOut = true; // until the relaunch — a late write must not put the old user back
  const result = await forgetStoredSignIn(store, fetchWithNet);
  console.info("sign-in of the previous server forgotten", { revocation: result.revocation, isCleared: result.isCleared });
}

function saveWindowState(win: BrowserWindow): void {
  try {
    writeWindowState(getWindowStatePath(), { bounds: win.getNormalBounds(), isMaximized: win.isMaximized() });
  } catch (error) {
    console.warn("window state not saved", { error: readErrorName(error) });
  }
}

function restartApp(): void {
  // After the IPC reply has gone; exit skips the windows' close events, so the window state is saved first
  setImmediate(() => {
    if (state.window !== null) saveWindowState(state.window);
    app.relaunch();
    app.exit(0);
  });
}

function createWindow(): BrowserWindow {
  const saved = fitWindowState(
    readWindowState(getWindowStatePath()),
    screen.getAllDisplays().map((display) => display.workArea),
  );
  const win = new BrowserWindow({
    ...saved.bounds,
    minWidth: MIN_WINDOW_SIZE.width,
    minHeight: MIN_WINDOW_SIZE.height,
    title: t("app.name"),
    // Written out although they are the defaults — the window shows a remote page, so these must not drift
    webPreferences: {
      contextIsolation: true,
      sandbox: true,
      nodeIntegration: false,
      webSecurity: true,
      spellcheck: false,
      preload: join(__dirname, "preload.js"),
      // The server origin is fixed for the life of the process (a new address restarts the app)
      additionalArguments: state.serverOrigin === null ? [] : [`${SERVER_ORIGIN_ARGUMENT}${state.serverOrigin}`],
    },
  });
  if (saved.isMaximized) win.maximize();
  win.on("close", () => saveWindowState(win));
  win.on("closed", () => {
    state.window = null;
  });
  // A page with unsaved edits refuses to unload; Electron then cancels the close, quit or load without a word unless it is asked here, as a browser would
  win.webContents.on("will-prevent-unload", (event) => {
    if (shouldLeavePage(dialog.showMessageBoxSync(win, buildUnloadPrompt(state.lang)))) event.preventDefault();
  });
  win.webContents.on("did-fail-load", (_event, errorCode, _description, validatedURL, isMainFrame) => {
    // Only a server or Keycloak page that did not load — a local page failing must not loop back to a local page
    if (isMainFrame && errorCode !== ERR_ABORTED && decideNavigation(validatedURL, getAllowedOrigins()) === "allow") void showLocalPage("offline");
  });
  // Electron shows no menu of its own on a right-click, so without this the editor has no mouse copy and paste
  win.webContents.on("context-menu", (_event, params) => showContextMenu(win, params));
  state.window = win;
  return win;
}

function showContextMenu(win: BrowserWindow, params: ContextMenuParams): void {
  const template = buildContextMenuTemplate(params, state.lang);
  if (template.length === 0) return;
  // The event's own frame and source type, as Electron asks — the OS places a keyboard- or touch-opened menu by them
  Menu.buildFromTemplate(template).popup({ window: win, frame: params.frame ?? undefined, sourceType: params.menuSourceType });
}

function focusWindow(): void {
  const win = state.window;
  if (win === null) return;
  if (win.isMinimized()) win.restore();
  win.focus();
}

/** Before the server page loads: its first read of the sign-in goes through these handlers */
async function openSignInStore(): Promise<void> {
  // Bound to the server of this start: a file sealed for another address (the address changed) is not handed to this server's page
  const store = await openAuthStore(getAuthStorePath(), createSafeStorageEncryptor(safeStorage), state.serverOrigin ?? NO_ORIGIN);
  state.authStore = store;
  if (!store.persistent) console.warn("auth store: encryption unavailable, the sign-in is kept in memory only");
  const bridgeStore: BridgeStore = {
    get: (key) => store.get(key),
    // A renewal that lands during sign-out must not put the user back before the page is reloaded
    set: (key, value) => (state.isSigningOut ? Promise.resolve() : store.set(key, value)),
    remove: (key) => store.remove(key),
    getAllKeys: () => store.getAllKeys(),
  };
  registerAuthStoreIpc(ipcMain, bridgeStore, (frameUrl) => state.serverOrigin !== null && isServerFrame(frameUrl, state.serverOrigin));
}

async function handleReady(): Promise<void> {
  state.lang = pickLang(app.getLocale());
  await openSignInStore(); // safeStorage answers only after ready
  const ses = session.defaultSession;
  ses.setPermissionRequestHandler((_contents, permission, callback, details) => {
    callback(isPermissionAllowed(permission, details.requestingUrl, state.serverOrigin));
  });
  ses.setPermissionCheckHandler((_contents, permission, requestingOrigin) => isPermissionAllowed(permission, requestingOrigin, state.serverOrigin));
  // The secure-origin switch also lets the plain-HTTP server register service workers. The web app has none, and one planted once on the LAN would answer every later start and read the bridge (W7): refuse their scripts, and drop any left from before
  ses.webRequest.onBeforeSendHeaders((details, callback) => callback({ cancel: isServiceWorkerScriptRequest(details.requestHeaders) }));
  if (state.serverOrigin !== null) {
    await ses.clearStorageData({ origin: state.serverOrigin, storages: ["serviceworkers", "cachestorage"] }).catch((error: unknown) => {
      console.warn("service workers not cleared", { error: readErrorName(error) });
    });
  }
  // The local pages' preload runs in every frame of the session and exposes nothing outside file: pages
  ses.registerPreloadScript({ type: "frame", id: LOCAL_PRELOAD_ID, filePath: join(__dirname, "local-preload.js") });
  registerLocalPageIpc(ipcMain, {
    isLocalPage: (frameUrl) => isLocalPageUrl(frameUrl, getPagesDir()),
    readInit: () => ({ lang: state.lang, messages: MESSAGES[state.lang], server: state.serverOrigin }),
    saveServer: (origin) => writeUserSettings(getSettingsPath(), { ...readUserSettings(getSettingsPath()), serverUrl: origin }),
    forgetSignIn: forgetOldServerSignIn,
    restart: restartApp,
    retry: () => void openServer(),
    openSetup: () => void showLocalPage("setup"),
  });
  startSelfUpdate(state.config);
  Menu.setApplicationMenu(buildMenu());
  createWindow();
  await openServer();
}

function main(): void {
  applyTestHooks(); // before the lock — Chromium keeps the single-instance lock in the userData folder
  if (!app.requestSingleInstanceLock()) {
    app.quit();
    return;
  }
  app.enableSandbox();
  const config = readAppConfig(getAppConfigPath());
  state.config = config;
  state.serverOrigin = resolveServerOrigin({ settings: readUserSettings(getSettingsPath()), config, env: process.env.SMDE_SERVER_URL, isPackaged: app.isPackaged });
  // Read once at start, before ready — so a changed address is saved and the app relaunched
  if (state.serverOrigin !== null && shouldTreatAsSecure(state.serverOrigin)) app.commandLine.appendSwitch("unsafely-treat-insecure-origin-as-secure", state.serverOrigin);
  app.setAppUserModelId(APP_ID);
  app.on("second-instance", focusWindow);
  app.on("web-contents-created", (_event, contents) => guardWebContents(contents));
  app.on("window-all-closed", () => app.quit());
  // A ready update is installed on the way out only after the updater hashed its file again (W10): it holds this quit once and ends it itself
  app.on("before-quit", (event) => {
    if (state.updater?.holdQuitForInstall() === true) event.preventDefault();
  });
  app
    .whenReady()
    .then(handleReady)
    .catch((error: unknown) => {
      console.error("start failed", { error: readErrorName(error) });
      app.exit(1);
    });
}

main();
