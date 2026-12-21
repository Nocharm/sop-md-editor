// 판 목록 — 판마다 상태 · Rev. · 날짜, 언어별 작성자(넘기기 단추는 지금 작성자나 관리자에게만)와 열기.
"use client";

import Link from "next/link";
import { useState } from "react";

import type { DocLang, DocumentDetail } from "@/lib/api-documents";
import { displayPersonName, formatDateTime, formatRevisionLabel } from "@/lib/documents-model";
import { useLang, useT } from "@/lib/i18n";
import type { Me } from "@/lib/use-me";

import { AuthorChangeModal } from "./author-change-modal";

interface RevisionListProps {
  document: DocumentDetail;
  me: Me | null;
  onChanged: () => void;
}

interface HandoverTarget {
  revisionId: number;
  lang: DocLang;
}

export function RevisionList({ document, me, onChanged }: RevisionListProps) {
  const t = useT();
  const [uiLang] = useLang();
  const [target, setTarget] = useState<HandoverTarget | null>(null);

  return (
    <>
      <ul data-testid="revision-list" className="flex flex-col gap-3">
        {document.revisions.map((revision) => {
          const latestUpdate = revision.sources.map((source) => source.updated_at).sort().at(-1);
          return (
          <li key={revision.id} data-testid={`revision-row-${revision.id}`} className="rounded-lg border border-line bg-surface p-4">
            <div className="flex items-baseline gap-3">
              <span className="font-medium">{formatRevisionLabel(revision, t)}</span>
              {latestUpdate ? <span className="text-xs text-ink-3">{formatDateTime(latestUpdate, uiLang)}</span> : null}
            </div>
            <ul className="mt-2 flex flex-col gap-1 text-sm">
              {revision.sources.map((source) => {
                const canHandOver = me !== null && (me.login_id === source.author_login || me.is_sysadmin);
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
