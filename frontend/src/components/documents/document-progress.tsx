// 문서 화면의 위쪽 — 마지막 판이 어디까지 왔는지(단계 줄)와 지금 할 일 하나(카드). 판 단추는 마지막 판에만 있어 여기 한 벌뿐이다(지난 판은 아래 이력에서 열거나 견준다).
"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import type { ReactNode } from "react";

import { PdfButton } from "@/components/editor/pdf-button";
import { EquisOpenLink } from "@/components/revisions/equis-open-link";
import { NextStepCard } from "@/components/revisions/next-step-card";
import { RevisionActions } from "@/components/revisions/revision-actions";
import { StepTrack } from "@/components/revisions/step-track";
import { buttonClass } from "@/components/ui/button";
import type { RevisionDetail } from "@/lib/api-documents";
import { useT } from "@/lib/i18n";
import { buildImportCheckHref, buildThreadHref } from "@/lib/lang-switch-model";
import { findNextStep, type NextStep } from "@/lib/next-step-model";

const HAS_PDF: ReadonlySet<NextStep> = new Set(["register", "wait-approval", "publish", "done"]);
const MAIN_ACTION: ReadonlySet<NextStep> = new Set(["confirm", "register", "publish"]); // 판 단추가 곧 지금 할 일인 단계 — 나머지는 글로 가는 단추가 먼저다

interface DocumentProgressProps {
  documentId: number;
  revision: RevisionDetail; // 마지막 판
  onChanged: () => void;
}

export function DocumentProgress({ documentId, revision, onChanged }: DocumentProgressProps) {
  const t = useT();
  const router = useRouter();
  const step = findNextStep(revision);
  const base = `/documents/${documentId}/revisions/${revision.id}`;
  const canAct = revision.actions.length > 0;

  let open: ReactNode = null; // 글로 가는 단추
  if (step === "check-word" || step === "write" || step === "review" || step === "confirm") {
    const href = step === "check-word" ? buildImportCheckHref(documentId, revision.id) : step === "review" ? `${base}/review` : base;
    const label = canAct ? t(`next-step.${step}.open`) : step === "review" ? t("next-step.review.open-screen") : t("revision.open");
    open = (
      <Link href={href} data-testid="next-step-open" className={buttonClass(canAct && step !== "confirm" ? "primary" : "secondary")}>
        {label}
      </Link>
    );
  }
  return (
    <>
      <StepTrack revision={revision} />
      <NextStepCard revision={revision} onChecked={onChanged}>
        {step === "confirm" ? null : open}
        {HAS_PDF.has(step) ? <PdfButton revisionId={revision.id} isDraft={false} /> : null}
        {step === "confirm" ? open : null}
        <EquisOpenLink revision={revision} />
        <RevisionActions
          key={`${revision.state}-${revision.actions.join()}`} // 답이 끊긴 뒤 다시 읽어 상태가 바뀌었으면 그때의 까닭 · 창은 지난 일이다
          primaryVariant={MAIN_ACTION.has(step) ? "primary" : "secondary"}
          revision={revision}
          onChanged={onChanged}
          onOpenedNext={(revisionId) => router.push(`/documents/${documentId}/revisions/${revisionId}`)}
          onSelectBlocker={(blocker) =>
            router.push(blocker.code === "import_not_confirmed" ? buildImportCheckHref(documentId, revision.id) : `${base}?lang=${blocker.lang}&line=${blocker.line}`)
          }
          onViewThreads={([first]) => router.push(buildThreadHref(documentId, revision.id, first.lang, first.id))}
        />
      </NextStepCard>
    </>
  );
}
