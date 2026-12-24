// 관리 · 직원 동기화 — 위에 사실 넷(직원 명단과의 연결 · 자동 동기화 · 마지막 성공 · 지금 앱에 있는 사람), 미리보기와 결과는 수 상자와 이름 칩으로, 아래에 지난 회차와 부서가 없어진 문서.
// 지금 동기화는 비활성 · 부서 지움이 있거나, 미리 보기가 없거나 낡았으면 확인 창을 거친다. 판정은 서버가 보낸 값만 그린다.
// 화면 꼴 출처: sop-archivist frontend/src/components/admin/hr-sync-panel.tsx(2026-12-22, 꼴만 보고 다시 씀).
"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import type { TileTone } from "@/components/ui/icon-tile";
import { Icon, type IconName } from "@/components/ui/icons";
import { Modal } from "@/components/ui/modal";
import { Tag, type TagTone } from "@/components/ui/tag";
import { isPreviewStale, needsSyncConfirm, readSourceState, type HrSourceState } from "@/lib/admin-model";
import { describeApiError } from "@/lib/api";
import { previewHrSync, runHrSync, type HrSyncPreview, type HrSyncResult, type HrSyncStatus } from "@/lib/api-admin";
import { formatDateTime } from "@/lib/documents-model";
import { useT } from "@/lib/i18n";
import { useDirectorySync } from "@/lib/use-directory-sync";

import { AreaHeader } from "./area-header";
import { ChangesCard } from "./directory-changes";
import { DirectoryOrphans, DirectoryRuns, ReasonText } from "./directory-history";
import { FactCard, FactGrid, Notice, OnTag, ShortTime } from "./facts";

const SOURCE_LOOK: Record<HrSourceState, { tone: TagTone; icon: IconName; tile: TileTone }> = {
  missing: { tone: "off", icon: "minus", tile: "plain" },
  ready: { tone: "plain", icon: "check", tile: "plain" },
  answered: { tone: "ok", icon: "check", tile: "ok" },
  silent: { tone: "bad", icon: "close", tile: "bad" },
};

function DirectoryFacts({ status }: { status: HrSyncStatus }) {
  const t = useT();
  const source = readSourceState(status);
  const look = SOURCE_LOOK[source];
  return (
    <>
      <FactGrid>
        <FactCard icon="link" tone={look.tile} label={t("admin.directory.fact.source")}>
          <Tag testId="directory-configured" data-configured={String(status.configured)} data-source={source} tone={look.tone} icon={look.icon}>
            {t(`admin.directory.source.${source}`)}
          </Tag>
        </FactCard>
        <FactCard icon="clock" label={t("admin.directory.fact.auto")}>
          <span data-testid="directory-enabled" data-enabled={String(status.enabled)}>
            <OnTag isOn={status.enabled} title={status.enabled ? undefined : t("admin.directory.auto-off")} />
          </span>
          {status.next_run_at ? (
            <span className="text-[13px] font-medium text-ink-2">
              {t("admin.directory.next-run")} <ShortTime at={status.next_run_at} isNext testId="directory-next-run" />
            </span>
          ) : null}
        </FactCard>
        <FactCard icon="check" label={t("admin.directory.fact.last")}>
          <ShortTime at={status.last_success_at} testId="directory-last-success" />
        </FactCard>
        <FactCard icon="people" label={t("admin.directory.fact.now")}>
          <span data-testid="directory-now">
            {t("admin.n.people", { n: status.employees })} · {t("admin.n.departments", { n: status.departments })}
          </span>
        </FactCard>
      </FactGrid>
      {status.configured ? null : (
        <Notice tone="warn" testId="directory-missing">
          {t("admin.directory.source-missing")}
        </Notice>
      )}
      {status.last_failure ? (
        <Notice tone="bad" testId="directory-last-failure">
          {t("admin.directory.last-failure", { at: formatDateTime(status.last_failure.at) })}: <ReasonText text={status.last_failure.detail} />
        </Notice>
      ) : null}
    </>
  );
}

