// 진행 중인 요청의 AbortController를 화면을 떠나거나(탭을 옮겨 <Activity>가 숨겨도 정리가 돈다) 컨트롤러가 바뀔 때 끊는다 — 떠난 화면이 느린 모델을 계속 부르지 않게. effect는 여기에만 둔다.
"use client";

import { useEffect } from "react";

export function useAbortOnLeave(controller: AbortController | null): void {
  useEffect(() => () => controller?.abort(), [controller]);
}
