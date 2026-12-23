// 템플릿 양식의 장 표 — 줄마다 두 언어 이름, 꼭 있어야 하는지, 아래에 빈 장에 보일 안내 글(비우면 defaultGuide가 보인다 — 설계 S22). 차례는 손잡이를 끌거나 손잡이에서 위 · 아래 글쇠로 바꾸고, 삭제는 줄에 올렸을 때 보인다.
"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { IconButton } from "@/components/ui/icon-button";
import { Icon } from "@/components/ui/icons";
import { Switch } from "@/components/ui/switch";
import { useT } from "@/lib/i18n";
import { MAX_GUIDE_CHARS, TEMPLATE_LANGS, addChapter, changeChapter, findBadNames, moveChapter, removeChapter, setChapterRequired, type ChapterForm, type TemplateForm, type TemplateLang } from "@/lib/template-form-model";

const GRID = "grid grid-cols-[1.75rem_1.25rem_minmax(0,1fr)_minmax(0,1fr)_5.5rem_1.75rem] items-center gap-x-3";
const NAME_CLASS = "h-8.5 w-full rounded-md border border-line-2 bg-surface px-2.5 text-sm aria-invalid:border-danger";
const GUIDE_CLASS = "field-sizing-content min-h-7.5 w-full resize-none rounded-md border border-line-2 bg-surface py-1 pr-2 pl-7 text-xs leading-relaxed text-ink-2 placeholder:text-ink-3 placeholder-shown:border-dashed";

function isBlank(chapter: ChapterForm): boolean {
  return TEMPLATE_LANGS.every((lang) => chapter.names[lang].trim() === "");
}

interface TemplateChaptersProps {
  form: TemplateForm;
  defaultGuide: Partial<Record<TemplateLang, string>>; // 비운 안내의 자리에 보일 글
  onChange: (form: TemplateForm) => void;
}

export function TemplateChapters({ form, defaultGuide, onChange }: TemplateChaptersProps) {
  const t = useT();
  const [drag, setDrag] = useState<{ id: number; over: number } | null>(null); // 끄는 장과 놓일 자리
  const bad = findBadNames(form);

  function handleDrop() {
    if (drag) onChange(moveChapter(form, drag.id, drag.over));
    setDrag(null);
  }

  return (
    <div className="flex flex-col items-start gap-3">
      <div data-testid="template-chapters" className="w-full overflow-hidden rounded-md border border-line bg-surface">
        <div className={`${GRID} border-b border-line bg-sunken px-3 py-2 text-xs font-semibold text-ink-2`}>
          <span />
          <span />
          <span>{t("admin.template.column-ko")}</span>
          <span>{t("admin.template.column-en")}</span>
          <span>{t("admin.template.required")}</span>
          <span />
        </div>
        {form.chapters.length === 0 ? <p data-testid="template-chapters-empty" className="px-4 py-6 text-center text-sm text-ink-3">{t("admin.template.no-chapters")}</p> : null}
        <ol>
          {form.chapters.map((chapter, index) => (
            <li
              key={chapter.id}
              data-testid={`template-chapter-${index}`}
              data-drop={drag !== null && drag.id !== chapter.id && drag.over === index ? "true" : undefined}
              onDragOver={(event) => {
                if (!drag) return;
                event.preventDefault();
                if (drag.over !== index) setDrag({ ...drag, over: index });
              }}
              onDrop={handleDrop}
              className={`reveal-row ${GRID} gap-y-1.5 border-b border-line px-3 py-2.5 last:border-b-0 data-[drop=true]:bg-accent-soft ${drag?.id === chapter.id ? "opacity-50" : ""}`}
            >
              <IconButton
                icon="grip"
                label={t("admin.template.move", { n: index + 1 })}
                tipSide="right"
                draggable
                data-testid={`template-chapter-move-${index}`}
                onDragStart={(event) => {
                  event.dataTransfer.effectAllowed = "move";
                  event.dataTransfer.setData("text/plain", String(index)); // 넣지 않으면 Firefox가 끌지 않는다
                  setDrag({ id: chapter.id, over: index });
                }}
                onDragEnd={() => setDrag(null)}
                onKeyDown={(event) => {
                  if (event.key !== "ArrowUp" && event.key !== "ArrowDown") return;
                  event.preventDefault();
                  onChange(moveChapter(form, chapter.id, index + (event.key === "ArrowUp" ? -1 : 1)));
                }}
                className="cursor-grab active:cursor-grabbing active:after:hidden" // 끄는 동안 이름표가 손잡이 그림에 찍히지 않게
              />
              <span className="text-center text-sm font-semibold tabular-nums">{index + 1}</span>
              {TEMPLATE_LANGS.map((lang) => (
                <input
                  key={lang}
                  data-testid={`template-chapter-name-${index}-${lang}`}
                  value={chapter.names[lang]}
                  aria-label={t(`admin.template.name-${lang}`)}
                  aria-invalid={bad.has(`${chapter.id}-${lang}`) && !isBlank(chapter)} // 방금 더한 빈 줄을 틀렸다고 하지 않는다 — 저장은 그래도 막힌다
                  onChange={(event) => onChange(changeChapter(form, chapter.id, { names: { ...chapter.names, [lang]: event.target.value } }))}
                  className={NAME_CLASS}
                />
              ))}
              <span className="flex">
                <Switch label={t("admin.template.required")} isOn={chapter.required} testId={`template-chapter-required-${index}`} onChange={(isOn) => onChange(setChapterRequired(form, chapter.id, isOn))} />
              </span>
              <IconButton
                icon="trash"
                label={t("admin.template.remove", { n: index + 1 })}
                tipSide="left"
                data-testid={`template-chapter-remove-${index}`}
                onClick={() => onChange(removeChapter(form, chapter.id))}
                className="reveal hover:text-danger!"
              />
              {TEMPLATE_LANGS.map((lang) => (
                <span key={lang} className={`relative flex self-start ${lang === "ko" ? "col-start-3" : ""}`}>
                  <Icon name="hint" className="pointer-events-none absolute top-2 left-2 size-3.5 text-accent" />
                  <textarea
                    rows={1}
                    data-testid={`template-chapter-guide-${index}-${lang}`}
                    value={chapter.guide[lang]}
                    maxLength={MAX_GUIDE_CHARS}
                    aria-label={t(`admin.template.guide-${lang}`)}
                    title={t(`admin.template.guide-${lang}`)}
                    placeholder={defaultGuide[lang] ?? ""}
                    onChange={(event) => onChange(changeChapter(form, chapter.id, { guide: { ...chapter.guide, [lang]: event.target.value.replace(/\s*\n\s*/g, " ") } }))} // 안내 글은 한 줄이다(서버 규칙) — 길면 화면에서만 접힌다
                    className={GUIDE_CLASS}
                  />
                </span>
              ))}
            </li>
          ))}
        </ol>
      </div>
      <Button data-testid="template-chapter-add" onClick={() => onChange(addChapter(form))}>
        <Icon name="plus" />
        {t("admin.template.add")}
      </Button>
      {bad.size > 0 ? (
        <p data-testid="template-bad-names" role="status" className="text-sm text-ink-2">
          {t("admin.template.bad-names")}
        </p>
      ) : null}
    </div>
  );
}
