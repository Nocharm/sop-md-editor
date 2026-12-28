// 문서 목록(홈) — 찾기와 새 문서, 내 할 일, 상태 · 종류 · 내 문서로 거르기, 아래 표. 한 줄이 한 문서이고 줄 전체가 문서로 가는 고리다.
"use client";

import Link from "next/link";
import { useState, type MouseEvent } from "react";

import { PdfButton } from "@/components/editor/pdf-button";
import { ImportedChip } from "@/components/imports/imported-chip";
import { PageHeader } from "@/components/page-header";
import { StartCards } from "@/components/tutorial/start-cards";
import { Button, buttonClass } from "@/components/ui/button";
import { IconLink } from "@/components/ui/icon-button";
import { Icon } from "@/components/ui/icons";
import { Segmented } from "@/components/ui/segmented";
import { Select } from "@/components/ui/select";
import { StatusChip } from "@/components/ui/status-chip";
import { listDepartments, listDocKinds, listDocuments, type Department, type DocumentRow, type RevisionState } from "@/lib/api-documents";
import { describeApiError } from "@/lib/api";
import {
  countByState,
  describeListTime,
  filterDocuments,
  filterDocumentsByKind,
  filterMyDocuments,
  formatDateTime,
  pickDepartmentName,
  sortDocuments,
  type DocumentSort,
  type StateFilter,
} from "@/lib/documents-model";
import { useLang, useT } from "@/lib/i18n";
import { FIRST_VIEW, keepListView, keepSeenRow, readListView, readSeenRow, type ListView } from "@/lib/list-view";
import { isPlainClick, watchList } from "@/lib/screen-fold";
import { useLoginId } from "@/lib/signed-in-user";
import { useApiResource } from "@/lib/use-api-resource";
import { DOCUMENTS_KEY } from "@/lib/use-known-document";
import { useKstToday } from "@/lib/use-kst-today";

import { EquisCell } from "./equis-cell";
import { TodoCards } from "./todo-cards";

const STATES = ["all", "draft", "frozen", "published"] as const satisfies readonly StateFilter[];
const SORTS = ["updated", "number", "title"] as const satisfies readonly DocumentSort[];
const HEAD = "px-4 py-2.5 text-left text-xs font-semibold whitespace-nowrap text-ink-2";
const CELL = "px-4 py-3 align-middle";

/** 줄에 올리면 오른쪽 끝에 뜨는 단추 — 문서 화면을 거치지 않고 글로, 두 언어 나란히, PDF, EQUIS. 마우스가 없는 화면에서는 글을 덮으니 내지 않는다(문서 화면에 모두 있다) */
function RowActions({ row, isMine }: { row: DocumentRow; isMine: boolean }) {
  const t = useT();
  const { revision } = row;
  const href = `/documents/${row.id}/revisions/${revision.id}`;
  const canWrite = isMine && revision.state === "draft";
  return (
    <span className="reveal reveal-over absolute top-1/2 right-3 z-10 flex -translate-y-1/2 items-center gap-0.5 rounded-md border border-line-2 bg-surface p-1 shadow-md">
      <Link href={href} data-testid={`docs-open-text-${row.id}`} className={buttonClass(canWrite ? "primary" : "ghost", "sm")}>
        <Icon name={canWrite ? "edit" : "document"} className="size-3.5" />
        {canWrite ? t("next-step.write.open") : t("docs.open-text")}
      </Link>
      {revision.authors.length > 1 ? <IconLink icon="compare" label={t("docs.open-pairs")} href={`${href}/pairs`} data-testid={`docs-open-pairs-${row.id}`} /> : null}
      <PdfButton revisionId={revision.id} isDraft={revision.state === "draft"} look="icon" />
      {row.equis?.url ? <IconLink icon="external" label={t("equis.open")} href={row.equis.url} target="_blank" rel="noreferrer" data-testid={`docs-open-equis-${row.id}`} /> : null}
    </span>
  );
}

interface RowProps {
  row: DocumentRow;
  departments: readonly Department[];
  hasEquis: boolean;
  isSeen: boolean; // 방금 보고 온 문서
}

/** 줄 안의 어느 고리로든 떠난다 — 돌아올 자리와, 펼쳐질 자리 */
function rememberRow(id: number, event: MouseEvent<HTMLElement>): void {
  if (!isPlainClick(event) || !(event.target instanceof Element && event.target.closest("a:not([target])"))) return; // EQUIS는 새 탭이다
  const { top, height } = event.currentTarget.getBoundingClientRect();
  keepSeenRow({ id, box: { top, height } });
}

