// 자동 번역 칸의 모델 줄 — 이름과 가장 최근 결과의 칩, 보통 걸리는 시간 · 마지막 성공 · 마지막 실패, 방금 해 본 연결 시험의 답. 부를 차례대로 선다.
"use client";

import { Button } from "@/components/ui/button";
import { IconTile, type TileTone } from "@/components/ui/icon-tile";
import type { IconName } from "@/components/ui/icons";
import { Tag, type TagTone } from "@/components/ui/tag";
import { findAiLabelKey, formatLatency } from "@/lib/ai-admin-model";
import { describeApiError } from "@/lib/api";
import type { AiModelRow, AiTestResult } from "@/lib/api-admin";
import { useLang, useT } from "@/lib/i18n";

import { ShortTime } from "./facts";

/** 모델 한 줄의 시험 — 기다리는 중 · 서버의 답(성공이든 까닭이든) · 끊김(서버 오류) · 사람이 멈춤 */
export type TestState = { kind: "waiting" } | { kind: "done"; result: AiTestResult } | { kind: "error"; error: unknown } | { kind: "stopped" };

const STATE_LOOK: Record<AiModelRow["state"], { tone: TagTone; icon: IconName; tile: TileTone }> = {
  ok: { tone: "ok", icon: "check", tile: "ok" },
  failed: { tone: "bad", icon: "close", tile: "bad" },
  unused: { tone: "off", icon: "minus", tile: "plain" },
};

function TestAnswer({ state, testId }: { state: TestState; testId: string }) {
  const t = useT();
  const [lang] = useLang();
  if (state.kind === "waiting" || state.kind === "stopped") {
    return (
      <span data-testid={testId} data-state={state.kind} className="text-ink-3">
        {t(state.kind === "waiting" ? "admin.ai.test-waiting" : "admin.ai.test-stopped")}
      </span>
    );
  }
  if (state.kind === "error") {
    return (
      <span data-testid={testId} data-state="error" role="alert" className="text-danger">
        {describeApiError(state.error, t)}
      </span>
    );
  }
  const { ok, code, latency_ms: latency } = state.result;
  const key = findAiLabelKey("test", code);
  return (
    <span data-testid={testId} data-state={ok ? "ok" : "failed"} data-code={code} className={`flex flex-wrap items-center gap-x-2 gap-y-1 ${ok ? "text-ink-2" : "text-danger"}`}>
      <Tag tone={ok ? "ok" : "bad"} icon={ok ? "check" : "close"} className="font-mono">
        {t(ok ? "admin.ai.test-ok" : "admin.ai.test-failed", { code, time: formatLatency(latency, lang) })}
      </Tag>
      {key ? t(key) : code}
    </span>
  );
}

interface AiModelCardProps {
  model: AiModelRow;
  index: number;
  isPrivateOnly: boolean;
  test: TestState | undefined;
  onTest?: () => void; // 모델이 여럿일 때만 — 하나면 머리의 단추가 그것이다
  isTestOff: boolean;
}

export function AiModelCard({ model, index, isPrivateOnly, test, onTest, isTestOff }: AiModelCardProps) {
  const t = useT();
  const [lang] = useLang();
  const look = STATE_LOOK[model.state];
  const codeKey = model.last_code === null ? null : findAiLabelKey("code", model.last_code);
  return (
    <li data-testid={`ai-model-${index}`} className="reveal-row flex flex-wrap items-center gap-x-6 gap-y-2.5 rounded-md border border-line bg-surface px-4 py-3">
      <div className="flex min-w-72 flex-1 items-center gap-3">
        <IconTile name="translate" tone={look.tile} />
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <h2 className="font-mono text-[15px] font-semibold [overflow-wrap:anywhere]">{model.name}</h2>
            <Tag testId={`ai-model-state-${index}`} tone={look.tone} icon={look.icon}>
              {t(`admin.ai.model.${model.state}`)}
            </Tag>
            {isPrivateOnly ? (
              <Tag icon="lock" title={t("admin.ai.private-hint")}>
                {t("admin.ai.private")}
              </Tag>
            ) : null}
          </div>
          <div role="status" className="text-[13px]">
            {test ? (
              <div className="mt-1">
                <TestAnswer state={test} testId={`ai-test-result-${index}`} />
              </div>
            ) : null}
          </div>
        </div>
      </div>
      {onTest ? (
        <Button size="sm" data-testid={`ai-test-run-${index}`} aria-label={t("admin.ai.test-run-aria", { name: model.name })} disabled={isTestOff} onClick={onTest} className="reveal">
          {t("admin.ai.test-run")}
        </Button>
      ) : null}
      <dl className="flex gap-x-6 text-[15px] font-semibold tabular-nums [&_dt]:text-xs [&_dt]:font-normal [&_dt]:text-ink-3">
        <div>
          <dt>{t("admin.ai.fact.answer")}</dt>
          <dd data-testid={`ai-model-time-${index}`}>{formatLatency(model.median_ms, lang)}</dd>
        </div>
        <div>
          <dt>{t("admin.ai.fact.last-ok")}</dt>
          <dd>
            <ShortTime at={model.last_ok_at} testId={`ai-model-ok-${index}`} />
          </dd>
        </div>
        <div className="max-w-72">
          <dt>{t("admin.ai.fact.last-failed")}</dt>
          <dd data-testid={`ai-model-failed-${index}`}>
            <ShortTime at={model.last_failed_at} />
            {model.last_code ? (
              <span className={`mt-0.5 block text-xs font-normal ${model.state === "failed" ? "text-danger" : "text-ink-3"}`}>
                <span className="font-mono">{model.last_code}</span>
                {codeKey ? ` - ${t(codeKey)}` : null}
              </span>
            ) : null}
          </dd>
        </div>
      </dl>
    </li>
  );
}
