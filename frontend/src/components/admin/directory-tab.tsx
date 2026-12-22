// 관리 · Directory sync 탭 — 상태(설정 · 켜짐 · 다음 실행 · 마지막 성공 · 실패) · 미리 보기(수 + 표본, 아무것도 쓰지 않음) · 지금 동기화(비활성 · 부서 지움이 있거나 미리 보기가 없거나 낡았으면 확인 창) · 최근 기록 표 · 고아 부서 목록.
// 화면 꼴 출처: sop-archivist frontend/src/components/admin/hr-sync-panel.tsx(2026-12-22, 꼴만 보고 다시 씀). 판정은 서버가 보낸 값만 그린다.
"use client";

import Link from "next/link";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";
import { buildRunCountArgs, isPreviewStale, isSampleCapped, needsSyncConfirm, parseHrReason } from "@/lib/admin-model";
import { describeApiError } from "@/lib/api";
import { runHrSync, previewHrSync, type HrSyncCounts, type HrSyncPreview, type HrSyncResult } from "@/lib/api-admin";
import { formatDateTime } from "@/lib/documents-model";
import { useLang, useT } from "@/lib/i18n";
import { useDirectorySync } from "@/lib/use-directory-sync";

const TILE_CLASS = "flex flex-col gap-2 rounded-md border border-line bg-surface p-4";

function ReasonText({ text }: { text: string | null }) {
  const t = useT();
  const reason = parseHrReason(text);
  if (!reason) return null;
  return (
    <>
      <span>{t(`admin.directory.reason.${reason.code}`)}</span>
      {reason.detail ? <span className="text-ink-3"> ({reason.detail})</span> : null}
    </>
  );
}

