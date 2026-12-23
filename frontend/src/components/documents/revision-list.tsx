// 개정 — 판마다 한 줄: Rev. · 상태 · 언제 무엇이 됐는지와 EQUIS의 어느 버전인지(칩), 아래에 언어마다의 작성자(누르면 그 언어로 열린다). 열기 · 비교 · 작성자 변경은 줄에 올렸을 때 보인다(설계 S25). 판 단추는 위의 카드(document-progress) 한 곳이다.
"use client";

import Link from "next/link";
import { useState } from "react";

import { ImportedChip } from "@/components/imports/imported-chip";
import { RoundChip } from "@/components/review/round-chip";
import { RevisionDates } from "@/components/revisions/revision-dates";
import { buttonClass } from "@/components/ui/button";
import { IconButton } from "@/components/ui/icon-button";
import { Icon } from "@/components/ui/icons";
import { StatusChip } from "@/components/ui/status-chip";
import { Tag, tagClass } from "@/components/ui/tag";
import type { DocLang, DocumentDetail, RevisionDetail } from "@/lib/api-documents";
import { buildPreviousCompareHref } from "@/lib/compare-model";
import { describeListTime, displayPersonName, formatDateTime, formatRevisionLabel } from "@/lib/documents-model";
import { useLang, useT } from "@/lib/i18n";
import { orderLangs } from "@/lib/lang-switch-model";
import { useKstToday } from "@/lib/use-kst-today";
import type { Me } from "@/lib/use-me";

import { AuthorChangeModal } from "./author-change-modal";

interface HandoverTarget {
  revisionId: number;
  lang: DocLang;
}

/** 언제 무엇이 됐는지 — 발행이면 승인일 · 시행일, 확정이면 확정한 때, 초안이면 마지막으로 고친 때 */
function RevisionMoment({ revision }: { revision: RevisionDetail }) {
  const t = useT();
  const today = useKstToday();
  const testId = `revision-dates-${revision.id}`;
  if (revision.state === "published" && revision.approved_on) return <RevisionDates dates={revision} testId={testId} />;
  const isConfirmed = revision.state === "frozen" && revision.frozen_at !== null;
  const at = isConfirmed ? revision.frozen_at : revision.sources.map((source) => source.updated_at).sort().at(-1);
  if (!at) return null;
  const when = describeListTime(at, today, t);
  return (
    <span data-testid={testId} title={formatDateTime(at)} className="text-sm text-ink-3 tabular-nums">
      {isConfirmed ? when : t("revision.edited-at", { at: when })}
    </span>
  );
}

function EquisMatchTag({ revision }: { revision: RevisionDetail }) {
  const t = useT();
  const match = revision.equis_match;
  if (!match) return null;
  const isCurrent = match.state === "current";
  return (
    <Tag testId={`revision-equis-${revision.id}`} tone={isCurrent ? "ok" : "accent"} icon={isCurrent ? "check" : "clock"}>
      {isCurrent ? t("equis.current") : t("equis.in-progress", { status: match.status })}
    </Tag>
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
  const [target, setTarget] = useState<HandoverTarget | null>(null);

  return (
    <section className="rounded-md border border-line bg-surface">
      <header className="flex items-center gap-2.5 border-b border-line px-5 py-3">
        <h2 className="text-base font-semibold">{t("revisions.title")}</h2>
        <Tag>{document.revisions.length}</Tag>
      </header>
      <ul data-testid="revision-list" className="divide-y divide-line">
        {document.revisions.map((revision) => {
          const compareHref = buildPreviousCompareHref(revision, uiLang);
          const href = `/documents/${document.id}/revisions/${revision.id}`;
          return (
            <li key={revision.id} data-testid={`revision-row-${revision.id}`} className="reveal-row flex flex-col gap-2 px-5 py-3 hover:bg-hover/60">
              <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
                <span className="text-[17px] font-semibold tracking-tight tabular-nums">{formatRevisionLabel(revision, t)}</span>
                <span className="flex flex-wrap items-center gap-1.5">
                  <StatusChip state={revision.state} testId={`revision-state-${revision.id}`} />
                  {revision.imported && !revision.imported.is_confirmed && revision.state === "draft" ? <ImportedChip testId={`revision-imported-${revision.id}`} /> : null}
                  {revision.review.round ? <RoundChip round={revision.review.round} testId={`revision-round-${revision.id}`} /> : null}
                  <EquisMatchTag revision={revision} />
                </span>
                <RevisionMoment revision={revision} />
                <span className="ml-auto flex items-center gap-1.5">
                  {compareHref ? (
                    <Link href={compareHref} data-testid={`revision-compare-${revision.id}`} title={t("compare.previous", { rev: revision.previous?.rev ?? "-" })} className={`reveal ${buttonClass("secondary", "sm")}`}>
                      <Icon name="compare" className="size-3.5" />
                      {t("compare.previous-short")}
                    </Link>
                  ) : null}
                  <Link href={href} data-testid={`revision-open-${revision.id}`} className={`reveal ${buttonClass("secondary", "sm")}`}>
                    {t("revision.open")}
                  </Link>
                </span>
              </div>
              <ul className="flex flex-wrap items-center gap-1.5">
                {orderLangs(revision.sources.map((source) => source.lang)).map((lang) => {
                  const source = revision.sources.find((each) => each.lang === lang);
                  if (!source) return null;
                  const canHandOver = revision.state === "draft" && me !== null && (me.login_id === source.author_login || me.is_sysadmin); // 초안만 — 아니면 서버가 409 revision_not_draft
                  return (
                    <li key={lang} className="flex items-center gap-0.5">
                      <Link href={`${href}?lang=${lang}`} data-testid={`revision-open-${revision.id}-${lang}`} title={t("revision.open-lang", { lang: t(`lang.${lang}`) })} className={`${tagClass()} hover:border-ink-4 hover:text-ink`}>
                        <span className="font-semibold uppercase">{lang}</span>
                        <span data-testid={`revision-author-${revision.id}-${lang}`}>{displayPersonName({ korean_name: "", name: source.author_name, login_id: source.author_login })}</span>
                      </Link>
                      {canHandOver ? (
                        <IconButton icon="edit" size="xs" label={t("revision.change-author")} data-testid={`author-change-${revision.id}-${lang}`} onClick={() => setTarget({ revisionId: revision.id, lang })} className="reveal" />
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
