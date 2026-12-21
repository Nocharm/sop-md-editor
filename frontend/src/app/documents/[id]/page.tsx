// 문서 하나 — 머리(번호 · 제목 · 종류)와 판 목록.
"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";

import { RevisionList } from "@/components/documents/revision-list";
import { describeApiError } from "@/lib/api";
import { getDocument } from "@/lib/api-documents";
import { useT } from "@/lib/i18n";
import { useApiResource } from "@/lib/use-api-resource";
import { useMe } from "@/lib/use-me";

export default function DocumentPage() {
  const t = useT();
  const params = useParams<{ id: string }>();
  const { me } = useMe();
  const router = useRouter();
  const documentId = Number(params.id);
  const { data, error, isLoading, reload } = useApiResource(`document-${documentId}`, () => getDocument(documentId));

  return (
    <section className="mx-auto flex max-w-4xl flex-col gap-4">
      <Link href="/" data-testid="document-back" className="text-sm text-accent hover:underline">{t("document.back")}</Link>
      {error ? <p data-testid="document-error" className="text-danger">{describeApiError(error, t)}</p> : null}
      {isLoading ? <p data-testid="document-loading" className="text-ink-3">{t("common.loading")}</p> : null}
      {data ? (
        <>
          <header data-testid="document-header" className="flex flex-col gap-1">
            <span className="font-mono text-xs text-ink-3">{data.doc_no ?? t("docs.no-number")}</span>
            <h1 className="text-xl font-semibold">{data.title}</h1>
            <span className="text-xs uppercase text-ink-2">{data.kind}</span>
          </header>
          <RevisionList
            document={data}
            me={me}
            onChanged={reload}
            onOpenedNext={(revisionId) => router.push(`/documents/${documentId}/revisions/${revisionId}`)}
            onOpenSource={(revisionId, blocker) => router.push(`/documents/${documentId}/revisions/${revisionId}?lang=${blocker.lang}&line=${blocker.line}`)}
          />
        </>
      ) : null}
    </section>
  );
}
