// 이 화면이 뜨기 전에 보낸 것의 답 — 보내는 사이 화면이나 언어를 옮겼다 곧바로 돌아오면, 답을 받는 함수는 내려간 앞 화면의 것이고 새 화면의 목록은 그 답보다 먼저 읽혔다. effect는 여기에만 둔다.
"use client";

import { useEffect, useEffectEvent, useRef } from "react";

/** key의 화면을 열 때 이미 보내는 중(isSending)이었으면 풀릴 때 한 번. 이 화면에서 보낸 것에는 부르지 않는다 — 보낸 곳이 답을 얹고 다시 읽는다 */
export function useOnEarlierAnswer(key: string, isSending: boolean, onAnswer: () => void): void {
  const handleAnswer = useEffectEvent(onAnswer);
  const opened = useRef<{ key: string; isWaiting: boolean } | null>(null);
  useEffect(() => {
    if (opened.current?.key !== key) opened.current = { key, isWaiting: isSending };
    if (isSending || !opened.current.isWaiting) return;
    opened.current.isWaiting = false;
    handleAnswer();
  }, [key, isSending]);
}
