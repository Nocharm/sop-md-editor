// 점검 보고서 — /documents/[id]/revisions/[rid]/report(설계 S16). 이 개정을 확정하려면 무엇이 남았는지를 고리와 세 수, 표 하나로 보이고, 누르면 고칠 자리로 간다.
// 무엇이 남았는지는 서버가 정한다(확정이 거절하는 까닭과 같은 판정). 고치고 돌아오거나 탭으로 돌아오면 다시 점검한다. PDF는 브라우저의 인쇄다 — 접힌 것까지 모두 찍고 단추는 뺀다.
"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";

import { LangTabs, type LangTabTarget } from "@/components/editor/lang-tabs";
import { PageHeader } from "@/components/page-header";
import { ReportHelpPanel } from "@/components/report/report-help";
import { ReportItems } from "@/components/report/report-items";
import { ReportSummary } from "@/components/report/report-summary";
import { Button, buttonClass } from "@/components/ui/button";
import { Icon } from "@/components/ui/icons";
import { StatusChip } from "@/components/ui/status-chip";
import { describeApiError } from "@/lib/api";
import { getAiState, setPairCheckDismissed } from "@/lib/api-ai";
import { getRevision, type DocLang } from "@/lib/api-documents";
import { getReport, type ReportGroup } from "@/lib/api-report";
import { describeListTime, formatDateTime, formatRevisionLabel } from "@/lib/documents-model";
import { useT } from "@/lib/i18n";
import { buildDraftsHref, buildPairsHref, buildSourceHref } from "@/lib/lang-switch-model";
import { pickChapter, type ChapterPick } from "@/lib/report-model";
import { useApiResource } from "@/lib/use-api-resource";
import { useKeptResource } from "@/lib/use-kept-resource";
import { useKstToday } from "@/lib/use-kst-today";
import { useOnVisible } from "@/lib/use-on-visible";

const DRAFTABLE: ReadonlySet<string> = new Set(["pair_missing", "pair_same_text", "pair_wrong_lang"]); // AI 초안으로 풀 수 있는 묶음

