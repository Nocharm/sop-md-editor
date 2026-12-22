// 남긴 글 막대 — 저장하지 못한 채 떠난 글(다시 로그인하기 전 · 다른 화면으로 가기 전)이 서버 글과 다르다. 편집기에는 넣지 않고(서버 글이 기준) 복사 · 버리기만. 여럿이면 새것부터 하나씩.
"use client";

import { Button } from "@/components/ui/button";
import { useT } from "@/lib/i18n";

import { CopyTextButton } from "./copy-text-button";

interface KeptTextBannerProps {
  text: string;
  olderCount: number; // 버리면 이어 보일 것의 수
  onDiscard: () => void;
}

export function KeptTextBanner({ text, olderCount, onDiscard }: KeptTextBannerProps) {
  const t = useT();
  return (
    <div data-testid="editor-kept-text" role="status" className="flex flex-wrap items-center gap-2 rounded-md border border-line-2 bg-surface px-3 py-2 text-sm">
      <span className="flex-1 text-warn">
        {t("editor.kept.message")}
        {olderCount > 0 ? ` ${t("editor.kept.older", { count: olderCount })}` : null}
      </span>
      <CopyTextButton testId="editor-kept-text-copy" readText={() => text} />
      <Button data-testid="editor-kept-text-discard" onClick={onDiscard}>
        {t("editor.kept.discard")}
      </Button>
    </div>
  );
}
