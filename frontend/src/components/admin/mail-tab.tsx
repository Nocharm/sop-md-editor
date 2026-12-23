// 관리 · 메일 — 위에 사실 넷(메일 서버 · 최근 7일 · 실패 · 마지막), 아래에 최근 메일마다 한 줄(종류 · 받는 사람 · 문서 · 결과). 실패한 줄은 올렸을 때 다시 보낸다.
// 첫 시도를 끝내지 않은 줄이 있는 동안만 몇 초마다 다시 읽는다. 받는 주소와 본문은 서버가 보내지 않는다.
"use client";

import Link from "next/link";
import { useState } from "react";

import { MiniBars } from "@/components/charts/mini-bars";
import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icons";
import { Tag } from "@/components/ui/tag";
import { findMailLabelKey, getMailKindLook, getMailStateLook, isStillSending } from "@/lib/admin-model";
import { describeApiError } from "@/lib/api";
import { listMails, MAIL_LIST_LIMIT, retryMail, sendTestMail, type MailList, type MailRow } from "@/lib/api-admin";
import { displayPersonNameForLang } from "@/lib/documents-model";
import { useLang, useT, type Translate } from "@/lib/i18n";
import { displayDepartmentForLang } from "@/lib/review-model";
import { useIntervalWhile } from "@/lib/use-interval";
import { useKeptResource } from "@/lib/use-kept-resource";

import { AreaHeader } from "./area-header";
import { FactCard, FactGrid, OnTag, SettingsNotice, ShortTime } from "./facts";

const MAIL_POLL_MS = 3000; // 보내는 중인 줄이 끝날 때까지 다시 읽는 간격
const HEAD = "px-4 py-2 text-left text-xs font-semibold whitespace-nowrap text-ink-2";
const CELL = "px-4 py-1.5 align-middle";

/** 모르는 이름은 서버가 준 글자 그대로 */
function labelOf(t: Translate, group: "kind" | "row" | "problem", value: string, args?: Record<string, number>): string {
  const key = findMailLabelKey(group, value);
  return key ? t(key, args) : value;
}

function MailFacts({ data }: { data: MailList }) {
  const t = useT();
  const { week } = data;
  return (
    <FactGrid>
      <FactCard icon="link" tone={data.configured ? "ok" : "plain"} label={t("admin.mail.fact.server")}>
        <span data-testid="mail-state" data-configured={String(data.configured)}>
          <OnTag isOn={data.configured} />
        </span>
      </FactCard>
      <FactCard icon="mail" label={t("admin.overview.week")}>
        <span data-testid="mail-week">{t("admin.n.mails", { n: week.sent })}</span>
        <MiniBars values={week.daily} label={t("admin.mail.daily", { values: week.daily.join(" · ") })} />
      </FactCard>
      <FactCard icon="close" tone={week.failed > 0 ? "bad" : "plain"} label={t("admin.mail.fact.failed")}>
        <span data-testid="mail-failed" className={week.failed > 0 ? "text-danger" : ""}>
          {week.failed}
        </span>
      </FactCard>
      <FactCard icon="clock" label={t("admin.mail.fact.last")}>
        <ShortTime at={week.last_sent_at} testId="mail-last" />
      </FactCard>
    </FactGrid>
  );
}

function MailResult({ row, maxAttempts }: { row: MailRow; maxAttempts: number }) {
  const t = useT();
  const look = getMailStateLook(row);
  const reasonKey = row.last_error === null ? null : findMailLabelKey("reason", row.last_error);
  return (
    <span className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
      <Tag tone={look.tone} icon={look.icon}>
        {labelOf(t, "row", look.state, { n: row.attempts, max: maxAttempts })}
      </Tag>
      {row.last_error === null ? null : <span className={`text-xs text-ink-3 [overflow-wrap:anywhere] ${reasonKey ? "" : "font-mono"}`}>{reasonKey ? t(reasonKey) : row.last_error}</span>}
    </span>
  );
}

function MailDocument({ row }: { row: MailRow }) {
  if (row.kind === "test") return <span className="text-ink-4">-</span>;
  if (row.document === null) return <span className="[overflow-wrap:anywhere]">{row.about}</span>;
  return (
    <span className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
      <Link href={`/documents/${row.document.id}`} data-testid={`mail-document-${row.id}`} className="[overflow-wrap:anywhere] hover:underline">
        {row.document.title}
      </Link>
      <Tag className="font-mono">{row.document.doc_no}</Tag>
    </span>
  );
}

interface MailRowsProps {
  data: MailList;
  canAct: boolean;
  onRetry: (id: number) => void;
}

