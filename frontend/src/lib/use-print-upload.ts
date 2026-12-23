// 출력물 PDF 올리기 — 고른 순간 바이트를 읽어(회사 PC의 문서 보안은 늦게 읽으면 거절한다) 올리고, 올라가는 중 · 못 올린 까닭을 든다. 올리기 상자와 "다른 PDF로 바꾸기"가 함께 쓴다.
"use client";

import { useRef, useState } from "react";

import type { PrintFile } from "./api-documents";
import { putPrint } from "./api-original";
import { checkPrintFile, type PrintFileProblem } from "./import-model";
import { pickFile } from "./picked-file";
import { useAbortOnUnmount } from "./use-abort-on-unmount";

export type PrintUploadFailure = { problem: PrintFileProblem } | { error: unknown }; // 보내기 전에 거른 것 · 보냈다가 안 된 것(읽지 못한 파일까지)

export interface PrintUpload {
  isBusy: boolean;
  failure: PrintUploadFailure | null;
  upload: (file: File) => Promise<void>;
}

export function usePrintUpload(importId: number, onUploaded: (print: PrintFile) => void): PrintUpload {
  const controllerRef = useRef<AbortController | null>(null); // 올리는 중인 것 하나 — 있으면 새로 시작하지 않는다
  useAbortOnUnmount(controllerRef);
  const [isBusy, setIsBusy] = useState(false);
  const [failure, setFailure] = useState<PrintUploadFailure | null>(null);

  async function upload(file: File) {
    if (controllerRef.current !== null) return;
    const problem = checkPrintFile(file);
    if (problem !== null) {
      setFailure({ problem });
      return;
    }
    const picked = pickFile(file);
    const controller = new AbortController();
    controllerRef.current = controller;
    setIsBusy(true);
    setFailure(null);
    try {
      const print = await putPrint(importId, picked.name, await picked.bytes, controller.signal);
      if (!controller.signal.aborted) onUploaded(print);
    } catch (error) {
      if (!controller.signal.aborted) setFailure({ error });
    } finally {
      controllerRef.current = null;
      setIsBusy(false);
    }
  }

  return { isBusy, failure, upload };
}
