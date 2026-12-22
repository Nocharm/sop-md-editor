// 얼리기 앞의 확인 창 — 안 닫힌 의견이 남았으면 몇 개인지와 처음 몇을, 저장하지 못해 남긴 글이 있으면 어느 언어인지를 보이고 묻는다. 막지는 않는다(D38). 의견을 읽지 못했으면 그 사실을 알리고 묻는다.
"use client";

import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";
import { describeApiError } from "@/lib/api";
import type { DocLang } from "@/lib/api-documents";
import type { ThreadView } from "@/lib/api-review";
import { displayPersonNameForLang } from "@/lib/documents-model";
import { useLang, useT, type Lang, type Translate } from "@/lib/i18n";
import type { FreezeAiNotice } from "@/lib/revision-actions-model";
import { getTaskKey, toSingleLine } from "@/lib/review-model";

const LISTED_THREADS = 5; // 개 — 나머지는 수만 적는다. 모두는 의견 칸에서 본다

interface FreezeThreadsDialogProps {
  threads: readonly ThreadView[]; // 안 닫힌 의견, 두 언어 모두 — 읽지 못했으면 빈 목록
  error: unknown; // 읽지 못한 까닭, 읽었으면 null
  keptLangs: readonly DocLang[]; // 저장하지 못해 남긴 글이 있는 언어
  isAiUnread: boolean; // AI 번역 확인의 수를 읽지 못했다(막지 않는다)
  ai: FreezeAiNotice | null; // AI 번역 확인의 의심 · 안 본 짝 — 알리기만 한다(0인 것은 안 보임)
  onView?: () => void; // 의견 보기 — 갈 곳을 모르는 화면이면 없다
  onConfirm: () => void;
  onClose: () => void;
}

function describeThread(thread: ThreadView, lang: Lang, t: Translate): string {
  const taskKey = getTaskKey(thread);
  const who = taskKey !== null ? t(taskKey) : displayPersonNameForLang(thread.created_by, lang);
  const quote = thread.quote || thread.origin?.quote; // 따라 고칠 것 · 되돌릴 일은 문단 전체라, 다른 언어의 글로 알아보게
  if (quote) return `${who} — “${toSingleLine(quote)}”`;
  return `${who} — ${t(thread.anchor.state === "general" ? "review.general" : "review.whole-paragraph")}`;
}

export function FreezeThreadsDialog({ threads, error, keptLangs, ai, isAiUnread, onView, onConfirm, onClose }: FreezeThreadsDialogProps) {
  const t = useT();
  const [lang] = useLang();
  const count = threads.length;
  const isUnknown = error !== null;
  let title = t(ai ? "review.freeze.ai-title" : "review.freeze.ai-unread-title");
  if (isUnknown) title = t("review.freeze.unknown-title");
  else if (count > 0) title = t(count === 1 ? "review.freeze.title-1" : "review.freeze.title", { n: count });
  else if (keptLangs.length > 0) title = t("review.freeze.kept-title");
  return (
    <Modal
      title={title}
      onClose={onClose}
      testId="freeze-open-threads-dialog"
      footer={
        <>
          {onView && count > 0 ? (
            <Button data-testid="freeze-open-threads-view" className="mr-auto" onClick={onView}>
              {t("review.freeze.view")}
            </Button>
          ) : null}
          <Button data-testid="freeze-open-threads-cancel" onClick={onClose}>
            {t("common.cancel")}
          </Button>
          <Button variant="primary" data-testid="freeze-open-threads-confirm" onClick={onConfirm}>
            {t("review.freeze.confirm")}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3 text-sm">
        {keptLangs.length > 0 ? <p data-testid="freeze-kept-text" className="text-warn">{t("review.freeze.kept", { langs: keptLangs.map((keptLang) => t(`lang.${keptLang}`)).join(", ") })}</p> : null}
        {isAiUnread ? (
          <p data-testid="freeze-ai-unread" className="text-warn">
            {t("review.freeze.ai-unread")}
          </p>
        ) : null}
        {ai ? (
          <div data-testid="freeze-ai" className="flex flex-col gap-0.5">
            {ai.suspects > 0 ? (
              <p data-testid="freeze-ai-suspects" className="font-medium">
                {t("review.freeze.ai-suspects", { n: ai.suspects })}
              </p>
            ) : null}
            {ai.unseen > 0 ? (
              <p data-testid="freeze-ai-unseen" className="font-medium">
                {t("review.freeze.ai-unseen", { n: ai.unseen })}
              </p>
            ) : null}
            <p className="text-xs text-ink-3">{t("review.freeze.ai-body")}</p>
          </div>
        ) : null}
        {isUnknown ? <p data-testid="freeze-open-threads-unknown">{t("review.freeze.unknown", { reason: describeApiError(error, t) })}</p> : null}
        {count > 0 ? (
          <>
            <p className="text-ink-2">{t("review.freeze.body")}</p>
            <div className="flex flex-col gap-1.5">
              <p className="font-medium">
                {t("review.open-comments")} <span data-testid="freeze-open-threads-count">{count}</span>
              </p>
              <ul className="divide-y divide-line rounded-md border border-line">
                {threads.slice(0, LISTED_THREADS).map((thread) => (
                  <li key={thread.id} data-testid={`freeze-open-threads-item-${thread.id}`} className="flex items-baseline gap-2 px-3 py-1.5">
                    <span className="shrink-0 rounded-sm border border-line-2 px-1 text-xs text-ink-2">{t(`lang.${thread.lang}`)}</span>
                    <span className="line-clamp-2 min-w-0 flex-1 [overflow-wrap:anywhere]">{describeThread(thread, lang, t)}</span>
                    {thread.kind === "suggestion" ? <span className="shrink-0 text-xs text-ink-3">{t("review.suggestion")}</span> : null}
                  </li>
                ))}
              </ul>
              {count > LISTED_THREADS ? <p className="text-xs text-ink-3">{t("review.freeze.more", { n: count - LISTED_THREADS })}</p> : null}
            </div>
          </>
        ) : null}
      </div>
    </Modal>
  );
}
