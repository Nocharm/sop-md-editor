// 읽은 Word의 그림 가운데 브라우저가 PNG로 바꿔야 하는 것(needs_png)을 차례로 바꿔 올린다 — 한 번에 하나(메모리), 못 바꾼 것은 화면이 다시 · 포기를 고르게 둔다.
// effect는 여기에만 둔다(ESLint). 일꾼은 하나만 돌고, 화면을 떠나면 다음 그림부터 하지 않는다.
"use client";

import { useEffect, useEffectEvent, useRef, useState } from "react";

import { ApiError } from "./api";
import { fetchImportImage, putImportImage, skipImportImage, type ImportImage, type ImportView } from "./api-imports";
import { isAnswerLost } from "./review-errors";
import { convertImageToPng } from "./metafile";

export type ImageStatus = "converting" | "uploading" | "failed";

export interface ImportImages {
  statuses: Readonly<Record<string, ImageStatus>>; // needs_png이고 일꾼이 건드린 그림만 — 없으면 차례를 기다린다
  retry: (assetId: string) => void;
  skip: (assetId: string) => Promise<void>;
  skipFailed: () => Promise<void>;
  skipError: unknown; // 포기가 거절되거나 답이 끊겼을 때
}

type Converter = typeof convertImageToPng;

/** needs_png인 그림을 바꿔 올린다. onView는 서버가 준 새 ImportView(그림 수가 줄어든다) */
export function useImportImages(
  importId: number,
  images: readonly ImportImage[],
  onView: (view: ImportView) => void,
  convert: Converter = convertImageToPng,
): ImportImages {
  const [statuses, setStatuses] = useState<Record<string, ImageStatus>>({});
  const [skipError, setSkipError] = useState<unknown>(null);
  const latest = useRef<readonly ImportImage[]>(images);
  const failed = useRef(new Set<string>()); // 못 바꾼 그림 — 다시를 누르기 전에는 다시 집지 않는다
  const isRunning = useRef(false);
  const isMounted = useRef(false);
  const [kick, setKick] = useState(0); // 다시를 누르면 일꾼을 깨운다 — effect 밖에서는 useEffectEvent를 부를 수 없다

  const setStatus = (assetId: string, status: ImageStatus | null) =>
    setStatuses((previous) => {
      const next = { ...previous };
      if (status === null) delete next[assetId];
      else next[assetId] = status;
      return next;
    });

  const work = useEffectEvent(async () => {
    if (isRunning.current) return;
    isRunning.current = true;
    try {
      for (;;) {
        const next = latest.current.find((image) => image.needs_png && !failed.current.has(image.asset_id));
        if (!next || !isMounted.current) return;
        setStatus(next.asset_id, "converting");
        let png: Blob | null = null;
        try {
          const { blob } = await fetchImportImage(importId, next.asset_id);
          png = await convert(await blob.arrayBuffer(), next.kind);
        } catch (error) {
          console.warn("import: a picture could not be read back", { status: error instanceof ApiError ? error.status : null });
        }
        if (!isMounted.current) return;
        if (png === null) {
          failed.current.add(next.asset_id);
          setStatus(next.asset_id, "failed");
          continue;
        }
        setStatus(next.asset_id, "uploading");
        try {
          const updated = await putImportImage(importId, next.asset_id, png);
          if (!isMounted.current) return;
          latest.current = updated.images; // 다음 그림은 새 답에서 — 화면이 다시 그리기 전에 이어 간다
          setStatus(next.asset_id, null);
          onView(updated);
        } catch (error) {
          if (!isMounted.current) return;
          // 올리기가 거절 · 끊김이면 이 그림은 멈춘다 — 답이 끊겼으면 서버가 받았을 수도 있어 다시를 누르면 새로 본다
          console.warn("import: a converted picture was not accepted", { status: error instanceof ApiError ? error.status : null, lost: isAnswerLost(error) });
          failed.current.add(next.asset_id);
          setStatus(next.asset_id, "failed");
        }
      }
    } finally {
      isRunning.current = false;
    }
  });

  const pendingKey = images.filter((image) => image.needs_png).map((image) => image.asset_id).join(",");
  useEffect(() => {
    isMounted.current = true;
    latest.current = images;
    void work();
    return () => {
      isMounted.current = false;
    };
    // images는 pendingKey로 갈음한다 — 그림 목록의 다른 칸이 바뀐 것만으로 일꾼을 깨우지 않는다
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [importId, pendingKey, kick]);

  async function skip(assetId: string): Promise<void> {
    setSkipError(null);
    try {
      const updated = await skipImportImage(importId, assetId);
      failed.current.delete(assetId);
      latest.current = updated.images;
      setStatus(assetId, null);
      onView(updated);
    } catch (error) {
      setSkipError(error);
    }
  }

  return {
    statuses,
    retry(assetId) {
      failed.current.delete(assetId);
      setStatus(assetId, null);
      setKick((count) => count + 1);
    },
    skip,
    async skipFailed() {
      for (const assetId of [...failed.current]) await skip(assetId);
    },
    skipError,
  };
}
