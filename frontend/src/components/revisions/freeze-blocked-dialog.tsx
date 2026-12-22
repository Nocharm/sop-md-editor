// 얼림 막힘 창 — 서버가 준 막는 검사를 언어 · 줄 · 문구로 늘어놓고, 누르면 그 언어 원문의 그 줄로 보낸다(검사 칸과 같은 문구 · 꼴).
// 대조를 끝내지 않은 들여온 초안(import_not_confirmed)은 줄의 일이 아니라 판의 일이라, 줄 대신 확인 목록으로 가는 단추로 보인다.
"use client";

import { Modal } from "@/components/ui/modal";
import type { FreezeBlocker } from "@/lib/api-revisions";
import { describeCheck } from "@/lib/check-model";
import { useT } from "@/lib/i18n";

interface FreezeBlockedDialogProps {
  blockers: readonly FreezeBlocker[];
  onSelect: (blocker: FreezeBlocker) => void;
  onClose: () => void;
}

export function FreezeBlockedDialog({ blockers, onSelect, onClose }: FreezeBlockedDialogProps) {
  const t = useT();
  return (
    <Modal title={t("freeze-blocked.title")} onClose={onClose} testId="freeze-blocked">
      <div className="flex flex-col gap-3 text-sm">
        <p className="text-ink-2">{t("freeze-blocked.intro")}</p>
        <ul className="max-h-[50vh] overflow-auto rounded-md border border-line">
          {blockers.map((blocker, index) => (
            <li key={`${index}-${blocker.lang}-${blocker.code}-${blocker.line}`} className="border-b border-line last:border-b-0">
              <button
                type="button"
                data-testid={`freeze-blocked-item-${index}`}
                onClick={() => onSelect(blocker)}
                className="flex w-full items-baseline gap-2 px-3 py-1.5 text-left hover:bg-hover"
              >
                {blocker.code === "import_not_confirmed" ? (
                  <span className="shrink-0 rounded-sm border border-danger px-1 text-xs text-danger">{t("freeze-blocked.whole")}</span>
                ) : (
                  <>
                    <span className="shrink-0 rounded-sm border border-danger px-1 text-xs text-danger">{t(`lang.${blocker.lang}`)}</span>
                    <span className="shrink-0 font-mono text-xs text-ink-3">{t("freeze-blocked.line", { line: blocker.line + 1 })}</span>
                  </>
                )}
                <span className="min-w-0 break-words">
                  {describeCheck(blocker, t)}
                  {blocker.code === "import_not_confirmed" ? <span className="ml-1 text-accent underline">{t("freeze-blocked.open-check")}</span> : null}
                </span>
              </button>
            </li>
          ))}
        </ul>
      </div>
    </Modal>
  );
}
