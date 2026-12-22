// 그림 주소 저장소 — 미리보기 HTML의 그림(img[data-asset-id] · img.md-icon[data-icon-key]) · 원문 :icon[키] 옆 그림 · 아이콘 고르기 창이 함께 쓴다.
// 인증 헤더로 받아(<img src>로는 헤더를 못 싣는다) PNG · JPEG는 object URL, 그 밖(SVG)은 data: URL로, 주소마다 한 번, 화면을 떠날 때 놓는다. effect는 이 파일에만 둔다(ESLint).
import type { EditorView } from "@codemirror/view";
import { useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore } from "react";

import { ApiError, apiFetchBlob } from "./api";
import { buildAssetImagePath, buildIconImagePath } from "./api-preview";
import { refreshIconPreview } from "./cm-icon-preview";

const MEDIA_SELECTOR = "img[data-asset-id], img.md-icon[data-icon-key]";
const FAILED_CLASS = "md-media-failed"; // preview.css가 경고 상자로 그린다
// blob: 주소는 만든 문서(앱)의 origin을 물려받고 서버 응답의 sandbox CSP는 따라오지 않는다 — SVG를 "새 탭에서 이미지 열기"하면 그 안 스크립트가
// 앱 origin에서 돈다. 그래서 스크립트가 없는 그림 종류만 blob:로, 나머지(SVG · 모르는 종류)는 불투명 origin인 data:로 쓴다
const OBJECT_URL_TYPES: ReadonlySet<string> = new Set(["image/png", "image/jpeg"]);

export interface MediaLoader {
  fill: (root: HTMLElement) => void; // 미리보기 그림에 주소를 꽂는다 — 받는 중이면 받은 뒤 그 뿌리에 꽂는다
  getUrl: (path: string) => string | null | undefined; // 받은 주소, 못 받았으면 null, 아직이면 undefined
  request: (path: string) => void; // 아직 받지 않은 주소를 받기 시작한다
  reload: (path: string) => void; // 그 주소의 그림이 바뀌었다 — 그 그림만 다시 받는다(옛 주소는 새 것이 오면 놓고, 받는 동안 늦게 온 옛 답은 새것을 덮지 못한다)
  subscribe: (listener: () => void) => () => void; // 받기가 하나 끝날 때마다(성공 · 실패)
  dispose: () => void; // 받은 object URL을 모두 놓는다 — 그 뒤에도 다시 쓸 수 있다(개발 모드 React는 effect를 두 번 돈다)
}

export interface MediaLoaderOptions {
  assetPath?: (assetId: string) => string; // 그림 주소 짓기 — 들여오기 미리보기는 아직 문서가 없어 들여오기의 그림 길을 쓴다
}

function readMediaPath(img: HTMLImageElement, assetPath: (assetId: string) => string): string | null {
  const { assetId, iconKey } = img.dataset;
  if (assetId) return assetPath(assetId);
  if (iconKey && img.classList.contains("md-icon")) return buildIconImagePath(iconKey);
  return null;
}

function readDataUrl(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => (typeof reader.result === "string" ? resolve(reader.result) : reject(new Error("FileReader gave no text")));
    reader.onerror = () => reject(reader.error ?? new Error("FileReader failed"));
    reader.readAsDataURL(blob);
  });
}

async function createImageUrl(blob: Blob): Promise<string> {
  const type = blob.type.split(";")[0].trim().toLowerCase();
  return OBJECT_URL_TYPES.has(type) ? URL.createObjectURL(blob) : readDataUrl(blob);
}

// data: 주소는 놓을 것이 없다 — object URL만 놓는다
function releaseUrl(url: string | null): void {
  if (url?.startsWith("blob:")) URL.revokeObjectURL(url);
}

function showUrl(img: HTMLImageElement, url: string | null): void {
  if (url === null) img.classList.add(FAILED_CLASS);
  else if (img.classList.contains(FAILED_CLASS)) img.classList.remove(FAILED_CLASS);
  if (url === null) return;
  if (img.getAttribute("src") !== url) img.src = url;
}

