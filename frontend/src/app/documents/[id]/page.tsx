// 문서 하나 — 머리(종류 · 번호 · 부서 · EQUIS 현행본), 어디까지 왔는지와 지금 할 일(마지막 판), 그 아래 개정과 활동.
"use client";

import { useParams } from "next/navigation";
import { useState } from "react";

import { DocumentProgress } from "@/components/documents/document-progress";
import { EquisBadge } from "@/components/documents/equis-cell";
import { RevisionList } from "@/components/documents/revision-list";
import { PageHeader } from "@/components/page-header";
import { ActivityCard } from "@/components/revisions/activity-card";
import { Icon } from "@/components/ui/icons";
import { Tag } from "@/components/ui/tag";
import { describeApiError } from "@/lib/api";
import { getDocument, listDepartments } from "@/lib/api-documents";
import { formatRevisionLabel, pickDepartmentName } from "@/lib/documents-model";
import { useLang, useT } from "@/lib/i18n";
import { useApiResource } from "@/lib/use-api-resource";
import { useKeptResource, useRereadUntilReached } from "@/lib/use-kept-resource";
import { useMe } from "@/lib/use-me";

export default function DocumentPage() {
  const t = useT();
  const [uiLang] = useLang();
  const params = useParams<{ id: string }>();
  const { me } = useMe();
  const documentId = Number(params.id);
  const kept = useKeptResource(`document-${documentId}`, () => getDocument(documentId)); // 판 단추의 답이 끊겨 다시 읽다 또 끊겨도 목록과 쓰던 사유가 남는다
  useRereadUntilReached(kept);
  const { data, error, isLoading, reload } = kept;
  const departments = useApiResource("departments", listDepartments); // 못 읽으면 부서 이름만 빠진다
  const [changes, setChanges] = useState(0); // 이 화면에서 한 일 — 활동을 다시 읽는다
  const latest = data?.revisions.at(0); // 새 판부터
  const department = data?.dept_code ? pickDepartmentName(departments.data?.find((each) => each.dept_code === data.dept_code), uiLang) : null;

  function handleChanged() {
    setChanges((count) => count + 1);
    reload();
  }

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
                <Tag className="uppercase">{data.kind}</Tag>
                <span className={data.doc_no ? "font-mono text-ink-2 [overflow-wrap:anywhere]" : ""}>{data.doc_no ?? t("docs.no-number")}</span>
                {department ? (
                  <span data-testid="document-department" className="inline-flex items-center gap-1 text-ink-2">
                    <Icon name="building" className="size-3.5 text-ink-3" />
                    {department}
                  </span>
                ) : null}
                {data.equis ? <EquisBadge info={data.equis} /> : null}
              </>
            }
          />
          {latest ? <DocumentProgress documentId={documentId} revision={latest} onChanged={handleChanged} /> : null}
          <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)]">
            <RevisionList document={data} me={me} onChanged={handleChanged} />
            {latest ? <ActivityCard documentId={documentId} revisionId={latest.id} revisionLabel={formatRevisionLabel(latest, t)} refreshKey={`${changes}-${latest.state}`} /> : null}
          </div>
        </>
      ) : null}
    </section>
  );
}
