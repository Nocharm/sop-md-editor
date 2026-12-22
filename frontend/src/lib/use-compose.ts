// 새 의견 쓰기를 쓰기 칸보다 오래 드는 훅 — 묶음(언어)마다 초안 · 보내는 중 · 안 된 까닭. 다른 언어를 보고 오거나 편집기가 새로 떠도 쓰던 글과 보내는 중인 것이 그대로다(다시 눌러 두 번 보내지 않게).
// 칸 자체가 내려가는 화면(편집 화면)은 그 위에서 이 훅을 부르고 칸에 넘긴다 — 카드에서 하던 일(use-card-work)과 같은 꼴.
"use client";

import { useState } from "react";

import type { AnchorInput } from "./api-review";
import { buildDraft, hasTypedDraft, type ComposeDraft } from "./review-model";

interface ComposeState {
  draft: ComposeDraft | null;
  isBusy: boolean; // 보내는 중 — 그동안은 새로 시작하지 못하게 부르는 쪽이 도구를 끈다
  error: unknown; // 실패해도 쓰던 글은 초안에 남는다
}

const NO_COMPOSE: ComposeState = { draft: null, isBusy: false, error: null };

export interface ComposeStore extends ComposeState {
  start: (kind: ComposeDraft["kind"], anchor: AnchorInput | null) => void; // 쓰던 것이 있으면 글을 이어받는다
  change: (value: { body: string; suggestion: string }) => void;
  cancel: () => void;
  /** 초안을 보내고 답을 돌려준다. 안 되면 error에 두고 다시 던진다 */
  post: <T>(send: (draft: ComposeDraft) => Promise<T>) => Promise<T>;
  hasUnsent: boolean; // 다른 묶음의 것까지 — 떠날 때 경고
}

export function useCompose(scope: string): ComposeStore {
  const [states, setStates] = useState<Readonly<Record<string, ComposeState>>>({});
  const current = states[scope] ?? NO_COMPOSE;

  function update(change: (state: ComposeState) => ComposeState) {
    setStates((all) => ({ ...all, [scope]: change(all[scope] ?? NO_COMPOSE) }));
  }

  return {
    ...current,
    start: (kind, anchor) => update((state) => ({ ...state, draft: buildDraft(state.draft, kind, anchor), error: null })),
    change: (value) => update((state) => (state.draft ? { ...state, draft: { ...state.draft, ...value } } : state)),
    cancel: () => update(() => NO_COMPOSE),
    async post(send) {
      const sent = current.draft;
      if (!sent) throw new Error("compose: there is no draft to post");
      update((state) => ({ ...state, isBusy: true, error: null }));
      try {
        const answer = await send(sent);
        // 보낸 초안일 때만 비운다 — 답을 기다리는 사이 새로 시작한 것이면 그 글은 아직 아무 데도 없다
        update((state) => ({ draft: state.draft === sent ? null : state.draft, isBusy: false, error: null }));
        return answer;
      } catch (error) {
        update((state) => ({ ...state, isBusy: false, error }));
        throw error;
      }
    },
    hasUnsent: Object.values(states).some(({ draft }) => draft !== null && hasTypedDraft(draft)),
  };
}
