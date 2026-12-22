// 저장하지 못해 남긴 원문을 편집 화면 하나에서 — 새것부터 하나씩 보이고, 서버 글과 같으면 지운다(effect는 공용 훅에만). 버리기 · 같은 글 저장도 지운다. 지금 로그인한 사람의 것만.
"use client";

import { useEffect, useSyncExternalStore } from "react";

import type { DocLang } from "./api-documents";
import { buildKeptTextKey, forgetText, keepText, listOfferedTexts, NO_KEPT_TEXTS, readKeptTexts, subscribeKeptText } from "./kept-text";
import { useLoginId } from "./signed-in-user";

export interface KeptText {
  text: string | null; // 서버 글과 다른 남긴 글 가운데 새것, 없으면 null
  olderCount: number; // 그 앞에 남긴 것 — text를 버리면 차례로 보인다
  keep: (source: string) => boolean; // 로그인하러 가기 전에 — 탭에 남기지 못했으면 false(부르는 쪽이 복사하라고 알리고 떠나지 않는다)
  leave: (source: string) => () => void; // 편집기가 닫힌다 — 남기고, 마지막 저장이 되면 부를 것(그 글 지우기)을 돌려준다
  discard: () => void;
  handleSaved: (source: string) => void; // 저장이 받아들여진 글 — 남긴 글과 같으면 이제 서버에 있다
}

/** serverText는 연 때의 서버 글 — 다른 글로 바뀌면 부르는 쪽(SourceEditor)이 key로 새로 마운트한다. 그때 닫히는 편집기가 남기는 글은 새 편집기가 뜬 뒤에 온다 */
export function useKeptText(revisionId: number, lang: DocLang, serverText: string): KeptText {
  const key = buildKeptTextKey(useLoginId(), revisionId, lang);
  const kept = useSyncExternalStore(
    subscribeKeptText,
    () => readKeptTexts(key),
    () => NO_KEPT_TEXTS,
  );
  const [offered = null, ...older] = listOfferedTexts(kept, serverText);
  const isOnServer = kept.includes(serverText);

  useEffect(() => {
    if (isOnServer) forgetText(key, serverText);
  }, [isOnServer, key, serverText]);

  return {
    text: offered,
    olderCount: older.length,
    keep(source) {
      const wasKept = readKeptTexts(key).includes(source);
      const isInTab = keepText(key, source);
      if (!isInTab && !wasKept) forgetText(key, source); // 부르는 쪽이 떠나지 않아 글은 편집기에 그대로다 — 편집기에 없는 글처럼 내놓지 않는다
      return isInTab;
    },
    leave(source) {
      keepText(key, source);
      return () => forgetText(key, source);
    },
    discard() {
      if (offered !== null) forgetText(key, offered);
    },
    handleSaved(source) {
      if (kept.includes(source)) forgetText(key, source);
    },
  };
}
