// 다시 읽어도 지난 자료를 지우지 않는 API 읽기 훅 — 검토 화면은 탭으로 돌아올 때마다 다시 읽는데, 그때 끊겨도 읽던 의견 · 문서와 쓰던 글이 남아야 한다. effect는 여기에만 둔다.
// 한 번 읽고 마는 화면은 use-api-resource를 쓴다(실패하면 자료를 비운다).
"use client";

import { useEffect, useEffectEvent, useRef, useState } from "react";

import { isAnswerLost } from "./review-errors";
import { useIntervalWhile } from "./use-interval";

export const REREAD_RETRY_MS = 10000; // 다시 읽기가 닿지 못한 뒤의 간격 — 줄이면 서버가 멈췄을 때 요청이 쌓인다

interface KeptState<T> {
  key: string;
  round: number; // 몇 번째 읽기의 답인가 — 지금 읽는 중인지 가른다
  data: T | null;
  error: unknown;
}

export interface KeptResource<T> {
  data: T | null; // 마지막으로 받은 것 — 다시 읽기가 실패해도 둔다
  error: unknown; // 마지막 읽기의 실패, 다음에 읽히면 null
  isLoading: boolean; // 자료도 오류도 아직 없다
  isFetching: boolean;
  reload: () => void;
  /** 서버 답 한 조각을 얹고 다시 읽는다 — 그 전에 나간 읽기의 답은 얹은 것보다 낡아 버린다 */
  update: (change: (data: T) => T) => void;
}

/** key가 바뀌면 새로 읽는다. 다른 key의 자료는 보이지 않는다 */
export function useKeptResource<T>(key: string, load: () => Promise<T>): KeptResource<T> {
  const [state, setState] = useState<KeptState<T> | null>(null);
  const [round, setRound] = useState(0);
  const generation = useRef(0); // 얹은 횟수 — 얹기 전에 나간 읽기의 늦은 답을 가른다
  const run = useEffectEvent(load); // load는 매 렌더 새 함수라 deps에 넣지 않는다 — key가 읽을 것을 정한다

  useEffect(() => {
    let isCurrent = true; // 떠났거나 다시 읽는 중이면 이 답은 버린다
    const started = generation.current;
    run().then(
      (data) => {
        if (isCurrent && started === generation.current) setState({ key, round, data, error: null });
      },
      (error: unknown) => {
        if (isCurrent && started === generation.current) setState((previous) => ({ key, round, data: previous?.key === key ? previous.data : null, error }));
      },
    );
    return () => {
      isCurrent = false;
    };
  }, [key, round]);

  const current = state?.key === key ? state : null;
  return {
    data: current?.data ?? null,
    error: current?.error ?? null,
    isLoading: current === null,
    isFetching: current === null || current.round !== round,
    reload: () => setRound((count) => count + 1),
    update(change) {
      generation.current += 1;
      setState((previous) => (previous?.key === key && previous.data !== null ? { ...previous, data: change(previous.data) } : previous));
      setRound((count) => count + 1);
    },
  };
}

/**
 * 지난 자료를 둔 채 다시 읽기가 닿지 못했으면(0 · 5xx) 닿을 때까지 다시 — 화면이 낡은 자료를 지금 것인 양 보인 채 남지 않게.
 * 처음 읽기는 화면을 연 사람에게 맡긴다. withFirst면 그것도 — 열려 있던 화면이 스스로 새로 읽는 것은(얼린 판의 원문) 다시 열 사람이 없다
 */
export function useRereadUntilReached(
  { data, error, isFetching, reload }: Pick<KeptResource<unknown>, "data" | "error" | "isFetching" | "reload">,
  { withFirst = false }: { withFirst?: boolean } = {},
): void {
  useIntervalWhile((withFirst || data !== null) && error !== null && isAnswerLost(error), REREAD_RETRY_MS, () => {
    if (!isFetching) reload(); // 간격보다 느린 답을 버리지 않게 — 새로 읽으면 앞의 답은 쓰지 않는다
  });
}
