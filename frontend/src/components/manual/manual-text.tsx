// 매뉴얼 글 그리기 — lib/manual.ts가 나눈 덩이를 요소로. HTML을 거치지 않아 글 속의 태그는 글자다. 굵은 글씨는 화면의 라벨이다(내용 시험이 문구와 대조한다).
import type { ReactNode } from "react";

import { Icon } from "@/components/ui/icons";
import { StatusChip } from "@/components/ui/status-chip";
import type { RevisionState } from "@/lib/api-documents";
import type { ManualBlock, ManualImageSizes } from "@/lib/manual";

import { ManualImage } from "./manual-image";

const INLINE_RE = /\*\*([^*]+)\*\*|\[([^\]]+)\]\((#[a-z0-9-]+)\)/g;

const STATES: Record<string, RevisionState> = { Draft: "draft", Confirmed: "frozen", Published: "published" }; // 화면에서 칩인 것은 여기서도 칩으로

function Label({ children }: { children: string }) {
  const state = STATES[children];
  return state ? <StatusChip state={state} /> : <strong className="font-semibold text-ink">{children}</strong>;
}

function formatInline(text: string): ReactNode[] {
  const parts: ReactNode[] = [];
  let end = 0;
  for (const match of text.matchAll(INLINE_RE)) {
    parts.push(text.slice(end, match.index));
    const [whole, label, name, href] = match;
    parts.push(
      label !== undefined ? (
        <Label key={match.index}>{label}</Label>
      ) : (
        <a key={match.index} href={href} className="text-accent-soft-ink underline underline-offset-2 hover:text-accent">
          {name}
        </a>
      ),
    );
    end = match.index + whole.length;
  }
  return [...parts, text.slice(end)];
}

interface BlockProps {
  block: ManualBlock;
  imageSizes: ManualImageSizes;
}

function Block({ block, imageSizes }: BlockProps) {
  switch (block.kind) {
    case "image":
      return <ManualImage name={block.name} alt={block.alt} size={imageSizes[block.name]} />;
    case "heading":
      return <h2 className="mt-5 text-lg font-semibold tracking-tight text-ink">{block.text}</h2>;
    case "note":
      return (
        <p className="flex gap-2.5 rounded-md border border-line bg-sunken px-3.5 py-2.5">
          <Icon name="note" className="mt-1.5 size-4 shrink-0 text-ink-3" />
          <span>{formatInline(block.text)}</span>
        </p>
      );
    case "list":
      return block.isOrdered ? (
        <ol className="flex flex-col gap-2.5">
          {block.items.map((item, index) => (
            <li key={index} className="flex gap-3">
              <span aria-hidden="true" className="mt-0.5 flex size-5.5 shrink-0 items-center justify-center rounded-full bg-primary text-xs font-semibold text-on-primary">
                {index + 1}
              </span>
              <span className="min-w-0">{formatInline(item)}</span>
            </li>
          ))}
        </ol>
      ) : (
        <ul className="flex list-disc flex-col gap-1.5 pl-5 marker:text-ink-4">
          {block.items.map((item, index) => (
            <li key={index}>{formatInline(item)}</li>
          ))}
        </ul>
      );
    case "table":
      return (
        <table className="w-full border-collapse">
          <thead>
            <tr>
              {block.head.map((cell, index) => (
                <th key={index} scope="col" className="border-b border-line-2 py-1.5 pr-4 text-left text-sm font-medium text-ink-3">
                  {cell}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {block.rows.map((row, index) => (
              <tr key={index}>
                {row.map((cell, column) => (
                  <td key={column} className={`border-b border-line py-2 pr-4 align-top ${column === 0 ? "w-[34%] text-ink" : ""}`}>
                    {formatInline(cell)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      );
    case "text":
      return <p>{formatInline(block.text)}</p>;
  }
}

interface ManualTextProps {
  blocks: readonly ManualBlock[];
  imageSizes: ManualImageSizes;
}

export function ManualText({ blocks, imageSizes }: ManualTextProps) {
  return (
    <div className="flex flex-col gap-3.5 text-[15px] leading-7 text-ink-2">
      {blocks.map((block, index) => (
        <Block key={index} block={block} imageSizes={imageSizes} />
      ))}
    </div>
  );
}
