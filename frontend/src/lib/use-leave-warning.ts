// 보내지 않은 글이 있을 때 창을 닫거나 새로 고치면 브라우저가 묻게 한다. 윈도우 앱은 will-prevent-unload로 같은 물음을 띄운다. 듣기는 여기에만 둔다.
"use client";

import { useEffect } from "react";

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
