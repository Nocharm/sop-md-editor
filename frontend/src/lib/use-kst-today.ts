// 오늘 날짜(KST, YYYY-MM-DD) — 자정을 넘겨 열어 둔 화면의 "n일 남음" · "오늘 14:20"이 낡지 않게 분마다 · 탭으로 돌아올 때 다시 본다. 날짜가 바뀔 때만 다시 그린다.
"use client";

import { useSyncExternalStore } from "react";

import { toKstDate } from "./review-model";

const CHECK_MS = 60_000; // 자정 뒤 늦어도 이만큼 안에 바뀐다

const listeners = new Set<() => void>(); // 카드마다 쓰므로 타이머는 모두가 하나를 나눈다
let timer: ReturnType<typeof setInterval> | null = null;

function notify(): void {
  for (const listener of listeners) listener();
}

function subscribeToday(listener: () => void): () => void {
  listeners.add(listener);
  if (timer === null) {
    timer = setInterval(notify, CHECK_MS);
    document.addEventListener("visibilitychange", notify); // 숨은 탭의 타이머는 브라우저가 늦춘다
  }
  return () => {
    listeners.delete(listener);
    if (listeners.size > 0 || timer === null) return;
    clearInterval(timer);
    timer = null;
    document.removeEventListener("visibilitychange", notify);
  };
}

function readToday(): string {
  return toKstDate(Date.now());
}

export function useKstToday(): string {
  return useSyncExternalStore(subscribeToday, readToday, readToday);
}
