// 점검 보고서 — /documents/[id]/revisions/[rid]/report(설계 S16). 이 개정을 확정하려면 무엇이 남았는지를 장마다의 수와 종류마다의 글로 보이고, 누르면 고칠 자리로 간다.
// 무엇이 남았는지는 서버가 정한다(확정이 거절하는 까닭과 같은 판정). 고치고 돌아오거나 탭으로 돌아오면 다시 점검한다. PDF는 브라우저의 인쇄다 — 접힌 것까지 모두 찍고 단추는 뺀다.
"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";

import { LangTabs, type LangTabTarget } from "@/components/editor/lang-tabs";
import { PageHeader } from "@/components/page-header";
import { ReportChapters } from "@/components/report/report-chapters";
import { ReportGroupSection } from "@/components/report/report-group";
import { ReportHelpPanel } from "@/components/report/report-help";
import { ReportSummary } from "@/components/report/report-summary";
import { Button, buttonClass } from "@/components/ui/button";
import { Icon } from "@/components/ui/icons";
import { StatusChip } from "@/components/ui/status-chip";
import { describeApiError } from "@/lib/api";
import { getAiState, setPairCheckDismissed } from "@/lib/api-ai";
import { getRevision, type DocLang } from "@/lib/api-documents";
import { getReport, type ReportGroup } from "@/lib/api-report";
import { formatDateTime, formatRevisionLabel } from "@/lib/documents-model";
import { useLang, useT } from "@/lib/i18n";
import { buildDraftsHref, buildPairsHref, buildSourceHref } from "@/lib/lang-switch-model";
import { pickChapter, pickName, type ChapterPick } from "@/lib/report-model";
import { useApiResource } from "@/lib/use-api-resource";
import { useKeptResource } from "@/lib/use-kept-resource";
import { useOnVisible } from "@/lib/use-on-visible";

const DRAFTABLE: ReadonlySet<string> = new Set(["pair_missing", "pair_same_text", "pair_wrong_lang"]); // AI 초안으로 풀 수 있는 묶음

export default function ReportPage() {
  const t = useT();
  const [uiLang] = useLang();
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
  const chapter = picked === undefined ? undefined : data?.chapters.find((each) => each.id === picked);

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
        <Link href={buildDraftsHref(params.id, revisionId, first)} data-testid="report-open-drafts" className={buttonClass("accent")}>
          <Icon name="translate" />
          {t("report.open-drafts")}
        </Link>
      );
    }
    if (!DRAFTABLE.has(group.code) || !ai.data?.is_on || ai.data.drafts.every((work) => work.blocks === 0)) return null;
    return (
      <Link href={buildPairsHref(params.id, revisionId, first)} data-testid={`report-make-drafts-${group.code}`} className={buttonClass("accent")}>
        <Icon name="translate" />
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
              <span className="font-mono text-xs [overflow-wrap:anywhere]">{revision.document.doc_no ?? t("docs.no-number")}</span>
              <span aria-hidden="true">·</span>
              <span>{formatRevisionLabel(revision, t)}</span>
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
              <span data-testid="report-made-at" className="mr-1 text-sm text-ink-3">
                {t("report.made-at", { at: formatDateTime(data.made_at) })}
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
        <div className={hasHelp ? "grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_22rem] print:block" : ""}>
          <div className="flex min-w-0 flex-col gap-6">
            <ReportSummary report={data} isDraft={revision?.state !== "frozen" && revision?.state !== "published"} />
            <ReportChapters chapters={data.chapters} picked={picked} onPick={setPicked} />
            {chapter ? (
              <p data-testid="report-picked" role="status" className="flex items-center gap-3 text-sm text-ink-2 print:hidden">
                {t("report.picked", { name: chapter.id === null ? t("report.place.head") : `${chapter.number} ${pickName(chapter.names, uiLang)}` })}
                <Button size="sm" data-testid="report-pick-clear" onClick={() => setPicked(undefined)}>
                  {t("report.show-all")}
                </Button>
              </p>
            ) : null}
            {groups.map((group) => (
              <ReportGroupSection
                key={`${group.severity}-${group.code}`}
                group={group}
                documentId={params.id}
                revisionId={revisionId}
                action={buildAction(group)}
                onDismiss={ai.data?.can_check ? handleDismiss : null}
                isDismissing={isDismissing}
              />
            ))}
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
