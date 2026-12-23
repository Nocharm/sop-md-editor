// 이 탭에만 있는 글이 있을 때 창을 닫거나 새로 고치면 브라우저가 묻게 한다. 윈도우 앱은 will-prevent-unload로 같은 물음을 띄운다. 듣기는 여기에만 둔다(편집기에 친 글은 use-autosave가 스스로 묻는다).
"use client";

import { useEffect, useSyncExternalStore } from "react";

import { hasImportDraft, subscribeImportDrafts } from "./import-draft";
import { hasKeptFlow, subscribeKeptFlows } from "./kept-flow";
import { hasKeptText, subscribeKeptText } from "./kept-text";
import { hasUnsentWork, subscribeUnsentWork } from "./unsent-work";

export function useLeaveWarning(hasUnsent: boolean): void {
  useEffect(() => {
    if (!hasUnsent) return; // 없을 때는 듣지도 않는다 — beforeunload를 듣는 페이지는 뒤로 가기 캐시에 들지 못한다
    function handleBeforeUnload(event: BeforeUnloadEvent) {
      event.preventDefault();
    }
    window.addEventListener("beforeunload", handleBeforeUnload);
    return () => window.removeEventListener("beforeunload", handleBeforeUnload);
  }, [hasUnsent]);
}

function subscribeTabText(listener: () => void): () => void {
  const stops = [subscribeKeptText(listener), subscribeKeptFlows(listener), subscribeUnsentWork(listener), subscribeImportDrafts(listener)];
  return () => stops.forEach((stop) => stop());
}

/** loginId가 쓰다 만 의견 · 저장하지 못해 남긴 원문 · 그리던 흐름도 · 만들지 않은 가져오기가 이 탭에 있는가 — 창을 닫으면 사라진다 */
export function useHasTabText(loginId: string | null): boolean {
  return useSyncExternalStore(
    subscribeTabText,
    () => loginId !== null && (hasUnsentWork(loginId) || hasKeptText(loginId) || hasKeptFlow(loginId) || hasImportDraft(loginId)),
    () => false,
  );
}

/**
 * 그런 글이 있는 동안 — 그 글을 쓰던 화면이 아니라 어느 화면에서 닫아도 묻게, 늘 떠 있는 인증 층이 건다.
 * null(로그인 화면)이면 묻지 않는다 — 누구의 것인지 모르고, Keycloak에 다녀오는 길은 탭의 글을 지우지 않는다
 */
export function useTabTextWarning(loginId: string | null): void {
  useLeaveWarning(useHasTabText(loginId));
}
