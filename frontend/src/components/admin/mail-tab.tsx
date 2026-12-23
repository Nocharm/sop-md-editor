// 관리 · Mail 탭 — 메일 켜짐 · 꺼짐 한 줄(꺼졌으면 빠진 env 이름 · 쓸 수 없는 설정), 나에게 시험 메일, 최근 50통 표, 실패 · 건너뜀 줄 다시 보내기. 시험 메일 · 다시 보낸 줄은 그 줄이 끝날 때까지 몇 초마다 다시 읽는다.
"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { findMailLabelKey } from "@/lib/admin-model";
import { describeApiError } from "@/lib/api";
import { listMails, retryMail, sendTestMail, type MailRow } from "@/lib/api-admin";
import { formatDateTime } from "@/lib/documents-model";
import { useT, type Translate } from "@/lib/i18n";
import { useIntervalWhile } from "@/lib/use-interval";
import { useKeptResource } from "@/lib/use-kept-resource";

import { AreaHeader } from "./area-header";

const MAIL_POLL_MS = 3000; // 보낸 줄이 sent · failed가 될 때까지 다시 읽는 간격
const TILE_CLASS = "flex flex-col gap-2 rounded-md border border-line bg-surface p-4";
const STATE_CLASS: Record<string, string> = {
  sent: "text-status-published-ink",
  failed: "text-danger",
  skipped: "text-warn",
};

/** 모르는 이름은 서버가 준 글자 그대로 */
function labelOf(t: Translate, group: "kind" | "row" | "problem", value: string): string {
  const key = findMailLabelKey(group, value);
  return key ? t(key) : value;
}

/** 첫 시도가 아직 끝나지 않은 줄 — 실패해 다시 시도를 기다리는 줄은 last_error가 있어 몇 분 뒤라 계속 다시 읽지 않는다 */
function isStillSending(row: MailRow): boolean {
  return row.state === "queued" && row.last_error === null;
}

