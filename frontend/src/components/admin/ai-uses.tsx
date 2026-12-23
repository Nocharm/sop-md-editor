// 자동 번역 칸의 기능마다 — 물은 항목의 수를 막대로, 곁에 호출 · 걸린 시간 · 토큰, 돌려보낸 답은 까닭마다의 칩. 통계만 복사는 회사에서 프롬프트를 고칠 때 가져올 재료다(글 · 사람 · 주소 없음).
"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Icon, type IconName } from "@/components/ui/icons";
import { Tag } from "@/components/ui/tag";
import { buildAiUsageText, findAiLabelKey, findFailureHintKey, formatLatency, orderUses, sortFailures } from "@/lib/ai-admin-model";
import type { AiAdmin, AiUseRow } from "@/lib/api-admin";
import { copyText } from "@/lib/clipboard";
import { useLang, useT } from "@/lib/i18n";

const FEATURE_ICONS: Record<string, IconName> = { draft: "translate", check: "compare", report: "hint", report_terms: "table" };
const HEAD = "px-3 py-2 text-xs font-semibold whitespace-nowrap text-ink-2 first:pl-4 last:pr-4";
const CELL = "px-3 py-2 align-top first:pl-4 last:pr-4";
const NUMBER = "text-right whitespace-nowrap tabular-nums";

function UseRow({ use, most }: { use: AiUseRow; most: number }) {
  const t = useT();
  const [lang] = useLang();
  const nameKey = findAiLabelKey("feature", use.feature);
  const failures = sortFailures(use.failed);
  return (
    <tr data-testid={`ai-use-${use.feature}`} className="border-t border-line hover:bg-hover">
      <th scope="row" className={`${CELL} text-left font-medium`}>
        <span className="flex items-center gap-2.5">
          <Icon name={Object.hasOwn(FEATURE_ICONS, use.feature) ? FEATURE_ICONS[use.feature] : "refresh"} className="text-ink-3" />
          {nameKey ? t(nameKey) : use.feature}
        </span>
      </th>
      <td className={`${CELL} w-1/2`}>
        <span aria-hidden="true" className="flex h-5 items-center">
          <span className="h-3 rounded-r-md bg-accent" style={{ width: `${(use.items / most) * 100}%` }} />
        </span>
        {failures.length > 0 ? (
          <span className="mt-1 flex flex-wrap items-center gap-1">
            <span className="mr-0.5 text-xs text-ink-3">{t("admin.ai.col.failed")}</span>
            {failures.map(([code, count]) => {
              const hintKey = findFailureHintKey(code);
              return (
                <Tag key={code} tone="warn" testId={`ai-use-${use.feature}-failed-${code}`} title={hintKey ? t(hintKey) : undefined}>
                  <span className="font-mono">{code}</span> {count}
                </Tag>
              );
            })}
          </span>
        ) : null}
      </td>
      <td className={`${CELL} ${NUMBER}`}>{use.items.toLocaleString(lang)}</td>
      <td className={`${CELL} ${NUMBER} text-ink-2`}>{use.calls.toLocaleString(lang)}</td>
      <td className={`${CELL} ${NUMBER} text-ink-2`}>{formatLatency(use.median_ms, lang)}</td>
      <td className={`${CELL} ${NUMBER} text-ink-2`}>{use.tokens.toLocaleString(lang)}</td>
    </tr>
  );
}

export function AiUses({ data }: { data: AiAdmin }) {
  const t = useT();
  const [copy, setCopy] = useState<{ text: string; isCopied: boolean } | null>(null);
  const uses = orderUses(data.uses);
  const most = Math.max(1, ...uses.map((use) => use.items));

  async function handleCopy() {
    // copyText는 첫 await 앞에서 복사한다 — 평문 HTTP의 execCommand 폴백은 누른 그 순간에만 된다
    const text = buildAiUsageText(data);
    setCopy({ text, isCopied: await copyText(text) });
  }

  return (
    <section className="overflow-hidden rounded-md border border-line bg-surface">
      <header className="flex items-center gap-2 px-4 py-2.5">
        <h2 className="text-base font-semibold tracking-tight">{t("admin.ai.use-title")}</h2>
        <Tag>{t("admin.ai.use-days", { days: data.days })}</Tag>
        <span role="status" className="ml-auto text-xs text-ink-3">
          {copy?.isCopied ? <span data-testid="ai-copy-result">{t("admin.ai.copied")}</span> : null}
        </span>
        <Button data-testid="ai-copy" size="sm" title={t("admin.ai.copy-note")} onClick={handleCopy}>
          {t("admin.ai.copy")}
        </Button>
      </header>
      {copy && !copy.isCopied ? (
        <div className="flex flex-col gap-2 border-t border-line px-4 py-3">
          <p data-testid="ai-copy-failed" role="alert" className="text-sm text-warn">
            {t("admin.ai.copy-failed")}
          </p>
          <textarea data-testid="ai-copy-text" readOnly rows={8} value={copy.text} aria-label={t("admin.ai.copy")} className="w-full rounded-md border border-line-2 bg-surface p-2 font-mono text-xs" />
        </div>
      ) : null}
      {uses.length === 0 ? (
        <p data-testid="ai-uses-empty" className="border-t border-line px-4 py-8 text-center text-sm text-ink-3">
          {t("admin.ai.use-empty", { days: data.days })}
        </p>
      ) : (
        <div className="overflow-x-auto">
          <table data-testid="ai-uses" className="w-full text-sm">
            <thead className="bg-sunken">
              <tr>
                <th scope="col" className={`${HEAD} text-left`}>{t("admin.ai.col.feature")}</th>
                <th scope="col" className={HEAD} aria-hidden="true" />
                {["items", "calls", "median", "tokens"].map((name) => (
                  <th key={name} scope="col" className={`${HEAD} text-right`}>
                    {t(`admin.ai.col.${name}`)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {uses.map((use) => (
                <UseRow key={use.feature} use={use} most={most} />
              ))}
            </tbody>
          </table>
        </div>
      )}
      {uses.some((use) => sortFailures(use.failed).length > 0) ? <p className="border-t border-line px-4 py-2 text-xs text-ink-3">{t("admin.ai.failed-note")}</p> : null}
    </section>
  );
}