function Row({ row, departments, hasEquis, isSeen }: RowProps) {
  const t = useT();
  const [lang] = useLang();
  const today = useKstToday();
  const loginId = useLoginId();
  const { revision } = row;
  const deptName = pickDepartmentName(departments.find((each) => each.dept_code === row.dept_code), lang);
  const authors = [...new Set(revision.authors.map((author) => author.name || author.login_id))];
  return (
    // 줄 전체가 고리 — 제목 고리의 ::after가 줄을 덮는다(표 안에 a로 tr을 감쌀 수 없어서)
    <tr data-seen={isSeen} onClickCapture={(event) => rememberRow(row.id, event)} className="reveal-row relative border-t border-line hover:bg-hover focus-within:bg-hover">
      <td className={`${CELL} min-w-72`}>
        <span className="flex items-center gap-3">
          <span title={row.kind === "SOP" || row.kind === "WI" ? t(`docs.kind-hint.${row.kind}`) : undefined} className="flex size-9 shrink-0 items-center justify-center overflow-hidden rounded-md border border-line bg-sunken text-xs font-semibold text-ink-2 uppercase">
            {row.kind.slice(0, 4)}
          </span>
          <span className="min-w-0">
            <Link
              href={`/documents/${row.id}`}
              data-testid={`docs-row-${row.id}`}
              className="text-[15px] font-semibold tracking-tight [overflow-wrap:anywhere] after:absolute after:inset-0 after:content-['']"
            >
              {row.title}
            </Link>
            <span className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-ink-3">
              <span className={row.doc_no ? "font-mono text-ink-2 [overflow-wrap:anywhere]" : ""}>{row.doc_no ?? t("docs.no-number")}</span>
              {deptName ? (
                <span className="inline-flex items-center gap-1 text-ink-2">
                  <Icon name="building" className="size-3 text-ink-3" />
                  {deptName}
                </span>
              ) : null}
              <span className="inline-flex gap-1">
                {revision.authors.map((author) => (
                  <span key={author.lang} className="rounded-md border border-line-2 px-1 text-[10.5px] leading-4 font-semibold text-ink-2">
                    {author.lang.toUpperCase()}
                  </span>
                ))}
              </span>
            </span>
          </span>
        </span>
      </td>
      <td className={`${CELL} text-[15px] font-semibold whitespace-nowrap tabular-nums`}>{revision.rev || <span className="text-ink-4">-</span>}</td>
      <td className={CELL}>
        <span className="flex flex-wrap gap-1">
          <StatusChip state={revision.state} testId={`docs-state-${row.id}`} />
          {revision.is_imported_draft ? <ImportedChip testId={`docs-imported-${row.id}`} /> : null}
        </span>
      </td>
      {hasEquis ? (
        <td data-testid={`docs-equis-${row.id}`} className={CELL}>
          <EquisCell info={row.equis} />
        </td>
      ) : null}
      <td className={`${CELL} text-ink-2`}>
        {authors.map((name) => (
          <span key={name} className="block whitespace-nowrap">
            {name}
          </span>
        ))}
      </td>
      <td className={`${CELL} whitespace-nowrap text-ink-2 tabular-nums`} title={formatDateTime(revision.updated_at)}>
        {describeListTime(revision.updated_at, today, t)}
        <RowActions row={row} isMine={revision.authors.some((author) => author.login_id === loginId)} />
      </td>
    </tr>
  );
}

const STATE_DOTS: Record<RevisionState, string> = { draft: "bg-status-draft-ink", frozen: "bg-status-frozen-ink", published: "bg-status-published-ink" };

function StateLabel({ state }: { state: RevisionState }) {
  const t = useT();
  return (
    <>
      <span aria-hidden="true" className={`size-1.5 rounded-full ${STATE_DOTS[state]}`} />
      {t(`revision.state.${state}`)}
    </>
  );
}

