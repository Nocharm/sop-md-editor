// 움직임의 공용 부품(설계 §15 S37) — 여백 막대(어디로 왔나 · 처리됐나) · 언어를 바꾸는 동안 붙어 있는 막대 · 닫히는 창의 잔상. 순수 DOM 함수이고 꼴은 app/motion.css에 있다.
// 막대는 글을 덮지 않고 왼쪽 여백에만 선다 — 미리보기는 PDF의 모양이라 글의 꼴을 바꾸지 않는다. 원문(CodeMirror)의 막대는 cm-arrival.ts.

export const MOTION = { fast: 120, base: 200, slow: 380, hold: 900, fade: 420 } as const; // ms — tokens.css의 --dur-*와 같다(motion.test.ts)

export type BarTone = "accent" | "done";

const MARGIN = 10; // px — 미리보기 글 왼쪽 끝에서 막대까지. 칸의 여백(20px) 안이어야 잘리지 않는다
const LEAVE_MS = 80; // 닫히는 창의 잔상 — 열릴 때보다 짧게

export function isCalm(): boolean {
  return typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches; // jsdom에는 없다
}

function createBar(tone: BarTone): HTMLElement {
  const bar = document.createElement("span");
  bar.className = "margin-bar";
  bar.dataset.tone = tone;
  bar.setAttribute("aria-hidden", "true");
  bar.addEventListener("animationend", ({ animationName }) => {
    if (animationName.startsWith("bar-fade")) bar.remove();
  });
  return bar;
}

/** 그 블록 · 줄 · 카드의 왼쪽에 막대를 긋는다. 잠시 뒤 스스로 사라진다. 미리보기 글이면 글의 왼쪽 여백에, 아니면 제 왼쪽 끝에 — 제 상자는 relative여야 한다 */
export function drawBar(target: Element, tone: BarTone = "accent"): void {
  const box = target.getBoundingClientRect();
  if (box.height === 0) return; // 숨은 칸
  const doc = target.closest(".md-doc");
  const host = doc ?? target;
  host.querySelector(":scope > .margin-bar")?.remove();
  // 온 곳의 표시는 화면에 하나 — 이어서 찾아갈 때 앞의 것이 남아 있으면 어느 쪽인지 헷갈린다
  if (tone === "accent") for (const earlier of document.querySelectorAll('.margin-bar[data-tone="accent"]:not([data-stay], [data-held])')) earlier.remove();
  const bar = createBar(tone);
  bar.style.height = `${box.height}px`;
  bar.style.top = "0";
  if (!doc && target.clientLeft > 3) bar.style.width = `${target.clientLeft}px`; // 제 띠가 있는 줄(나란히 보기)이면 그 띠를 덮는다
  bar.style.left = "0";
  host.append(bar);
  const origin = bar.getBoundingClientRect(); // 기준 상자의 자리는 놓아 보고 안다 — 테두리 · 굴림을 따로 셈하지 않는다
  bar.style.top = `${box.top - origin.top}px`;
  bar.style.left = `${(doc ? doc.getBoundingClientRect().left - MARGIN : box.left) - origin.left}px`;
}

let heldBar: HTMLElement | null = null; // 화면에 하나 — 언어를 바꾸면 편집기가 내려가므로 화면 밖(body)에 둔다

/** 언어를 바꾸는 동안 보던 줄의 자리에 막대를 붙여 둔다 — 새 원문이 같은 높이에 서면 releaseBar가 놓는다 */
export function holdBar({ left, top, height }: Pick<DOMRect, "left" | "top" | "height">): void {
  heldBar?.remove();
  heldBar = createBar("accent");
  heldBar.dataset.held = "true";
  Object.assign(heldBar.style, { left: `${left}px`, top: `${top}px`, height: `${height}px` });
  document.body.append(heldBar);
}

export function releaseBar(): void {
  if (heldBar) heldBar.dataset.held = "leaving";
  heldBar = null;
}

/** 화면이 내려가거나(ref의 정리) 새 원문을 읽지 못했을 때 — 놓을 편집기가 오지 않으니 여기서 놓는다 */
export function releaseBarOnLeave(element: Element | null): (() => void) | undefined {
  return element ? releaseBar : undefined;
}

export function releaseBarOnShow(element: Element | null): void {
  if (element) releaseBar();
}

/** 보이던 모습 그대로의 사본 — 누름 · 포커스 · 읽어 주기 · 시험에는 없는 것이라 testid와 id를 뗀다. 담는 상자는 부르는 쪽이 꾸미고 거둔다 */
export function copyLook(element: HTMLElement, { left, top, width, height }: DOMRect): { sheet: HTMLElement; copy: HTMLElement } {
  const sheet = document.createElement("div");
  const copy = element.cloneNode(true) as HTMLElement;
  for (const node of [copy, ...copy.querySelectorAll<HTMLElement>("[data-testid], [id]")]) {
    node.removeAttribute("data-testid");
    node.removeAttribute("id");
  }
  for (const bar of copy.querySelectorAll(".margin-bar")) bar.remove(); // 사본에서 다시 그어진다
  Object.assign(copy.style, { position: "fixed", inset: "auto", left: `${left}px`, top: `${top}px`, width: `${width}px`, height: `${height}px`, maxWidth: "none", margin: "0" });
  sheet.inert = true;
  sheet.setAttribute("aria-hidden", "true");
  sheet.append(copy);
  return { sheet, copy };
}

/** 거둬지는 창 · 메뉴의 잔상을 잠깐 남긴다 — React는 곧바로 DOM에서 빼므로 베낀 것이 대신 옅어진다. 누름 · 포커스 · 시험에는 없는 것이다 */
export function leaveGhost(element: HTMLElement, { hasBackdrop = false }: { hasBackdrop?: boolean } = {}): void {
  if (typeof element.animate !== "function" || isCalm()) return; // jsdom에는 없다
  const box = element.getBoundingClientRect();
  if (box.width === 0) return;
  const { sheet: ghost, copy } = copyLook(element, box);
  copy.classList.remove("enter-pop");
  ghost.className = `pointer-events-none fixed inset-0 z-50 ${hasBackdrop ? "bg-scrim/45" : ""}`;
  document.body.append(ghost);
  ghost.animate([{ opacity: 1 }, { opacity: 0 }], { duration: LEAVE_MS, fill: "forwards" }).finished.then(
    () => ghost.remove(),
    () => ghost.remove(),
  );
}
