// "수만 복사"(D64) — 읽은 Word의 숫자만 클립보드로. 들여오기 화면과 편집 화면의 확인 띠가 함께 쓴다. 복사가 막히면 골라 복사할 글을 보인다.
"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import type { ImportView } from "@/lib/api-imports";
import { copyText } from "@/lib/clipboard";
import { useT } from "@/lib/i18n";
import { buildCountsText } from "@/lib/import-model";

interface CopyCountsProps {
  view: ImportView;
  isInline?: boolean; // 확인 띠의 끝내기 줄 — 작은 단추만 줄 끝에 서고, 무엇이 복사되는지는 호버에
}

export function CopyCounts({ view, isInline = false }: CopyCountsProps) {
  const t = useT();
  const [copied, setCopied] = useState<{ text: string; ok: boolean } | null>(null);

  async function handleCopy() {
    const text = buildCountsText(view, new Date());
    setCopied({ text, ok: await copyText(text) });
  }

  return (
    <div className={isInline ? "contents" : "flex flex-col gap-1"}>
      <Button
        size={isInline ? "sm" : "md"}
        className={isInline ? "ml-auto" : "w-fit"}
        title={isInline ? t("imports.copy-counts.help") : undefined}
        data-testid="import-copy-counts"
        onClick={() => void handleCopy()}
      >
        {t("imports.copy-counts")}
      </Button>
      {isInline ? null : <p className="text-xs text-ink-3">{t("imports.copy-counts.help")}</p>}
      {copied?.ok ? (
        <p data-testid="import-copy-done" role="status" className="text-xs text-ink-2">
          {t("imports.copy-counts.done")}
        </p>
      ) : null}
      {copied && !copied.ok ? (
        <div className={`flex flex-col gap-1 ${isInline ? "basis-full" : ""}`}>
          <p data-testid="import-copy-failed" role="alert" className="text-xs text-warn">
            {t("imports.copy-counts.failed")}
          </p>
          <textarea data-testid="import-copy-text" readOnly rows={8} value={copied.text} className="w-full rounded-md border border-line-2 bg-surface p-2 font-mono text-xs" />
        </div>
      ) : null}
    </div>
  );
}
