// 값이 잠시 그대로일 때만 따라가는 훅 — 글을 치는 동안 글자마다 서버에 묻지 않게.
"use client";

import { useEffect, useState } from "react";

export function useSettledValue<T>(value: T, waitMs: number): T {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), waitMs);
    return () => clearTimeout(timer);
  }, [value, waitMs]);
  return settled;
}
