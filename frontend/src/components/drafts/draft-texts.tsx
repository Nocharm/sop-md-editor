// 초안 한 문단의 두 글 — 문단 하나면 원문 아래에 AI의 글을 크게, 표나 흐름도처럼 조각이 여럿이면 조각마다 나란히. 여기서 고칠 수 없는 문단은 그린 모습 그대로.
"use client";

import Link from "next/link";

import { PreviewHtml } from "@/components/preview-html";
import type { DocLang } from "@/lib/api-documents";
import type { PairDetail, PairPiece } from "@/lib/api-report";
import type { DraftStatus } from "@/lib/draft-focus-model";
import { useT } from "@/lib/i18n";
import { splitPiece } from "@/lib/piece-text";

import { PieceField } from "./piece-field";

const STATUS_CLASS: Record<DraftStatus, string> = {
  draft: "border-status-draft-line bg-status-draft-bg text-status-draft-ink",
  confirmed: "border-status-published-line bg-status-published-bg text-status-published-ink",
  making: "border-accent/30 bg-accent-soft text-accent-soft-ink",
  empty: "border-line-2 bg-sunken text-ink-2",
};

/** 읽기만 하는 글 — 링크는 이름표만, 굵은 글은 굵게 */
function SourceText({ piece }: { piece: PairPiece | undefined }) {
  return splitPiece(piece ?? { text: "", marks: [] }).map((part, index) =>
    part.isSyntax ? null : (
      <span key={index} className={`${part.isMarked ? "rounded-xs bg-review-mark" : ""} ${part.isLink ? "underline decoration-ink-3 decoration-1 underline-offset-4" : ""} ${part.isStrong ? "font-semibold" : ""}`}>
        {part.text}
      </span>
    ),
  );
}

interface DraftTextsProps {
  detail: PairDetail;
  lang: DocLang; // AI가 쓴 언어
  partner: DocLang;
  status: DraftStatus;
  texts: readonly string[] | null; // 고치는 중인 글 — 손대지 않았으면 null
  editorHref: string;
  onEdit: (texts: string[]) => void;
  onEnter: (pressedAt: number) => void;
}

export function DraftTexts({ detail, lang, partner, status, texts, editorHref, onEdit, onEnter }: DraftTextsProps) {
  const t = useT();
  const mine = detail.pieces[lang] ?? null;
  const other = detail.pieces[partner] ?? null;
  const writtenName = t("drafts.written", { lang: t(`lang.${lang}`) });
  const sourceLabel = <h2 className="text-sm font-semibold text-ink-2">{t("drafts.source", { lang: t(`lang.${partner}`) })}</h2>;
  const writtenLabel = (
    <h2 className="flex items-center gap-2.5 text-sm font-semibold text-ink-2">
      {writtenName}
      <span data-testid="draft-status" data-status={status} className={`inline-flex h-6 items-center rounded-md border px-2 text-xs font-medium ${STATUS_CLASS[status]}`}>
        {t(`drafts.status.${status}`)}
      </span>
    </h2>
  );

  if (mine === null || other === null || mine.length === 0) {
    const mineHtml = detail.row[lang]?.html;
    const otherHtml = detail.row[partner]?.html;
    return (
      <div className="flex flex-col gap-6">
        <div className="flex flex-col gap-2">
          {sourceLabel}
          {otherHtml ? <PreviewHtml html={otherHtml} /> : <p className="text-ink-3">{t("pairs.missing")}</p>}
        </div>
        <div className="flex flex-col gap-2">
          {writtenLabel}
          {mineHtml ? <PreviewHtml html={mineHtml} /> : <p className="text-ink-3">{t("pairs.missing")}</p>}
        </div>
        {status === "draft" ? (
          <p data-testid="draft-not-editable" className="text-sm text-ink-2">
            {t("drafts.not-editable")} -{" "}
            <Link href={editorHref} className="text-accent-soft-ink hover:underline">
              {t("drafts.open-editor")}
            </Link>
          </p>
        ) : null}
      </div>
    );
  }

  const isSingle = mine.length === 1 && other.length === 1;
  const isBlank = status === "making" || status === "empty"; // 버린 초안의 자리에는 원문의 사본이 있다 — AI의 글처럼 보이지 않게 비워 둔다
  const fields = mine.map((piece, index) => (
    <PieceField
      key={index}
      piece={piece}
      value={isBlank ? "" : (texts?.[index] ?? piece.text)}
      size={isSingle ? "large" : "small"}
      label={writtenName}
      isDisabled={status !== "draft"}
      testId={`draft-piece-${index}`}
      onChange={(value) => onEdit(mine.map((each, at) => (at === index ? value : (texts?.[at] ?? each.text))))}
      onEnter={onEnter}
    />
  ));

  if (isSingle) {
    return (
      <div className="flex flex-col gap-7">
        <div className="flex flex-col gap-2">
          {sourceLabel}
          <p data-testid="draft-source" className="text-[22px] leading-normal [overflow-wrap:anywhere]">
            <SourceText piece={other[0]} />
          </p>
        </div>
        <div className="flex flex-col gap-2">
          {writtenLabel}
          {fields}
        </div>
      </div>
    );
  }
  return (
    <div className="grid grid-cols-2 items-start gap-x-5 gap-y-2.5">
      {sourceLabel}
      {writtenLabel}
      {fields.map((field, index) => (
        <div key={index} className="contents">
          <p className="rounded-md bg-sunken px-3 py-2 text-[15px] leading-relaxed [overflow-wrap:anywhere]">
            <SourceText piece={other[index]} />
          </p>
          {field}
        </div>
      ))}
    </div>
  );
}
