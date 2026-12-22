// Alt+L — 두 언어 사이 오가기(D26). 창 keydown을 캡처로 듣는다 — 원문 칸(CodeMirror)보다 먼저 받아 글자가 들어가지 않게. 창 듣기는 공용 훅에만(ESLint).
import { useEffect, useEffectEvent } from "react";

import { isLangShortcut } from "./lang-switch-model";

/** 열린 창(모달)이 있으면 Alt+L을 그대로 둔다 — 창 밖은 inert이고, 옮기면 창에 쓰던 것(표 격자 · 사유)을 잃는다. 앱의 창은 모두 showModal이라 open이 곧 모달 */
function isModalOpen(): boolean {
  return document.querySelector("dialog[open]") !== null;
}

/** onToggle이 null이면 듣지 않는다(한 언어 판 — 글쇠도 그대로 둔다). 처리기는 늘 최신 것을 부른다 — 바뀔 때마다 다시 걸지 않게 */
export function useLangShortcut(onToggle: (() => void) | null): void {
  const isEnabled = onToggle !== null;
  const handleToggle = useEffectEvent(() => onToggle?.());

  useEffect(() => {
    if (!isEnabled) return;
    function handleKeyDown(event: KeyboardEvent) {
      if (!isLangShortcut(event) || isModalOpen()) return;
      event.preventDefault(); // macOS Option+L은 ¬를 친다 — 막힌 keydown은 글자를 넣지 않고, CodeMirror도 막힌 사건은 건너뛴다
      if (!event.repeat) handleToggle(); // 누른 채 두면 한 번만
    }
    window.addEventListener("keydown", handleKeyDown, { capture: true });
    return () => window.removeEventListener("keydown", handleKeyDown, { capture: true });
  }, [isEnabled]);
}