export function DocumentList() {
  const t = useT();
  const loginId = useLoginId();
  const [view, setView] = useState(() => readListView(loginId)); // 문서에 다녀와도 그대로
  const { query, state, kind, isMine, sort } = view;
  const [seenId] = useState(() => readSeenRow()?.id ?? null); // 보고 온 줄
  const { data, error, isLoading } = useApiResource(DOCUMENTS_KEY, () => listDocuments(), { keepFor: loginId });
  const kinds = useApiResource("doc-kinds", listDocKinds, { keepFor: loginId }); // 종류를 못 읽으면 거르기에는 "모든 종류"만 — 목록은 그대로 보이고 까닭을 한 줄로
  const departments = useApiResource("departments", listDepartments, { keepFor: loginId }); // 못 읽으면 부서 이름만 빠진다

  const found = filterMyDocuments(filterDocumentsByKind(filterDocuments(data ?? [], query), kind || null), isMine ? loginId : null);
  const counts = countByState(found);
  const rows = sortDocuments(state === "all" ? found : found.filter((row) => row.revision.state === state), sort);
  const hasEquis = (data ?? []).some((row) => row.equis); // 조회가 꺼진 서버면 칸째 없다
  const isFiltered = query.trim() !== "" || state !== "all" || kind !== "" || isMine;

  function changeView(change: Partial<ListView>) {
    const next = { ...view, ...change };
    keepListView(loginId, next);
    setView(next);
  }

  function clearFilters() {
    changeView({ ...FIRST_VIEW, sort });
  }

  return (
    <section ref={watchList} className="mx-auto flex max-w-7xl flex-col gap-5">
      <PageHeader
        testId="docs-header"
        title={t("docs.title")}
        actions={
          <>
            <span className="relative inline-flex">
              <Icon name="search" className="pointer-events-none absolute top-1/2 left-2.5 -translate-y-1/2 text-ink-3" />
              <input
                data-testid="docs-search"
                type="search"
                value={query}
                onChange={(event) => changeView({ query: event.target.value })}
                placeholder={t("docs.search")}
                aria-label={t("docs.search")}
                className="h-8.5 w-80 rounded-md border border-line-2 bg-surface pr-2 pl-8.5 text-sm"
              />
            </span>
            <Link href="/documents/new" data-testid="new-doc-open" className={buttonClass("primary")}>
              <Icon name="plus" />
              {t("docs.new")}
            </Link>
          </>
        }
      />
      <StartCards />
      <TodoCards />
      {error ? <p data-testid="docs-error" className="text-danger">{describeApiError(error, t)}</p> : null}
      {isLoading ? <p data-testid="docs-loading" className="text-ink-3">{t("common.loading")}</p> : null}
      {data && data.length === 0 ? (
        <div data-testid="docs-empty" className="flex flex-col items-center gap-1 rounded-md border border-dashed border-line-2 px-6 py-14 text-center">
          <Icon name="document" className="mb-2 size-7 text-ink-4" />
          <p className="font-semibold">{t("docs.empty")}</p>
        </div>
      ) : null}
      {data && data.length > 0 ? (
        <div className="flex flex-col gap-3">
          <div className="flex flex-wrap items-center gap-2">
            <Segmented
              label={t("docs.state-filter")}
              value={state}
              onChange={(value) => changeView({ state: value })}
              items={STATES.map((each) => ({ value: each, label: each === "all" ? t("docs.state-all") : <StateLabel state={each} />, count: counts[each], testId: `docs-state-filter-${each}` }))}
            />
            <Select
              data-testid="docs-kind-filter"
              aria-label={t("docs.kind-filter")}
              icon="document"
              value={kind}
              onChange={(value) => changeView({ kind: value })}
              options={[
                { value: "", label: t("docs.kind-all") },
                ...(kinds.data ?? []).map((entry) => ({ value: entry.kind, label: entry.kind, hint: entry.kind === "SOP" || entry.kind === "WI" ? t(`docs.kind-hint.${entry.kind}`) : undefined })),
              ]}
            />
            <button
              type="button"
              data-testid="docs-mine"
              aria-pressed={isMine}
              onClick={() => changeView({ isMine: !isMine })}
              className={`${buttonClass()} aria-pressed:border-accent-soft-ink/30 aria-pressed:bg-accent-soft aria-pressed:font-semibold aria-pressed:text-accent-soft-ink`}
            >
              <Icon name="person" className="size-3.5" />
              {t("docs.mine")}
            </button>
            {isFiltered ? (
              <Button variant="ghost" data-testid="docs-clear" onClick={clearFilters}>
                {t("docs.clear-filters")}
              </Button>
            ) : null}
            <Select
              className="ml-auto"
              data-testid="docs-sort"
              aria-label={t("docs.sort")}
              value={sort}
              onChange={(value) => changeView({ sort: SORTS.find((each) => each === value) ?? "updated" })}
              options={SORTS.map((each) => ({ value: each, label: t(`docs.sort.${each}`) }))}
            />
          </div>
          {kinds.error ? (
            <p data-testid="docs-kinds-error" role="status" className="text-xs text-warn">
              {t("docs.kinds-error", { reason: describeApiError(kinds.error, t) })}
            </p>
          ) : null}
          {rows.length === 0 ? <p data-testid="docs-no-match" className="rounded-md border border-line px-4 py-10 text-center text-ink-2">{t("docs.no-match")}</p> : null}
          {rows.length > 0 ? (
            <div className="overflow-x-auto rounded-md border border-line-2 bg-surface">
              <table data-testid="docs-list" className="w-full text-sm">
                <thead className="bg-sunken">
                  <tr>
                    <th scope="col" className={`${HEAD} w-[40%]`}>{t("docs.col.document")}</th>
                    <th scope="col" className={HEAD}>{t("docs.col.rev")}</th>
                    <th scope="col" className={HEAD}>{t("docs.col.state")}</th>
                    {hasEquis ? <th scope="col" className={HEAD}>{t("docs.col.equis")}</th> : null}
                    <th scope="col" className={HEAD}>{t("docs.col.authors")}</th>
                    <th scope="col" className={HEAD}>{t("docs.col.updated")}</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((row) => (
                    <Row key={row.id} row={row} isSeen={row.id === seenId} departments={departments.data ?? []} hasEquis={hasEquis} />
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
