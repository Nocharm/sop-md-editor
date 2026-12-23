// 로그인한 사람과 그 사람의 설정을 읽는 훅 — 페이지에 하나인 저장소(me-store.ts)를 함께 본다. 몇 곳에서 불러도 요청은 한 번이다.
"use client";

import { useCallback, useSyncExternalStore } from "react";

import { NOT_ASKED, readMe, subscribeMe, type MeView } from "./me-store";
import { useLoginId } from "./signed-in-user";

export type { Me } from "./api-me";

export function useMe(): MeView {
  const loginId = useLoginId();
  const subscribe = useCallback((listener: () => void) => subscribeMe(loginId, listener), [loginId]);
  return useSyncExternalStore(subscribe, () => readMe(loginId), () => NOT_ASKED);
}
