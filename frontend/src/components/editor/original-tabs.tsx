// 오른쪽 칸의 탭 가운데 원본 둘(Word · PDF)과 그 곁의 단추들. 미리보기 · 의견과 한 줄에 서고(설계 S23), PDF가 없으면 그 탭은 꺼지고 올리기 단추가 곁에 선다.
"use client";

import { Icon, type IconName } from "@/components/ui/icons";
import type { RevisionImport } from "@/lib/api-documents";
import { useT } from "@/lib/i18n";
import type { OriginalPrint } from "@/lib/use-original-print";
import type { OriginalKind } from "@/lib/use-side-work";

import { OriginalDownload } from "./original-download";
import { PrintMenu } from "./print-menu";
import { PrintUpload } from "./print-upload";

export const SIDE_TAB_CLASS =
  "inline-flex h-7.5 items-center gap-1.5 px-2.5 text-xs whitespace-nowrap text-ink-2 enabled:hover:bg-hover aria-pressed:bg-accent-soft aria-pressed:font-medium aria-pressed:text-accent-soft-ink disabled:bg-sunken disabled:text-ink-4";

const KINDS: readonly (readonly [OriginalKind, IconName])[] = [
  ["word", "word"],
  ["print", "pdf"],
];

interface OriginalTabsProps {
  hasFile: boolean; // 발행하면 원본은 지워진다 — 두 탭 모두 끄고 까닭은 올려 두면 보인다
  original: OriginalPrint;
  isActive: boolean; // 원본 칸이 보인다
  onPick: (kind: OriginalKind) => void;
}

export function OriginalTabs({ hasFile, original, isActive, onPick }: OriginalTabsProps) {
  const t = useT();
  const { print, shown, canChange } = original;
  return KINDS.map(([kind, icon]) => {
    const isMissing = !hasFile || (kind === "print" && print === null);
    const hint = isMissing ? (canChange ? "original.no-print" : "print.none") : "original.hint";
    return (
      <button
        key={kind}
        type="button"
        data-testid={`editor-side-${kind}`}
        aria-pressed={isActive && shown === kind}
        disabled={isMissing}
        title={t(hasFile ? hint : "rule.import_file_gone")}
        onClick={() => onPick(kind)}
        className={SIDE_TAB_CLASS}
      >
        <Icon name={icon} className="size-3.5" />
        {t(`original.view.${kind}`)}
      </button>
    );
  });
}

/** 원본을 보는 동안의 단추 — 올리기나 PDF 메뉴, Word 파일 다운로드 */
export function OriginalActions({ imported, original }: { imported: RevisionImport; original: OriginalPrint }) {
  const { print, shown, canChange, isBusy, failure, upload, place } = original;
  return (
    <>
      {!print && canChange ? <PrintUpload isBusy={isBusy} failure={failure} onPick={(file) => void upload(file)} /> : null}
      {print && shown === "print" && canChange ? <PrintMenu importId={imported.import_id} print={print} onChanged={place} /> : null}
      <span className="ml-auto" />
      <OriginalDownload importId={imported.import_id} />
    </>
  );
}