function PreviewCard({ preview, at }: { preview: HrSyncPreview; at: string }) {
  const t = useT();
  return (
    <section data-testid="directory-preview" className="rounded-md border border-accent/35 bg-surface px-4 py-3.5">
      <ChangesCard prefix="directory-preview" icon="eye" tone="accent" title={t("admin.directory.preview-title")} tag={<Tag tone="accent">{t("admin.directory.preview-tag")}</Tag>} at={at} changes={preview}>
        {preview.would_abort ? (
          <Notice tone="warn" testId="directory-preview-abort">
            {t("admin.directory.abort-preview")}: <ReasonText text={preview.would_abort} />
          </Notice>
        ) : null}
        {preview.orphan_documents_after > 0 ? (
          <Notice tone="plain" testId="directory-preview-orphans-after">
            {t("admin.directory.orphans-after", { n: preview.orphan_documents_after })}
          </Notice>
        ) : null}
      </ChangesCard>
    </section>
  );
}

function ResultCard({ result }: { result: HrSyncResult }) {
  const t = useT();
  const isStopped = result.aborted_reason !== null;
  return (
    <section data-testid="directory-result" data-aborted={String(isStopped)} className="rounded-md border border-line bg-surface px-4 py-3.5">
      <ChangesCard
        prefix="directory-result"
        icon={isStopped ? "warning" : "check"}
        tone={isStopped ? "warn" : "ok"}
        title={t("admin.directory.result-title")}
        tag={<Tag tone={isStopped ? "warn" : "ok"}>{t(isStopped ? "admin.directory.result-stopped" : "admin.directory.result-applied")}</Tag>}
        at={result.ran_at}
        changes={result}
      >
        {isStopped ? (
          <Notice tone="warn" testId="directory-result-abort">
            {t("admin.directory.abort-result")}: <ReasonText text={result.aborted_reason} />
          </Notice>
        ) : null}
      </ChangesCard>
    </section>
  );
}

export function DirectoryTab() {
  const t = useT();
  const { status, runs, orphans, reloadAll } = useDirectorySync();
  const [previewState, setPreviewState] = useState<{ data: HrSyncPreview; at: string } | null>(null);
  const [result, setResult] = useState<HrSyncResult | null>(null);
  const [actionError, setActionError] = useState<unknown>(null);
  const [busy, setBusy] = useState<"preview" | "sync" | null>(null);
  const [isConfirmOpen, setIsConfirmOpen] = useState(false);

  const info = status.data;
  const canAct = info?.configured === true && busy === null;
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

  const errors: [string, unknown][] = [["directory-status-error", status.error], ["directory-action-error", actionError], ["directory-runs-error", runs.error], ["directory-orphans-error", orphans.error]];
  return (
    <div data-testid="admin-directory" className="flex flex-col gap-4">
      <AreaHeader
        area="directory"
        actions={
          <>
            <span role="status" className="text-sm text-ink-3">
              {busy ? <span data-testid="directory-busy">{t("admin.directory.working")}</span> : null}
              {result ? <span className="sr-only">{t(result.aborted_reason === null ? "admin.directory.result-applied" : "admin.directory.result-stopped")}</span> : null}
            </span>
            <Button data-testid="directory-preview-run" disabled={!canAct} onClick={handlePreview}>
              <Icon name="eye" />
              {t("admin.directory.preview-run")}
            </Button>
            <Button data-testid="directory-sync-run" variant="primary" disabled={!canAct} onClick={handleSyncClick}>
              <Icon name="refresh" />
              {t("admin.directory.sync-run")}
            </Button>
          </>
        }
      />
      {errors.map(([testId, error]) =>
        error ? (
          <p key={testId} data-testid={testId} role="alert" className="text-danger">
            {describeApiError(error, t)}
          </p>
        ) : null,
      )}
      {status.isLoading ? <p className="text-ink-3">{t("common.loading")}</p> : null}
      {info ? <DirectoryFacts status={info} /> : null}
      {previewState ? <PreviewCard preview={previewState.data} at={previewState.at} /> : null}
      {result ? <ResultCard result={result} /> : null}
      {orphans.data ? <DirectoryOrphans departments={orphans.data} /> : null}
      {runs.data ? <DirectoryRuns runs={runs.data} /> : null}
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
