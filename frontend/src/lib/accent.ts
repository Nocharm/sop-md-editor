// 사람마다 포인트 색(설계 6.2) — 견본 여섯 가운데 하나를 브라우저(localStorage smde.accent)에 저장하고 <html data-accent>로 칠한다.
// 화면 언어(i18n.tsx useLang)와 같은 꼴: 외부 저장소 + 구독(훅은 use-accent.ts). 머리 스크립트가 첫 그림 전에 같은 허용 값으로 칠한다.
// React를 들이지 않는다 — 서버 컴포넌트인 루트 레이아웃이 ACCENT_BOOT_SCRIPT를 읽는데, Next는 React 훅을 부르는 모듈을 서버 컴포넌트에 들이지 못하게 한다.

export const ACCENT_IDS = ["indigo", "green", "amber", "rose", "slate", "mono"] as const; // tokens.css의 [data-accent] 덩이와 같은 차례 — tokens.test.ts가 대조
export type AccentId = (typeof ACCENT_IDS)[number];
export const DEFAULT_ACCENT: AccentId = "indigo";
export const ACCENT_STORAGE_KEY = "smde.accent";

const listeners = new Set<() => void>();

export function normalizeAccent(value: string | null): AccentId {
  return ACCENT_IDS.find((id) => id === value) ?? DEFAULT_ACCENT;
}

export function readAccent(): AccentId {
  try {
    return normalizeAccent(window.localStorage.getItem(ACCENT_STORAGE_KEY));
  } catch {
    return DEFAULT_ACCENT; // 사생활 모드 등 저장소 접근이 던지는 브라우저 — 기본색으로 그린다
  }
}

export function writeAccent(id: AccentId): void {
  try {
    window.localStorage.setItem(ACCENT_STORAGE_KEY, id);
  } catch (error) {
    // 저장하지 못해도 이 화면에서는 바꾼다 — 다음에 열면 기본색(설계 5: 다른 PC에서 기본색인 것과 같은 값)
    console.warn("accent not saved", error instanceof Error ? error.name : "unknown");
  }
  document.documentElement.dataset.accent = id;
  listeners.forEach((listener) => listener());
}

export function subscribeAccent(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

// 루트 레이아웃 <head>의 한 줄 — 하이드레이션 뒤에 칠하면 남보라가 잠깐 보였다가 바뀐다. 값은 위 상수뿐이라(JSON) 끼워 넣을 남의 글이 없다
const BOOT_IDS = JSON.stringify(ACCENT_IDS);
const BOOT_KEY = JSON.stringify(ACCENT_STORAGE_KEY);
const BOOT_DEFAULT = JSON.stringify(DEFAULT_ACCENT);
export const ACCENT_BOOT_SCRIPT = `(function(){var d=document.documentElement;try{var v=window.localStorage.getItem(${BOOT_KEY});d.dataset.accent=${BOOT_IDS}.indexOf(v)>=0?v:${BOOT_DEFAULT}}catch(e){d.dataset.accent=${BOOT_DEFAULT}}})();`;
