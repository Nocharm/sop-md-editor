// 설정 화면 가운데의 네 절 — 화면 · 쓰기 · 새 문서 · 메일. 고르면 바로 바뀌고 저장된다(me-store.ts). 첫 그림에 쓰는 다섯은 이 브라우저의 것을, 나머지는 서버가 준 것을 보인다.
"use client";

import { Segmented } from "@/components/ui/segmented";
import { Select } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { Tag } from "@/components/ui/tag";
import { ACCENT_IDS } from "@/lib/accent";
import { describeApiError } from "@/lib/api";
import { listDepartments, listDocKinds, type DocLang } from "@/lib/api-documents";
import type { Me } from "@/lib/api-me";
import { findDeptCode, pickDepartmentName, pickStartKind } from "@/lib/documents-model";
import { useLang, useT } from "@/lib/i18n";
import { changePreferences } from "@/lib/me-store";
import { TEXT_SIZES } from "@/lib/text-size";
import { useApiResource } from "@/lib/use-api-resource";
import { useAccent, useHasLineNumbers, useIsCursorFollowed, useTextSize } from "@/lib/use-kept-choice";

import { SettingRow, SettingSection } from "./setting-card";

const LANGS: readonly DocLang[] = ["ko", "en"];
const SIZE_LABEL_CLASS = { small: "text-xs", normal: "", large: "text-base" } as const; // 단추의 글자가 곧 견본이다

interface SectionProps {
  id: string;
}

export function ScreenSection({ id }: SectionProps) {
  const t = useT();
  const [lang] = useLang();
  const accent = useAccent();
  const textSize = useTextSize();
  return (
    <SettingSection id={id} title={t("settings.nav.screen")}>
      <SettingRow icon="globe" name={t("settings.lang")} hint={t("settings.lang.hint")}>
        <Segmented
          label={t("settings.lang")}
          value={lang}
          onChange={(picked) => changePreferences({ lang: picked })}
          items={LANGS.map((each) => ({ value: each, label: t(`lang.${each}`), testId: `settings-lang-${each}` }))}
        />
      </SettingRow>
      <SettingRow icon="drop" name={t("settings.accent")}>
        <div role="group" aria-label={t("settings.accent")} className="flex items-center gap-2.25">
          {ACCENT_IDS.map((each) => (
            <button
              key={each}
              type="button"
              data-testid={`settings-accent-${each}`}
              data-accent={each} // 견본은 자기 덩이의 --accent로 칠한다 — 색 값은 tokens.css에만
              data-tip={t(`accent.${each}`)}
              aria-label={t(`accent.${each}`)}
              aria-pressed={accent === each}
              onClick={() => changePreferences({ accent: each })}
              className={`size-5.5 rounded-full bg-accent ring-offset-2 ring-offset-surface ${accent === each ? "ring-2 ring-ink" : "hover:ring-2 hover:ring-line-2"}`}
            />
          ))}
        </div>
      </SettingRow>
      <SettingRow icon="text-size" name={t("settings.size")} hint={t("settings.size.hint")}>
        <Segmented
          label={t("settings.size")}
          value={textSize}
          onChange={(picked) => changePreferences({ text_size: picked })}
          items={TEXT_SIZES.map((each) => ({ value: each, label: <span className={SIZE_LABEL_CLASS[each]}>{t(`settings.size.${each}`)}</span>, testId: `settings-size-${each}` }))}
        />
      </SettingRow>
    </SettingSection>
  );
}

export function WritingSection({ id }: SectionProps) {
  const t = useT();
  const hasLineNumbers = useHasLineNumbers();
  const isCursorFollowed = useIsCursorFollowed();
  return (
    <SettingSection id={id} title={t("settings.nav.writing")}>
      <SettingRow icon="line-numbers" name={t("settings.line-numbers")}>
        <Switch label={t("settings.line-numbers")} isOn={hasLineNumbers} onChange={(isOn) => changePreferences({ has_line_numbers: isOn })} testId="settings-line-numbers" />
      </SettingRow>
      <SettingRow icon="compare" name={t("settings.cursor-follow")}>
        <Switch label={t("settings.cursor-follow")} isOn={isCursorFollowed} onChange={(isOn) => changePreferences({ is_cursor_followed: isOn })} testId="settings-cursor-follow" />
      </SettingRow>
    </SettingSection>
  );
}

