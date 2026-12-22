// 문서 하나 — 머리(번호 · 제목 · 종류)와 판 목록.
"use client";

import { useParams, useRouter } from "next/navigation";

import { RevisionList } from "@/components/documents/revision-list";
import { PageHeader } from "@/components/page-header";
import { describeApiError } from "@/lib/api";
import { getDocument } from "@/lib/api-documents";
import { useT } from "@/lib/i18n";
import { buildImportCheckHref, buildThreadHref } from "@/lib/lang-switch-model";
import { useKeptResource, useRereadUntilReached } from "@/lib/use-kept-resource";
import { useMe } from "@/lib/use-me";

export default function DocumentPage() {
  const t = useT();
  const params = useParams<{ id: string }>();
  const { me } = useMe();
  const router = useRouter();
  const documentId = Number(params.id);
  const kept = useKeptResource(`document-${documentId}`, () => getDocument(documentId)); // 판 단추의 답이 끊겨 다시 읽다 또 끊겨도 목록과 쓰던 사유가 남는다
  useRereadUntilReached(kept);
  const { data, error, isLoading, reload } = kept;

  return (
    <section className="mx-auto flex max-w-4xl flex-col gap-5">
      {error ? <p data-testid="document-error" className="text-danger">{describeApiError(error, t)}</p> : null}
      {isLoading ? <p data-testid="document-loading" className="text-ink-3">{t("common.loading")}</p> : null}
      {data ? (
        <>
          <PageHeader
            testId="document-header"
            crumbs={[{ label: t("rail.documents"), href: "/", testId: "document-back" }]}
            title={data.title}
            meta={
              <>
                <span className="font-mono text-xs [overflow-wrap:anywhere]">{data.doc_no ?? t("docs.no-number")}</span>
                <span aria-hidden="true">·</span>
                <span className="uppercase">{data.kind}</span>
              </>
            }
          />
          <RevisionList
            document={data}
            me={me}
            onChanged={reload}
            onOpenedNext={(revisionId) => router.push(`/documents/${documentId}/revisions/${revisionId}`)}
            onOpenSource={(revisionId, blocker) =>
              router.push(
                blocker.code === "import_not_confirmed"
                  ? buildImportCheckHref(documentId, revisionId)
                  : `/documents/${documentId}/revisions/${revisionId}?lang=${blocker.lang}&line=${blocker.line}`,
              )
            }
            onOpenThread={(revisionId, thread) => router.push(buildThreadHref(documentId, revisionId, thread.lang, thread.id))}
          />
        </>
      ) : null}
    </section>
  );
}
