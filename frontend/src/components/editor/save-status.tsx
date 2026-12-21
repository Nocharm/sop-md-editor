// 저장 상태 한 줄 — Saved hh:mm · Saving… · Unsaved · Offline — retrying · Not saved — 까닭(거절 · 로그인 끝) · Read only.
"use client";

import { describeApiError } from "@/lib/api";
import { shouldRetrySave, type SaveState } from "@/lib/autosave-model";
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
  auth: "editor.status.refused",
};

interface SaveStatusProps {
  state: SaveState;
  savedAt: string | null; // 이 화면에서 저장한 때 — 오늘이라 시각만
  sourceUpdatedAt: string; // 열 때 원문의 마지막 저장 — 며칠 전일 수 있어 날짜까지
  failure: unknown; // 마지막 저장 실패 — 서버가 거절한 것이면 까닭을 보인다
}

export function SaveStatus({ state, savedAt, sourceUpdatedAt, failure }: SaveStatusProps) {
  const t = useT();
  const [lang] = useLang();
  const time = savedAt ? formatTime(savedAt, lang) : formatDateTime(sourceUpdatedAt, lang);
  const tone = state === "error" || state === "conflict" || state === "auth" ? "text-warn" : "text-ink-3";
  const isRefused = state === "auth" || (state === "error" && !shouldRetrySave(failure));
  return (
    <span data-testid="editor-save-status" data-state={state} role="status" className={`text-xs ${tone}`}>
      {isRefused
        ? t("editor.status.refused", { reason: describeApiError(failure, t) })
        : t(LABEL_KEYS[state], { time })}
    </span>
  );
}
