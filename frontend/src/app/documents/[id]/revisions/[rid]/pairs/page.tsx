// 짝 보기 화면 — /documents/[id]/revisions/[rid]/pairs. 두 언어의 같은 블록을 한 행에 나란히(서버가 짝지은 행 그대로), 어긋난 행은 이전 · 다음으로 오간다.
// 칸을 두 번 누르면 그 언어 편집 화면의 그 줄로, 언어 탭은 고른 행의 그 언어 줄(없으면 0)로 간다.
"use client";

import { useParams, useRouter } from "next/navigation";
import { useMemo, useState } from "react";

import { PageHeader } from "@/components/page-header";
import { PairTable } from "@/components/pairs/pair-table";
import { LangTabs, type LangTabTarget } from "@/components/editor/lang-tabs";
import { Button } from "@/components/ui/button";
import { describeApiError } from "@/lib/api";
import { getRevision, type DocLang } from "@/lib/api-documents";
import { getPairs, type PairRow } from "@/lib/api-pairs";
import { formatRevisionLabel } from "@/lib/documents-model";
import { useT } from "@/lib/i18n";
import { buildSourceHref } from "@/lib/lang-switch-model";
import { listMismatchRows, stepMismatch } from "@/lib/pairs-model";
import { useApiResource } from "@/lib/use-api-resource";
import { useMediaBlobs, useMediaLoader } from "@/lib/use-media-blobs";

/** 그 행의 그 언어 줄 — 칸이 있으면 첫 줄, 빠졌으면 서버가 알린 넣을 자리(짝 없음 검사의 줄), 그것도 없으면 null */
function pickLine(row: PairRow, lang: DocLang): number | null {
  const side = row[lang];
  if (side) return side.line;
  return row.issues.find((issue) => issue.lang === lang && issue.code === "pair_missing")?.line ?? null;
}

export default function PairsPage() {
  const t = useT();
  const params = useParams<{ id: string; rid: string }>();
  const router = useRouter();
  const revisionId = Number(params.rid);
  const { data: revision } = useApiResource(`revision-${revisionId}`, () => getRevision(revisionId));
  const { data, error } = useApiResource(`pairs-${revisionId}`, () => getPairs(revisionId));
  const [selected, setSelected] = useState<number | null>(null);
  const [root, setRoot] = useState<HTMLDivElement | null>(null);
  const mediaLoader = useMediaLoader();
  useMediaBlobs(mediaLoader, root, data ? String(data.rows.length) : "");
  const rows = useMemo(() => data?.rows ?? [], [data]);
  const mismatchCount = useMemo(() => listMismatchRows(rows).length, [rows]);

  function openSource(lang: DocLang, line: number) {
    router.push(buildSourceHref(params.id, revisionId, lang, line));
  }

  function handleStep(direction: 1 | -1) {
    const next = stepMismatch(rows, selected, direction);
    if (next === null) return;
    setSelected(next);
    root?.querySelector(`[data-testid="pairs-row-${next}"]`)?.scrollIntoView({ block: "center" });
  }

  function handleOpen(index: number, lang: DocLang) {
    setSelected(index);
    const line = pickLine(rows[index], lang);
    if (line !== null) openSource(lang, line);
  }

  function handleTab(target: LangTabTarget) {
    if (target === "pairs") return;
    const row = selected === null ? undefined : rows[selected];
    openSource(target, (row ? pickLine(row, target) : null) ?? 0);
  }

  const langs: DocLang[] = revision ? revision.sources.map((source) => source.lang) : ["en", "ko"];
  return (
    <section className="flex flex-col gap-3">
      <PageHeader
        testId="pairs-header"
        crumbs={[
          { label: t("rail.documents"), href: "/" },
          { label: revision?.document.doc_no ?? t("docs.no-number"), href: `/documents/${params.id}`, testId: "pairs-back" },
        ]}
        title={revision ? revision.document.title : t("pairs.title")}
        meta={
          <>
            {revision ? <span>{formatRevisionLabel(revision, t)}</span> : null}
            <LangTabs langs={langs} addable={[]} current="pairs" busy={false} onSelect={handleTab} onAdd={() => undefined} />
          </>
        }
        actions={
          <span className="flex items-center gap-2 text-sm text-ink-3">
            <span data-testid="pairs-count">{t("pairs.count", { n: mismatchCount })}</span>
            <Button data-testid="pairs-prev" disabled={stepMismatch(rows, selected, -1) === null} onClick={() => handleStep(-1)}>
              {t("pairs.prev")}
            </Button>
            <Button data-testid="pairs-next" disabled={stepMismatch(rows, selected, 1) === null} onClick={() => handleStep(1)}>
              {t("pairs.next")}
            </Button>
          </span>
        }
      />
      {error ? (
        <p data-testid="pairs-error" className="text-danger">
          {describeApiError(error, t)}
        </p>
      ) : null}
      {!data && !error ? (
        <p data-testid="pairs-loading" className="text-ink-3">
          {t("common.loading")}
        </p>
      ) : null}
      {data ? (
        <div ref={setRoot}>
          <PairTable rows={rows} selected={selected} onSelect={setSelected} onOpen={handleOpen} />
        </div>
      ) : null}
    </section>
  );
}
