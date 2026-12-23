// 직원 동기화의 지난 회차 표와, 부서가 없어진 문서 — 둘 다 우리 표만 읽어 HR 설정이 없어도 보인다. 회차가 바꾼 것은 칩으로, 까닭은 온전한 문장으로.
"use client";

import Link from "next/link";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { IconTile } from "@/components/ui/icon-tile";
import { Tag } from "@/components/ui/tag";
import { buildRunCountArgs, listChangeChips, parseHrReason } from "@/lib/admin-model";
import type { HrSyncRun, OrphanDepartment } from "@/lib/api-admin";
import { useT } from "@/lib/i18n";

import { ShortTime } from "./facts";

const SHOWN_RUNS = 5; // 처음 보이는 회차 — 더 있으면 펼친다
const HEAD = "px-4 py-2 text-left text-xs font-semibold whitespace-nowrap text-ink-2";
const CELL = "px-4 py-2 align-top";

/** 서버가 준 까닭 코드를 문장으로 — 뒤에 붙은 수나 예외 이름은 괄호에 그대로 */
export function ReasonText({ text }: { text: string | null }) {
  const t = useT();
  const reason = parseHrReason(text);
  if (!reason) return null;
  return (
    <>
      <span>{t(`admin.directory.reason.${reason.code}`)}</span>
      {reason.detail ? <span className="opacity-80"> ({reason.detail})</span> : null}
    </>
  );
}

function RunChanges({ run }: { run: HrSyncRun }) {
  const t = useT();
  const chips = listChangeChips(run, t);
  if (chips.length === 0) return <span className="text-ink-3">{t("admin.directory.no-change")}</span>;
  const full = t("admin.directory.run-counts", buildRunCountArgs(run));
  return (
    <span title={full} className="flex flex-wrap gap-1">
      <span aria-hidden="true" className="contents">
        {chips.map(({ tone, text }) => (
          <Tag key={text} tone={tone}>
            {text}
          </Tag>
        ))}
      </span>
      <span className="sr-only">{full}</span>
    </span>
  );
}

export function DirectoryRuns({ runs }: { runs: readonly HrSyncRun[] }) {
  const t = useT();
  const [isOpen, setIsOpen] = useState(false);
  const hidden = runs.length - SHOWN_RUNS;
  return (
    <section className="overflow-hidden rounded-md border border-line bg-surface">
      <h2 className="px-4 pt-3 pb-2.5 text-base font-semibold tracking-tight">{t("admin.directory.runs-title")}</h2>
      {runs.length === 0 ? (
        <p data-testid="directory-runs-empty" className="border-t border-line px-4 py-6 text-center text-sm text-ink-3">
          {t("admin.directory.runs-empty")}
        </p>
      ) : (
        <div className="overflow-x-auto">
          <table data-testid="directory-runs" className="w-full text-sm">
            <thead className="bg-sunken">
              <tr>
                {["time", "outcome", "counts", "trigger", "detail"].map((name) => (
                  <th key={name} scope="col" className={HEAD}>
                    {t(`admin.directory.col.${name}`)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {(isOpen ? runs : runs.slice(0, SHOWN_RUNS)).map((run, index) => (
                <tr key={run.id} data-testid={`directory-run-${index}`} data-run-id={run.id} data-trigger={run.trigger} data-outcome={run.outcome} className="border-t border-line hover:bg-hover">
                  <td className={`${CELL} font-medium whitespace-nowrap tabular-nums`}>
                    <ShortTime at={run.ran_at} />
                  </td>
                  <td className={CELL}>
                    <Tag tone={run.outcome === "success" ? "ok" : "bad"} icon={run.outcome === "success" ? "check" : "close"}>
                      {t(`admin.directory.outcome.${run.outcome}`)}
                    </Tag>
                  </td>
                  <td className={CELL}>
                    <RunChanges run={run} />
                  </td>
                  <td className={`${CELL} whitespace-nowrap text-ink-2`}>{t(`admin.directory.trigger.${run.trigger}`)}</td>
                  <td className={`${CELL} w-2/5 text-ink-2`}>
                    <ReasonText text={run.detail} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {hidden > 0 ? (
        <div className="border-t border-line px-2 py-1">
          <Button size="sm" variant="ghost" data-testid="directory-runs-more" aria-expanded={isOpen} onClick={() => setIsOpen((open) => !open)}>
            {isOpen ? t("admin.less") : t("admin.more", { n: hidden })}
          </Button>
        </div>
      ) : null}
    </section>
  );
}

export function DirectoryOrphans({ departments }: { departments: readonly OrphanDepartment[] }) {
  const t = useT();
  const count = departments.reduce((sum, department) => sum + department.documents.length, 0);
  return (
    <section className="flex flex-col gap-2.5 rounded-md border border-line bg-surface px-4 py-2.5">
      <header className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
        <IconTile name="building" tone={count > 0 ? "warn" : "ok"} />
        <h2 className="text-base font-semibold tracking-tight">{t("admin.directory.orphans-title")}</h2>
        {count > 0 ? (
          <Tag testId="directory-orphans-count" tone="warn" icon="warning">
            {count}
          </Tag>
        ) : (
          <Tag testId="directory-orphans-empty" tone="ok" icon="check">
            {t("admin.directory.orphans-none")}
          </Tag>
        )}
        {count > 0 ? <p className="text-sm text-ink-3">{t("admin.directory.orphans-note")}</p> : null}
      </header>
      {count > 0 ? (
        <ul data-testid="directory-orphans" className="-mx-4 border-t border-line">
          {departments.map((department) => (
            <li key={department.dept_code} data-testid={`directory-orphan-${department.dept_code}`} className="flex flex-wrap items-center gap-x-4 gap-y-1.5 border-b border-line px-4 py-2 last:border-b-0">
              <Tag className="font-mono">{department.dept_code}</Tag>
              {department.documents.map((document) => (
                <span key={document.id} className="inline-flex items-center gap-1.5 text-sm">
                  <Link href={`/documents/${document.id}`} data-testid={`directory-orphan-doc-${document.id}`} className="font-medium hover:underline">
                    {document.title}
                  </Link>
                  {document.doc_no ? <span className="font-mono text-xs text-ink-3">{document.doc_no}</span> : null}
                </span>
              ))}
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}
