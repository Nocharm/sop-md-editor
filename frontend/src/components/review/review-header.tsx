// 검토 화면의 머리 — 경로 · 제목 · 문서 번호 · Rev. · 판 상태 · 차수 칩 · 언어 탭과, 문서 전체 의견 · 검토 끝(취소) · 작성자의 편집 화면 고리. 단추는 서버 actions에 있는 것만.
"use client";

import Link from "next/link";

import { LangTabs } from "@/components/editor/lang-tabs";
import { PageHeader } from "@/components/page-header";
import { Button, buttonClass } from "@/components/ui/button";
import { Icon } from "@/components/ui/icons";
import { StatusChip } from "@/components/ui/status-chip";
import { describeApiError } from "@/lib/api";
import type { DocLang, RevisionDetail } from "@/lib/api-documents";
import type { ActiveRound, RoundAction } from "@/lib/api-review";
import { formatRevisionLabel } from "@/lib/documents-model";
import { useT } from "@/lib/i18n";

import { RoundChip } from "./round-chip";

interface ReviewHeaderProps {
  revision: RevisionDetail;
  lang: DocLang;
  round: (ActiveRound & { actions: RoundAction[] }) | null;
  canComment: boolean;
  isPosting: boolean; // 의견을 보내는 중 — 그 사이 새로 쓰기 시작하지 않게
  editorHref: string | null; // 이 언어의 작성자일 때만(서버 판정 can_write)
  isDoneBusy: boolean;
  doneError: unknown;
  onOpenLang: (lang: DocLang) => void;
  onAddGeneral: () => void;
  onDone: (isDone: boolean) => void;
}

export function ReviewHeader({
  revision,
  lang,
  round,
  canComment,
  isPosting,
  editorHref,
  isDoneBusy,
  doneError,
  onOpenLang,
  onAddGeneral,
  onDone,
}: ReviewHeaderProps) {
  const t = useT();
  const docNo = revision.document.doc_no ?? t("docs.no-number");
  return (
    <PageHeader
      testId="review-header"
      crumbs={[
        { label: t("rail.documents"), href: "/" },
        { label: docNo, href: `/documents/${revision.document.id}`, testId: "review-back" },
        { label: t("review.title") },
      ]}
      title={revision.document.title}
      meta={
        <>
          <span className="font-mono text-xs [overflow-wrap:anywhere] text-ink-2">{docNo}</span>
          <span className="text-ink-2">{formatRevisionLabel(revision, t)}</span>
          <StatusChip state={revision.state} testId="revision-state" />
          {round ? <RoundChip round={round} /> : null}
          <LangTabs
            langs={revision.sources.map((source) => source.lang)}
            addable={[]}
            current={lang}
            busy={false}
            hasWork={false}
            onSelect={(target) => {
              if (target !== "pairs" && target !== "report") onOpenLang(target);
            }}
            onAdd={() => undefined}
          />
        </>
      }
      actions={
        <>
          {doneError ? (
            <span data-testid="review-done-error" role="alert" className="text-xs text-danger">
              {describeApiError(doneError, t)}
            </span>
          ) : null}
          {editorHref !== null ? (
            <Link href={editorHref} data-testid="review-open-editor" className={buttonClass()}>
              <Icon name="edit" />
              {t("review.open-editor")}
            </Link>
          ) : null}
          {canComment ? (
            <Button data-testid="review-general-add" disabled={isPosting} onClick={onAddGeneral}>
              <Icon name="chat" />
              {t("review.general")}
            </Button>
          ) : null}
          {round?.actions.includes("done") ? (
            <Button variant="primary" data-testid="review-done" disabled={isDoneBusy} onClick={() => onDone(true)}>
              <Icon name="check" />
              {t("review.done")}
            </Button>
          ) : null}
          {round?.actions.includes("undo_done") ? (
            <Button data-testid="review-undo-done" disabled={isDoneBusy} onClick={() => onDone(false)}>
              <Icon name="undo" />
              {t("review.undo-done")}
            </Button>
          ) : null}
        </>
      }
    />
  );
}
