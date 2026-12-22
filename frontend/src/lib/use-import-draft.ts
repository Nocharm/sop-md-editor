// 미리보기 화면의 입력(import-draft.ts)을 화면에서 — 떠났다 돌아와도 같은 것이 보인다.
"use client";

import { useSyncExternalStore } from "react";

import { buildImportDraftKey, forgetImportDraft, readImportDraft, subscribeImportDrafts, updateImportDraft, type ImportDraft } from "./import-draft";
import { useLoginId } from "./signed-in-user";

export interface ImportDraftStore {
  draft: ImportDraft;
  update: (change: (draft: ImportDraft) => ImportDraft) => void;
  forget: () => void;
}

export function useImportDraft(importId: number): ImportDraftStore {
  const key = buildImportDraftKey(useLoginId(), importId);
  const draft = useSyncExternalStore(
    subscribeImportDrafts,
    () => readImportDraft(key),
    () => readImportDraft(key),
  );
  return { draft, update: (change) => updateImportDraft(key, change), forget: () => forgetImportDraft(key) };
}
