// 저장 상태 한 줄 — 저장됐으면 체크와 때만("저장됨"은 읽는 기계와 툴팁에), 나머지는 그림과 말로: Saving… · Unsaved · Offline — retrying · Not saved — 까닭(거절 · 로그인 끝) · Read only.
"use client";

import { Icon, type IconName } from "@/components/ui/icons";
import { describeApiError } from "@/lib/api";
import { shouldRetrySave, type SaveState } from "@/lib/autosave-model";
import { describeListTime, formatDateTime } from "@/lib/documents-model";
import { useT } from "@/lib/i18n";
import { useKstToday } from "@/lib/use-kst-today";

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

const STATE_ICONS: Partial<Record<SaveState, IconName>> = { idle: "check", dirty: "edit", saving: "refresh", "saving-dirty": "refresh", conflict: "warning", error: "warning", auth: "warning", readonly: "lock" };

interface SaveStatusProps {
  state: SaveState;
  savedAt: string | null; // 이 화면에서 저장한 때
  sourceUpdatedAt: string; // 열 때 원문의 마지막 저장
  failure: unknown; // 마지막 저장 실패 — 서버가 거절한 것이면 까닭을 보인다
}

export function SaveStatus({ state, savedAt, sourceUpdatedAt, failure }: SaveStatusProps) {
  const t = useT();
  const today = useKstToday();
  const at = savedAt ?? sourceUpdatedAt;
  const tone = state === "error" || state === "conflict" || state === "auth" ? "text-warn" : "text-ink-3";
  const isRefused = state === "auth" || (state === "error" && !shouldRetrySave(failure));
  const icon = STATE_ICONS[state];
  return (
    <span data-testid="editor-save-status" data-state={state} role="status" title={state === "idle" ? `${t("editor.status.saved")} ${formatDateTime(at)}` : undefined} className={`inline-flex items-center gap-1 text-xs tabular-nums ${tone}`}>
      {icon ? <Icon name={icon} className={`size-3.5 ${state === "saving" || state === "saving-dirty" ? "animate-spin" : ""}`} /> : null}
      {state === "idle" ? (
        <span>
          <span className="sr-only">{t("editor.status.saved")} </span>
          {describeListTime(at, today, t)}
        </span>
      ) : (
        <span>{isRefused ? t("editor.status.refused", { reason: describeApiError(failure, t) }) : t(LABEL_KEYS[state])}</span>
      )}
    </span>
  );
}
