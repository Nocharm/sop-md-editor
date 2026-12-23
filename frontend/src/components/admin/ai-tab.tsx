// 관리 · 자동 번역 — 모델마다 한 줄(가장 최근 결과 · 걸리는 시간)과 연결 시험(하나 또는 차례로, 멈춤 있음), 아래에 기능마다의 수. 꺼졌으면 켜는 법과 설정 문제마다 고칠 줄. 주소 · 토큰 · 글은 서버가 보내지 않는다.
"use client";

import { useRef, useState } from "react";
import { flushSync } from "react-dom";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icons";
import { findAiLabelKey } from "@/lib/ai-admin-model";
import { describeApiError } from "@/lib/api";
import { getAiAdmin, testAiModel } from "@/lib/api-admin";
import { useT } from "@/lib/i18n";
import { useAbortOnLeave } from "@/lib/use-abort-on-leave";
import { useKeptResource } from "@/lib/use-kept-resource";

import { AiModelCard, type TestState } from "./ai-models";
import { AiUses } from "./ai-uses";
import { AreaHeader } from "./area-header";
import { OnTag, SettingsNotice } from "./facts";

function isAbort(error: unknown): boolean {
  return typeof error === "object" && error !== null && "name" in error && error.name === "AbortError";
}

export function AiTab() {
  const t = useT();
  const ai = useKeptResource("admin-ai", () => getAiAdmin());
  const [tests, setTests] = useState<Record<string, TestState>>({});
  const [stopper, setStopper] = useState<AbortController | null>(null);
  const testButton = useRef<HTMLButtonElement>(null); // 멈춤 단추가 사라지면 포커스가 갈 자리
  useAbortOnLeave(stopper); // 떠나거나 탭을 옮기면 끊고 남은 모델도 부르지 않는다

  const { data } = ai;
  const models = data?.models ?? [];
  const isSingle = models.length === 1;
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
    flushSync(() => setStopper(null)); // 시험 단추가 다시 켜진 뒤에 포커스를 옮긴다
    if (isStopped) testButton.current?.focus();
    ai.reload(); // 시험도 기록에 한 줄이라 마지막 성공 · 실패가 바뀐다
  }

  /** 모델이 하나도 안 보이는 까닭 — 이름이 없음 · 꺼져서 읽지 않음 · 설정을 읽지 못함 */
  function findEmptyKey(isOn: boolean, problems: readonly string[]): string {
    if (problems.includes("no_model")) return "admin.ai.models-empty";
    return !isOn && problems.length === 0 ? "admin.ai.models-off" : "admin.ai.models-unread";
  }

  return (
    <div data-testid="admin-ai" className="flex flex-col gap-4">
      <AreaHeader
        area="ai"
        meta={
          data ? (
            <span data-testid="ai-state" data-on={String(data.is_on)} className="inline-flex items-center gap-2">
              <OnTag isOn={data.is_on} />
              {data.is_on ? t("admin.ai.when") : null}
            </span>
          ) : null
        }
        actions={
          models.length > 0 ? (
            <>
              {isTesting ? (
                <Button data-testid="ai-test-stop" onClick={() => stopper?.abort()}>
                  {t("admin.ai.test-stop")}
                </Button>
              ) : null}
              <Button ref={testButton} data-testid={isSingle ? "ai-test-run-0" : "ai-test-all"} disabled={!canTest} aria-busy={isTesting} onClick={() => void runTests(models.map((model) => model.name))}>
                <Icon name="refresh" />
                {t(isSingle ? "admin.ai.test-run" : "admin.ai.test-all")}
              </Button>
            </>
          ) : null
        }
      />
      {ai.error ? (
        <p data-testid="ai-error" role="alert" className="text-danger">
          {describeApiError(ai.error, t)}
        </p>
      ) : null}
      {ai.isLoading ? <p className="text-ink-3">{t("common.loading")}</p> : null}
      {data ? (
        <>
          <SettingsNotice
            testId="ai"
            text={data.is_on ? undefined : t(data.problems.length > 0 ? "admin.ai.status.broken" : "admin.ai.status.off")}
            problems={data.problems.map((code) => {
              const key = findAiLabelKey("problem", code);
              return { code, text: key ? t(key) : code };
            })}
          />
          {models.length === 0 ? (
            <p data-testid="ai-models-empty" className="rounded-md border border-line px-4 py-6 text-center text-sm text-ink-3">
              {t(findEmptyKey(data.is_on, data.problems))}
            </p>
          ) : (
            <ol aria-label={t("admin.ai.models-title")} className="flex flex-col gap-2">
              {models.map((model, index) => (
                <AiModelCard key={model.name} model={model} index={index} isPrivateOnly={data.is_private_only} test={tests[model.name]} onTest={isSingle ? undefined : () => void runTests([model.name])} isTestOff={!canTest} />
              ))}
            </ol>
          )}
          <AiUses data={data} />
        </>
      ) : null}
    </div>
  );
}