/** 시험을 위해 React 밖에 둔다. null은 못 받은 주소 — 다시 묻지 않는다(미리보기가 바뀔 때마다 같은 404를 묻지 않게, 새로 열면 다시) */
export function createMediaLoader({ assetPath = buildAssetImagePath }: MediaLoaderOptions = {}): MediaLoader {
  const urls = new Map<string, string | null>();
  const loading = new Set<string>();
  const roots = new Set<HTMLElement>();
  const listeners = new Set<() => void>();
  const tokens = new Map<string, number>(); // 주소마다 마지막으로 시작한 받기의 번호 — 그보다 앞선 받기의 답은 버린다
  let generation = 0; // dispose마다 하나 — 그 전에 나간 요청의 늦은 답은 놓고 버린다

  async function load(path: string): Promise<void> {
    const started = generation;
    const token = (tokens.get(path) ?? 0) + 1;
    tokens.set(path, token);
    loading.add(path);
    let url: string | null = null;
    try {
      const { blob } = await apiFetchBlob(path);
      url = await createImageUrl(blob);
    } catch (error) {
      // 그림 주소에는 원문이 없지만 로그에는 상태 코드만 남긴다
      console.warn("media: a picture could not be loaded", { status: error instanceof ApiError ? error.status : null });
    }
    if (started !== generation || tokens.get(path) !== token) {
      releaseUrl(url); // 놓고 간 뒤이거나 더 새 받기가 이 주소를 맡았다
      return;
    }
    loading.delete(path);
    const previous = urls.get(path);
    if (previous && previous !== url) releaseUrl(previous);
    urls.set(path, url);
    // 받는 동안 미리보기가 다시 그려졌을 수 있다 — 그때 뿌리에 있는 같은 주소의 그림에 모두 꽂는다
    for (const root of roots) {
      for (const img of root.querySelectorAll<HTMLImageElement>(MEDIA_SELECTOR)) {
        if (readMediaPath(img, assetPath) === path) showUrl(img, url);
      }
    }
    for (const listener of [...listeners]) listener();
  }

  function request(path: string): void {
    if (!urls.has(path) && !loading.has(path)) void load(path);
  }

  return {
    fill(root) {
      roots.add(root);
      for (const img of root.querySelectorAll<HTMLImageElement>(MEDIA_SELECTOR)) {
        const path = readMediaPath(img, assetPath);
        if (path === null) continue;
        const url = urls.get(path);
        if (url !== undefined) showUrl(img, url);
        else request(path);
      }
    },
    getUrl: (path) => urls.get(path),
    request,
    reload(path) {
      void load(path);
    },
    subscribe(listener) {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
    dispose() {
      generation += 1;
      for (const url of urls.values()) releaseUrl(url);
      urls.clear();
      tokens.clear();
      loading.clear();
      roots.clear();
    },
  };
}

/** 원문 :icon[키] 옆 그림의 주소 읽기 — 아직 받지 않았으면 받기를 시작하고 null */
export function createIconUrlReader(loader: MediaLoader): (key: string) => string | null {
  return (key) => {
    const path = buildIconImagePath(key);
    const url = loader.getUrl(path);
    if (url === undefined) loader.request(path);
    return url ?? null;
  };
}

/** 편집 화면 하나의 그림 저장소 — 미리보기 · 원문 아이콘 그림 · 아이콘 고르기 창이 같은 주소를 한 번만 받는다. 떠날 때 놓는다 */
export function useMediaLoader(options?: MediaLoaderOptions): MediaLoader {
  const [loader] = useState(() => createMediaLoader(options));
  useLayoutEffect(() => () => loader.dispose(), [loader]);
  return loader;
}

/** drawn(미리보기 HTML이나, 여러 조각을 그렸으면 그 목록)이 바뀌어 다시 그려지면 그림을 다시 꽂는다 — 그리기 전에(layout effect) 꽂아 받아 둔 그림이 깜빡이지 않게 */
export function useMediaBlobs(loader: MediaLoader, root: HTMLElement | null, drawn: string | readonly object[] | null): void {
  useLayoutEffect(() => {
    if (root && drawn) loader.fill(root);
  }, [loader, root, drawn]);
}

/** 그림 하나의 주소 — 받기 전 · 못 받으면 null, 받으면 다시 그린다 */
export function useMediaUrl(loader: MediaLoader, path: string): string | null {
  useEffect(() => {
    loader.request(path);
  }, [loader, path]);
  return useSyncExternalStore(
    loader.subscribe,
    () => loader.getUrl(path) ?? null,
    () => null,
  );
}

/** 그림을 하나 받을 때마다 원문의 아이콘 그림 장식을 다시 계산하게 한다 */
export function useIconPreviewRefresh(view: EditorView | null, loader: MediaLoader): void {
  useEffect(() => {
    if (!view) return;
    return loader.subscribe(() => view.dispatch({ effects: refreshIconPreview.of(null) }));
  }, [view, loader]);
}

/**
 * 바꾸기가 끝나 목록에서 빠진 그림만 다시 받는다 — 바꾸기 전 바이트를 주소마다 한 번만 받는 저장소가 계속 쓰지 않게(그림 하나가 못 바뀌어도 다른 그림은 새 바이트로).
 * paths는 지금 바꿀 그림의 주소들 — 앞 번에 있다가 지금 없는 것이 다시 받을 것이다. 미리보기를 새로 세우지 않아 굴린 자리 · 고른 줄이 남는다.
 */
export function useMediaReload(loader: MediaLoader, paths: readonly string[]): void {
  const previous = useRef<readonly string[]>(paths);
  const key = paths.join("\n");
  useEffect(() => {
    const now = new Set(paths);
    for (const path of previous.current) if (!now.has(path)) loader.reload(path);
    previous.current = paths;
    // paths는 key로 갈음한다 — 같은 주소 목록이 새 배열로 와도 다시 받지 않는다
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loader, key]);
}