interface ServedSectionProps extends SectionProps {
  me: Me | null; // 서버가 준 설정이 오기 전에는 고르는 것을 내지 않는다 — 기본값을 고른 것처럼 보이지 않게
}

export function NewDocSection({ id, me }: ServedSectionProps) {
  const t = useT();
  const [uiLang] = useLang();
  const kinds = useApiResource("doc-kinds", listDocKinds);
  const departments = useApiResource("departments", listDepartments);
  const preferences = me?.preferences;
  const error = kinds.error ?? departments.error;
  const all = departments.data ?? [];
  const mine = findDeptCode(all, me?.department ?? "");
  const nameOf = (code: string) => pickDepartmentName(all.find((dept) => dept.dept_code === code), uiLang);
  const others = all.filter((dept) => dept.dept_code !== mine);
  return (
    <SettingSection id={id} title={t("settings.new-doc.title")}>
      <SettingRow icon="document" name={t("new-doc.kind")}>
        {preferences && kinds.data ? (
          <Segmented
            label={t("new-doc.kind")}
            value={pickStartKind(kinds.data, preferences.new_doc_kind)}
            onChange={(picked) => changePreferences({ new_doc_kind: picked })}
            items={kinds.data.map(({ kind }) => ({ value: kind, label: kind, testId: `settings-kind-${kind}` }))}
          />
        ) : null}
      </SettingRow>
      <SettingRow icon="translate" name={t("new-doc.lang")}>
        {preferences ? (
          <Segmented
            label={t("new-doc.lang")}
            value={preferences.new_doc_lang ?? uiLang}
            onChange={(picked) => changePreferences({ new_doc_lang: picked })}
            items={LANGS.map((each) => ({ value: each, label: t(`lang.${each}`), testId: `settings-doc-lang-${each}` }))}
          />
        ) : null}
      </SettingRow>
      <SettingRow icon="building" name={t("new-doc.dept")}>
        {preferences && departments.data ? (
          // 첫 항목은 내 부서 — 고르면 비워 두어, 부서를 옮기면 새 부서를 따라간다
          <Select
            data-testid="settings-dept"
            aria-label={t("new-doc.dept")}
            icon="building"
            className="w-47.5"
            value={others.find((dept) => dept.dept_code === preferences.new_doc_dept)?.dept_code ?? ""}
            onChange={(code) => changePreferences({ new_doc_dept: code || null })}
            options={[
              { value: "", label: nameOf(mine) ?? t("new-doc.dept.none"), hint: mine ? t("settings.new-doc.my-dept") : undefined },
              ...others.map((dept) => ({ value: dept.dept_code, label: pickDepartmentName(dept, uiLang) ?? dept.dept_code })),
            ]}
          />
        ) : null}
      </SettingRow>
      {error ? (
        <p data-testid="settings-new-doc-error" role="alert" className="border-t border-line px-4.5 py-2.5 text-sm text-danger">
          {describeApiError(error, t)}
        </p>
      ) : null}
    </SettingSection>
  );
}

export function MailSection({ id, me }: ServedSectionProps) {
  const t = useT();
  const preferences = me?.preferences;
  return (
    <SettingSection id={id} title={t("settings.mail.title")}>
      <SettingRow icon="people" name={t("settings.mail.request")} hint={t("settings.mail.request.hint")}>
        <Tag tone="off" icon="lock">
          {t("settings.mail.always")}
        </Tag>
      </SettingRow>
      <SettingRow icon="chat" name={t("settings.mail.comments")} hint={t("settings.mail.comments.hint")}>
        {preferences ? (
          <Switch label={t("settings.mail.comments")} isOn={preferences.is_comment_mail_on} onChange={(isOn) => changePreferences({ is_comment_mail_on: isOn })} testId="settings-mail-comments" />
        ) : null}
      </SettingRow>
      <SettingRow icon="clock" name={t("settings.mail.due")} hint={t("settings.mail.due.hint")}>
        {preferences ? <Switch label={t("settings.mail.due")} isOn={preferences.is_due_mail_on} onChange={(isOn) => changePreferences({ is_due_mail_on: isOn })} testId="settings-mail-due" /> : null}
      </SettingRow>
    </SettingSection>
  );
}
