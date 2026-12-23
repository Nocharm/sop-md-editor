// 개정 이력 — 판마다 한 줄: Rev. · 상태 · 언제 무엇이 됐는지, 오른쪽에 EQUIS의 어느 버전인지와 앞 판과 비교 · 열기. 아래 작은 줄은 언어마다의 작성자(넘기기 단추는 초안의 지금 작성자나 관리자에게만). 판 단추는 위의 카드(document-progress) 한 곳이다.
"use client";

import Link from "next/link";
import { useState } from "react";

import { ImportedChip } from "@/components/imports/imported-chip";
import { RoundChip } from "@/components/review/round-chip";
import { buttonClass } from "@/components/ui/button";
import { StatusChip } from "@/components/ui/status-chip";
import type { DocLang, DocumentDetail, RevisionDetail } from "@/lib/api-documents";
import { buildPreviousCompareHref } from "@/lib/compare-model";
import { describeListTime, displayPersonName, formatDateTime, formatRevisionLabel } from "@/lib/documents-model";
import { useLang, useT, type Translate } from "@/lib/i18n";
import { orderLangs } from "@/lib/lang-switch-model";
import { useKstToday } from "@/lib/use-kst-today";
import type { Me } from "@/lib/use-me";

import { AuthorChangeModal } from "./author-change-modal";

interface HandoverTarget {
  revisionId: number;
  lang: DocLang;
}

/** 언제 무엇이 됐는지 한 마디 — 발행이면 승인일 · 시행일, 확정이면 확정한 날, 초안이면 마지막으로 고친 때 */
function describeMoment(revision: RevisionDetail, today: string, t: Translate): string {
  if (revision.state === "published" && revision.approved_on && revision.effective_on) return t("revision.dates", { approved: revision.approved_on, effective: revision.effective_on });
  if (revision.state === "frozen" && revision.frozen_at) return t("revision.confirmed-at", { at: describeListTime(revision.frozen_at, today, t) });
  const latest = revision.sources.map((source) => source.updated_at).sort().at(-1);
  return latest ? t("revision.edited-at", { at: describeListTime(latest, today, t) }) : "";
}

function EquisChip({ revision }: { revision: RevisionDetail }) {
  const t = useT();
  const match = revision.equis_match;
  if (!match) return null;
  const isCurrent = match.state === "current";
  return (
    <span
      data-testid={`revision-equis-${revision.id}`}
      data-state={match.state}
      className={`inline-flex h-5.5 items-center gap-1.5 rounded-md border px-2 text-xs font-medium whitespace-nowrap before:size-1.5 before:rounded-full before:bg-current ${isCurrent ? "border-status-published-line bg-status-published-bg text-status-published-ink" : "border-line-2 bg-surface text-ink-2"}`}
    >
      {isCurrent ? t("equis.current") : t("equis.in-progress", { status: match.status })}
    </span>
  );
}

interface RevisionListProps {
  document: DocumentDetail;
  me: Me | null;
  onChanged: () => void;
}

export function RevisionList({ document, me, onChanged }: RevisionListProps) {
  const t = useT();
  const [uiLang] = useLang();
  const today = useKstToday();
  const [target, setTarget] = useState<HandoverTarget | null>(null);
  const checkedAt = document.equis?.checked_at ?? null;

  return (
    <section className="rounded-md border border-line bg-surface">
      <header className="flex flex-wrap items-center gap-x-4 gap-y-1 border-b border-line px-5 py-3">
        <h2 className="flex-1 text-base font-semibold">{t("revisions.title")}</h2>
        {checkedAt ? (
          <span className="text-xs text-ink-3" title={formatDateTime(checkedAt)}>
            {t("equis.checked-at", { at: describeListTime(checkedAt, today, t) })}
          </span>
        ) : null}
      </header>
      <ul data-testid="revision-list" className="divide-y divide-line">
        {document.revisions.map((revision) => {
          const compareHref = buildPreviousCompareHref(revision, uiLang);
          const href = `/documents/${document.id}/revisions/${revision.id}`;
          return (
            <li key={revision.id} data-testid={`revision-row-${revision.id}`} className="flex flex-col gap-2 px-5 py-3.5">
              <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
                <span className="min-w-20 text-[17px] font-semibold tracking-tight tabular-nums">{formatRevisionLabel(revision, t)}</span>
                <span className="flex flex-wrap items-center gap-1.5">
                  <StatusChip state={revision.state} testId={`revision-state-${revision.id}`} />
                  {revision.imported && !revision.imported.is_confirmed && revision.state === "draft" ? <ImportedChip testId={`revision-imported-${revision.id}`} /> : null}
                  {revision.review.round ? <RoundChip round={revision.review.round} testId={`revision-round-${revision.id}`} /> : null}
                </span>
                <span data-testid={`revision-dates-${revision.id}`} className="text-sm text-ink-2 tabular-nums">
                  {describeMoment(revision, today, t)}
                </span>
                <span className="ml-auto flex flex-wrap items-center gap-2">
                  <EquisChip revision={revision} />
                  {compareHref ? (
                    <Link href={compareHref} data-testid={`revision-compare-${revision.id}`} className={buttonClass("secondary", "sm")}>
                      {t("compare.previous", { rev: revision.previous?.rev ?? "-" })}
                    </Link>
                  ) : null}
                  <Link href={href} data-testid={`revision-open-${revision.id}`} className={buttonClass("secondary", "sm")}>
                    {t("revision.open")}
                  </Link>
                </span>
              </div>
              <ul className="flex flex-wrap gap-x-6 gap-y-1 text-xs text-ink-3">
                {orderLangs(revision.sources.map((source) => source.lang)).map((lang) => {
                  const source = revision.sources.find((each) => each.lang === lang);
                  if (!source) return null;
                  const canHandOver = revision.state === "draft" && me !== null && (me.login_id === source.author_login || me.is_sysadmin); // 초안만 — 아니면 서버가 409 revision_not_draft
                  return (
                    <li key={lang} className="flex items-center gap-2">
                      <Link href={`${href}?lang=${lang}`} data-testid={`revision-open-${revision.id}-${lang}`} className="font-medium text-ink-2 hover:underline">
                        {t(`lang.${lang}`)}
                      </Link>
                      <span data-testid={`revision-author-${revision.id}-${lang}`}>{displayPersonName({ korean_name: "", name: source.author_name, login_id: source.author_login })}</span>
                      {canHandOver ? (
                        <button
                          type="button"
                          data-testid={`author-change-${revision.id}-${lang}`}
                          onClick={() => setTarget({ revisionId: revision.id, lang })}
                          className="text-accent hover:underline"
                        >
                          {t("revision.change-author")}
                        </button>
                      ) : null}
                    </li>
                  );
                })}
              </ul>
            </li>
          );
        })}
      </ul>
      {target ? <AuthorChangeModal revisionId={target.revisionId} lang={target.lang} onClose={() => setTarget(null)} onChanged={onChanged} /> : null}
    </section>
  );
}