export function MailTab() {
  const t = useT();
  const mail = useKeptResource("admin-mail", () => listMails());
  const [watchedId, setWatchedId] = useState<number | null>(null);
  const [busy, setBusy] = useState<"test" | number | null>(null);
  const [actionError, setActionError] = useState<unknown>(null);

  const data = mail.data;
  const watched = watchedId === null ? null : (data?.mails.find((row) => row.id === watchedId) ?? null);
  const isWaiting = watchedId !== null && (watched === null || isStillSending(watched)); // 줄이 목록에 아직 없는 동안도 기다린다
  useIntervalWhile(isWaiting, MAIL_POLL_MS, () => {
    if (!mail.isFetching) mail.reload(); // 읽는 중에 다시 부르면 그 답을 버린다 — 3초보다 느린 답이 영영 안 보이지 않게
  });

  async function handleTest() {
    setActionError(null);
    setBusy("test");
    try {
      setWatchedId((await sendTestMail()).id);
    } catch (caught) {
      setActionError(caught);
    }
    setBusy(null);
    mail.reload();
  }

  async function handleRetry(id: number) {
    setActionError(null);
    setBusy(id);
    try {
      await retryMail(id);
      setWatchedId(id);
    } catch (caught) {
      setActionError(caught);
    }
    setBusy(null);
    mail.reload();
  }

  const shownError = actionError ?? mail.error;
  const canAct = data?.configured === true && busy === null;

  return (
    <div data-testid="admin-mail" className="flex flex-col gap-4">
      <AreaHeader area="mail" />
      {shownError ? (
        <p data-testid="mail-error" role="alert" className="text-danger">
          {describeApiError(shownError, t)}
        </p>
      ) : null}
      {mail.isLoading ? <p className="text-ink-3">{t("common.loading")}</p> : null}
      {data ? (
        <>
          <section data-testid="mail-status" className={TILE_CLASS}>
            <p data-testid="mail-state" data-configured={String(data.configured)} className={`text-sm ${data.configured ? "text-ink-2" : "text-warn"}`}>
              {t(data.configured ? "admin.mail.status.on" : "admin.mail.status.off")}
            </p>
            {data.missing.length > 0 ? (
              <p data-testid="mail-missing" className="font-mono text-xs break-words text-ink-2">
                {t("admin.missing", { names: data.missing.join(", ") })}
              </p>
            ) : null}
            {data.problems.length > 0 ? (
              <ul className="flex flex-col gap-0.5 text-sm text-warn">
                {data.problems.map((code) => (
                  <li key={code} data-testid={`mail-problem-${code}`}>
                    {labelOf(t, "problem", code)}
                  </li>
                ))}
              </ul>
            ) : null}
            <div className="flex flex-wrap items-center gap-2">
              <Button data-testid="mail-test-run" disabled={!canAct} onClick={handleTest}>
                {t("admin.mail.test-run")}
              </Button>
              <span role="status" className="text-xs text-ink-3">
                {isWaiting ? <span data-testid="mail-waiting">{t("admin.mail.waiting")}</span> : null}
              </span>
            </div>
          </section>

          <section className={TILE_CLASS}>
            <h3 className="text-sm font-semibold">{t("admin.mail.recent-title")}</h3>
            {data.mails.length === 0 ? (
              <p data-testid="mail-empty" className="text-ink-3">
                {t("admin.mail.empty")}
              </p>
            ) : (
              <div className="overflow-x-auto">
                <table data-testid="mail-table" className="w-full text-left text-sm">
                  <thead className="text-xs whitespace-nowrap text-ink-3">
                    <tr>
                      <th className="py-1 pr-3 font-medium">{t("admin.mail.col.kind")}</th>
                      <th className="py-1 pr-3 font-medium">{t("admin.mail.col.to")}</th>
                      <th className="py-1 pr-3 font-medium">{t("admin.mail.col.subject")}</th>
                      <th className="py-1 pr-3 font-medium">{t("admin.mail.col.state")}</th>
                      <th className="py-1 pr-3 font-medium">{t("admin.mail.col.attempts")}</th>
                      <th className="py-1 pr-3 font-medium">{t("admin.mail.col.time")}</th>
                      <th className="py-1 pr-3 font-medium">{t("admin.mail.col.reason")}</th>
                      <th className="py-1">
                        <span className="sr-only">{t("admin.mail.col.action")}</span>
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {data.mails.map((row) => (
                      <tr key={row.id} data-testid={`mail-row-${row.id}`} data-state={row.state} data-kind={row.kind} className="align-top">
                        <td className="py-1.5 pr-3 whitespace-nowrap">{labelOf(t, "kind", row.kind)}</td>
                        <td className="min-w-36 py-1.5 pr-3 font-mono text-xs [overflow-wrap:anywhere]">{row.to_login}</td>
                        <td className="min-w-40 py-1.5 pr-3 [overflow-wrap:anywhere]">{row.subject}</td>
                        <td className={`py-1.5 pr-3 whitespace-nowrap ${STATE_CLASS[row.state] ?? "text-ink-2"}`}>{labelOf(t, "row", row.state)}</td>
                        <td className="py-1.5 pr-3 tabular-nums">{row.attempts}</td>
                        <td className="py-1.5 pr-3 text-xs whitespace-nowrap text-ink-2">{formatDateTime(row.created_at)}</td>
                        <td className="min-w-32 py-1.5 pr-3 text-xs text-ink-3 [overflow-wrap:anywhere]">{row.last_error}</td>
                        <td className="py-1.5">
                          {row.can_retry ? (
                            <Button data-testid={`mail-retry-${row.id}`} size="sm" aria-label={t("admin.mail.retry-aria", { id: row.id })} disabled={!canAct} onClick={() => void handleRetry(row.id)}>
                              {t("admin.mail.retry")}
                            </Button>
                          ) : null}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      ) : null}
    </div>
  );
}
