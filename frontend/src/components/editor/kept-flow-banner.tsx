// 그리던 흐름도 막대 — 적용하기 전에 로그인이 끝났거나 새로 고쳤다. 이어서 그리기는 그 흐름도를 열면 창이 묻고, 여기서는 남아 있다고 알리고 복사 · 버리기만.
"use client";

import { Button } from "@/components/ui/button";
import { describeFlowchart } from "@/lib/flow-outline";
import { useT } from "@/lib/i18n";
import type { KeptFlow } from "@/lib/kept-flow";

import { CopyTextButton } from "./copy-text-button";

interface KeptFlowBannerProps {
  flow: KeptFlow;
  isReadOnly: boolean; // 원문을 더 고칠 수 없다 — 열 수 없으니 복사만
  onDiscard: () => void;
}

export function KeptFlowBanner({ flow, isReadOnly, onDiscard }: KeptFlowBannerProps) {
  const t = useT();
  const textKey = flow.origin.markdown === null ? "flow.kept.banner-new" : "flow.kept.banner-edit";
  return (
    <div data-testid="editor-kept-flow" role="status" className="flex flex-wrap items-center gap-2 rounded-md border border-line-2 bg-surface px-3 py-2 text-sm">
      <span className="flex-1 text-warn">{t(isReadOnly ? "flow.kept.banner-readonly" : textKey)}</span>
      <CopyTextButton testId="editor-kept-flow-copy" label={t("flow.copy-outline")} readText={() => describeFlowchart(flow.graph, t)} />
      <Button data-testid="editor-kept-flow-discard" onClick={onDiscard}>
        {t("editor.kept.discard")}
      </Button>
    </div>
  );
}
