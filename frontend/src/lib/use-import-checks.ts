// 확인 목록의 "봄" 표시(import-checks.ts)를 화면에서 — 같은 브라우저의 다른 탭에서 표시해도 따라온다.
"use client";

import { useSyncExternalStore } from "react";

import { buildChecksKey, forgetImportChecks, readImportChecks, setImportCheck, subscribeImportChecks } from "./import-checks";
import { useLoginId } from "./signed-in-user";

export interface ImportChecks {
  seen: ReadonlySet<string>;
  set: (id: string, isSeen: boolean) => void;
  forget: () => void;
}

function subscribe(listener: () => void): () => void {
  window.addEventListener("storage", listener);
  const stop = subscribeImportChecks(listener);
  return () => {
    window.removeEventListener("storage", listener);
    stop();
  };
}

const NOTHING: ReadonlySet<string> = new Set();

export function useImportChecks(importId: number): ImportChecks {
  const key = buildChecksKey(useLoginId(), importId);
  const seen = useSyncExternalStore(
    subscribe,
    () => readImportChecks(key),
    () => NOTHING,
  );
  return { seen, set: (id, isSeen) => setImportCheck(key, id, isSeen), forget: () => forgetImportChecks(key) };
}