function CountGroup({ title, prefix, items }: { title: string; prefix: string; items: [string, number][] }) {
  const t = useT();
  return (
    <div className="flex flex-col gap-1">
      <h4 className="text-xs font-medium text-ink-3">{title}</h4>
      <dl className="flex flex-wrap gap-x-5 gap-y-1">
        {items.map(([key, value]) => (
          <div key={key} className="flex items-baseline gap-1.5">
            <dt className="text-xs text-ink-3">{t(`admin.directory.count.${key.replace("departments_", "")}`)}</dt>
            <dd data-testid={`${prefix}-${key}`} className="text-sm font-medium tabular-nums">
              {value}
            </dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

function Counts({ prefix, counts }: { prefix: string; counts: HrSyncCounts }) {
  const t = useT();
  return (
    <>
      <CountGroup
        title={t("admin.directory.people")}
        prefix={prefix}
        items={[
          ["scanned", counts.scanned],
          ["created", counts.created],
          ["updated", counts.updated],
          ["deactivated", counts.deactivated],
          ["reactivated", counts.reactivated],
          ["skipped", counts.skipped],
          ["duplicates", counts.duplicates],
        ]}
      />
      <CountGroup
        title={t("admin.directory.departments")}
        prefix={prefix}
        items={[
          ["departments_scanned", counts.departments_scanned],
          ["departments_created", counts.departments_created],
          ["departments_updated", counts.departments_updated],
          ["departments_deleted", counts.departments_deleted],
          ["departments_skipped", counts.departments_skipped],
        ]}
      />
    </>
  );
}

function SampleList({ id, title, items, total }: { id: string; title: string; items: string[]; total: number }) {
  const t = useT();
  if (items.length === 0) return null;
  return (
    <div data-testid={id} className="flex flex-col gap-1">
      <h4 className="text-xs font-medium text-ink-3">
        {title} ({items.length}
        {isSampleCapped(items, total) ? ` · ${t("admin.directory.sample.capped", { n: items.length })}` : ""})
      </h4>
      <p className="break-words font-mono text-xs text-ink-2">{items.join(", ")}</p>
    </div>
  );
}

function PreviewTile({ preview, previewedAt }: { preview: HrSyncPreview; previewedAt: string }) {
  const t = useT();
  const [lang] = useLang();
  return (
    <section data-testid="directory-preview" className={TILE_CLASS}>
      <h3 className="text-sm font-semibold">{t("admin.directory.preview-title")}</h3>
      <p data-testid="directory-preview-at" className="text-xs text-ink-3">
        {t("admin.directory.preview-at", { at: formatDateTime(previewedAt, lang) })}
      </p>
      {preview.would_abort ? (
        <p data-testid="directory-preview-abort" role="alert" className="text-sm text-warn">
          {t("admin.directory.abort-preview")} <ReasonText text={preview.would_abort} />
        </p>
      ) : null}
      <Counts prefix="directory-preview" counts={preview} />
      <SampleList id="directory-sample-create" title={t("admin.directory.sample.create")} items={preview.create_login_ids} total={preview.created} />
      <SampleList id="directory-sample-deactivate" title={t("admin.directory.sample.deactivate")} items={preview.deactivate_login_ids} total={preview.deactivated} />
      <SampleList id="directory-sample-reactivate" title={t("admin.directory.sample.reactivate")} items={preview.reactivate_login_ids} total={preview.reactivated} />
      <SampleList id="directory-sample-delete-dept" title={t("admin.directory.sample.delete-dept")} items={preview.delete_dept_codes} total={preview.departments_deleted} />
      <p data-testid="directory-preview-orphans-after" className="text-sm text-ink-2">
        {t("admin.directory.orphans-after", { n: preview.orphan_documents_after })}
      </p>
    </section>
  );
}

function ResultTile({ result }: { result: HrSyncResult }) {
  const t = useT();
  const [lang] = useLang();
  return (
    <section data-testid="directory-result" data-aborted={result.aborted_reason ? "true" : "false"} className={TILE_CLASS}>
      <h3 className="text-sm font-semibold">{t("admin.directory.result-title")}</h3>
      <p data-testid="directory-result-at" className="text-xs text-ink-3">
        {t("admin.directory.result-at", { at: formatDateTime(result.ran_at, lang) })}
      </p>
      {result.aborted_reason ? (
        <p data-testid="directory-result-abort" role="alert" className="text-sm text-warn">
          {t("admin.directory.abort-result")} <ReasonText text={result.aborted_reason} />
        </p>
      ) : (
        <p role="status" className="text-sm text-ink-2">{t("admin.directory.result-done")}</p>
      )}
      <Counts prefix="directory-result" counts={result} />
    </section>
  );
}

export function DirectoryTab() {
  const t = useT();
  const [lang] = useLang();
  const { status, runs, orphans, reloadAll } = useDirectorySync();
  const [previewState, setPreviewState] = useState<{ data: HrSyncPreview; at: string } | null>(null);
  const [result, setResult] = useState<HrSyncResult | null>(null);
  const [actionError, setActionError] = useState<unknown>(null);
  const [busy, setBusy] = useState<"preview" | "sync" | null>(null);
  const [isConfirmOpen, setIsConfirmOpen] = useState(false);

  const info = status.data;
  const canAct = info?.configured === true && busy === null;
  const none = t("admin.directory.none");
  // 확인 창 판정은 최근 회차보다 앞서 본 미리 보기를 없는 것으로 본다 — 그 사이 HR 자료가 바뀌었을 수 있다
  const preview = previewState && !isPreviewStale(previewState.at, runs.data?.[0]?.ran_at) ? previewState.data : null;

  async function handlePreview() {
    setActionError(null);
    setResult(null);
    setPreviewState(null); // 새 미리 보기가 실패해도 옛 것이 남아 확인을 건너뛰게 하지 않는다
    setBusy("preview");
    try {
      setPreviewState({ data: await previewHrSync(), at: new Date().toISOString() });
    } catch (caught) {
      setActionError(caught);
    }
    setBusy(null);
  }

  async function handleSync() {
    setIsConfirmOpen(false);
    setActionError(null);
    setResult(null); // 실패한 이번 시도 밑에 지난 결과가 남아 이번 것처럼 읽히지 않게
    setBusy("sync");
    try {
      setResult(await runHrSync());
      setPreviewState(null); // 동기화한 뒤의 미리 보기는 낡았다 — 다음 동기화는 다시 확인을 받는다
    } catch (caught) {
      setPreviewState(null); // 실패한 때(다른 곳이 돌고 있었을 수도)의 미리 보기도 믿지 않는다
      setActionError(caught);
    }
    setBusy(null);
    reloadAll(); // 막힌 때도 다시 읽는다 — 돌고 있던 맞추기 · 5분 간격의 까닭이 상태에 있다
  }

  function handleSyncClick() {
    if (needsSyncConfirm(preview)) setIsConfirmOpen(true);
    else void handleSync();
  }

  return (
    <div data-testid="admin-directory" className="flex flex-col gap-3">
      {status.error ? (
        <p data-testid="directory-status-error" role="alert" className="text-danger">
          {describeApiError(status.error, t)}
        </p>
      ) : null}
      {actionError ? (
        <p data-testid="directory-action-error" role="alert" className="text-danger">
          {describeApiError(actionError, t)}
        </p>
      ) : null}
      {status.isLoading ? <p className="text-ink-3">{t("common.loading")}</p> : null}
      {info ? (
        <section data-testid="directory-status" className={TILE_CLASS}>
          <p data-testid="directory-configured" data-configured={String(info.configured)} className={`text-sm ${info.configured ? "text-ink-2" : "text-warn"}`}>
            {t(info.configured ? "admin.directory.configured-yes" : "admin.directory.configured-no")}
          </p>
          <p data-testid="directory-enabled" data-enabled={String(info.enabled)} className="text-sm text-ink-2">
            {t(info.enabled ? "admin.directory.enabled-on" : "admin.directory.enabled-off")}
          </p>
          <p className="text-xs text-ink-3">
            <span data-testid="directory-next-run">{t("admin.directory.next-run", { at: info.next_run_at ? formatDateTime(info.next_run_at, lang) : none })}</span>
            {" · "}
            <span data-testid="directory-last-success">
              {t("admin.directory.last-success", { at: info.last_success_at ? formatDateTime(info.last_success_at, lang) : none })}
            </span>
            {" · "}
            <span data-testid="directory-last-failure">
              {t("admin.directory.last-failure", { at: info.last_failure ? formatDateTime(info.last_failure.at, lang) : none })}
              {info.last_failure ? (
                <>
                  {" - "}
                  <ReasonText text={info.last_failure.detail} />
                </>
              ) : null}
            </span>
          </p>
          <div className="flex flex-wrap items-center gap-2">
            <Button data-testid="directory-preview-run" disabled={!canAct} onClick={handlePreview}>
              {t("admin.directory.preview-run")}
            </Button>
            <Button data-testid="directory-sync-run" variant="primary" disabled={!canAct} onClick={handleSyncClick}>
              {t("admin.directory.sync-run")}
            </Button>
            <span role="status" className="text-xs text-ink-3">
              {busy ? <span data-testid="directory-busy">{t("admin.directory.working")}</span> : null}
            </span>
          </div>
        </section>
      ) : null}
      {previewState ? <PreviewTile preview={previewState.data} previewedAt={previewState.at} /> : null}
      {result ? <ResultTile result={result} /> : null}

      <section className={TILE_CLASS}>
        <h3 className="text-sm font-semibold">{t("admin.directory.runs-title")}</h3>
        {runs.error ? (
          <p data-testid="directory-runs-error" role="alert" className="text-danger">
            {describeApiError(runs.error, t)}
          </p>
        ) : null}
        {runs.data && runs.data.length === 0 ? (
          <p data-testid="directory-runs-empty" className="text-ink-3">
            {t("admin.directory.runs-empty")}
          </p>
        ) : null}
        {runs.data && runs.data.length > 0 ? (
          <table data-testid="directory-runs" className="w-full text-left text-sm">
            <thead className="text-xs text-ink-3">
              <tr>
                <th className="py-1 pr-3 font-medium">{t("admin.directory.col.time")}</th>
                <th className="py-1 pr-3 font-medium">{t("admin.directory.col.trigger")}</th>
                <th className="py-1 pr-3 font-medium">{t("admin.directory.col.outcome")}</th>
                <th className="py-1 pr-3 font-medium">{t("admin.directory.col.counts")}</th>
                <th className="py-1 font-medium">{t("admin.directory.col.detail")}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {runs.data.map((run, index) => (
                <tr key={run.id} data-testid={`directory-run-${index}`} data-run-id={run.id} data-trigger={run.trigger} data-outcome={run.outcome} className="align-top">
                  <td className="whitespace-nowrap py-1.5 pr-3 text-ink-2">{formatDateTime(run.ran_at, lang)}</td>
                  <td className="py-1.5 pr-3">{t(`admin.directory.trigger.${run.trigger}`)}</td>
                  <td className={`py-1.5 pr-3 ${run.outcome === "failure" ? "text-danger" : ""}`}>{t(`admin.directory.outcome.${run.outcome}`)}</td>
                  <td className="py-1.5 pr-3 text-xs text-ink-2">{t("admin.directory.run-counts", buildRunCountArgs(run))}</td>
                  <td className="py-1.5 text-xs">
                    <ReasonText text={run.detail} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : null}
      </section>

      <section className={TILE_CLASS}>
        <h3 className="text-sm font-semibold">{t("admin.directory.orphans-title")}</h3>
        <p className="text-xs text-ink-3">{t("admin.directory.orphans-note")}</p>
        {orphans.error ? (
          <p data-testid="directory-orphans-error" role="alert" className="text-danger">
            {describeApiError(orphans.error, t)}
          </p>
        ) : null}
        {orphans.data && orphans.data.length === 0 ? (
          <p data-testid="directory-orphans-empty" className="text-ink-3">
            {t("admin.directory.orphans-empty")}
          </p>
        ) : null}
        {orphans.data && orphans.data.length > 0 ? (
          <ul data-testid="directory-orphans" className="flex flex-col divide-y divide-line">
            {orphans.data.map((department) => (
              <li key={department.dept_code} data-testid={`directory-orphan-${department.dept_code}`} className="flex flex-col gap-1 py-2">
                <span className="font-mono text-sm">{department.dept_code}</span>
                <ul className="flex flex-col gap-0.5 pl-3">
                  {department.documents.map((document) => (
                    <li key={document.id} className="text-sm">
                      <Link href={`/documents/${document.id}`} data-testid={`directory-orphan-doc-${document.id}`} className="underline underline-offset-2 hover:text-accent">
                        {document.title}
                      </Link>
                      {document.doc_no ? <span className="text-xs text-ink-3"> · {document.doc_no}</span> : null}
                    </li>
                  ))}
                </ul>
              </li>
            ))}
          </ul>
        ) : null}
      </section>

      {isConfirmOpen ? (
        <Modal
          title={t("admin.directory.confirm-title")}
          testId="directory-confirm"
          onClose={() => setIsConfirmOpen(false)}
          footer={
            <>
              <Button data-testid="directory-confirm-cancel" onClick={() => setIsConfirmOpen(false)}>
                {t("common.cancel")}
              </Button>
              <Button data-testid="directory-confirm-run" variant="primary" onClick={handleSync}>
                {t("admin.directory.confirm-run")}
              </Button>
            </>
          }
        >
          <p data-testid="directory-confirm-text" className="text-sm text-ink-2">
            {preview
              ? t("admin.directory.confirm-changes", { deactivated: preview.deactivated, departments_deleted: preview.departments_deleted })
              : t("admin.directory.confirm-no-preview")}
          </p>
        </Modal>
      ) : null}
    </div>
  );
}
