// 판 목록 — 판마다 상태 · 검토 차수 · Rev. · 날짜 · 판 단추(서버 actions), 언어별 작성자(넘기기 단추는 초안의 지금 작성자나 관리자에게만)와 열기.
"use client";

import Link from "next/link";
import { useState } from "react";

import type { DocLang, DocumentDetail } from "@/lib/api-documents";
import { buildPreviousCompareHref } from "@/lib/compare-model";
import { displayPersonName, formatDateTime, formatRevisionLabel } from "@/lib/documents-model";
import { useLang, useT } from "@/lib/i18n";
import type { ThreadView } from "@/lib/api-review";
import type { FreezeBlocker } from "@/lib/api-revisions";
import type { Me } from "@/lib/use-me";

import { ImportedChip } from "@/components/imports/imported-chip";
import { RoundChip } from "@/components/review/round-chip";
import { RevisionActions } from "@/components/revisions/revision-actions";
import { RevisionDates } from "@/components/revisions/revision-dates";
import { StatusChip } from "@/components/ui/status-chip";

import { AuthorChangeModal } from "./author-change-modal";

interface RevisionListProps {
  document: DocumentDetail;
  me: Me | null;
  onChanged: () => void;
  onOpenedNext: (revisionId: number) => void;
  onOpenSource?: (revisionId: number, blocker: FreezeBlocker) => void; // 얼림이 막혔을 때 그 줄로 — 없으면 막힘 목록만 보인다
  onOpenThread?: (revisionId: number, thread: ThreadView) => void; // 얼리기 앞의 "의견 보기" — 없으면 그 단추가 없다
}

interface HandoverTarget {
  revisionId: number;
  lang: DocLang;
}

export function RevisionList({ document, me, onChanged, onOpenedNext, onOpenSource, onOpenThread }: RevisionListProps) {
  const t = useT();
  const [uiLang] = useLang();
  const [target, setTarget] = useState<HandoverTarget | null>(null);

  return (
    <>
      <ul data-testid="revision-list" className="flex flex-col gap-3">
        {document.revisions.map((revision) => {
          const latestUpdate = revision.sources.map((source) => source.updated_at).sort().at(-1);
          const compareHref = buildPreviousCompareHref(revision, uiLang);
          return (
          <li key={revision.id} data-testid={`revision-row-${revision.id}`} className="rounded-md border border-line bg-surface p-4">
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
              <span className="font-medium">{formatRevisionLabel(revision, t)}</span>
              <StatusChip state={revision.state} testId={`revision-state-${revision.id}`} />
              {revision.imported && !revision.imported.is_confirmed && revision.state === "draft" ? <ImportedChip testId={`revision-imported-${revision.id}`} /> : null}
              {revision.review.round ? <RoundChip round={revision.review.round} testId={`revision-round-${revision.id}`} /> : null}
              {latestUpdate ? <span className="text-xs text-ink-3">{formatDateTime(latestUpdate)}</span> : null}
              <RevisionDates revision={revision} testId={`revision-dates-${revision.id}`} />
              <span className="flex-1" />
              {compareHref ? (
                <Link href={compareHref} data-testid={`revision-compare-${revision.id}`} className="text-sm whitespace-nowrap text-accent hover:underline">
                  {t("compare.previous", { rev: revision.previous?.rev ?? "—" })}
                </Link>
              ) : null}
              <RevisionActions
                key={`${revision.state}-${revision.actions.join()}`} // 답이 끊긴 뒤 다시 읽어 상태가 바뀌었으면 그때의 까닭 · 창은 지난 일이다
                revision={revision}
                onChanged={onChanged}
                onOpenedNext={onOpenedNext}
                onSelectBlocker={(blocker) => onOpenSource?.(revision.id, blocker)}
                onViewThreads={onOpenThread ? ([first]) => onOpenThread(revision.id, first) : undefined}
                testIdSuffix={String(revision.id)}
              />
            </div>
            <ul className="mt-2 flex flex-col gap-1 text-sm">
              {revision.sources.map((source) => {
                const canHandOver = revision.state === "draft" && me !== null && (me.login_id === source.author_login || me.is_sysadmin); // 초안만 — 아니면 서버가 409 revision_not_draft
                return (
                  <li key={source.lang} className="flex items-center gap-3">
                    <span className="w-16 text-ink-3">{t(`lang.${source.lang}`)}</span>
                    <span data-testid={`revision-author-${revision.id}-${source.lang}`}>
                      {displayPersonName({ korean_name: "", name: source.author_name, login_id: source.author_login })}
                    </span>
                    {canHandOver ? (
                      <button
                        type="button"
                        data-testid={`author-change-${revision.id}-${source.lang}`}
                        onClick={() => setTarget({ revisionId: revision.id, lang: source.lang })}
                        className="text-xs text-accent hover:underline"
                      >
                        {t("revision.change-author")}
                      </button>
                    ) : null}
                    <span className="flex-1" />
                    <Link
                      href={`/documents/${document.id}/revisions/${revision.id}?lang=${source.lang}`}
                      data-testid={`revision-open-${revision.id}-${source.lang}`}
                      className="text-accent hover:underline"
                    >
                      {t("revision.open")}
                    </Link>
                  </li>
                );
              })}
            </ul>
          </li>
          );
        })}
      </ul>
      {target ? (
        <AuthorChangeModal revisionId={target.revisionId} lang={target.lang} onClose={() => setTarget(null)} onChanged={onChanged} />
      ) : null}
    </>
  );
}
