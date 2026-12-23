// "이렇게 보입니다" — 고른 언어 · 색 · 글자 크기 · 줄 번호로 그린 작은 편집 화면. 진짜 부품과 같은 토큰을 써서 고르는 대로 바뀐다. 누르는 것이 아니라 그림이라 통째로 inert다.
"use client";

import { Button } from "@/components/ui/button";
import { Segmented } from "@/components/ui/segmented";
import { StatusChip } from "@/components/ui/status-chip";
import { useLang, useT } from "@/lib/i18n";
import { scaleText } from "@/lib/text-size";
import { useHasLineNumbers } from "@/lib/use-kept-choice";

const FIRST_LINE = 54; // 긴 문서의 가운데쯤 — 줄 번호가 무엇인지 보이게
const HEADING_CLASS = "text-[1.15em] font-semibold";

function ignorePress(): void {}

export function LookPicture() {
  const t = useT();
  const [lang] = useLang();
  const hasLineNumbers = useHasLineNumbers();
  const [clause, ...steps] = [t("settings.look.clause"), t("settings.look.first"), t("settings.look.second")];
  const lines = [
    <span key="heading" className={HEADING_CLASS}>
      <span className="text-accent">5.1</span> <span className="font-normal text-ink-4">##</span> {clause}
    </span>,
    ...steps,
  ];
  return (
    <div role="img" aria-label={t("settings.look")}>
      <div inert className="select-none">
        <div className="flex flex-wrap items-center gap-2 border-b border-line px-3 py-2">
          <StatusChip state="draft" />
          <Segmented size="sm" label={t("lang-tabs.label")} value={lang} onChange={ignorePress} items={(["ko", "en"] as const).map((each) => ({ value: each, label: t(`lang.${each}`), testId: `settings-look-${each}` }))} />
          <Button size="sm" variant="primary" className="ml-auto">
            {t("revision.action.freeze")}
          </Button>
        </div>
        <div className="grid grid-cols-2" style={{ fontSize: scaleText("13px") }}>
          <ol className="border-r border-line py-2.5">
            {lines.map((line, index) => (
              <li key={index} className={`flex items-baseline gap-2.5 px-3 py-1 ${index === 1 ? "bg-accent/5" : ""}`}>
                {hasLineNumbers ? (
                  <span data-testid={`settings-look-line-${FIRST_LINE + index}`} className="text-ink-4 tabular-nums" style={{ fontSize: scaleText("11px") }}>
                    {FIRST_LINE + index}
                  </span>
                ) : null}
                <span className="min-w-0">{line}</span>
              </li>
            ))}
          </ol>
          <div className="px-3.5 py-2.5 text-doc-ink">
            <p className={`py-1 ${HEADING_CLASS}`}>5.1&ensp;{clause}</p>
            {steps.map((step) => (
              <p key={step} className="py-1 pl-[1.1em]">
                {step}
              </p>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
