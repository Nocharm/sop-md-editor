// 요소가 화면에 보이는지 — 위의 대시보드가 굴러 사라지면 얇은 줄을 내는 데 쓴다. effect는 여기에만 둔다.
"use client";

import { useEffect, useState } from "react";

/** [ref로 줄 함수, 보이는지] — 재기 전과 IntersectionObserver가 없는 곳(시험의 jsdom)에서는 보이는 것으로 친다 */
export function useInView(): [(element: Element | null) => void, boolean] {
  const [element, setElement] = useState<Element | null>(null);
  const [isInView, setIsInView] = useState(true);

  useEffect(() => {
    if (!element || typeof IntersectionObserver === "undefined") return;
    const observer = new IntersectionObserver(([entry]) => setIsInView(entry.isIntersecting));
    observer.observe(element);
    return () => observer.disconnect();
  }, [element]);

  return [setElement, isInView];
}
