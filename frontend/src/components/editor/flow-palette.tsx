// 흐름도 왼쪽의 상자 셋 — 그림으로 끌어 놓거나(놓은 칸에 생긴다) 눌러서 더한다(맨 뒤에). 그림을 받지 못해도 누르기는 된다.
"use client";

import { Icon } from "@/components/ui/icons";
import type { FlowKind } from "@/lib/api-flowchart";
import { FLOW_KINDS } from "@/lib/flow-model";
import { useT } from "@/lib/i18n";

export const FLOW_KIND_TYPE = "application/x-sop-flow-kind"; // 끄는 동안 그림 칸이 알아보는 이름 — 다른 것을 끌어 왔을 때와 가른다

export function FlowPalette({ onAdd }: { onAdd: (kind: FlowKind) => void }) {
  const t = useT();
  return (
    <div role="group" aria-label={t("flow.palette")} className="flex min-h-0 flex-col gap-2.5 overflow-auto border-r border-line bg-surface p-3">
      <h3 className="text-xs font-semibold text-ink-2">{t("flow.palette")}</h3>
      {FLOW_KINDS.map((kind) => (
        <button
          key={kind}
          type="button"
          draggable
          data-testid={`flow-add-${kind}`}
          title={t("flow.add", { kind: t(`flow.kind.${kind}`) })}
          onClick={() => onAdd(kind)}
          onDragStart={(event) => {
            event.dataTransfer.setData(FLOW_KIND_TYPE, kind);
            event.dataTransfer.effectAllowed = "copy";
          }}
          className="flex cursor-grab flex-col items-center gap-1.5 rounded-md border border-line-2 bg-surface px-2 py-3.5 text-sm hover:border-accent hover:bg-hover active:cursor-grabbing"
        >
          <Icon name={`flow-${kind}`} className="size-7" />
          {t(`flow.kind.${kind}`)}
        </button>
      ))}
      <p className="text-xs text-ink-3">{t("flow.palette-hint")}</p>
    </div>
  );
}
