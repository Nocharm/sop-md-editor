// 관리 · EQUIS 조회 — 켜짐 · 꺼짐과 빠진 설정, 마지막 성공 · 실패, 문서들이 쓰는 번호를 상태마다 센 수, 번호 하나로 지금 한 번 조회하는 시험. 주소 · 표 이름은 서버가 보내지 않는다.
"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { describeApiError } from "@/lib/api";
import { getEquisAdmin, testEquis, type EquisTest } from "@/lib/api-admin";
import { formatDateTime } from "@/lib/documents-model";
import { useT } from "@/lib/i18n";
import { useKeptResource } from "@/lib/use-kept-resource";

const TILE_CLASS = "flex flex-col gap-2 rounded-md border border-line bg-surface p-4";
const COUNTS = ["found", "not_found", "unavailable", "pending"] as const;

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
    <div data-testid="admin-equis" className="flex flex-col gap-3">
      {equis.error ? (
        <p data-testid="equis-error" role="alert" className="text-danger">
          {describeApiError(equis.error, t)}
        </p>
      ) : null}
      {equis.isLoading ? <p className="text-ink-3">{t("common.loading")}</p> : null}
      {data ? (
        <>
          <section className={TILE_CLASS}>
            <p data-testid="equis-state" data-on={String(data.is_enabled)} className={`text-sm ${data.is_enabled ? "text-ink-2" : "text-warn"}`}>
              {t(data.is_enabled ? "admin.equis.status.on" : "admin.equis.status.off")}
            </p>
            {data.missing.length > 0 ? (
              <p data-testid="equis-missing" className="font-mono text-xs break-words text-ink-2">
                {t("admin.mail.missing", { names: data.missing.join(", ") })}
              </p>
            ) : null}
            {data.problems.length > 0 ? (
              <ul className="flex flex-col gap-0.5 text-sm text-warn">
                {data.problems.map((code) => (
                  <li key={code} data-testid={`equis-problem-${code}`}>
                    {t(`admin.equis.problem.${code}`)}
                  </li>
                ))}
              </ul>
            ) : null}
            <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-sm sm:grid-cols-4">
              {COUNTS.map((state) => (
                <div key={state}>
                  <dt className="text-xs text-ink-3">{t(`admin.equis.count.${state}`)}</dt>
                  <dd data-testid={`equis-count-${state}`} className="text-lg font-semibold tabular-nums">
                    {data.counts[state]}
                  </dd>
                </div>
              ))}
            </dl>
            <p className="text-xs text-ink-3">
              {t("admin.equis.last-success", { at: data.last_success_at ? formatDateTime(data.last_success_at) : t("admin.overview.never") })}
              {data.last_failure ? <span className="text-danger"> · {t("admin.equis.last-failure", { at: formatDateTime(data.last_failure.at), reason: data.last_failure.reason })}</span> : null}
            </p>
          </section>
          <section className={TILE_CLASS}>
            <h2 className="text-sm font-semibold">{t("admin.equis.test-title")}</h2>
            <div className="flex flex-wrap items-center gap-2">
              <input
                data-testid="equis-test-number"
                value={number}
                onChange={(event) => setNumber(event.target.value)}
                placeholder={t("admin.equis.test-number")}
                aria-label={t("admin.equis.test-number")}
                className="h-8.5 w-72 rounded-md border border-line-2 bg-surface px-2.5 font-mono text-sm placeholder:font-sans"
              />
              <Button data-testid="equis-test-run" disabled={!data.is_enabled || isTesting} aria-busy={isTesting} onClick={handleTest}>
                {t("admin.equis.test-run")}
              </Button>
              <span role="status" className="text-sm">
                {isTesting ? <span className="text-ink-3">{t("admin.equis.test-waiting")}</span> : null}
                {result ? (
                  <span data-testid="equis-test-result" data-ok={String(result.ok)} className={result.ok ? "text-status-published-ink" : "text-danger"}>
                    {t(result.ok ? `admin.equis.test.${result.state}` : "admin.equis.test.failed", { ms: result.ms, reason: result.reason ?? "" })}
                  </span>
                ) : null}
                {testError ? (
                  <span data-testid="equis-test-error" className="text-danger">
                    {describeApiError(testError, t)}
                  </span>
                ) : null}
              </span>
            </div>
          </section>
        </>
      ) : null}
    </div>
  );
}
