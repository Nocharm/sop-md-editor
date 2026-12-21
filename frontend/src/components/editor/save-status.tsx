// 저장 상태 한 줄 — Saved hh:mm · Saving… · Unsaved · Offline — retrying · Read only.
"use client";

import type { SaveState } from "@/lib/autosave-model";
import { formatDateTime, formatTime } from "@/lib/documents-model";
import { useLang, useT } from "@/lib/i18n";

const LABEL_KEYS: Record<SaveState, string> = {
  idle: "editor.status.saved",
  dirty: "editor.status.unsaved",
  saving: "editor.status.saving",
  "saving-dirty": "editor.status.saving",
  conflict: "editor.status.unsaved",
  readonly: "editor.status.readonly",
  error: "editor.status.offline",
};

interface SaveStatusProps {
  state: SaveState;
  savedAt: string | null; // 이 화면에서 저장한 때 — 오늘이라 시각만
  sourceUpdatedAt: string; // 열 때 원문의 마지막 저장 — 며칠 전일 수 있어 날짜까지
}

export function SaveStatus({ state, savedAt, sourceUpdatedAt }: SaveStatusProps) {
  const t = useT();
  const [lang] = useLang();
  const time = savedAt ? formatTime(savedAt, lang) : formatDateTime(sourceUpdatedAt, lang);
  const tone = state === "error" || state === "conflict" ? "text-warn" : "text-ink-3";
  return (
    <span data-testid="editor-save-status" data-state={state} role="status" className={`text-xs ${tone}`}>
      {t(LABEL_KEYS[state], { time })}
    </span>
  );
}
