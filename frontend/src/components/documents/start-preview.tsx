// 새 문서 화면의 오른쪽(설계 S31) — 빈 문서면 만들었을 때의 종이(머리글 · 장 번호 · 안내 글을 그림표로 짚음)와 그다음 세 걸음, Word면 앞으로의 세 걸음. 보여 주기만 한다: 진짜 원문은 서버가 템플릿으로 만든다.
"use client";

import type { ReactNode } from "react";

import { Icon, type IconName } from "@/components/ui/icons";
import type { DocLang } from "@/lib/api-documents";
import { getTemplate } from "@/lib/api-documents";
import { listStartChapters, type StartChapter } from "@/lib/documents-model";
import { useT } from "@/lib/i18n";
import { useApiResource } from "@/lib/use-api-resource";

import { ConfirmPicture, LookPicture, ReadPicture, ReviewPicture, SidePicture, WritePicture } from "./start-pictures";

/** 종이의 한 줄에서 오른쪽 밖으로 뻗은 선과 이름표 — 종이의 오른쪽 여백(px-6)만큼 선이 더 간다. 칸이 좁으면 내지 않는다. isHanging이면 선이 이름표의 위쪽에 닿는다(위의 이름표와 가까울 때 겹치지 않게) */
function Callout({ icon, text, isHanging = false, className = "top-1/2" }: { icon: IconName; text: string; isHanging?: boolean; className?: string }) {
  return (
    <span className={`absolute left-full flex @max-[27rem]:hidden ${isHanging ? "-translate-y-4 items-start" : "-translate-y-1/2 items-center"} ${className}`}>
      <span aria-hidden="true" className={`w-11 border-t-[1.5px] border-accent ${isHanging ? "mt-4" : ""}`} />
      <span className="flex w-29 flex-col gap-1 rounded-md border border-line-2 bg-surface px-2.5 py-2 text-xs leading-snug text-ink [word-break:keep-all]">
        <Icon name={icon} className="text-accent" />
        {text}
      </span>
    </span>
  );
}

/** 짚을 장 둘 — 번호는 둘째 장 앞의 틈에서(글자를 가로지르지 않게), 안내 글은 그 아래 장에서 */
function pickCalloutRows(chapters: readonly StartChapter[]): { number: number; guide: number } {
  const numbered = chapters.flatMap((chapter, index) => (chapter.number ? [index] : []));
  const number = numbered.find((index) => index > 0) ?? -1;
  return { number, guide: Math.min(Math.max(number, 0) + 1, chapters.length - 1) };
}

interface StartPreviewProps {
  kind: string;
  lang: DocLang;
  docNo: string;
  title: string;
  rev: string;
}

