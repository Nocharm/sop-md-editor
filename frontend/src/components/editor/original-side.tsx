// 원본 Word 칸 — 보는 꼴 고르기(Word 보기 | 출력물 PDF), Word 다운로드, 출력물의 올리기 · 교체 · 삭제(S14). 그린 것은 숨기기만 한다(다시 그리면 몇 초다).
"use client";

import { useState } from "react";

import type { DocLang, PrintFile, RevisionImport } from "@/lib/api-documents";
import type { BlockInfo } from "@/lib/api-preview";
import { useT } from "@/lib/i18n";
import { forgetPrint } from "@/lib/use-print-view";
import type { OriginalKind } from "@/lib/use-side-work";

import { OriginalDownload } from "./original-download";
import { OriginalPane } from "./original-pane";
import { PrintMenu } from "./print-menu";
import { PrintPane } from "./print-pane";
import { PrintUpload } from "./print-upload";

const KINDS: readonly OriginalKind[] = ["word", "print"];
const KIND_CLASS =
  "inline-flex h-7 items-center px-2.5 text-xs whitespace-nowrap text-ink-2 hover:bg-hover aria-pressed:bg-accent-soft aria-pressed:font-medium aria-pressed:text-accent-soft-ink";

/** 이 칸에서 방금 바꾼 출력물 — 판을 다시 읽기 전에도 맞게. 다시 읽은 판(base가 달라진다)이 오면 그것을 따른다 */
interface ChangedPrint {
  base: PrintFile | null;
  print: PrintFile | null;
}

interface OriginalSideProps {
  imported: RevisionImport;
  lang: DocLang; // 지금 고치는 원문의 언어
  isActive: boolean; // 이 칸이 보인다
  kind: OriginalKind | null; // 사람이 고른 보기 — 고르기 전이면 null
  onKind: (kind: OriginalKind) => void;
  cursorBlockId: string | null;
  readBlocks: () => BlockInfo[];
  onSelectLine: (line: number) => void; // 원문의 그 줄로
  beside: HTMLElement | null; // 나란히 선 미리보기의 굴림 칸 — 크게 대조일 때만
  onChanged: () => void; // 출력물을 올리거나 지웠다 — 판을 다시 읽는다
}

export function OriginalSide({ imported, lang, isActive, kind, onKind, cursorBlockId, readBlocks, onSelectLine, beside, onChanged }: OriginalSideProps) {
  const t = useT();
  const { import_id: importId } = imported;
  const [changed, setChanged] = useState<ChangedPrint | null>(null);
  const [turn, setTurn] = useState(0); // 출력물이 바뀔 때마다 새 칸으로 — 앞 종이의 자리 · 배율이 남지 않게
  const print = changed && changed.base === imported.print ? changed.print : imported.print;
  const canChange = imported.actions.includes("change_print");
  const shown = kind ?? (print ? "print" : "word"); // 출력물이 있으면 그것부터 — 종이가 가장 정확하다
  const [opened, setOpened] = useState<readonly OriginalKind[]>([]); // 한 번이라도 본 것 — 그 뒤로는 숨기기만
  if (isActive && !opened.includes(shown)) setOpened([...opened, shown]);
  const pane = { importId, lang, cursorBlockId, readBlocks, onSelectLine, beside };

  function handlePrintChanged(next: PrintFile | null) {
    forgetPrint();
    setTurn((count) => count + 1);
    setChanged({ base: imported.print, print: next });
    onKind("print"); // 지운 뒤에 Word 보기로 튀지 않게 — 그 자리에서 다시 올린다
    onChanged();
  }

  return (
    <div className="flex h-full min-h-0 flex-col gap-2">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
        <div role="group" aria-label={t("original.view")} className="inline-flex divide-x divide-line-2 overflow-hidden rounded-md border border-line-2 bg-surface">
          {KINDS.map((each) => (
            <button key={each} type="button" data-testid={`original-view-${each}`} aria-pressed={shown === each} onClick={() => onKind(each)} className={KIND_CLASS}>
              {t(`original.view.${each}`)}
            </button>
          ))}
        </div>
        {shown === "word" || print ? <span className="text-xs text-ink-3">{t("original.hint")}</span> : null}
        <div className="ml-auto flex flex-wrap items-center gap-2">
          <OriginalDownload importId={importId} />
          {shown === "print" && print && canChange ? <PrintMenu importId={importId} print={print} onChanged={handlePrintChanged} /> : null}
        </div>
      </div>
      <div className="grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)] grid-rows-[minmax(0,1fr)] *:[grid-area:1/1]">
        {opened.includes("word") ? (
          <div className={`min-h-0 min-w-0 ${shown === "word" ? "" : "invisible"}`}>
            <OriginalPane {...pane} isActive={isActive && shown === "word"} />
          </div>
        ) : null}
        {opened.includes("print") ? (
          <div className={`min-h-0 min-w-0 ${shown === "print" ? "" : "invisible"}`}>
            {print ? <PrintPane key={turn} {...pane} isActive={isActive && shown === "print"} /> : <PrintUpload importId={importId} canChange={canChange} onUploaded={handlePrintChanged} />}
          </div>
        ) : null}
      </div>
    </div>
  );
}
