// 원본 칸 — Word로 그린 것과 출력물 PDF를 겹쳐 두고 고른 것만 보인다(고르기는 위의 탭 줄, original-tabs). 한 번 그린 것은 숨기기만 한다(다시 그리면 몇 초다).
// 위의 띠는 고친 글이 여기에 반영되지 않는다는 말이다(설계 S39) — 크게 대조면 바로 곁에 미리보기가 있고 두 칸의 위 끝이 나란해야 해서 두지 않는다.
"use client";

import { useState, type DragEvent } from "react";

import type { DocLang } from "@/lib/api-documents";
import type { BlockInfo } from "@/lib/api-preview";
import type { OriginalPrint } from "@/lib/use-original-print";
import type { OriginalKind } from "@/lib/use-side-work";

import { OriginalPane } from "./original-pane";
import { OriginalStrip } from "./original-tabs";
import { PrintPane } from "./print-pane";

interface OriginalSideProps {
  importId: number;
  original: OriginalPrint;
  lang: DocLang; // 지금 고치는 원문의 언어
  isActive: boolean; // 이 칸이 보인다
  cursorBlockId: string | null;
  readBlocks: () => BlockInfo[];
  onSelectLine: (line: number) => void; // 원문의 그 줄로
  beside: HTMLElement | null; // 나란히 선 미리보기의 굴림 칸 — 크게 대조일 때만
}

export function OriginalSide({ importId, original, lang, isActive, cursorBlockId, readBlocks, onSelectLine, beside }: OriginalSideProps) {
  const { print, shown, turn, canChange, upload } = original;
  const [opened, setOpened] = useState<readonly OriginalKind[]>([]); // 한 번이라도 본 것 — 그 뒤로는 숨기기만
  if (isActive && !opened.includes(shown)) setOpened([...opened, shown]);
  const pane = { importId, lang, cursorBlockId, readBlocks, onSelectLine, beside };
  const canDrop = canChange && print === null; // 아직 없을 때만 — 있는 것을 바꾸는 일은 메뉴에서 묻는다

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    const [file] = Array.from(event.dataTransfer.files);
    if (file) void upload(file);
  }

  return (
    <div
      data-testid="original-side"
      onDragOver={canDrop ? (event) => event.preventDefault() : undefined}
      onDrop={canDrop ? handleDrop : undefined}
      className="flex h-full min-h-0 flex-col"
    >
      {beside ? null : <OriginalStrip />}
      <div className="relative grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)] grid-rows-[minmax(0,1fr)] *:[grid-area:1/1]">
        {opened.includes("word") ? (
          <div className={`min-h-0 min-w-0 ${shown === "word" ? "" : "invisible"}`}>
            <OriginalPane {...pane} isActive={isActive && shown === "word"} />
          </div>
        ) : null}
        {opened.includes("print") && print ? (
          <div className={`min-h-0 min-w-0 ${shown === "print" ? "" : "invisible"}`}>
            <PrintPane key={turn} {...pane} isActive={isActive && shown === "print"} />
          </div>
        ) : null}
      </div>
    </div>
  );
}