export default function ReportPage() {
  const t = useT();
  const today = useKstToday();
  const params = useParams<{ id: string; rid: string }>();
  const router = useRouter();
  const revisionId = Number(params.rid);
  const { data: revision } = useApiResource(`revision-${revisionId}`, () => getRevision(revisionId));
  const report = useKeptResource(`report-${revisionId}`, () => getReport(revisionId));
  const langs: DocLang[] = revision ? revision.sources.map((source) => source.lang) : [];
  const ai = useApiResource(`ai-${revisionId}-${langs.length}`, () => (langs.length > 1 ? getAiState(revisionId) : Promise.resolve(null)));
  const [picked, setPicked] = useState<ChapterPick>(undefined);
  const [isDismissing, setIsDismissing] = useState(false);
  const [failure, setFailure] = useState<{ error: unknown } | null>(null);
  useOnVisible(report.reload);

  const { data } = report;
  const hasHelp = data !== null && data.groups.length > 0 && ai.data?.is_on === true && ai.data.can_check; // 켜져 있고 물을 수 있는 사람일 때만
  const groups = data ? pickChapter(data.groups, picked) : [];
  const draftable = groups.find(({ code }) => DRAFTABLE.has(code))?.code; // 번역 제안은 판 전체에 한 번이라 단추도 첫 묶음에만

  async function handleDismiss(checkId: number) {
    setIsDismissing(true);
    setFailure(null);
    try {
      await setPairCheckDismissed(checkId, true);
      report.reload();
    } catch (error) {
      setFailure({ error });
    } finally {
      setIsDismissing(false);
    }
  }

  function handleTab(target: LangTabTarget) {
    if (target === "pairs") router.push(buildPairsHref(params.id, revisionId));
    else if (target !== "report") router.push(buildSourceHref(params.id, revisionId, target, 0));
  }

  function buildAction(group: ReportGroup) {
    const first = group.items.find((item) => item.block_id !== null)?.block_id;
    if (!first) return null;
    if (group.code === "ai_draft") {
      return (
        <Link href={buildDraftsHref(params.id, revisionId, first)} data-testid="report-open-drafts" className={buttonClass("accent", "sm")}>
          <Icon name="translate" className="size-3.5" />
          {t("report.open-drafts")}
        </Link>
      );
    }
    if (group.code !== draftable || !ai.data?.is_on || ai.data.drafts.every((work) => work.blocks === 0)) return null;
    return (
      <Link href={buildPairsHref(params.id, revisionId, first)} data-testid={`report-make-drafts-${group.code}`} className={buttonClass("accent", "sm")}>
        <Icon name="translate" className="size-3.5" />
        {t("report.make-drafts")}
      </Link>
    );
  }

  return (
    <section className="flex flex-col gap-5">
      <p className="-mb-3 hidden text-sm font-medium text-ink-2 print:block">{t("report.title")}</p>
      <PageHeader
        testId="report-header"
        crumbs={[
          { label: t("rail.documents"), href: "/" },
          { label: revision?.document.doc_no ?? t("docs.no-number"), href: `/documents/${params.id}`, testId: "report-back" },
        ]}
        title={revision ? revision.document.title : t("report.title")}
        meta={
          revision ? (
            <>
              <span className="font-mono text-xs [overflow-wrap:anywhere] text-ink-2">{revision.document.doc_no ?? t("docs.no-number")}</span>
              <span className="text-ink-2">{formatRevisionLabel(revision, t)}</span>
              <StatusChip state={revision.state} testId="revision-state" />
              <span className="contents print:hidden">
                <LangTabs langs={langs} addable={[]} current="report" busy={false} onSelect={handleTab} onAdd={() => undefined} />
              </span>
            </>
          ) : null
        }
        actions={
          <span className="flex items-center gap-2">
            {data ? (
              <span data-testid="report-made-at" title={formatDateTime(data.made_at)} className="mr-1 inline-flex items-center gap-1 text-xs text-ink-3 tabular-nums">
                <Icon name="clock" className="size-3.5" />
                <span className="print:hidden">{describeListTime(data.made_at, today, t)}</span>
                <span className="hidden print:inline">{formatDateTime(data.made_at)}</span>
              </span>
            ) : null}
            <Button data-testid="report-reload" disabled={report.isFetching} onClick={report.reload} className="print:hidden">
              <Icon name="refresh" />
              {t("report.reload")}
            </Button>
            <Button data-testid="report-print" disabled={!data} title={t("report.print-hint")} onClick={() => window.print()} className="print:hidden">
              <Icon name="download" />
              {t("report.print")}
            </Button>
          </span>
        }
      />
      {report.error || failure ? (
        <p data-testid="report-error" role="alert" className="text-sm text-danger">
          {describeApiError(failure ? failure.error : report.error, t)}
        </p>
      ) : null}
      {report.isLoading ? <p className="text-ink-3">{t("common.loading")}</p> : null}
      {data ? (
        <div className={hasHelp ? "grid items-start gap-5 xl:grid-cols-[minmax(0,1fr)_21rem] print:block" : ""}>
          <div className="flex min-w-0 flex-col gap-5">
            <ReportSummary report={data} isDraft={revision?.state !== "frozen" && revision?.state !== "published"} />
            {data.groups.length > 0 ? (
              <ReportItems
                groups={groups}
                total={data.groups.reduce((sum, group) => sum + group.count, 0)}
                chapters={data.chapters}
                picked={picked}
                onPick={setPicked}
                documentId={params.id}
                revisionId={revisionId}
                buildAction={buildAction}
                onDismiss={ai.data?.can_check ? handleDismiss : null}
                isDismissing={isDismissing}
              />
            ) : null}
            {data.groups.length === 0 ? (
              <p data-testid="report-clean" className="flex items-center gap-2 text-sm text-ink-2">
                <Icon name="check" className="text-ink-3" />
                {t("report.clean")}
              </p>
            ) : null}
          </div>
          {hasHelp ? <ReportHelpPanel documentId={params.id} revisionId={revisionId} report={data} writable={(ai.data?.drafts ?? []).map((work) => work.lang)} onChanged={report.reload} /> : null}
        </div>
      ) : null}
    </section>
  );
}
