// 문서 목록 — 머리에 찾기 · 종류 거르기 · 새 문서, 나에게 온 검토 요청(있을 때만), 아래 표(번호 · 제목 · 종류 · Rev. · 상태 · 작성자 · 고친 때). 행 전체가 문서로 가는 고리.
"use client";

import Link from "next/link";
import { useState } from "react";

import { PageHeader } from "@/components/page-header";
import { ReviewRequests } from "@/components/review/review-requests";
import { Button } from "@/components/ui/button";
import { ImportedChip } from "@/components/imports/imported-chip";
import { StatusChip } from "@/components/ui/status-chip";
import { listDocKinds, listDocuments } from "@/lib/api-documents";
import { describeApiError } from "@/lib/api";
import { filterDocuments, filterDocumentsByKind, formatDateTime } from "@/lib/documents-model";
import { useLang, useT } from "@/lib/i18n";
import { useApiResource } from "@/lib/use-api-resource";

import { NewDocumentModal } from "./new-document-modal";

const COLUMNS = ["no", "title", "kind", "rev", "state", "authors", "updated"] as const;
const CELL = "px-3 py-2.5 align-middle";

export function DocumentList() {
  const t = useT();
  const [lang] = useLang();
  const [query, setQuery] = useState("");
  const [kind, setKind] = useState(""); // "" = 모든 종류
  const [isCreating, setIsCreating] = useState(false);
  const { data, error, isLoading } = useApiResource("documents", () => listDocuments());
  const kinds = useApiResource("doc-kinds", listDocKinds); // 종류를 못 읽으면 거르기에는 "모든 종류"만 — 목록은 그대로 보이고 까닭을 한 줄로

  const rows = data ? filterDocumentsByKind(filterDocuments(data, query), kind || null) : [];

  return (
    <section className="mx-auto flex max-w-6xl flex-col gap-4">
      <PageHeader
        testId="docs-header"
        title={t("docs.title")}
        actions={
          <>
            <input
              data-testid="docs-search"
              type="search"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder={t("docs.search")}
              aria-label={t("docs.search")}
              className="h-8 w-64 rounded-md border border-line-2 bg-surface px-2 text-sm"
            />
            <select
              data-testid="docs-kind-filter"
              value={kind}
              onChange={(event) => setKind(event.target.value)}
              aria-label={t("docs.kind-filter")}
              className="h-8 rounded-md border border-line-2 bg-surface px-2 text-sm"
            >
              <option value="">{t("docs.kind-all")}</option>
              {(kinds.data ?? []).map((entry) => (
                <option key={entry.kind} value={entry.kind}>
                  {entry.kind}
                </option>
              ))}
            </select>
            <Button variant="primary" data-testid="new-doc-open" onClick={() => setIsCreating(true)}>
              {t("docs.new")}
            </Button>
          </>
        }
      />
      <ReviewRequests />
      {error ? <p data-testid="docs-error" className="text-danger">{describeApiError(error, t)}</p> : null}
      {kinds.error ? (
        <p data-testid="docs-kinds-error" role="status" className="text-xs text-warn">
          {t("docs.kinds-error", { reason: describeApiError(kinds.error, t) })}
        </p>
      ) : null}
      {isLoading ? <p data-testid="docs-loading" className="text-ink-3">{t("common.loading")}</p> : null}
      {data && rows.length === 0 ? <p data-testid="docs-empty" className="text-ink-3">{t(data.length === 0 ? "docs.empty" : "docs.no-match")}</p> : null}
      {rows.length > 0 ? (
        <div className="overflow-x-auto rounded-md border border-line bg-surface">
          <table data-testid="docs-list" className="w-full text-sm">
            <thead className="border-b border-line bg-sunken text-left text-xs text-ink-3">
              <tr>
                {COLUMNS.map((column) => (
                  <th key={column} scope="col" className="px-3 py-2 font-medium whitespace-nowrap">
                    {t(`docs.col.${column}`)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {rows.map((row) => (
                // 행 전체가 고리 — 제목 고리의 ::after가 행을 덮는다(표 안에 a로 tr을 감쌀 수 없어서)
                <tr key={row.id} className="relative hover:bg-hover focus-within:bg-hover">
                  <td className={`${CELL} w-44 font-mono text-xs text-ink-3 [overflow-wrap:anywhere]`}>{row.doc_no ?? t("docs.no-number")}</td>
                  <td className={`${CELL} min-w-64 font-medium [overflow-wrap:anywhere]`}>
                    <Link href={`/documents/${row.id}`} data-testid={`docs-row-${row.id}`} className="after:absolute after:inset-0 after:content-['']">
                      {row.title}
                    </Link>
                  </td>
                  <td className={`${CELL} text-xs text-ink-2 uppercase`}>{row.kind}</td>
                  <td className={`${CELL} whitespace-nowrap text-ink-2`}>{row.revision.rev ?? "—"}</td>
                  <td className={CELL}>
                    <span className="flex flex-wrap gap-1">
                      <StatusChip state={row.revision.state} testId={`docs-state-${row.id}`} />
                      {row.revision.is_imported_draft ? <ImportedChip testId={`docs-imported-${row.id}`} /> : null}
                    </span>
                  </td>
                  <td className={`${CELL} text-xs text-ink-2`}>
                    {row.revision.authors.map((author) => (
                      <span key={author.lang} className="block whitespace-nowrap">
                        <span className="text-ink-3">{author.lang.toUpperCase()}</span> {author.name || author.login_id}
                      </span>
                    ))}
                  </td>
                  <td className={`${CELL} text-xs whitespace-nowrap text-ink-3`}>{formatDateTime(row.revision.updated_at, lang)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      {isCreating ? <NewDocumentModal onClose={() => setIsCreating(false)} /> : null}
    </section>
  );
}
