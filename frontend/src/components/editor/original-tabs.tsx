// 오른쪽 칸의 탭 가운데 원본 둘(Word · PDF)과 그 곁의 단추들. 미리보기 · 의견과 한 줄에 서되 자물쇠를 단 다른 묶음이고(설계 S23 · S39 — 고친 것이 반영되지 않는 칸이다), PDF가 없으면 그 탭은 꺼지고 올리기 단추가 곁에 선다.
"use client";

import { Icon, type IconName } from "@/components/ui/icons";
import type { RevisionImport } from "@/lib/api-documents";
import { useT } from "@/lib/i18n";
import type { OriginalPrint } from "@/lib/use-original-print";
import type { OriginalKind } from "@/lib/use-side-work";

import { OriginalDownload } from "./original-download";
import { PrintMenu } from "./print-menu";
import { PrintUpload } from "./print-upload";

const TAB_CLASS = "inline-flex h-7.5 items-center gap-1.5 px-2.5 text-xs whitespace-nowrap text-ink-2 enabled:hover:bg-hover aria-pressed:font-medium disabled:bg-sunken disabled:text-ink-4";
export const SIDE_TAB_CLASS = `${TAB_CLASS} aria-pressed:bg-accent-soft aria-pressed:text-accent-soft-ink`;
export const SIDE_TABS_CLASS = "inline-flex divide-x divide-line-2 overflow-hidden rounded-md border border-line-2 bg-surface";
const FIXED_TAB_CLASS = `${TAB_CLASS} aria-pressed:bg-desk aria-pressed:text-ink`; // 포인트 색은 쓰는 글을 따라오는 칸에만 — 원본은 가져온 때 그대로다(설계 S39)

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
  const tabs = KINDS.map(([kind, icon]) => {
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
        className={FIXED_TAB_CLASS}
      >
        <Icon name={icon} className="size-3.5" />
        {t(`original.view.${kind}`)}
      </button>
    );
  });
  return (
    <div role="group" aria-label={t("original.fixed")} data-testid="original-tabs" className={SIDE_TABS_CLASS}>
      <span aria-hidden="true" title={t("original.fixed")} className="inline-flex items-center bg-sunken px-2 text-ink-3">
        <Icon name="lock" className="size-3.5" />
      </span>
      {tabs}
    </div>
  );
}

/** 원본의 종이 위에 늘 서 있는 띠 — 여기서 고친 것을 찾지 않게 */
export function OriginalStrip() {
  const t = useT();
  return (
    <p data-testid="original-strip" className="flex items-center gap-1.5 -mb-1 rounded-t-md bg-ink-2 px-3 pt-1.5 pb-2.5 text-xs text-surface">
      <Icon name="lock" className="size-3.5 shrink-0" />
      {t("original.fixed")}
    </p>
  );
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
