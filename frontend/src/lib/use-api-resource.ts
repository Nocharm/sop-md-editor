// API 한 번 읽기 공용 훅 — 불러오는 중 · 오류 · 다시 읽기. effect는 여기에만 둔다.
"use client";

import { useEffect, useEffectEvent, useState } from "react";

interface ResourceState<T> {
  key: string;
  data: T | null;
  error: unknown;
}

export interface ApiResource<T> {
  data: T | null;
  error: unknown;
  isLoading: boolean;
  reload: () => void;
}

/** key가 바뀌면 다시 읽는다. 다른 key의 낡은 답은 읽는 중으로 본다 */
export function useApiResource<T>(key: string, load: () => Promise<T>): ApiResource<T> {
  const [state, setState] = useState<ResourceState<T> | null>(null);
  const [reloadCount, setReloadCount] = useState(0);
  const run = useEffectEvent(load); // load는 매 렌더 새 함수라 deps에 넣지 않는다 — key가 읽을 것을 정한다

  useEffect(() => {
    let isCurrent = true; // 늦게 온 답이 새 요청의 결과를 덮지 않게
    run().then(
      (data) => {
        if (isCurrent) setState({ key, data, error: null });
      },
      (error: unknown) => {
        if (isCurrent) setState({ key, data: null, error });
      },
    );
    return () => {
      isCurrent = false;
    };
  }, [key, reloadCount]);

  const current = state?.key === key ? state : null;
  return {
    data: current?.data ?? null,
    error: current?.error ?? null,
    isLoading: current === null,
    reload: () => setReloadCount((count) => count + 1),
  };
}
