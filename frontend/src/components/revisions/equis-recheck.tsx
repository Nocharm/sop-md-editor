// EQUIS 다시 확인 — 사람이 누를 때만 바로 묻고(`fresh`), 답이 오면 판을 다시 읽게 한다(판정은 그 판의 equis_match). 여느 때는 서버가 5분마다 읽어 둔 것을 보인다.
"use client";

import { useState } from "react";

import { Icon } from "@/components/ui/icons";
import { lookUpEquis, type EquisInfo } from "@/lib/api-documents";
import { describeListTime, formatDateTime } from "@/lib/documents-model";
import { useT } from "@/lib/i18n";
import { useKstToday } from "@/lib/use-kst-today";

interface EquisRecheckProps {
  info: EquisInfo;
  onChecked: () => void;
}

export function EquisRecheck({ info, onChecked }: EquisRecheckProps) {
  const t = useT();
  const today = useKstToday();
  const [state, setState] = useState<"idle" | "busy" | "checked" | "failed">("idle");

  async function handleClick() {
    setState("busy");
    try {
      const found = await lookUpEquis(info.number, { fresh: true });
      setState(found.state === "unavailable" ? "failed" : "checked");
      onChecked();
    } catch {
      setState("failed"); // 꺼졌거나(503) 답이 끊겼다 — 어느 쪽이든 사람이 할 일은 같다
    }
  }

  let status = info.checked_at ? t("equis.checked-at", { at: describeListTime(info.checked_at, today, t) }) : t("equis.pending");
  if (state === "busy") status = t("equis.checking");
  if (state === "checked") status = t("equis.checked-now");
  if (state === "failed") status = t("equis.recheck-failed");
  return (
    <span className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-ink-3">
      <span data-testid="equis-recheck-status" role="status" title={info.checked_at ? formatDateTime(info.checked_at) : undefined} className={state === "failed" ? "text-warn" : ""}>
        {status}
      </span>
      <button
        type="button"
        data-testid="equis-recheck"
        disabled={state === "busy"}
        onClick={handleClick}
        className="inline-flex items-center gap-1 rounded-md px-1 font-medium text-accent hover:underline disabled:opacity-50"
      >
        <Icon name="refresh" className="size-3" />
        {t("equis.recheck")}
      </button>
    </span>
  );
}
