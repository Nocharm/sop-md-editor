// 관리 · EQUIS 조회 — 켜짐과 마지막 조회, 문서들의 번호가 EQUIS의 어디에 있는지(칩마다의 수). 머리에서 번호 하나로 지금 한 번 조회해 본다. 주소 · 표 이름은 서버가 보내지 않는다.
"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Icon, type IconName } from "@/components/ui/icons";
import { Tag, type TagTone } from "@/components/ui/tag";
import { describeApiError } from "@/lib/api";
import { getEquisAdmin, testEquis, type EquisAdmin, type EquisTest } from "@/lib/api-admin";
import { formatDateTime } from "@/lib/documents-model";
import { useT } from "@/lib/i18n";
import { useKeptResource } from "@/lib/use-kept-resource";

import { AreaHeader } from "./area-header";
import { FactCard, FactGrid, Notice, OnTag, SettingsNotice, ShortTime } from "./facts";

interface CountLook {
  name: keyof EquisAdmin["counts"];
  tone: TagTone;
  icon: IconName;
  isRare?: boolean; // 0이면 보이지 않는다
}

const COUNTS: readonly CountLook[] = [
  { name: "current", tone: "ok", icon: "check" },
  { name: "in_progress", tone: "accent", icon: "clock" },
  { name: "not_found", tone: "off", icon: "minus" },
  { name: "retired", tone: "bad", icon: "warning", isRare: true },
  { name: "unavailable", tone: "warn", icon: "warning", isRare: true },
  { name: "pending", tone: "plain", icon: "clock", isRare: true },
];

export function EquisTab() {
  const t = useT();
  const equis = useKeptResource("admin-equis", () => getEquisAdmin());
  const [number, setNumber] = useState("");
  const [isTesting, setIsTesting] = useState(false);
  const [result, setResult] = useState<EquisTest | null>(null);
  const [testError, setTestError] = useState<unknown>(null);
  const { data } = equis;

  async function handleTest() {
    setIsTesting(true);
    setResult(null);
    setTestError(null);
    try {
      setResult(await testEquis(number));
    } catch (caught) {
      setTestError(caught);
    }
    setIsTesting(false);
    equis.reload(); // 시험도 여느 조회처럼 남아 마지막 성공 · 실패가 바뀐다
  }

  return (
    <div data-testid="admin-equis" className="flex flex-col gap-4">
      <div>
        <AreaHeader
          area="equis"
          actions={
            <>
              <input
                data-testid="equis-test-number"
                value={number}
                onChange={(event) => setNumber(event.target.value)}
                placeholder={t("admin.equis.test-number")}
                aria-label={t("admin.equis.test-number")}
                className="h-8.5 w-72 rounded-md border border-line-2 bg-surface px-2.5 font-mono text-sm placeholder:font-sans"
              />
              <Button data-testid="equis-test-run" disabled={!data?.is_enabled || isTesting} aria-busy={isTesting} onClick={handleTest}>
                <Icon name="refresh" />
                {t("admin.equis.test-run")}
              </Button>
            </>
          }
        />
        <div role="status">
          {isTesting ? <p className="mt-3 text-sm text-ink-3">{t("admin.equis.test-waiting")}</p> : null}
          {result ? (
            <div data-testid="equis-test-result" data-ok={String(result.ok)} className="mt-3">
              <Notice tone={result.ok ? "ok" : "bad"}>{t(result.ok ? `admin.equis.test.${result.state}` : "admin.equis.test.failed", { ms: result.ms, reason: result.reason ?? "" })}</Notice>
            </div>
          ) : null}
          {testError ? (
            <div className="mt-3">
              <Notice tone="bad" testId="equis-test-error">
                {describeApiError(testError, t)}
              </Notice>
            </div>
          ) : null}
        </div>
      </div>
      {equis.error ? (
        <p data-testid="equis-error" role="alert" className="text-danger">
          {describeApiError(equis.error, t)}
        </p>
      ) : null}
      {equis.isLoading ? <p className="text-ink-3">{t("common.loading")}</p> : null}
      {data ? (
        <>
          <FactGrid>
            <FactCard icon="link" tone={data.is_enabled ? "ok" : "plain"} label={t("admin.equis.fact.state")}>
              <OnTag isOn={data.is_enabled} testId="equis-state" title={t("admin.equis.reads")} />
            </FactCard>
            <FactCard icon="clock" label={t("admin.equis.fact.last")}>
              <ShortTime at={data.last_success_at} testId="equis-last" />
            </FactCard>
            <FactCard icon="document" label={t("admin.equis.fact.numbers")} className="col-span-2">
              {COUNTS.filter(({ name, isRare }) => !isRare || data.counts[name] > 0).map(({ name, tone, icon }) => (
                <Tag key={name} testId={`equis-count-${name}`} tone={tone} icon={icon}>
                  {t(`admin.equis.count.${name}`, { n: data.counts[name] })}
                </Tag>
              ))}
            </FactCard>
          </FactGrid>
          <SettingsNotice
            testId="equis"
            text={data.is_enabled ? undefined : t("admin.equis.off")}
            missing={data.missing}
            problems={data.problems.map((code) => ({ code, text: t(`admin.equis.problem.${code}`) }))}
          />
          {data.last_failure ? (
            <Notice tone="bad" testId="equis-last-failure">
              {t("admin.equis.last-failure", { at: formatDateTime(data.last_failure.at), reason: data.last_failure.reason })}
            </Notice>
          ) : null}
        </>
      ) : null}
    </div>
  );
}
