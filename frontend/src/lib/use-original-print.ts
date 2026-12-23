// 원본의 출력물 PDF — 서버가 준 것에 이 화면에서 방금 올리거나 지운 것을 얹고(판을 다시 읽기 전에도 맞게), 어느 보기(Word · PDF)를 보일지 정한다. 탭 줄과 원본 칸이 함께 쓴다.
"use client";

import { useState } from "react";

import type { PrintFile, RevisionImport } from "./api-documents";
import { usePrintUpload, type PrintUploadFailure } from "./use-print-upload";
import { forgetPrint } from "./use-print-view";
import type { OriginalKind } from "./use-side-work";

/** 방금 바꾼 출력물 — 다시 읽은 판(base가 달라진다)이 오면 그것을 따른다 */
interface ChangedPrint {
  base: PrintFile | null;
  print: PrintFile | null;
}

export interface OriginalPrint {
  print: PrintFile | null;
  shown: OriginalKind;
  turn: number; // 출력물이 바뀔 때마다 는다 — 새 칸으로 그려 앞 종이의 자리 · 배율이 남지 않게
  canChange: boolean; // 서버 판정(actions의 change_print)
  isBusy: boolean;
  failure: PrintUploadFailure | null;
  upload: (file: File) => Promise<void>;
  place: (print: PrintFile | null) => void; // 교체 · 삭제가 끝났다
}

/** picked는 사람이 고른 보기(고르기 전이면 null) — 출력물이 있으면 그것부터(종이가 가장 정확하다), 없으면 늘 Word */
export function useOriginalPrint(imported: RevisionImport | null, picked: OriginalKind | null, onPick: (kind: OriginalKind) => void, onChanged: () => void): OriginalPrint {
  const [changed, setChanged] = useState<ChangedPrint | null>(null);
  const [turn, setTurn] = useState(0);
  const base = imported?.print ?? null;
  const print = changed && changed.base === base ? changed.print : base;

  function place(next: PrintFile | null) {
    forgetPrint();
    setTurn((count) => count + 1);
    setChanged({ base, print: next });
    if (next) onPick("print"); // 올리면 바로 그 종이를 보인다
    onChanged();
  }

  const { isBusy, failure, upload } = usePrintUpload(imported?.import_id ?? 0, place); // 들여온 판이 아니면 부르는 곳이 없다
  return { print, shown: print ? (picked ?? "print") : "word", turn, canChange: imported?.actions.includes("change_print") ?? false, isBusy, failure, upload, place };
}
