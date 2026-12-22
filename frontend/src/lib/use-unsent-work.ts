// 보내지 않은 검토 글(unsent-work.ts)을 화면에서 — 새 의견 쓰기(compose)와 카드마다 하던 일(cards). 화면이 내려가도 글과 보내는 중인 것이 그대로다(다시 눌러 두 번 보내지 않게).
"use client";

import { useEffect, useSyncExternalStore } from "react";

import type { DocLang } from "./api-documents";
import type { AnchorInput } from "./api-review";
import { buildDraft, NO_WORK, type CardWork, type ComposeDraft } from "./review-model";
import { useLoginId } from "./signed-in-user";
import {
  buildUnsentKey,
  forgetOthersWork,
  forgetSeenRefusals,
  hasUnsentWork,
  NO_COMPOSE,
  NO_UNSENT_WORK,
  readUnsentWork,
  subscribeUnsentWork,
  updateUnsentWork,
  type ComposeState,
  type UnsentWork,
} from "./unsent-work";

export interface CardWorkStore {
  works: UnsentWork["cards"];
  update: (threadId: number, change: Partial<CardWork>) => void;
}

export interface ComposeStore extends ComposeState {
  start: (kind: ComposeDraft["kind"], anchor: AnchorInput | null) => void; // 쓰던 것이 있으면 글을 이어받는다
  change: (value: { body: string; suggestion: string }) => void;
  cancel: () => void;
  /** 초안을 보내고 답을 돌려준다. 안 되면 error에 두고 다시 던진다 */
  post: <T>(send: (draft: ComposeDraft) => Promise<T>) => Promise<T>;
}

export interface UnsentWorkStore {
  work: UnsentWork; // 이 언어의 것
  cards: CardWorkStore;
  compose: ComposeStore;
  hasUnsent: boolean; // 다른 언어의 것까지 — 창을 닫을 때 묻는다
}

/** 지금 로그인한 사람의 것만. lang이 null이면(판을 아직 못 읽음) 하던 일이 없는 셈이다 */
export function useUnsentWork(revisionId: number, lang: DocLang | null): UnsentWorkStore {
  const loginId = useLoginId();
  const key = lang === null ? null : buildUnsentKey(loginId, revisionId, lang);
  const work = useSyncExternalStore(
    subscribeUnsentWork,
    () => (key === null ? NO_UNSENT_WORK : readUnsentWork(key)),
    () => NO_UNSENT_WORK,
  );
  const hasUnsent = useSyncExternalStore(
    subscribeUnsentWork,
    () => hasUnsentWork(loginId, revisionId),
    () => false,
  );

  function update(change: (current: UnsentWork) => UnsentWork) {
    if (key !== null) updateUnsentWork(key, change);
  }

  function updateCompose(change: (compose: ComposeState) => ComposeState) {
    update((current) => ({ ...current, compose: change(current.compose) }));
  }

  useEffect(() => {
    if (key !== null) forgetSeenRefusals(key);
  }, [key]);

  return {
    work,
    hasUnsent,
    cards: {
      works: work.cards,
      update: (threadId, change) =>
        update((current) => ({ ...current, cards: { ...current.cards, [threadId]: { ...(current.cards[threadId] ?? NO_WORK), ...change } } })),
    },
    compose: {
      ...work.compose,
      start: (kind, anchor) => updateCompose((compose) => ({ ...compose, draft: buildDraft(compose.draft, kind, anchor), error: null })),
      change: (value) => updateCompose((compose) => (compose.draft ? { ...compose, draft: { ...compose.draft, ...value } } : compose)),
      cancel: () => updateCompose(() => NO_COMPOSE),
      async post(send) {
        const sent = work.compose.draft;
        if (!sent) throw new Error("compose: there is no draft to post");
        updateCompose((compose) => ({ ...compose, isBusy: true, error: null }));
        try {
          const answer = await send(sent);
          // 보낸 초안일 때만 비운다 — 답을 기다리는 사이 새로 시작한 것이면 그 글은 아직 아무 데도 없다
          updateCompose((compose) => ({ draft: compose.draft === sent ? null : compose.draft, isBusy: false, error: null }));
          return answer;
        } catch (error) {
          updateCompose((compose) => ({ ...compose, isBusy: false, error }));
          throw error;
        }
      },
    },
  };
}

/** 인증 층이 부른다 — 로그인한 사람을 알 때마다(부팅 · 다시 로그인) 다른 사람이 이 탭에 남긴 글을 지운다. null이면 아직 모른다 */
export function useForgetOthersWork(loginId: string | null): void {
  useEffect(() => {
    if (loginId !== null) forgetOthersWork(loginId);
  }, [loginId]);
}
