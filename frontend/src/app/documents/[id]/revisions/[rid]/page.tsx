// 판 하나의 원문 편집 화면 — ?lang=ko|en(없거나 그 언어 원문이 없으면 첫 원문). 왼쪽 원문 · 오른쪽 미리보기 · 아래 검사 칸은 SourceEditor가 그린다.
"use client";

import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";

import { SourceEditor } from "@/components/editor/source-editor";
import { PublishedBanner } from "@/components/revisions/published-banner";
import { describeApiError } from "@/lib/api";
import { getRevision, getSource, type DocLang, type RevisionDetail, type RevisionState } from "@/lib/api-documents";
import { formatRevisionLabel } from "@/lib/documents-model";
import { useT } from "@/lib/i18n";
import { useApiResource } from "@/lib/use-api-resource";

const STATE_CLASS: Record<RevisionState, string> = {
  draft: "border-line-2 text-ink-2",
  frozen: "border-warn text-warn",
  published: "border-accent text-accent",
};

interface RevisionSourceProps {
  revision: RevisionDetail;
  lang: DocLang;
  initialLine?: number;
  onRevisionChanged: () => void;
  onOpenedNext: (revisionId: number) => void;
  onOpenSource: (lang: DocLang, line: number) => void;
}

function RevisionSource({ revision, lang, initialLine, onRevisionChanged, onOpenedNext, onOpenSource }: RevisionSourceProps) {
  const t = useT();
  // 상태가 바뀌면(얼림 · 풀기 · 발행) can_write도 바뀐다 — 상태를 key에 넣어 원문을 다시 읽는다
  const { data, error, reload } = useApiResource(`source-${revision.id}-${lang}-${revision.state}`, () => getSource(revision.id, lang));
  if (error) return <p data-testid="editor-error" className="text-danger">{describeApiError(error, t)}</p>;
  if (!data) return <p data-testid="editor-loading" className="text-ink-3">{t("common.loading")}</p>;
  return (
    <SourceEditor
      key={`${revision.id}-${lang}-${revision.state}-${data.version}`}
      revision={revision}
      source={data}
      initialLine={initialLine}
      onReload={reload}
      onRevisionChanged={onRevisionChanged}
      onOpenedNext={onOpenedNext}
      onOpenSource={onOpenSource}
    />
  );
}

export default function RevisionEditorPage() {
  const t = useT();
  const params = useParams<{ id: string; rid: string }>();
  const searchParams = useSearchParams();
  const router = useRouter();
  const revisionId = Number(params.rid);
  const { data: revision, error, isLoading, reload } = useApiResource(`revision-${revisionId}`, () => getRevision(revisionId));
  const requested = searchParams.get("lang");
  const lang = revision ? (revision.sources.find((source) => source.lang === requested) ?? revision.sources[0])?.lang : undefined;
  const requestedLine = searchParams.get("line"); // 0부터 — 얼림 막힘 목록이 다른 언어 원문의 그 줄로 보낼 때
  const initialLine = requestedLine !== null && /^\d+$/.test(requestedLine) ? Number(requestedLine) : undefined;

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
            <span data-testid="revision-state" data-state={revision.state} className={`rounded-sm border px-1.5 text-xs ${STATE_CLASS[revision.state]}`}>
              {t(`revision.state.${revision.state}`)}
            </span>
          </header>
          {revision.state === "published" ? <PublishedBanner /> : null}
          {lang ? (
            <RevisionSource
              revision={revision}
              lang={lang}
              initialLine={initialLine}
              onRevisionChanged={reload}
              onOpenedNext={(nextId) => router.push(`/documents/${params.id}/revisions/${nextId}`)}
              onOpenSource={(nextLang, line) => router.push(`/documents/${params.id}/revisions/${revisionId}?lang=${nextLang}&line=${line}`)}
            />
          ) : (
            <p data-testid="editor-no-source" className="text-ink-3">{t("rule.source_not_found")}</p>
          )}
        </>
      ) : null}
    </section>
  );
}
