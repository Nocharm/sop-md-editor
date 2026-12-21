// 미리보기 그림 — 서버 HTML의 그림(img[data-asset-id] · img.md-icon[data-icon-key])을 인증 헤더로 받아 object URL을 꽂는다(<img src>로는 헤더를 못 싣는다).
// 주소마다 한 번 받고 미리보기가 바뀌어도 다시 쓴다, 미리보기를 떠날 때 놓는다. effect는 이 파일에만 둔다(ESLint).
import { useLayoutEffect, useRef } from "react";

import { ApiError, apiFetchBlob } from "./api";
import { buildAssetImagePath, buildIconImagePath } from "./api-preview";

const MEDIA_SELECTOR = "img[data-asset-id], img.md-icon[data-icon-key]";
const FAILED_CLASS = "md-media-failed"; // preview.css가 경고 상자로 그린다

export interface MediaLoader {
  fill: (root: HTMLElement) => void;
  dispose: () => void;
}

function readMediaPath(img: HTMLImageElement): string | null {
  const { assetId, iconKey } = img.dataset;
  if (assetId) return buildAssetImagePath(assetId);
  if (iconKey && img.classList.contains("md-icon")) return buildIconImagePath(iconKey);
  return null;
}

/** 시험을 위해 React 밖에 둔다. null은 못 받은 주소 — 다시 묻지 않는다(미리보기가 바뀔 때마다 같은 404를 묻지 않게, 새로 열면 다시) */
export function createMediaLoader(): MediaLoader {
  const urls = new Map<string, string | null>();
  const loading = new Set<string>();
  let isDisposed = false;

  function show(img: HTMLImageElement, url: string | null): void {
    if (url === null) img.classList.add(FAILED_CLASS);
    else if (img.getAttribute("src") !== url) img.src = url;
  }

  // 받는 동안 미리보기가 다시 그려졌을 수 있다 — 그때 뿌리에 있는 같은 주소의 그림에 모두 꽂는다
  function showLoaded(root: HTMLElement, path: string, url: string | null): void {
    for (const img of root.querySelectorAll<HTMLImageElement>(MEDIA_SELECTOR)) {
      if (readMediaPath(img) === path) show(img, url);
    }
  }

  async function load(root: HTMLElement, path: string): Promise<void> {
    loading.add(path);
    let url: string | null = null;
    try {
      const { blob } = await apiFetchBlob(path);
      url = URL.createObjectURL(blob);
    } catch (error) {
      // 그림 주소에는 원문이 없지만 로그에는 상태 코드만 남긴다
      console.warn("preview: a picture could not be loaded", { status: error instanceof ApiError ? error.status : null });
    } finally {
      loading.delete(path);
    }
    if (isDisposed) {
      if (url !== null) URL.revokeObjectURL(url);
      return;
    }
    urls.set(path, url);
    showLoaded(root, path, url);
  }

  return {
    fill(root) {
      if (isDisposed) return;
      for (const img of root.querySelectorAll<HTMLImageElement>(MEDIA_SELECTOR)) {
        const path = readMediaPath(img);
        if (path === null) continue;
        const url = urls.get(path);
        if (url !== undefined) show(img, url);
        else if (!loading.has(path)) void load(root, path);
      }
    },
    dispose() {
      isDisposed = true;
      for (const url of urls.values()) {
        if (url !== null) URL.revokeObjectURL(url);
      }
      urls.clear();
    },
  };
}

/** html이 바뀌어 미리보기가 다시 그려지면 그림을 다시 꽂는다 — 그리기 전에(layout effect) 꽂아 받아 둔 그림이 깜빡이지 않게 */
export function useMediaBlobs(root: HTMLElement | null, html: string): void {
  const loaderRef = useRef<MediaLoader | null>(null);

  // 아래 effect보다 먼저 선언한다 — 같은 종류의 effect는 선언 차례로 돈다
  useLayoutEffect(() => {
    const loader = createMediaLoader();
    loaderRef.current = loader;
    return () => {
      loaderRef.current = null;
      loader.dispose();
    };
  }, []);

  useLayoutEffect(() => {
    if (root && html) loaderRef.current?.fill(root);
  }, [root, html]);
}
