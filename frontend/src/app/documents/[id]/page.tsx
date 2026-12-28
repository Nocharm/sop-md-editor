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
import { Placeholder, Waiting } from "@/components/ui/placeholder";
import { Tag } from "@/components/ui/tag";
import { describeApiError } from "@/lib/api";
import { getDocument, listDepartments } from "@/lib/api-documents";
import { formatRevisionLabel, pickDepartmentName } from "@/lib/documents-model";
import { useLang, useT } from "@/lib/i18n";
import { watchDocument } from "@/lib/screen-fold";
import { useLoginId } from "@/lib/signed-in-user";
import { useApiResource } from "@/lib/use-api-resource";
import { useKeptResource, useRereadUntilReached } from "@/lib/use-kept-resource";
import { useKnownDocument } from "@/lib/use-known-document";
import { useMe } from "@/lib/use-me";

export default function DocumentPage() {
  const t = useT();
  const [uiLang] = useLang();
  const params = useParams<{ id: string }>();
  const { me } = useMe();
  const loginId = useLoginId();
  const documentId = Number(params.id);
  const kept = useKeptResource(`document-${documentId}`, () => getDocument(documentId)); // 판 단추의 답이 끊겨 다시 읽다 또 끊겨도 목록과 쓰던 사유가 남는다
  useRereadUntilReached(kept);
  const { data, error, isLoading, reload } = kept;
  const departments = useApiResource("departments", listDepartments, { keepFor: loginId }); // 못 읽으면 부서 이름만 빠진다
  const [changes, setChanges] = useState(0); // 이 화면에서 한 일 — 활동을 다시 읽는다
  const known = useKnownDocument(documentId);
  const head = data ?? (isLoading ? known : null); // 목록에서 본 줄로 머리부터 세운다
  const [watchRef] = useState(() => watchDocument(documentId)); // 그릴 때마다 새 함수면 React가 떼었다 붙여 다시 펼친다
  const latest = data?.revisions.at(0); // 새 판부터
  const department = head?.dept_code ? pickDepartmentName(departments.data?.find((each) => each.dept_code === head.dept_code), uiLang) : null;

  function handleChanged() {
    setChanges((count) => count + 1);
    reload();
  }

  return (
    <section ref={watchRef} className="mx-auto flex max-w-6xl flex-col gap-5">
      {error ? <p data-testid="document-error" className="text-danger">{describeApiError(error, t)}</p> : null}
      {head || isLoading ? (
        <PageHeader
          testId="document-header"
          crumbs={[{ label: t("rail.documents"), href: "/", testId: "document-back" }, { label: head ? (head.doc_no ?? t("docs.no-number")) : "" }]}
          title={head?.title ?? <Placeholder className="h-8 w-72" />}
          meta={
            head ? (
              <>
                <Tag className="uppercase">{head.kind}</Tag>
                <span className={head.doc_no ? "font-mono text-ink-2 [overflow-wrap:anywhere]" : ""}>{head.doc_no ?? t("docs.no-number")}</span>
                {department ? (
                  <span data-testid="document-department" className="inline-flex items-center gap-1 text-ink-2">
                    <Icon name="building" className="size-3.5 text-ink-3" />
                    {department}
                  </span>
                ) : null}
                {head.equis ? <EquisBadge info={head.equis} /> : null}
              </>
            ) : (
              <Placeholder className="h-5 w-48" />
            )
          }
        />
      ) : null}
      {isLoading ? (
        <Waiting testId="document-loading" className="flex flex-col gap-5">
          <Placeholder className="h-[4.75rem]" />
          <Placeholder className="h-[5.25rem]" />
          <div className="grid gap-5 lg:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)]">
            <Placeholder className="h-40" />
            <Placeholder className="h-40" />
          </div>
        </Waiting>
      ) : null}
      {data ? (
        <div className="enter-fade flex flex-col gap-5">
          {latest ? <DocumentProgress documentId={documentId} revision={latest} onChanged={handleChanged} /> : null}
          <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)]">
            <RevisionList document={data} me={me} onChanged={handleChanged} />
            {latest ? <ActivityCard documentId={documentId} revisionId={latest.id} revisionLabel={formatRevisionLabel(latest, t)} refreshKey={`${changes}-${latest.state}`} /> : null}
          </div>
        </div>
      ) : null}
    </section>
  );
}
