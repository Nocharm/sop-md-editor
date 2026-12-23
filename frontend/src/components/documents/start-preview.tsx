// 새 문서 화면의 오른쪽 — 빈 문서면 만들었을 때의 첫 모습(머리 표 · 장 번호 · 장마다의 안내 글), Word면 앞으로의 세 걸음. 보여 주기만 한다: 진짜 원문은 서버가 템플릿으로 만든다.
"use client";

import { Icon, type IconName } from "@/components/ui/icons";
import type { DocLang } from "@/lib/api-documents";
import { getTemplate } from "@/lib/api-documents";
import { listStartChapters } from "@/lib/documents-model";
import { useT } from "@/lib/i18n";
import { useApiResource } from "@/lib/use-api-resource";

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
  const fallback = kind === "WI" ? t("new-doc.guide.WI") : "";
  return (
    <section aria-label={t("new-doc.preview")} data-testid="new-doc-preview" className="flex flex-col gap-2.5">
      <h2 className="text-base font-semibold">{t("new-doc.preview")}</h2>
      <div className="flex min-h-72 flex-col gap-5 rounded-md border border-line-2 bg-surface px-6 py-6 shadow-[0_8px_24px_rgb(9_9_11/0.07)]">
        <div className="grid grid-cols-[minmax(6.5rem,auto)_minmax(0,1fr)_auto] divide-x divide-doc-line border border-doc-line text-xs text-doc-ink">
          <span className="px-2 py-1.5 [overflow-wrap:anywhere]">{docNo || <span className="text-ink-3">{t("new-doc.preview.no-number")}</span>}</span>
          <span className="px-2 py-1.5 [overflow-wrap:anywhere]">{title || <span className="text-ink-3">{t("new-doc.preview.untitled")}</span>}</span>
          <span className="px-2 py-1.5 whitespace-nowrap">Rev. {rev || "-"}</span>
        </div>
        <ol className="flex flex-col gap-4">
          {chapters.map((chapter) => (
            <li key={chapter.name} className="grid grid-cols-[1.25rem_minmax(0,1fr)] gap-x-1.5 gap-y-1">
              {chapter.number ? <b className="font-semibold text-accent-soft-ink tabular-nums">{chapter.number}</b> : null}
              <b className={`font-semibold ${chapter.number ? "" : "col-span-2"}`}>{chapter.name}</b>
              {chapter.guide || fallback ? <span className="col-start-2 text-sm text-ink-3">{chapter.guide || fallback}</span> : null}
            </li>
          ))}
        </ol>
      </div>
      <p className="text-xs text-ink-3">{t("new-doc.preview.note")}</p>
    </section>
  );
}

const WORD_STEPS: readonly (readonly [string, IconName])[] = [
  ["read", "word"],
  ["check", "checks"],
  ["compare", "compare"],
];

export function WordSteps() {
  const t = useT();
  return (
    <section aria-label={t("new-doc.word-steps")} className="flex flex-col gap-2.5">
      <h2 className="text-base font-semibold">{t("new-doc.word-steps")}</h2>
      <ol className="flex flex-col rounded-md border border-line-2 bg-surface">
        {WORD_STEPS.map(([name, icon], index) => (
          <li key={name} className="flex gap-3.5 border-line px-5 py-4 not-first:border-t">
            <span className="flex size-9 shrink-0 items-center justify-center rounded-md bg-accent-soft text-accent-soft-ink">
              <Icon name={icon} className="size-[18px]" />
            </span>
            <span className="flex flex-col gap-0.5">
              <b className="font-semibold">
                {index + 1}. {t(`new-doc.word-step.${name}`)}
              </b>
              <span className="text-sm text-ink-2">{t(`new-doc.word-step.${name}.hint`)}</span>
            </span>
          </li>
        ))}
      </ol>
    </section>
  );
}
