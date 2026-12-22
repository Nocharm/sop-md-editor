// "내 글 복사" 단추와 결과 한 줄 — 충돌 · 읽기 전용 · 로그인 끝 · 남긴 글 막대와, 보낼 수 없게 된 의견 글이 함께 쓴다(testid `<testId>` · `<testId>-result`).
"use client";

import { useState, type ComponentProps } from "react";

import { Button } from "@/components/ui/button";
import { copyText } from "@/lib/clipboard";
import { useT } from "@/lib/i18n";

type CopyResult = "copied" | "failed";

interface CopyTextButtonProps {
  testId: string;
  readText: () => string; // 누를 때 읽는다 — 그 사이 친 글까지
  onCopied?: () => void;
  size?: ComponentProps<typeof Button>["size"];
  label?: string; // 없으면 "내 글 복사"
}

export function CopyTextButton({ testId, readText, onCopied, size, label }: CopyTextButtonProps) {
  const t = useT();
  const [copyResult, setCopyResult] = useState<CopyResult | null>(null);

  async function handleCopy() {
    // copyText는 첫 await 앞에서 복사한다 — 평문 HTTP의 execCommand 폴백은 누른 그 순간에만 된다
    const isCopied = await copyText(readText());
    setCopyResult(isCopied ? "copied" : "failed");
    if (isCopied) onCopied?.();
  }

  return (
    <>
      <Button data-testid={testId} size={size} onClick={handleCopy}>
        {label ?? t("editor.conflict.copy")}
      </Button>
      {copyResult ? (
        <span data-testid={`${testId}-result`} className="text-xs text-ink-3">
          {t(copyResult === "copied" ? "editor.conflict.copied" : "editor.conflict.copy-failed")}
        </span>
      ) : null}
    </>
  );
}
