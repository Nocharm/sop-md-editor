// 읽은 Word의 그림 가운데 브라우저가 PNG로 바꿔야 하는 것(needs_png)을 차례로 바꿔 올린다 — 한 번에 하나(메모리).
// 바꾸기는 Web Worker에서 하고 그림마다 기한(15초)을 둔다: 기한이 지나거나 화면을 떠나면 Worker를 죽인다. 기한을 넘긴 그림은 탭에 기억해 화면을 다시 열어도 저절로 다시 하지 않는다.
// 바꾸기 실패와 올리기 실패는 다르다: 올리기가 끊기거나 거절되면 들여오기를 다시 읽어(이미 됐으면 끝) 서버의 까닭을 보인다 — 멀쩡한 그림을 포기하게 만들지 않는다.
// effect · 타이머는 여기에만 둔다(ESLint).
"use client";

import { useEffect, useEffectEvent, useRef, useState } from "react";

import { ApiError } from "./api";
import { fetchImportImage, getImport, putImportImage, skipImportImage, type ImportImage, type ImportView } from "./api-imports";
import { convertImageToPng, type ConvertFailure, type ConvertResult } from "./metafile";
import { keepInTab, readInTab, removeInTab } from "./tab-storage";

export const IMAGE_DEADLINE_MS = 15000; // 그림 하나를 바꾸는 데 주는 시간 — 늘리면 못 그리는 그림이 탭 뒤에서 오래 CPU를 쓴다

export type ImageStatus = "converting" | "uploading" | "failed" | "upload_failed";
export type ImageFailure = ConvertFailure | "upload";

export interface ImportImages {
  statuses: Readonly<Record<string, ImageStatus>>; // 일꾼이 건드린 그림만 — 없으면 차례를 기다린다
  failures: Readonly<Record<string, ImageFailure>>; // failed · upload_failed인 그림의 까닭
  uploadErrors: Readonly<Record<string, unknown>>; // 올리기가 거절 · 끊긴 까닭(서버가 말한 것)
  skippedCount: number; // 포기한 그림 수 — 서버 HTML이 그 자리를 문단으로 바꾸니 미리보기를 다시 읽을 때를 알린다
  redrawnCount: number; // 이 화면에서 브라우저가 다시 그려 올린 그림 수 — 원래와 견주라고 알린다
  retry: (assetId: string) => void;
  skip: (assetId: string) => Promise<void>; // 어느 상태에서든 — 기다림 · 바꾸는 중 · 실패
  skipFailed: () => Promise<void>;
  skipError: unknown;
}

type Converter = (bytes: ArrayBuffer, kind: ImportImage["kind"], signal?: AbortSignal) => Promise<ConvertResult>;

const timedOutKey = (importId: number) => `smde.importImageTimeout.1.${importId}`; // 그림 id만 — 글 없음

function readTimedOut(importId: number): string[] {
  const text = readInTab(timedOutKey(importId));
  if (text === null) return [];
  try {
    const parsed: unknown = JSON.parse(text);
    return Array.isArray(parsed) ? parsed.filter((id): id is string => typeof id === "string") : [];
  } catch {
    return [];
  }
}

function writeTimedOut(importId: number, ids: ReadonlySet<string>): void {
  if (ids.size === 0) removeInTab(timedOutKey(importId));
  else keepInTab(timedOutKey(importId), JSON.stringify([...ids]));
}

