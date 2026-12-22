// 창 안의 되돌리기 글쇠 — Ctrl/Cmd+Z 되돌리기, Ctrl/Cmd+Shift+Z · Ctrl+Y 다시 하기. 글 칸 안에서 누른 것인지 함께 알려, 그 칸의 되돌리기(브라우저)에 맡길지는 부르는 쪽이 정한다. 듣기는 여기에만 둔다.
// 모달이 열린 동안 쓴다 — 바깥은 inert라 글쇠가 모두 그 창의 것이다. window에서 듣는 까닭: 되돌려서 포커스를 쥔 것이 사라지면 글쇠가 페이지(body)로 가 창 안의 듣기에 닿지 않는다.
"use client";

import { useEffect, useEffectEvent } from "react";

import type { ShortcutKey } from "./autosave-model";

export type HistoryAction = "undo" | "redo";

/** 한글 입력 중에는 key가 자모로 오므로 라틴 글자가 아닐 때만 자판 자리(code)로 본다 — isSaveShortcut과 같게 */
export function readHistoryAction(event: ShortcutKey & Pick<KeyboardEvent, "shiftKey">): HistoryAction | null {
  if (!(event.ctrlKey || event.metaKey) || event.altKey) return null;
  const typed = event.key.toLowerCase();
  const key = /^[a-z]$/.test(typed) ? typed : event.code.replace(/^Key/, "").toLowerCase();
  if (key === "z") return event.shiftKey ? "redo" : "undo";
  return key === "y" && event.ctrlKey && !event.shiftKey ? "redo" : null; // 윈도우의 다시 하기
}

function isTextField(target: EventTarget | null): boolean {
  return target instanceof HTMLTextAreaElement || target instanceof HTMLInputElement;
}

/** onAction이 거짓을 돌려주면 글쇠를 그대로 둔다. 처리기는 늘 최신 것을 부른다 — 바뀔 때마다 다시 걸지 않게 */
export function useUndoKeys(onAction: (action: HistoryAction, isInField: boolean) => boolean): void {
  const handleAction = useEffectEvent(onAction);
  useEffect(() => {
    function handleKeyDown(event: KeyboardEvent) {
      const action = readHistoryAction(event);
      if (action !== null && handleAction(action, isTextField(event.target))) event.preventDefault();
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, []);
}
