// 검토 화면 — /documents/[id]/revisions/[rid]/review?lang=ko|en&thread=<의견 id>. lang이 없거나 그 언어 원문이 없으면 화면 언어, 그것도 없으면 첫 원문(메일 고리에는 lang이 없다). 판을 읽어 ReviewScreen에 넘기고 언어를 주소로 옮긴다.
"use client";

import { useParams, useRouter, useSearchParams } from "next/navigation";

import { ReviewScreen } from "@/components/review/review-screen";
import { describeApiError } from "@/lib/api";
import { getRevision } from "@/lib/api-documents";
import { useLang, useT } from "@/lib/i18n";
import { buildReviewHref, pickReviewLang } from "@/lib/review-model";
import { useKeptResource } from "@/lib/use-kept-resource";

export default function ReviewPage() {
  const t = useT();
  const [uiLang] = useLang();
  const params = useParams<{ id: string; rid: string }>();
  const searchParams = useSearchParams();
  const router = useRouter();
  const revisionId = Number(params.rid);
  // 탭으로 돌아와 다시 읽다 끊겨도 화면(쓰던 의견)이 내려가지 않게 — use-api-resource는 실패하면 자료를 비운다
  const { data: revision, error, isLoading, reload } = useKeptResource(`revision-${revisionId}`, () => getRevision(revisionId));
  const lang = revision ? pickReviewLang(revision.sources.map((source) => source.lang), searchParams.get("lang"), uiLang) : null;
  const requestedThread = searchParams.get("thread");

  if (revision && lang) {
    return (
      <ReviewScreen
        revision={revision}
        lang={lang}
        requestedThreadId={requestedThread !== null && /^\d+$/.test(requestedThread) ? Number(requestedThread) : null}
        onReloadRevision={reload}
        onOpenLang={(next) => router.push(buildReviewHref(params.id, revisionId, next))}
      />
    );
  }
  return (
    <section>
      {isLoading ? <p data-testid="review-loading" className="text-ink-3">{t("common.loading")}</p> : null}
      {error ? <p data-testid="review-error" className="text-danger">{describeApiError(error, t)}</p> : null}
      {revision ? <p data-testid="review-no-source" className="text-ink-3">{t("rule.source_not_found")}</p> : null}
    </section>
  );
}