/** needs_png인 그림을 바꿔 올린다. onView는 서버가 준 새 ImportView(그림 수가 줄어든다) */
export function useImportImages(
  importId: number,
  images: readonly ImportImage[],
  onView: (view: ImportView) => void,
  convert: Converter = convertImageToPng,
  deadlineMs: number = IMAGE_DEADLINE_MS, // 시험이 줄인다
): ImportImages {
  const [timedOut] = useState(() => new Set(readTimedOut(importId))); // 기한을 넘긴 그림 — 탭이 기억한다
  const [statuses, setStatuses] = useState<Record<string, ImageStatus>>(() => Object.fromEntries([...timedOut].map((id) => [id, "failed" as const])));
  const [failures, setFailures] = useState<Record<string, ImageFailure>>(() => Object.fromEntries([...timedOut].map((id) => [id, "timeout" as const])));
  const [uploadErrors, setUploadErrors] = useState<Record<string, unknown>>({});
  const [redrawnCount, setRedrawnCount] = useState(0);
  const [skippedCount, setSkippedCount] = useState(0);
  const [skipError, setSkipError] = useState<unknown>(null);
  const [kick, setKick] = useState(0); // 다시를 누르면 일꾼을 깨운다 — effect 밖에서는 useEffectEvent를 부를 수 없다
  const [stopped] = useState(() => new Set(timedOut)); // 다시 집지 않을 그림 — 실패 · 포기
  const latest = useRef<readonly ImportImage[]>(images);
  const inFlight = useRef<{ assetId: string; controller: AbortController } | null>(null);
  const isRunning = useRef(false);
  const isMounted = useRef(false);

  const setStatus = (assetId: string, status: ImageStatus | null) =>
    setStatuses((previous) => {
      const next = { ...previous };
      if (status === null) delete next[assetId];
      else next[assetId] = status;
      return next;
    });
  const fail = (assetId: string, status: "failed" | "upload_failed", failure: ImageFailure, error?: unknown) => {
    stopped.add(assetId);
    setStatus(assetId, status);
    setFailures((previous) => ({ ...previous, [assetId]: failure }));
    if (error !== undefined) setUploadErrors((previous) => ({ ...previous, [assetId]: error }));
  };

  const work = useEffectEvent(async () => {
    if (isRunning.current) return;
    isRunning.current = true;
    try {
      for (;;) {
        const next = latest.current.find((image) => image.needs_png && !stopped.has(image.asset_id));
        if (!next || !isMounted.current) return;
        const assetId = next.asset_id;
        setStatus(assetId, "converting");
        const controller = new AbortController();
        inFlight.current = { assetId, controller };
        let isLate = false;
        const timer = setTimeout(() => {
          isLate = true;
          controller.abort();
        }, deadlineMs);
        let result: ConvertResult;
        try {
          const { blob } = await fetchImportImage(importId, assetId);
          result = await convert(await blob.arrayBuffer(), next.kind, controller.signal);
        } catch (error) {
          console.warn("import: a picture could not be read back", { status: error instanceof ApiError ? error.status : null });
          result = { failure: "failed" };
        } finally {
          clearTimeout(timer);
          inFlight.current = null;
        }
        if (stopped.has(assetId)) continue; // 기다리는 사이 사람이 포기했다
        if ("failure" in result) {
          if (result.failure === "aborted" && !isLate) {
            if (!isMounted.current) return; // 화면을 떠났다 — 개발 모드의 다시 마운트면 같은 그림을 처음부터
            continue;
          }
          const failure: ImageFailure = isLate ? "timeout" : result.failure;
          if (failure === "timeout") {
            timedOut.add(assetId);
            writeTimedOut(importId, timedOut);
          }
          fail(assetId, "failed", failure);
          continue;
        }
        setStatus(assetId, "uploading");
        try {
          const updated = await putImportImage(importId, assetId, result.png);
          if (!isMounted.current) return;
          latest.current = updated.images;
          stopped.add(assetId); // 올렸는데도 서버가 아직 바꿀 그림이라 하면 같은 그림을 끝없이 다시 올리지 않는다
          if (updated.images.some((image) => image.asset_id === assetId && image.needs_png)) {
            fail(assetId, "upload_failed", "upload");
          } else {
            setStatus(assetId, null);
            setRedrawnCount((count) => count + 1);
          }
          onView(updated);
        } catch (error) {
          if (!isMounted.current) return;
          // 올리기가 끊기거나 거절됐다 — 그림이 나쁜 것이 아니다. 서버가 이미 받았는지 다시 읽어 본다(받았으면 끝)
          console.warn("import: a converted picture was not accepted", { status: error instanceof ApiError ? error.status : null });
          const fresh = await getImport(importId).catch(() => null);
          if (!isMounted.current) return;
          if (fresh !== null && !fresh.images.some((image) => image.asset_id === assetId && image.needs_png)) {
            latest.current = fresh.images;
            setStatus(assetId, null);
            setRedrawnCount((count) => count + 1);
            onView(fresh);
          } else {
            fail(assetId, "upload_failed", "upload", error);
          }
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
      inFlight.current?.controller.abort(); // 화면을 떠나면 도는 Worker를 죽인다
    };
    // images는 pendingKey로 갈음한다 — 그림 목록의 다른 칸이 바뀐 것만으로 일꾼을 깨우지 않는다
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [importId, pendingKey, kick]);

  async function skip(assetId: string): Promise<void> {
    setSkipError(null);
    stopped.add(assetId);
    if (inFlight.current?.assetId === assetId) inFlight.current.controller.abort();
    try {
      const updated = await skipImportImage(importId, assetId);
      latest.current = updated.images;
      setStatus(assetId, null);
      setSkippedCount((count) => count + 1);
      onView(updated);
    } catch (error) {
      stopped.delete(assetId); // 포기하지 못했다 — 그림은 아직 그대로다
      setSkipError(error);
      setKick((count) => count + 1);
    }
  }

  return {
    statuses,
    failures,
    uploadErrors,
    skippedCount,
    redrawnCount,
    retry(assetId) {
      stopped.delete(assetId);
      timedOut.delete(assetId);
      writeTimedOut(importId, timedOut);
      setFailures((previous) => {
        const next = { ...previous };
        delete next[assetId];
        return next;
      });
      setStatus(assetId, null);
      setKick((count) => count + 1);
    },
    skip,
    async skipFailed() {
      const failedIds = Object.entries(statuses).filter(([, status]) => status === "failed" || status === "upload_failed").map(([id]) => id);
      for (const assetId of failedIds) await skip(assetId);
    },
    skipError,
  };
}
