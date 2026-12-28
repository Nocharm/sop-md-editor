// 검사 판 — 검사 알약(check-pill)이 여는 판의 내용. 서버 검사를 막음 먼저 · 경고 · 다시 볼 곳(나란히 보기로 가는 단추) 차례로 늘어놓고, 줄을 누르면 원문 그 줄로, 서버 고침이 있으면 고치기 단추
// (글을 지우는 고침은 지울 글을 보이고 한 번 묻는다).
"use client";

import { useId, useState } from "react";

import { Button } from "@/components/ui/button";
import type { IconName } from "@/components/ui/icons";
import { Tag, type TagTone } from "@/components/ui/tag";
import type { Issue } from "@/lib/api-preview";
import { describeCheck, groupChecks, readLostText } from "@/lib/check-model";
import { useT } from "@/lib/i18n";

import { DraftsNotice } from "./drafts-notice";

const SEVERITY_LOOKS: Record<Issue["severity"], { tone: TagTone; icon: IconName }> = {
  block: { tone: "bad", icon: "warning" },
  warn: { tone: "warn", icon: "warning" },
  suspect: { tone: "accent", icon: "eye" }, // 막음 · 경고와 그림으로도 가른다
};

const FIX_LABELS: Partial<Record<string, string>> = { ai_draft: "check-panel.confirm", pair_missing: "check-panel.copy" }; // 고침이 하는 일이 "고치기"가 아닌 코드 — 단추가 무엇을 하는지 스스로 말하게

export interface CheckPanelProps {
  id?: string;
  checks: readonly Issue[];
  canFix: boolean; // 쓸 수 있는 원문일 때만 고치기 단추 — 서버 판정 can_write와 자동 저장의 읽기 전용을 따른다
  onSelect: (issue: Issue) => void;
  onFix: (issue: Issue) => void;
  onOpenView: ((view: "pairs" | "drafts", blockId: string) => void) | null; // 짝 보기 · AI 초안 확인의 그 문단으로 — 한 언어뿐이면 null
}

export function CheckPanel({ id, checks, canFix, onSelect, onFix, onOpenView }: CheckPanelProps) {
  const t = useT();
  const { block, warn, suspect } = groupChecks(checks);
  const ordered = [...block, ...warn, ...suspect];
  const [asked, setAsked] = useState<Issue | null>(null); // 묻고 있는 검사 — 새 미리보기가 오면 검사가 새 객체라 물음이 저절로 걷힌다(낡은 고침을 얹지 않게)
  const askId = useId();

  return (
    // 검사가 수백 개여도 판은 창 높이의 60%까지 — 넘치면 판 안에서 굴린다(설계 개편 Review Focus 5)
    <section
      id={id}
      data-testid="check-panel"
      aria-label={t("check-panel.title")}
      className="enter-pop max-h-[60vh] w-[min(36rem,calc(100vw-7rem))] overflow-auto rounded-md border border-line bg-surface shadow-lg"
    >
      <h2 className="sticky top-0 border-b border-line bg-surface px-3 py-2 text-sm font-semibold">{t("check-panel.title")}</h2>
      <DraftsNotice checks={checks} onOpen={onOpenView ? (blockId) => onOpenView("drafts", blockId) : null} />
      {ordered.length === 0 ? (
        <p data-testid="check-empty" className="px-3 py-2 text-sm text-ink-3">
          {t("check-panel.empty")}
        </p>
      ) : (
        <ul data-testid="check-list">
          {ordered.map((issue, index) => (
            <li key={`${index}-${issue.code}-${issue.line}`} data-code={issue.code} className="reveal-row flex flex-wrap items-center gap-2 border-b border-line px-3 py-1 last:border-b-0 hover:bg-hover/60">
              <button
                type="button"
                data-testid={`check-item-${index}`}
                onClick={() => onSelect(issue)}
                className="flex min-w-0 flex-1 items-start gap-2 rounded-md px-1 py-1 text-left text-sm"
              >
                <Tag {...SEVERITY_LOOKS[issue.severity]} className="shrink-0">
                  {t(`check-panel.severity.${issue.severity}`)}
                </Tag>
                <span className="shrink-0 text-xs leading-5.5 text-ink-3 tabular-nums">{t("check-panel.line", { line: issue.line + 1 })}</span>
                <span className="min-w-0 leading-5.5 break-words">{describeCheck(issue, t)}</span>
              </button>
              {issue.severity === "suspect" && onOpenView && issue.block_id !== null ? (
                <Button size="sm" data-testid={`check-open-pairs-${index}`} onClick={() => onOpenView("pairs", issue.block_id ?? "")} className="reveal shrink-0">
                  {t("check-panel.open-pairs-one")}
                </Button>
              ) : null}
              {canFix && issue.fix.length > 0 && asked !== issue ? (
                // 고칠 수 있다는 것은 흐린 표지로 늘 보이고, 줄에 올리면 같은 자리에 단추가 뜬다(설계 S25)
                <span className="grid shrink-0 items-center justify-items-end [&>*]:[grid-area:1/1]">
                  <Tag tone="plain" aria-hidden="true" className="reveal-rest">
                    {t(FIX_LABELS[issue.code] ?? "check-panel.fix")}
                  </Tag>
                  <Button size="sm" data-testid={`check-fix-${index}`} onClick={() => (readLostText(issue) ? setAsked(issue) : onFix(issue))} className="reveal">
                    {t(FIX_LABELS[issue.code] ?? "check-panel.fix")}
                  </Button>
                </span>
              ) : null}
              {canFix && asked === issue ? (
                <p data-testid={`check-fix-ask-${index}`} className="flex basis-full flex-wrap items-center gap-1.5 px-1 pb-1 text-sm">
                  <span id={askId} className="min-w-0 break-words">
                    {t("check-panel.fix-deletes", { texts: readLostText(issue) })}
                  </span>
                  <Button
                    size="sm"
                    autoFocus
                    data-testid={`check-fix-confirm-${index}`}
                    aria-describedby={askId}
                    onClick={() => {
                      setAsked(null);
                      onFix(issue);
                    }}
                  >
                    {t("check-panel.fix")}
                  </Button>
                  <Button size="sm" variant="ghost" data-testid={`check-fix-cancel-${index}`} onClick={() => setAsked(null)}>
                    {t("common.cancel")}
                  </Button>
                </p>
              ) : null}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
