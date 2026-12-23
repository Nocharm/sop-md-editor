// 고칠 수 있는 글 한 칸 — 글자 칸의 글은 투명하고, 뒤에 겹친 같은 글이 보인다: 숫자와 단위를 칠하고, 링크의 주소 같은 표시는 흐리게, 높이는 글에 맞춘다. Enter는 줄바꿈이 아니라 확인이다(조각은 한 줄이다).
"use client";

import type { PairPiece } from "@/lib/api-report";
import { splitPiece } from "@/lib/piece-text";

const TEXT_CLASS = "[grid-area:1/1] whitespace-pre-wrap [overflow-wrap:anywhere]";
const SIZE_CLASS = { large: "px-5 py-4 text-[22px] leading-normal", small: "px-3 py-2 text-[15px] leading-relaxed" } as const;

interface PieceFieldProps {
  piece: PairPiece;
  value: string;
  size: keyof typeof SIZE_CLASS;
  label: string;
  isDisabled: boolean;
  testId: string;
  onChange: (value: string) => void;
  onEnter: (pressedAt: number) => void;
}

export function PieceField({ piece, value, size, label, isDisabled, testId, onChange, onEnter }: PieceFieldProps) {
  const marks = value === piece.text ? piece.marks : []; // 고친 글의 숫자는 확인할 때 서버가 다시 견준다
  return (
    <span className="grid rounded-md border border-line-2 bg-surface focus-within:border-accent focus-within:ring-1 focus-within:ring-accent">
      <span aria-hidden="true" className={`${TEXT_CLASS} ${SIZE_CLASS[size]}`}>
        {splitPiece({ text: value, marks }).map((part, index) => {
          let color = ""; // 글자의 폭을 바꾸지 않는 것만 — 굵게 하면 글자 칸과 어긋난다
          if (part.isMarked) color = "rounded-xs bg-review-mark";
          else if (part.isSyntax) color = "text-ink-3";
          else if (part.isLink) color = "text-accent-soft-ink";
          return (
            <span key={index} className={color}>
              {part.text}
            </span>
          );
        })}{" "}
      </span>
      <textarea
        rows={1}
        data-testid={testId}
        aria-label={label}
        value={value}
        disabled={isDisabled}
        spellCheck={false}
        onChange={(event) => onChange(event.target.value.replace(/\s*\n\s*/g, " "))}
        onKeyDown={(event) => {
          if (event.key !== "Enter" || event.nativeEvent.isComposing) return;
          event.preventDefault();
          if (!event.repeat) onEnter(event.timeStamp);
        }}
        className={`${TEXT_CLASS} ${SIZE_CLASS[size]} resize-none overflow-hidden bg-transparent text-transparent caret-ink outline-none selection:bg-accent/20`}
      />
    </span>
  );
}
