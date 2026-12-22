// 창이 열린 뒤 처음 포커스를 줄 곳 — showModal은 창의 첫 단추(닫기)에 포커스를 두고, autoFocus는 창이 열리기 전에 불려 먹지 않는다. effect는 여기에만 둔다.
"use client";

import { useEffect, useEffectEvent } from "react";

export function useMountFocus(onFocus: () => void): void {
  const focus = useEffectEvent(onFocus);
  useEffect(() => focus(), []);
}
