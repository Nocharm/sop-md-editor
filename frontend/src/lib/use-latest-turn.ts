// 답을 기다렸다 화면을 옮기는 일의 차례 — 그사이 다른 것을 시작했거나 화면을 떠났으면 늦은 답은 쓰지 않는다. 듣기 · effect는 여기에만 둔다.
"use client";

import { useEffect, useRef } from "react";

/** 부르면 차례를 하나 받고, 받은 함수가 참인 동안만 아직 그 차례다. 고리를 누른 때부터 떠나는 중이다 — Next는 새 화면이 준비될 때까지 이 화면을 내리지 않는다 */
export function useLatestTurn(): () => () => boolean {
  const turn = useRef(0);
  useEffect(() => {
    function handleClick(event: MouseEvent) {
      if (event.target instanceof Element && event.target.closest("a[href]")) turn.current += 1;
    }
    window.addEventListener("click", handleClick, { capture: true });
    return () => {
      window.removeEventListener("click", handleClick, { capture: true });
      turn.current += 1;
    };
  }, []);
  return () => {
    turn.current += 1;
    const mine = turn.current;
    return () => turn.current === mine;
  };
}
