// 판 하나의 원문 편집 화면 — ?lang=ko|en(없거나 그 언어 원문이 없으면 첫 원문). 왼쪽 칸이 원문, 오른쪽 칸은 미리보기 자리다.
"use client";

import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";

import { SourceEditor } from "@/components/editor/source-editor";
import { describeApiError } from "@/lib/api";
import { getRevision, getSource, type DocLang, type RevisionDetail } from "@/lib/api-documents";
import { formatRevisionLabel } from "@/lib/documents-model";
import { useT } from "@/lib/i18n";
import { useApiResource } from "@/lib/use-api-resource";

interface RevisionSourceProps {
  revision: RevisionDetail;
  lang: DocLang;
}

function RevisionSource({ revision, lang }: RevisionSourceProps) {
  const t = useT();
  const { data, error, reload } = useApiResource(`source-${revision.id}-${lang}`, () => getSource(revision.id, lang));
  if (error) return <p data-testid="editor-error" className="text-danger">{describeApiError(error, t)}</p>;
  if (!data) return <p data-testid="editor-loading" className="text-ink-3">{t("common.loading")}</p>;
  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
      <SourceEditor
        key={`${revision.id}-${lang}-${data.version}`}
        revisionId={revision.id}
        revisionState={revision.state}
        source={data}
        onReload={reload}
      />
    </div>
  );
}

export default function RevisionEditorPage() {
  const t = useT();
  const params = useParams<{ id: string; rid: string }>();
  const searchParams = useSearchParams();
  const revisionId = Number(params.rid);
  const { data: revision, error, isLoading } = useApiResource(`revision-${revisionId}`, () => getRevision(revisionId));
  const requested = searchParams.get("lang");
  const lang = revision ? (revision.sources.find((source) => source.lang === requested) ?? revision.sources[0])?.lang : undefined;

  return (
    <section className="flex flex-col gap-3">
      <Link href={`/documents/${params.id}`} data-testid="editor-back" className="text-sm text-accent hover:underline">
        {t("editor.back")}
      </Link>
      {error ? <p data-testid="editor-error" className="text-danger">{describeApiError(error, t)}</p> : null}
      {isLoading ? <p data-testid="editor-loading" className="text-ink-3">{t("common.loading")}</p> : null}
      {revision ? (
        <>
          <header data-testid="editor-header" className="flex flex-wrap items-baseline gap-3">
            <span className="font-mono text-xs text-ink-3">{revision.document.doc_no ?? t("docs.no-number")}</span>
            <h1 className="text-lg font-semibold">{revision.document.title}</h1>
            <span className="text-sm text-ink-2">{formatRevisionLabel(revision, t)}</span>
            {lang ? <span data-testid="editor-lang" className="text-sm text-ink-3">{t(`lang.${lang}`)}</span> : null}
          </header>
          {lang ? (
            <RevisionSource revision={revision} lang={lang} />
          ) : (
            <p data-testid="editor-no-source" className="text-ink-3">{t("rule.source_not_found")}</p>
          )}
        </>
      ) : null}
    </section>
  );
}