export function StartPreview({ kind, lang, docNo, title, rev }: StartPreviewProps) {
  const t = useT();
  const { data } = useApiResource(`template-${kind}`, async () => (kind ? getTemplate(kind) : null)); // 못 읽으면 이 칸만 빈다 — 만들기는 그대로 된다
  const chapters = data ? listStartChapters(data, lang) : [];
  const fallback = data?.default_guide?.[lang] ?? "";
  const picked = pickCalloutRows(chapters);
  return (
    <div className="flex flex-col gap-6">
      <section aria-label={t("new-doc.preview")} className="flex flex-col gap-2.5">
        <h2 className="text-base font-semibold">{t("new-doc.preview")}</h2>
        <div className="@container relative h-88 overflow-hidden rounded-md bg-desk/60 px-6 pt-5">
          <div data-testid="new-doc-preview" className="flex min-h-120 w-full max-w-76 flex-col gap-4 bg-surface px-6 py-5.5 shadow-paper">
            <div className="relative">
              <div className="grid grid-cols-[minmax(5.5rem,auto)_minmax(0,1fr)_auto] divide-x divide-doc-line border border-doc-line text-xs text-doc-ink">
                <span className="px-2 py-1.5 [overflow-wrap:anywhere]">{docNo || <span className="text-ink-3">{t("new-doc.preview.no-number")}</span>}</span>
                <span className="px-2 py-1.5 [overflow-wrap:anywhere]">{title || <span className="text-ink-3">{t("new-doc.preview.untitled")}</span>}</span>
                <span className="px-2 py-1.5 whitespace-nowrap">Rev. {rev || "-"}</span>
              </div>
              <Callout icon="document" text={t("new-doc.callout.head")} className="top-4" />
            </div>
            <ol className="relative flex flex-col gap-4">
              {picked.number < 0 ? null : <span aria-hidden="true" className="absolute -inset-y-1 -left-1.5 w-6 rounded-md border-[1.5px] border-accent @max-[27rem]:hidden" />}
              {chapters.map((chapter, index) => {
                const guide = chapter.guide || fallback;
                return (
                  <li key={chapter.name} className="relative grid grid-cols-[1.25rem_minmax(0,1fr)] gap-x-1.5 gap-y-0.5">
                    {index === picked.number ? (
                      <>
                        <span aria-hidden="true" className="absolute -top-2 right-0 left-4.5 border-t-[1.5px] border-accent @max-[27rem]:hidden" />
                        <Callout icon="list-numbered" text={t("new-doc.callout.numbers")} className="-top-2" />
                      </>
                    ) : null}
                    {chapter.number ? <b className="font-semibold text-accent-soft-ink tabular-nums">{chapter.number}</b> : null}
                    <b className={`font-semibold ${chapter.number ? "" : "col-span-2"}`}>{chapter.name}</b>
                    {guide ? (
                      <span className="relative col-start-2 flex items-center text-xs text-ink-3">
                        <span className={index === picked.guide ? "@min-[27rem]:-mx-1 @min-[27rem]:rounded-md @min-[27rem]:px-1 @min-[27rem]:outline-[1.5px] @min-[27rem]:outline-accent" : ""}>{guide}</span>
                        {index === picked.guide ? (
                          <>
                            <span aria-hidden="true" className="ml-1 h-0 flex-1 border-t-[1.5px] border-accent @max-[27rem]:hidden" />
                            <Callout icon="hint" text={t("new-doc.callout.guide")} isHanging />
                          </>
                        ) : null}
                      </span>
                    ) : null}
                  </li>
                );
              })}
            </ol>
          </div>
        </div>
      </section>
      <section aria-label={t("new-doc.next")} className="flex flex-col gap-2.5">
        <h2 className="text-base font-semibold">{t("new-doc.next")}</h2>
        <ol className="grid gap-2.5 sm:grid-cols-3">
          <NextStep index={1} name="write" picture={<WritePicture />} />
          <NextStep index={2} name="review" picture={<ReviewPicture />} />
          <NextStep index={3} name="confirm" picture={<ConfirmPicture />} />
        </ol>
      </section>
    </div>
  );
}

function StepTitle({ index, children }: { index: number; children: ReactNode }) {
  return (
    <b className="font-semibold">
      <span className="mr-1.5 text-accent">{index}</span>
      {children}
    </b>
  );
}

function NextStep({ index, name, picture }: { index: number; name: string; picture: ReactNode }) {
  const t = useT();
  return (
    <li className="overflow-hidden rounded-md border border-line bg-surface">
      {picture}
      <div className="px-3 pt-2 pb-2.5">
        <StepTitle index={index}>{t(`new-doc.next.${name}`)}</StepTitle>
        <p className="text-xs leading-snug text-ink-2 [word-break:keep-all]">{t(`new-doc.next.${name}.hint`)}</p>
      </div>
    </li>
  );
}

const WORD_STEPS: readonly (readonly [string, ReactNode])[] = [
  ["read", <ReadPicture key="read" />],
  ["check", <LookPicture key="check" />],
  ["compare", <SidePicture key="compare" />],
];

export function WordSteps() {
  const t = useT();
  return (
    <section aria-label={t("new-doc.word-steps")} data-testid="new-doc-word-steps" className="flex flex-col gap-2.5">
      <h2 className="text-base font-semibold">{t("new-doc.word-steps")}</h2>
      <ol className="flex flex-col gap-2.5">
        {WORD_STEPS.map(([name, picture], index) => (
          <li key={name} className="grid grid-cols-[13rem_minmax(0,1fr)] items-center overflow-hidden rounded-md border border-line bg-surface">
            <div className="border-r border-line">{picture}</div>
            <div className="px-4.5">
              <StepTitle index={index + 1}>{t(`new-doc.word-step.${name}`)}</StepTitle>
              <p className="mt-0.5 text-sm text-ink-2 [word-break:keep-all]">{t(`new-doc.word-step.${name}.hint`)}</p>
            </div>
          </li>
        ))}
      </ol>
    </section>
  );
}
