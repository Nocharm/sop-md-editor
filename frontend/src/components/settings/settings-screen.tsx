// 설정 화면(/settings, 설계 §15 S30) — 왼쪽은 절의 차례, 가운데는 고르는 줄들, 오른쪽은 고른 대로 보이는 그림 · 내 정보 · 윈도우 앱. 저장 단추는 없다: 바꾸면 바로 저장되고 머리의 칩이 그것을 말한다. 창이 좁으면 한 줄로 선다.
"use client";

import { PageHeader } from "@/components/page-header";
import { buttonClass } from "@/components/ui/button";
import { Icon, type IconName } from "@/components/ui/icons";
import { Tag, type TagTone } from "@/components/ui/tag";
import { ApiError, describeApiError } from "@/lib/api";
import { findInstallerHref } from "@/lib/desktop-installer";
import { useT } from "@/lib/i18n";
import type { SaveState } from "@/lib/me-store";
import { useApiResource } from "@/lib/use-api-resource";
import { useCurrentSection } from "@/lib/use-current-section";
import { useMe } from "@/lib/use-me";
import { useSettledValue } from "@/lib/use-settled-value";

import { LookPicture } from "./look-picture";
import { MyInfo } from "./my-info";
import { SettingRow, SettingSection } from "./setting-card";
import { MailSection, NewDocSection, ScreenSection, WritingSection } from "./setting-sections";

const NAV: readonly { name: string; icon: IconName }[] = [
  { name: "screen", icon: "eye" },
  { name: "writing", icon: "edit" },
  { name: "new-doc", icon: "document" },
  { name: "mail", icon: "mail" },
  { name: "me", icon: "person" },
];
const toId = (name: string) => `settings-${name}`;
const NAV_IDS = NAV.map(({ name }) => toId(name));

const SAVE_LOOKS: Record<SaveState, { tone: TagTone; icon: IconName }> = {
  saved: { tone: "ok", icon: "check" },
  saving: { tone: "off", icon: "refresh" },
  failed: { tone: "bad", icon: "warning" },
};
const SAVE_QUIET_MS = 250; // 이보다 빨리 끝난 저장은 알리지 않는다 — 누를 때마다 칩이 깜빡이지 않게

interface SaveChipProps {
  state: SaveState;
  error: unknown;
}

function SaveChip({ state, error }: SaveChipProps) {
  const t = useT();
  const shown = useSettledValue(state, SAVE_QUIET_MS);
  const isUpToPerson = error instanceof ApiError && (error.status === 401 || error.status === 422); // 다시 로그인하거나 다른 것을 골라야 한다 — 그 밖은 다음에 바꿀 때 함께 간다
  return (
    <div role="status" className="flex flex-wrap items-center justify-end gap-x-2.5 gap-y-1">
      {shown === "failed" ? (
        <span data-testid="settings-save-reason" className="text-xs text-danger">
          {isUpToPerson ? describeApiError(error, t) : t("settings.save.again")}
        </span>
      ) : null}
      <Tag testId="settings-save" data-state={shown} {...SAVE_LOOKS[shown]}>
        {t(`settings.save.${shown}`)}
      </Tag>
    </div>
  );
}

function SettingsNav() {
  const t = useT();
  const [current, markCurrent] = useCurrentSection(NAV_IDS);
  return (
    <nav aria-label={t("settings.sections")} className="flex flex-wrap gap-0.5 lg:sticky lg:top-6 lg:flex-col">
      {NAV.map(({ name, icon }) => {
        const isCurrent = current === toId(name);
        return (
          <a
            key={name}
            href={`#${toId(name)}`}
            data-testid={`settings-nav-${name}`}
            aria-current={isCurrent ? "location" : undefined}
            onClick={() => markCurrent(toId(name))}
            className={`flex h-9 items-center gap-2.25 rounded-md px-2.75 text-sm ${isCurrent ? "bg-accent-soft font-semibold text-accent-soft-ink" : "text-ink-2 hover:bg-hover"}`}
          >
            <Icon name={icon} />
            {t(`settings.nav.${name}`)}
          </a>
        );
      })}
    </nav>
  );
}

/** 설치 파일이 정말 이 서버에 있을 때만 — 없거나 이미 그 앱 안이면 아무것도 보이지 않는다 */
function DesktopApp() {
  const t = useT();
  const { data: href } = useApiResource("desktop-installer", findInstallerHref);
  if (!href) return null;
  return (
    <SettingSection id="settings-app" title={t("settings.app")}>
      <SettingRow icon="download" name={t("settings.app.name")} hint={t("settings.app.hint")}>
        <a href={href} download data-testid="settings-app-download" className={buttonClass("secondary", "sm")}>
          {t("settings.app.download")}
        </a>
      </SettingRow>
    </SettingSection>
  );
}

export function SettingsScreen() {
  const t = useT();
  const { me, error, saveState, saveError } = useMe();
  return (
    <section className="mx-auto flex max-w-7xl flex-col gap-4.5">
      <PageHeader testId="settings-header" title={t("settings.title")} actions={<SaveChip state={saveState} error={saveError} />} />
      {!me && error ? (
        <p data-testid="settings-error" role="alert" className="text-sm text-danger">
          {describeApiError(error, t)}
        </p>
      ) : null}
      <div className="grid items-start gap-6.5 lg:grid-cols-[9.5rem_minmax(0,1.5fr)_minmax(18rem,1fr)] xl:grid-cols-[10.75rem_minmax(0,1fr)_25rem]">
        <SettingsNav />
        <div className="flex min-w-0 flex-col gap-5">
          <ScreenSection id={toId("screen")} />
          <WritingSection id={toId("writing")} />
          <NewDocSection id={toId("new-doc")} me={me} />
          <MailSection id={toId("mail")} me={me} />
        </div>
        <div className="flex min-w-0 flex-col gap-5 lg:sticky lg:top-6">
          <SettingSection id="settings-look" title={t("settings.look")}>
            <LookPicture />
          </SettingSection>
          <SettingSection id={toId("me")} title={t("settings.nav.me")}>
            {me ? <MyInfo me={me} /> : <p className="px-4.5 py-4 text-sm text-ink-3">{t(error ? "rail.me.error" : "common.loading")}</p>}
          </SettingSection>
          <DesktopApp />
        </div>
      </div>
    </section>
  );
}
