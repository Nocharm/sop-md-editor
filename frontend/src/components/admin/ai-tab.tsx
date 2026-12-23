// 관리 · AI 탭 — 켜짐 · 꺼짐 한 줄(꺼졌으면 켜는 법 · 설정 문제마다 고칠 줄), 모델마다 마지막 성공 · 실패와 시험(하나 또는 차례로, 멈춤 있음), 지난 30일 기능별 수, 수만 복사. 주소 · 토큰 · 글은 서버가 보내지 않는다.
"use client";

import { useRef, useState } from "react";
import { flushSync } from "react-dom";

import { Button } from "@/components/ui/button";
import { buildAiUsageText, findAiLabelKey, findFailureHintKey, formatLatency, sortFailures } from "@/lib/ai-admin-model";
import { describeApiError } from "@/lib/api";
import { getAiAdmin, testAiModel, type AiTestResult } from "@/lib/api-admin";
import { copyText } from "@/lib/clipboard";
import { formatDateTime } from "@/lib/documents-model";
import { useLang, useT, type Translate } from "@/lib/i18n";
import { useAbortOnLeave } from "@/lib/use-abort-on-leave";
import { useKeptResource } from "@/lib/use-kept-resource";

import { AreaHeader } from "./area-header";

const TILE_CLASS = "flex flex-col gap-2 rounded-md border border-line bg-surface p-4";
const NUMBER_CELL = "py-1.5 pr-3 text-right tabular-nums whitespace-nowrap";

/** 모델 한 줄의 시험 — 기다리는 중 · 서버의 답(성공이든 까닭이든) · 끊김(서버 오류) · 사람이 멈춤 */
type TestState = { kind: "waiting" } | { kind: "done"; result: AiTestResult } | { kind: "error"; error: unknown } | { kind: "stopped" };

function isAbort(error: unknown): boolean {
  return typeof error === "object" && error !== null && "name" in error && error.name === "AbortError";
}

/** 모르는 이름은 서버가 준 글자 그대로 */
function labelOf(t: Translate, group: "problem" | "code" | "test" | "feature", value: string): string {
  const key = findAiLabelKey(group, value);
  return key ? t(key) : value;
}

