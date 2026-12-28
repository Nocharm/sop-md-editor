// API 한 번 읽기 공용 훅 — 불러오는 중 · 오류 · 다시 읽기. effect는 여기에만 둔다.
"use client";

import { useEffect, useEffectEvent, useState } from "react";

import { keepAnswer, readKeptAnswer, takeTurn } from "./kept-answers";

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

export interface ApiResourceOptions {
  keepFor?: string; // 로그인 아이디 — 답을 이 창에 두어, 돌아왔을 때 그 답으로 먼저 서고 뒤에서 다시 읽는다. 다시 읽지 못해도 앞의 답은 남는다
}

/** key가 바뀌면 다시 읽는다. 다른 key의 낡은 답은 읽는 중으로 본다 */
export function useApiResource<T>(key: string, load: () => Promise<T>, { keepFor }: ApiResourceOptions = {}): ApiResource<T> {
  const [state, setState] = useState<ResourceState<T> | null>(() => {
    const kept = keepFor === undefined ? null : readKeptAnswer<T>(keepFor, key);
    return kept === null ? null : { key, data: kept, error: null };
  });
  const [reloadCount, setReloadCount] = useState(0);
  const run = useEffectEvent(load); // load는 매 렌더 새 함수라 deps에 넣지 않는다 — key가 읽을 것을 정한다

  useEffect(() => {
    let isCurrent = true; // 늦게 온 답이 새 요청의 결과를 덮지 않게
    const turn = takeTurn();
    run().then(
      (data) => {
        if (keepFor !== undefined) keepAnswer(keepFor, key, data, turn);
        if (isCurrent) setState({ key, data, error: null });
      },
      (error: unknown) => {
        if (isCurrent) setState((previous) => ({ key, data: keepFor !== undefined && previous?.key === key ? previous.data : null, error }));
      },
    );
    return () => {
      isCurrent = false;
    };
  }, [key, reloadCount, keepFor]);

  const current = state?.key === key ? state : null;
  return {
    data: current?.data ?? null,
    error: current?.error ?? null,
    isLoading: current === null,
    reload: () => setReloadCount((count) => count + 1),
  };
}
