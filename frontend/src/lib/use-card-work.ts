// 의견 카드에서 하던 일(쓰던 답글 · 고치던 글 · 보내는 중 · 안 된 까닭)을 카드보다 오래 드는 훅 — 다시 읽기 · 거르기 · 언어 바꾸기로 카드가 내려가도 글을 잃거나 두 번 보내지 않게.
// 의견 칸(thread-panel)이 스스로 하나 갖는다. 칸 자체가 내려가는 화면(편집 화면은 언어 · version마다 새로 마운트)은 그 위에서 이 훅을 부르고 칸에 넘긴다.
"use client";

import { useState } from "react";

import { hasUnsentText, NO_WORK, type CardWork } from "./review-model";

type WorkGroup = Readonly<Record<number, CardWork>>;
const NO_WORKS: WorkGroup = {};

export interface CardWorkStore {
  works: WorkGroup; // 의견 id → 하던 일. 없으면 하던 일이 없다
  update: (threadId: number, change: Partial<CardWork>) => void;
  hasUnsent: boolean; // 다른 묶음의 것까지 — 떠날 때 경고
}

/** scope는 한 목록의 이름(언어) — 이 묶음에 있는데 목록에 없는 의견은 지워진 것이다. 다른 언어의 것과 섞이면 그 구별이 안 된다 */
export function useCardWork(scope = ""): CardWorkStore {
  const [groups, setGroups] = useState<Readonly<Record<string, WorkGroup>>>({});
  return {
    works: groups[scope] ?? NO_WORKS,
    update(threadId, change) {
      setGroups((current) => {
        const group = current[scope] ?? NO_WORKS;
        return { ...current, [scope]: { ...group, [threadId]: { ...(group[threadId] ?? NO_WORK), ...change } } };
      });
    },
    hasUnsent: Object.values(groups).some((group) => Object.values(group).some(hasUnsentText)),
  };
}