export function AiTab() {
  const t = useT();
  const [lang] = useLang();
  const ai = useKeptResource("admin-ai", () => getAiAdmin());
  const [tests, setTests] = useState<Record<string, TestState>>({});
  const [stopper, setStopper] = useState<AbortController | null>(null);
  const [copy, setCopy] = useState<{ text: string; isCopied: boolean } | null>(null);
  const modelsTitle = useRef<HTMLHeadingElement>(null); // 멈춤 단추가 사라지면 포커스가 갈 자리
  useAbortOnLeave(stopper); // 떠나거나 탭을 옮기면 끊고 남은 모델도 부르지 않는다

  const data = ai.data;
  const isTesting = stopper !== null;
  const canTest = data?.is_on === true && !isTesting;

  async function runTests(names: string[]) {
    const controller = new AbortController();
    setStopper(controller);
    setTests({});
    let isStopped = false;
    for (const name of names) {
      setTests((prev) => ({ ...prev, [name]: { kind: "waiting" } }));
      try {
        const result = await testAiModel(name, controller.signal);
        setTests((prev) => ({ ...prev, [name]: { kind: "done", result } }));
      } catch (caught) {
        const state: TestState = isAbort(caught) ? { kind: "stopped" } : { kind: "error", error: caught };
        setTests((prev) => ({ ...prev, [name]: state }));
        if (isAbort(caught)) {
          isStopped = true;
          break; // 멈추면 남은 모델도 부르지 않는다
        }
      }
    }
    flushSync(() => setStopper(null)); // 멈춤 단추가 지워진 뒤에 포커스를 옮긴다
    if (isStopped) modelsTitle.current?.focus();
    ai.reload(); // 시험도 기록에 한 줄이라 마지막 성공 · 실패가 바뀐다
  }

  async function handleCopy() {
    if (!data) return;
    // copyText는 첫 await 앞에서 복사한다 — 평문 HTTP의 execCommand 폴백은 누른 그 순간에만 된다
    const text = buildAiUsageText(data);
    setCopy({ text, isCopied: await copyText(text) });
  }

  function renderTest(name: string, index: number) {
    const state = tests[name];
    if (!state) return null;
    if (state.kind === "waiting") return <span data-testid={`ai-test-result-${index}`} data-state="waiting" className="text-xs text-ink-3">{t("admin.ai.test-waiting")}</span>;
    if (state.kind === "stopped") return <span data-testid={`ai-test-result-${index}`} data-state="stopped" className="text-xs text-ink-3">{t("admin.ai.test-stopped")}</span>;
    if (state.kind === "error") return <span data-testid={`ai-test-result-${index}`} data-state="error" role="alert" className="text-xs text-danger">{describeApiError(state.error, t)}</span>;
    const { result } = state;
    const time = formatLatency(result.latency_ms);
    return (
      <span data-testid={`ai-test-result-${index}`} data-state={result.ok ? "ok" : "failed"} data-code={result.code} className={`flex flex-col gap-0.5 text-xs ${result.ok ? "text-status-published-ink" : "text-danger"}`}>
        <span className="font-mono">{t(result.ok ? "admin.ai.test-ok" : "admin.ai.test-failed", { code: result.code, time })}</span>
        <span className={result.ok ? "text-ink-3" : "text-ink-2"}>{labelOf(t, "test", result.code)}</span>
      </span>
    );
  }

  return (
    <div data-testid="admin-ai" className="flex flex-col gap-4">
      <AreaHeader area="ai" />
      {ai.error ? (
        <p data-testid="ai-error" role="alert" className="text-danger">
          {describeApiError(ai.error, t)}
        </p>
      ) : null}
      {ai.isLoading ? <p className="text-ink-3">{t("common.loading")}</p> : null}
      {data ? (
        <>
          <section data-testid="ai-status" className={TILE_CLASS}>
            <p data-testid="ai-state" data-on={String(data.is_on)} className={`text-sm ${data.is_on ? "text-ink-2" : "text-warn"}`}>
              {t(data.is_on ? "admin.ai.status.on" : data.problems.length > 0 ? "admin.ai.status.broken" : "admin.ai.status.off")}
            </p>
            {data.problems.length > 0 ? (
              <ul className="flex flex-col gap-0.5 text-sm text-warn">
                {data.problems.map((code) => (
                  <li key={code} data-testid={`ai-problem-${code}`}>
                    {labelOf(t, "problem", code)}
                  </li>
                ))}
              </ul>
            ) : null}
          </section>

          <section className={TILE_CLASS}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 ref={modelsTitle} tabIndex={-1} className="text-sm font-semibold outline-none">
                {t("admin.ai.models-title")}
              </h3>
              <div className="flex flex-wrap items-center gap-2">
                {isTesting ? (
                  <Button data-testid="ai-test-stop" size="sm" onClick={() => stopper?.abort()}>
                    {t("admin.ai.test-stop")}
                  </Button>
                ) : null}
                {data.models.length > 1 ? (
                  <Button data-testid="ai-test-all" size="sm" disabled={!canTest} onClick={() => void runTests(data.models.map((model) => model.name))}>
                    {t("admin.ai.test-all")}
                  </Button>
                ) : null}
              </div>
            </div>
            {data.models.length === 0 ? (
              <p data-testid="ai-models-empty" className="text-ink-3">
                {t(data.problems.includes("no_model") ? "admin.ai.models-empty" : !data.is_on && data.problems.length === 0 ? "admin.ai.models-off" : "admin.ai.models-unread")}
              </p>
            ) : (
              <div className="overflow-x-auto">
                <table data-testid="ai-models" className="w-full text-left text-sm">
                  <thead className="text-xs whitespace-nowrap text-ink-3">
                    <tr>
                      <th className="py-1 pr-3 font-medium">{t("admin.ai.col.model")}</th>
                      <th className="py-1 pr-3 font-medium">{t("admin.ai.col.last-ok")}</th>
                      <th className="py-1 pr-3 font-medium">{t("admin.ai.col.last-failed")}</th>
                      <th className="py-1 font-medium">{t("admin.ai.col.test")}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {data.models.map((model, index) => (
                      <tr key={model.name} data-testid={`ai-model-${index}`} className="align-top">
                        <td className="min-w-40 py-1.5 pr-3 font-mono text-xs [overflow-wrap:anywhere]">{model.name}</td>
                        <td data-testid={`ai-model-ok-${index}`} className="py-1.5 pr-3 text-xs whitespace-nowrap text-ink-2">
                          {model.last_ok_at ? formatDateTime(model.last_ok_at) : t("admin.ai.never")}
                        </td>
                        <td data-testid={`ai-model-failed-${index}`} className="min-w-36 py-1.5 pr-3 text-xs text-ink-2">
                          {model.last_failed_at ? (
                            <span className="flex flex-col gap-0.5">
                              <span className="whitespace-nowrap">{formatDateTime(model.last_failed_at)}</span>
                              {model.last_code ? (
                                <span className="font-mono text-warn [overflow-wrap:anywhere]" title={labelOf(t, "code", model.last_code)}>
                                  {model.last_code}
                                </span>
                              ) : null}
                            </span>
                          ) : (
                            t("admin.ai.never")
                          )}
                        </td>
                        <td className="min-w-48 py-1.5">
                          <div className="flex flex-col items-start gap-1">
                            <Button data-testid={`ai-test-run-${index}`} size="sm" aria-label={t("admin.ai.test-run-aria", { name: model.name })} disabled={!canTest} onClick={() => void runTests([model.name])}>
                              {t("admin.ai.test-run")}
                            </Button>
                            <span role="status">{renderTest(model.name, index)}</span>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section className={TILE_CLASS}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-sm font-semibold">{t("admin.ai.use-title", { days: data.days })}</h3>
              <div className="flex flex-wrap items-center gap-2">
                {copy?.isCopied ? (
                  <span data-testid="ai-copy-result" role="status" className="text-xs text-ink-3">
                    {t("admin.ai.copied")}
                  </span>
                ) : null}
                <Button data-testid="ai-copy" size="sm" onClick={handleCopy}>
                  {t("admin.ai.copy")}
                </Button>
              </div>
            </div>
            <p className="text-xs text-ink-3">{t("admin.ai.copy-note")}</p>
            {copy && !copy.isCopied ? (
              <>
                <p data-testid="ai-copy-failed" role="alert" className="text-xs text-warn">
                  {t("admin.ai.copy-failed")}
                </p>
                <textarea data-testid="ai-copy-text" readOnly rows={8} value={copy.text} aria-label={t("admin.ai.copy")} className="w-full rounded-md border border-line-2 bg-surface p-2 font-mono text-xs" />
              </>
            ) : null}
            <p data-testid="ai-failed-note" className="text-xs text-ink-3">
              {t("admin.ai.failed-note")}
            </p>
            {data.uses.length === 0 ? (
              <p data-testid="ai-uses-empty" className="text-ink-3">
                {t("admin.ai.use-empty", { days: data.days })}
              </p>
            ) : (
              <div className="overflow-x-auto">
                <table data-testid="ai-uses" className="w-full text-left text-sm">
                  <thead className="text-xs text-ink-3">
                    <tr>
                      <th className="py-1 pr-3 font-medium whitespace-nowrap">{t("admin.ai.col.feature")}</th>
                      <th className="py-1 pr-3 text-right font-medium whitespace-nowrap">{t("admin.ai.col.calls")}</th>
                      <th className="py-1 pr-3 text-right font-medium whitespace-nowrap">{t("admin.ai.col.items")}</th>
                      <th className="py-1 pr-3 font-medium whitespace-nowrap">{t("admin.ai.col.failed")}</th>
                      <th className="py-1 pr-3 text-right font-medium whitespace-nowrap">{t("admin.ai.col.median")}</th>
                      <th className="py-1 text-right font-medium whitespace-nowrap">{t("admin.ai.col.tokens")}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {data.uses.map((use) => (
                      <tr key={use.feature} data-testid={`ai-use-${use.feature}`} className="align-top">
                        <td className="py-1.5 pr-3 [overflow-wrap:anywhere]">{labelOf(t, "feature", use.feature)}</td>
                        <td className={NUMBER_CELL}>{use.calls.toLocaleString(lang)}</td>
                        <td className={NUMBER_CELL}>{use.items.toLocaleString(lang)}</td>
                        <td className="min-w-40 py-1.5 pr-3 text-xs">
                          {sortFailures(use.failed).length === 0 ? (
                            <span className="text-ink-3">-</span>
                          ) : (
                            <ul className="flex flex-wrap gap-x-3 gap-y-0.5">
                              {sortFailures(use.failed).map(([code, count]) => {
                                const hintKey = findFailureHintKey(code);
                                return (
                                  <li key={code} data-testid={`ai-use-${use.feature}-failed-${code}`} title={hintKey ? t(hintKey) : undefined} className="font-mono whitespace-nowrap text-warn">
                                    {code} <span className="tabular-nums">{count}</span>
                                  </li>
                                );
                              })}
                            </ul>
                          )}
                        </td>
                        <td className={NUMBER_CELL}>{formatLatency(use.median_ms)}</td>
                        <td className="py-1.5 text-right tabular-nums whitespace-nowrap">{use.tokens.toLocaleString(lang)}</td>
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