function MailRows({ data, canAct, onRetry }: MailRowsProps) {
  const t = useT();
  const [lang] = useLang();
  return (
    <div className="overflow-x-auto rounded-md border border-line bg-surface">
      <table data-testid="mail-table" className="w-full text-sm">
        <thead className="bg-sunken">
          <tr>
            {["kind", "to", "document", "state"].map((name) => (
              <th key={name} scope="col" className={HEAD}>
                {t(`admin.mail.col.${name}`)}
              </th>
            ))}
            <th scope="col" className={HEAD}>
              <span className="sr-only">{t("admin.mail.col.action")}</span>
            </th>
            <th scope="col" className={`${HEAD} text-right`}>{t("admin.mail.col.time")}</th>
          </tr>
        </thead>
        <tbody>
          {data.mails.map((row) => {
            const kind = getMailKindLook(row.kind);
            return (
              <tr key={row.id} data-testid={`mail-row-${row.id}`} data-state={row.state} data-kind={row.kind} className="reveal-row h-10 border-t border-line hover:bg-hover">
                <td className={CELL}>
                  <Tag tone={kind.tone} icon={kind.icon}>
                    {labelOf(t, "kind", row.kind)}
                  </Tag>
                </td>
                <td className={`${CELL} whitespace-nowrap`}>
                  <span className="font-semibold">{displayPersonNameForLang(row.to, lang)}</span>
                  <span className="ml-1.5 text-xs text-ink-3">{displayDepartmentForLang(row.to, lang)}</span>
                </td>
                <td className={`${CELL} min-w-60`} title={row.subject}>
                  <MailDocument row={row} />
                </td>
                <td className={`${CELL} min-w-40`}>
                  <MailResult row={row} maxAttempts={data.max_attempts} />
                </td>
                <td className={`${CELL} text-right`}>
                  {row.can_retry ? (
                    <Button size="sm" data-testid={`mail-retry-${row.id}`} aria-label={t("admin.mail.retry-aria", { id: row.id })} disabled={!canAct} onClick={() => onRetry(row.id)} className="reveal">
                      <Icon name="refresh" className="size-3.5" />
                      {t("admin.mail.retry")}
                    </Button>
                  ) : null}
                </td>
                <td className={`${CELL} text-right whitespace-nowrap text-ink-2 tabular-nums`}>
                  <ShortTime at={row.created_at} />
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export function MailTab() {
  const t = useT();
  const mail = useKeptResource("admin-mail", () => listMails());
  const [isBusy, setIsBusy] = useState(false);
  const [actionError, setActionError] = useState<unknown>(null);

  const { data } = mail;
  const isWaiting = data !== null && data.configured && data.mails.some(isStillSending); // 꺼진 서버에 남은 줄은 아무도 보내지 않는다
  useIntervalWhile(isWaiting, MAIL_POLL_MS, () => {
    if (!mail.isFetching) mail.reload(); // 읽는 중에 다시 부르면 그 답을 버린다 — 3초보다 느린 답이 영영 안 보이지 않게
  });

  async function handleAction(run: () => Promise<unknown>) {
    setActionError(null);
    setIsBusy(true);
    try {
      await run();
    } catch (caught) {
      setActionError(caught);
    }
    setIsBusy(false);
    mail.reload();
  }

  const shownError = actionError ?? mail.error;
  const canAct = data?.configured === true && !isBusy;
  return (
    <div data-testid="admin-mail" className="flex flex-col gap-4">
      <AreaHeader
        area="mail"
        actions={
          <>
            <span role="status" className="text-sm text-ink-3">
              {isWaiting ? <span data-testid="mail-waiting">{t("admin.mail.waiting")}</span> : null}
            </span>
            <Button data-testid="mail-test-run" disabled={!canAct} onClick={() => void handleAction(sendTestMail)}>
              <Icon name="mail" />
              {t("admin.mail.test-run")}
            </Button>
          </>
        }
      />
      {shownError ? (
        <p data-testid="mail-error" role="alert" className="text-danger">
          {describeApiError(shownError, t)}
        </p>
      ) : null}
      {mail.isLoading ? <p className="text-ink-3">{t("common.loading")}</p> : null}
      {data ? (
        <>
          <MailFacts data={data} />
          <SettingsNotice testId="mail" text={data.configured ? undefined : t("admin.mail.off")} missing={data.missing} problems={data.problems.map((code) => ({ code, text: labelOf(t, "problem", code) }))} />
          {data.mails.length === 0 ? (
            <p data-testid="mail-empty" className="rounded-md border border-line px-4 py-10 text-center text-ink-2">
              {t("admin.mail.empty")}
            </p>
          ) : (
            <MailRows data={data} canAct={canAct} onRetry={(id) => void handleAction(() => retryMail(id))} />
          )}
          {data.mails.length >= MAIL_LIST_LIMIT ? <p className="text-xs text-ink-3">{t("admin.mail.limit", { n: data.mails.length })}</p> : null}
        </>
      ) : null}
    </div>
  );
}
