// 튜토리얼을 시작하거나 이어 하기 — 첫 화면의 카드와 물음표 메뉴가 함께 쓴다. 시작은 늘 새 연습 문서이고, 이어 하기는 하던 장면의 화면으로 간다.
"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import type { TutorialPlace } from "./api-me";
import { startPractice, type PracticeRole } from "./api-practice";
import { useLang } from "./i18n";
import { changePreferences } from "./me-store";
import { buildStepHref, listScenes } from "./tutorial-scenes";

export interface TutorialStart {
  busyRole: PracticeRole | null;
  error: unknown;
  start: (role: PracticeRole) => Promise<boolean>; // 됐으면 참 — 안 된 까닭은 error에
  resume: (place: TutorialPlace) => void;
}

export function useTutorialStart(): TutorialStart {
  const router = useRouter();
  const [lang] = useLang();
  const [busyRole, setBusyRole] = useState<PracticeRole | null>(null);
  const [error, setError] = useState<unknown>(null);

  function open(place: TutorialPlace) {
    const step = listScenes(place.role).at(place.scene - 1)?.steps.at(0);
    if (step) router.push(buildStepHref(step, place));
  }

  return {
    busyRole,
    error,
    start: async (role) => {
      setBusyRole(role);
      setError(null);
      try {
        const place = { role, lang, ...(await startPractice(role, lang)), scene: 1, is_paused: false };
        changePreferences({ is_tutorial_card_on: false, tutorial: place });
        open(place);
        return true;
      } catch (caught) {
        setError(caught);
        return false;
      } finally {
        setBusyRole(null);
      }
    },
    resume: (place) => {
      const again = { ...place, is_paused: false };
      changePreferences({ tutorial: again });
      open(again);
    },
  };
}
