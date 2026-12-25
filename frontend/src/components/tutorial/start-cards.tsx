// 첫 화면의 튜토리얼(설계 §15 S36, 사용자가 고른 시안 "나") — 역할마다 그림 하나와 시작. 한 번 시작하거나 닫으면 다시 나오지 않고, 그 뒤로는 왼쪽 아래 물음표에서 시작한다.
"use client";

import { Button } from "@/components/ui/button";
import { IconButton } from "@/components/ui/icon-button";
import { Icon } from "@/components/ui/icons";
import { Tag } from "@/components/ui/tag";
import { describeApiError } from "@/lib/api";
import { useT } from "@/lib/i18n";
import { changePreferences } from "@/lib/me-store";
import { listScenes, TUTORIAL_ROLES } from "@/lib/tutorial-scenes";
import { useMe } from "@/lib/use-me";
import { useTutorialStart } from "@/lib/use-tutorial-start";

import { RolePicture } from "./pictures";

export function StartCards() {
  const t = useT();
  const { me } = useMe();
  const { start, busyRole, error } = useTutorialStart();
  if (!me?.preferences?.is_tutorial_card_on) return null; // 읽는 동안에도 자리를 잡지 않는다
  return (
    <section data-testid="tutorial-start" aria-label={t("tutorial.title")} className="flex flex-col gap-2.5">
      <div className="flex items-center gap-2.5">
        <h2 className="text-lg font-bold tracking-tight">{t("tutorial.title")}</h2>
        <p className="text-[13px] text-ink-2">{t("tutorial.start.note")}</p>
        <IconButton icon="close" tipSide="left" label={t("tutorial.start.close")} data-testid="tutorial-start-close" className="ml-auto" onClick={() => changePreferences({ is_tutorial_card_on: false })} />
      </div>
      <ul className="grid grid-cols-1 gap-3 lg:grid-cols-2">
        {TUTORIAL_ROLES.map((role, index) => (
          <li key={role} className={`grid grid-cols-[13.75rem_minmax(0,1fr)] overflow-hidden rounded-md border bg-surface ${index === 0 ? "border-accent ring-1 ring-accent" : "border-line-2"}`}>
            <div className="flex items-center border-r border-line bg-sunken">
              <RolePicture role={role} />
            </div>
            <div className="flex flex-col items-start px-4 py-3.5">
              <h3 className="flex flex-wrap items-center gap-2 text-[17px] leading-snug font-bold tracking-tight">
                {t(`tutorial.role.${role}`)}
                <Tag tone="accent">{t("tutorial.scenes", { n: listScenes(role).length })}</Tag>
              </h3>
              <p className="mt-1 mb-3 text-sm text-ink-2">{t(`tutorial.role.${role}.about`)}</p>
              <Button variant={index === 0 ? "primary" : "secondary"} data-testid={`tutorial-start-${role}`} disabled={busyRole !== null} aria-busy={busyRole === role} className="mt-auto" onClick={() => void start(role)}>
                {t("tutorial.start")}
                <Icon name="chevron-right" className="size-3.5" />
              </Button>
            </div>
          </li>
        ))}
      </ul>
      {error ? (
        <p role="alert" data-testid="tutorial-start-error" className="text-sm text-danger">
          {t("tutorial.start-failed", { reason: describeApiError(error, t) })}
        </p>
      ) : null}
    </section>
  );
}
