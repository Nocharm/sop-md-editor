// 윈도우 앱 다리 — 앱 preload가 서버 페이지에만 거는 window.smdeDesktop(로그인 보관은 앱이 DPAPI로 파일에). 모양이 아니면 없는 것(브라우저)으로 본다.
// 짝: desktop/src/preload.ts(다리를 거는 쪽) · desktop/src/ipc.ts(받는 쪽이 보낸 프레임 origin과 키 · 값 크기를 다시 본다)

/** oidc-client-ts StateStore와 같은 꼴 — UserManager의 userStore로 그대로 꽂는다 */
export interface DesktopAuthStore {
  get(key: string): Promise<string | null>;
  set(key: string, value: string): Promise<void>;
  remove(key: string): Promise<string | null>;
  getAllKeys(): Promise<string[]>;
}

export interface DesktopBridge {
  version: number;
  authStore: DesktopAuthStore;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function isDesktopAuthStore(value: unknown): value is DesktopAuthStore {
  return (
    isRecord(value) &&
    typeof value.get === "function" &&
    typeof value.set === "function" &&
    typeof value.remove === "function" &&
    typeof value.getAllKeys === "function"
  );
}

/** 브라우저(다리 없음) · 서버 렌더(window 없음) · 모양이 다른 값은 null */
export function readDesktopBridge(source: unknown = globalThis.window): DesktopBridge | null {
  if (!isRecord(source)) return null;
  const bridge = source.smdeDesktop;
  if (!isRecord(bridge) || typeof bridge.version !== "number" || !isDesktopAuthStore(bridge.authStore)) return null;
  return { version: bridge.version, authStore: bridge.authStore };
}
