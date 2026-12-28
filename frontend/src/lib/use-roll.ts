// 누른 곳까지 짧게 굴리기(설계 §15 S37) — 멀면 가까운 곳까지 바로 간 뒤 마지막 한 화면만 굴린다. 위아래 어느 쪽으로 갔는지는 보이고 걸리는 때는 늘 같다.
// 훅은 아니지만 그리기 틀(rAF)을 쓰므로 이 이름의 파일에 둔다(ESLint).
import { isCalm } from "./motion";

export const ROLL_MS = 300;
const NEAR = 0.9; // 굴릴 거리의 한도 — 칸 높이의 몇 배

let stopCurrent: (() => void) | null = null; // 굴림은 한 번에 하나 — 새로 누르면 앞의 것은 그친다

/** jump가 칸을 그 자리로 옮긴다(재는 일은 부르는 쪽의 것). 그 자리까지 굴러가 보이고 onArrive(true), 그 사이 사람이 굴렸으면 그 자리에서 onArrive(false) */
export function rollInto(scroller: Element, jump: () => void, onArrive: (isWhole: boolean) => void): void {
  stopCurrent?.();
  const start = scroller.scrollTop;
  jump();
  const end = scroller.scrollTop;
  const far = scroller.clientHeight * NEAR;
  if (Math.abs(end - start) < 2 || far === 0 || isCalm()) {
    onArrive(true);
    return;
  }
  const from = end - Math.sign(end - start) * Math.min(Math.abs(end - start), far);
  scroller.scrollTop = from;
  const controller = new AbortController();
  const { signal } = controller;
  let startedAt: number | null = null;
  let frame = 0;
  function stop() {
    cancelAnimationFrame(frame);
    controller.abort();
    if (stopCurrent === stop) stopCurrent = null;
  }
  function step(now: number) {
    startedAt ??= now;
    const share = Math.min((now - startedAt) / ROLL_MS, 1);
    scroller.scrollTop = from + (end - from) * (1 - (1 - share) ** 3);
    if (share < 1) {
      frame = requestAnimationFrame(step);
      return;
    }
    stop();
    onArrive(true);
  }
  const options = { capture: true, passive: true, signal };
  // 사람이 굴리면 그 자리에서 놓는다
  for (const type of ["wheel", "touchmove"]) {
    window.addEventListener(
      type,
      () => {
        stop();
        onArrive(false);
      },
      options,
    );
  }
  // 다른 것을 누르거나 치면 기다리게 하지 않고 바로 선다 — 도중에 그치면 갈 곳이 화면 밖에 남는다
  function land() {
    stop();
    scroller.scrollTop = end;
    onArrive(true);
  }
  window.addEventListener("keydown", land, options);
  // 누르는 동안은 멈춰 있다가 뗀 뒤에 선다 — 누른 채로 옮기면 단추가 포인터 밑에서 빠져나가 누름이 사라진다
  window.addEventListener(
    "pointerdown",
    () => {
      cancelAnimationFrame(frame);
      const held = scroller.scrollTop;
      const release = () => {
        cancelAnimationFrame(frame);
        // click은 pointerup 바로 뒤에 온다. 그 누름이 새로 굴리면 앞의 것은 그치고, 그 사이 스스로 옮겨 갔으면(굴림 막대) 그대로 둔다
        frame = requestAnimationFrame(() => {
          if (Math.abs(scroller.scrollTop - held) < 2) land();
          else {
            stop();
            onArrive(false);
          }
        });
      };
      for (const type of ["pointerup", "pointercancel"]) window.addEventListener(type, release, options);
    },
    options,
  );
  stopCurrent = stop;
  frame = requestAnimationFrame(step);
}
