// 문서 목록 — 찾기 · 새 문서 단추 · 문서 줄(번호 · 제목 · 종류 · 판 · 작성자 · 고친 때).
"use client";

import Link from "next/link";
import { useState } from "react";

import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { StatusChip } from "@/components/ui/status-chip";
import { listDocuments } from "@/lib/api-documents";
import { describeApiError } from "@/lib/api";
import { filterDocuments, formatDateTime, formatRevisionLabel } from "@/lib/documents-model";
import { useLang, useT } from "@/lib/i18n";
import { useApiResource } from "@/lib/use-api-resource";

import { NewDocumentModal } from "./new-document-modal";

export function DocumentList() {
  const t = useT();
  const [lang] = useLang();
  const [query, setQuery] = useState("");
  const [isCreating, setIsCreating] = useState(false);
  const { data, error, isLoading } = useApiResource("documents", () => listDocuments());

  const rows = data ? filterDocuments(data, query) : [];

  return (
    <section className="mx-auto flex max-w-5xl flex-col gap-4">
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
            <Button variant="primary" data-testid="new-doc-open" onClick={() => setIsCreating(true)}>
              {t("docs.new")}
            </Button>
          </>
        }
      />
      {error ? <p data-testid="docs-error" className="text-danger">{describeApiError(error, t)}</p> : null}
      {isLoading ? <p data-testid="docs-loading" className="text-ink-3">{t("common.loading")}</p> : null}
      {data && rows.length === 0 ? <p data-testid="docs-empty" className="text-ink-3">{t(data.length === 0 ? "docs.empty" : "docs.no-match")}</p> : null}
      {rows.length > 0 ? (
        <ul data-testid="docs-list" className="divide-y divide-line rounded-lg border border-line bg-surface">
          {rows.map((row) => (
            <li key={row.id}>
              <Link href={`/documents/${row.id}`} data-testid={`docs-row-${row.id}`} className="flex flex-col gap-1 px-4 py-3 hover:bg-hover">
                <span className="flex items-baseline gap-3">
                  <span className="font-mono text-xs text-ink-3">{row.doc_no ?? t("docs.no-number")}</span>
                  <span className="font-medium">{row.title}</span>
                  <span className="rounded border border-line-2 px-1.5 text-xs uppercase text-ink-2">{row.kind}</span>
                </span>
                <span className="flex items-center gap-2 text-xs text-ink-3">
                  <StatusChip state={row.revision.state} testId={`docs-state-${row.id}`} />
                  {formatRevisionLabel(row.revision, t)}
                  {" · "}
                  {row.revision.authors.map((author) => `${author.lang.toUpperCase()} ${author.name || author.login_id}`).join(", ")}
                  {" · "}
                  {formatDateTime(row.revision.updated_at, lang)}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      ) : null}
      {isCreating ? <NewDocumentModal onClose={() => setIsCreating(false)} /> : null}
    </section>
  );
}
