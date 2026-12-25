// 물음표 메뉴의 내용 — 보던 화면의 매뉴얼 절과 튜토리얼. 하다 만 연습은 그 장면부터 잇고, 처음부터 다시 할 수도 있다. 연습 문서는 하나라 다른 연습을 시작하면 하던 것은 처음부터가 된다.
"use client";

import Link from "next/link";

import { IconButton } from "@/components/ui/icon-button";
import { Icon } from "@/components/ui/icons";
import { describeApiError } from "@/lib/api";
import type { PracticeRole } from "@/lib/api-practice";
import { useT } from "@/lib/i18n";
import { listScenes, TUTORIAL_ROLES } from "@/lib/tutorial-scenes";
import { useMe } from "@/lib/use-me";
import { useTutorialStart } from "@/lib/use-tutorial-start";

const ITEM_CLASS = "flex min-w-0 flex-1 items-center gap-2.5 rounded-md px-2.5 py-2 text-left hover:bg-hover disabled:opacity-50";
const ROLE_ICONS = { author: "edit", reviewer: "chat" } as const satisfies Record<PracticeRole, string>;

interface HelpMenuProps {
  manualHref: string;
  isManualPath: boolean;
  isNewTab: boolean; // 하던 화면을 두고 곁에 연다
  onClose: () => void;
}

export function HelpMenu({ manualHref, isManualPath, isNewTab, onClose }: HelpMenuProps) {
  const t = useT();
  const { me } = useMe();
  const { start, resume, busyRole, error } = useTutorialStart();
  const place = me?.preferences?.tutorial ?? null;

  // 시작은 서버를 기다린다 — 되고 나서 닫아야 안 된 까닭이 보인다
  async function handleStart(role: PracticeRole) {
    if (await start(role)) onClose();
  }

  return (
    <div className="flex flex-col gap-1">
      <Link href={manualHref} target={isNewTab ? "_blank" : undefined} data-testid="rail-manual" aria-current={isManualPath ? "page" : undefined} onClick={onClose} className={ITEM_CLASS}>
        <Icon name="document" className="text-ink-2" />
        <span className="font-semibold">{t("rail.manual")}</span>
        <span className="ml-auto text-xs text-ink-3">{isManualPath ? null : t("rail.manual.here")}</span>
      </Link>
      <span aria-hidden="true" className="h-px bg-line" />
      {TUTORIAL_ROLES.map((role) => {
        const mine = place?.role === role ? place : null;
        const total = listScenes(role).length;
        return (
          <span key={role} className="flex items-center">
            <button
              type="button"
              data-testid={`rail-tutorial-${role}`}
              disabled={busyRole !== null}
              aria-busy={busyRole === role}
              title={place && !mine ? t("tutorial.resets", { role: t(`tutorial.role.${place.role}`) }) : undefined}
              onClick={() => {
                if (!mine) {
                  void handleStart(role);
                  return;
                }
                resume(mine);
                onClose();
              }}
              className={ITEM_CLASS}
            >
              <Icon name={ROLE_ICONS[role]} className="text-ink-2" />
              <span className="font-semibold">{t(`tutorial.role.${role}`)}</span>
              <span className="ml-auto text-xs text-ink-3 tabular-nums">{mine ? t("tutorial.resume", { scene: mine.scene, total }) : t("tutorial.scenes", { n: total })}</span>
            </button>
            {mine ? <IconButton icon="refresh" tipSide="left" label={t("tutorial.restart")} data-testid={`rail-tutorial-restart-${role}`} disabled={busyRole !== null} onClick={() => void handleStart(role)} /> : null}
          </span>
        );
      })}
      {error ? (
        <p role="alert" data-testid="rail-tutorial-error" className="px-2.5 py-1 text-xs text-danger">
          {t("tutorial.start-failed", { reason: describeApiError(error, t) })}
        </p>
      ) : null}
    </div>
  );
}
