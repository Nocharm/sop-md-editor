// 홈의 "검토 요청" — 나에게 열린 차수(안 끝낸 것 먼저, 마감 가까운 차례는 서버가). 없으면 아무것도 안 보이고, 줄 전체가 검토 화면으로 가는 고리.
"use client";

import Link from "next/link";

import { describeApiError } from "@/lib/api";
import { listAssigned, type AssignedView } from "@/lib/api-review";
import { displayPersonNameForLang, formatRevisionLabel } from "@/lib/documents-model";
import { useLang, useT, type Lang } from "@/lib/i18n";
import { buildReviewHref, countDaysLeft, describeDaysLeft, formatShortDate, pickReviewLang } from "@/lib/review-model";
import { useApiResource } from "@/lib/use-api-resource";
import { useKstToday } from "@/lib/use-kst-today";

const CHIP_CLASS = "inline-flex h-5 items-center rounded-md rounded-l-none border border-l-2 border-line-2 bg-surface px-1.5 text-xs font-medium whitespace-nowrap";

interface RequestRowProps {
  request: AssignedView;
  lang: Lang;
  today: string;
}

function RequestRow({ request, lang, today }: RequestRowProps) {
  const t = useT();
  const { document: doc, round, revision_id: revisionId } = request;
  const daysLeft = countDaysLeft(round.due_on, today);
  const days = describeDaysLeft(daysLeft);
  const isDone = request.done_at !== null;
  const dueText = daysLeft === 0 ? t(days.key) : `${t("review.due", { due: formatShortDate(round.due_on, today) })} · ${t(days.key, days.args)}`;
  return (
    // 줄 전체가 고리 — 제목 고리의 ::after가 줄을 덮는다(문서 목록의 줄과 같게)
    <li className="relative flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2.5 hover:bg-hover focus-within:bg-hover">
      <Link
        href={buildReviewHref(doc.id, revisionId, pickReviewLang(request.langs, null, lang) ?? undefined)}
        data-testid={`review-request-${revisionId}`}
        data-done={isDone ? "true" : "false"}
        className="min-w-0 font-medium [overflow-wrap:anywhere] after:absolute after:inset-0 after:content-['']"
      >
        {doc.title}
      </Link>
      <span className="font-mono text-xs text-ink-3 [overflow-wrap:anywhere]">{doc.doc_no ?? t("docs.no-number")}</span>
      <span className="text-xs whitespace-nowrap text-ink-2">
        {formatRevisionLabel(request, t)} · R{round.no}
      </span>
      <span className="min-w-0 text-xs text-ink-3 [overflow-wrap:anywhere]">{t("review.requested-by", { name: displayPersonNameForLang(request.requested_by, lang) })}</span>
      <span className="ml-auto flex flex-wrap gap-1.5">
        {isDone ? <span className={`${CHIP_CLASS} border-l-status-published-ink text-ink-2`}>{t("review.finished")}</span> : null}
        <span className={`${CHIP_CLASS} ${daysLeft < 0 && !isDone ? "border-l-warn text-warn" : "text-ink-2"}`}>{dueText}</span>
      </span>
    </li>
  );
}

export function ReviewRequests() {
  const t = useT();
  const [lang] = useLang();
  const today = useKstToday();
  const { data, error } = useApiResource("review-assigned", listAssigned);

  if (error) {
    return (
      <p data-testid="review-requests-error" role="status" className="text-xs text-warn">
        {t("review.requests-error", { reason: describeApiError(error, t) })}
      </p>
    );
  }
  if (!data || data.length === 0) return null; // 읽는 동안에도 자리를 잡지 않는다 — 검토를 부탁받지 않은 사람이 대부분이다
  return (
    <section data-testid="review-requests" aria-label={t("review.requests")} className="flex flex-col gap-1.5">
      <h2 className="text-sm font-semibold">
        {t("review.requests")} <span className="text-ink-3">{data.length}</span>
      </h2>
      <ul className="divide-y divide-line rounded-md border border-line bg-surface text-sm">
        {data.map((request) => (
          <RequestRow key={request.round.id} request={request} lang={lang} today={today} />
        ))}
      </ul>
    </section>
  );
}
