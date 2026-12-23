// 파일 고르기 — 브라우저의 파일 칸은 글자처럼 보여 누를 곳을 모른다. 단추로 그리고 고른 이름을 곁에 적는다(Word 올리기와 같은 꼴). 파일을 읽고 거르는 일은 부르는 쪽이 한다.
"use client";

import { useId, useRef } from "react";

import { useT } from "@/lib/i18n";

import { Button } from "./button";

interface FilePickerProps {
  label: string;
  accept: string; // 고르기 창의 거름일 뿐 — 판정은 서버
  file: File | null;
  testId: string; // 파일 칸의 것, 단추는 `<testId>-choose`
  onPick: (file: File | null) => void;
}

export function FilePicker({ label, accept, file, testId, onPick }: FilePickerProps) {
  const t = useT();
  const labelId = useId();
  const nameId = useId();
  const inputRef = useRef<HTMLInputElement>(null);
  return (
    <div role="group" aria-labelledby={labelId} className="flex flex-col gap-1">
      <span id={labelId}>{label}</span>
      <input
        ref={inputRef}
        type="file"
        hidden
        accept={accept}
        data-testid={testId}
        onChange={(event) => onPick(event.target.files?.[0] ?? null)}
      />
      <div className="flex min-w-0 items-center gap-2">
        <Button data-testid={`${testId}-choose`} aria-describedby={nameId} className="shrink-0" onClick={() => inputRef.current?.click()}>
          {t(file ? "file-picker.choose-other" : "file-picker.choose")}
        </Button>
        <span id={nameId} className="min-w-0 truncate text-ink-3">
          {file ? file.name : t("file-picker.none")}
        </span>
      </div>
    </div>
  );
}
