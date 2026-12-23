// 문서 하나 — 머리(번호 · 종류 · EQUIS 현행본), 어디까지 왔는지와 지금 할 일(마지막 판), 개정 이력.
"use client";

import { useParams } from "next/navigation";

import { DocumentProgress } from "@/components/documents/document-progress";
import { EquisLine } from "@/components/documents/equis-cell";
import { RevisionList } from "@/components/documents/revision-list";
import { PageHeader } from "@/components/page-header";
import { describeApiError } from "@/lib/api";
import { getDocument } from "@/lib/api-documents";
import { useT } from "@/lib/i18n";
import { useKeptResource, useRereadUntilReached } from "@/lib/use-kept-resource";
import { useMe } from "@/lib/use-me";

export default function DocumentPage() {
  const t = useT();
  const params = useParams<{ id: string }>();
  const { me } = useMe();
  const documentId = Number(params.id);
  const kept = useKeptResource(`document-${documentId}`, () => getDocument(documentId)); // 판 단추의 답이 끊겨 다시 읽다 또 끊겨도 목록과 쓰던 사유가 남는다
  useRereadUntilReached(kept);
  const { data, error, isLoading, reload } = kept;
  const latest = data?.revisions.at(0); // 새 판부터

  return (
    <section className="mx-auto flex max-w-6xl flex-col gap-5">
      {error ? <p data-testid="document-error" className="text-danger">{describeApiError(error, t)}</p> : null}
      {isLoading ? <p data-testid="document-loading" className="text-ink-3">{t("common.loading")}</p> : null}
      {data ? (
        <>
          <PageHeader
            testId="document-header"
            crumbs={[{ label: t("rail.documents"), href: "/", testId: "document-back" }, { label: data.doc_no ?? t("docs.no-number") }]}
            title={data.title}
            meta={
              <>
                <span className={data.doc_no ? "font-mono text-xs [overflow-wrap:anywhere]" : ""}>{data.doc_no ?? t("docs.no-number")}</span>
                <span aria-hidden="true">·</span>
                <span className="uppercase">{data.kind}</span>
                {data.equis ? (
                  <>
                    <span aria-hidden="true">·</span>
                    <EquisLine info={data.equis} />
                  </>
                ) : null}
              </>
            }
          />
          {latest ? <DocumentProgress documentId={documentId} revision={latest} onChanged={reload} /> : null}
          <RevisionList document={data} me={me} onChanged={reload} />
        </>
      ) : null}
    </section>
  );
}
