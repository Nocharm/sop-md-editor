// 다시 로그인 전 남긴 글을 편집 화면 하나에서 — 열 때 한 번 읽고, 서버 글과 같으면 지운다(effect는 공용 훅에만). 버리기 · 같은 글 저장도 지운다. 지금 로그인한 사람의 것만.
"use client";

import { useEffect, useState } from "react";

import type { DocLang } from "./api-documents";
import { buildKeptTextKey, pickOfferedText } from "./kept-text";
import { useLoginId } from "./signed-in-user";
import { keepInTab, readInTab, removeInTab } from "./tab-storage";

export interface KeptText {
  text: string | null; // 서버 글과 다른 남긴 글, 없으면 null
  keep: (source: string) => boolean; // 떠나기 전에 — 남기지 못했으면 false(부르는 쪽이 복사하라고 알리고 떠나지 않는다)
  discard: () => void;
  handleSaved: (source: string) => void; // 저장이 받아들여진 글 — 남긴 글과 같으면 이제 서버에 있다
}

/** 다른 판 · 언어 · 서버 글로 바뀌면 부르는 쪽(SourceEditor)이 key로 새로 마운트한다 — 열 때 한 번만 읽는다 */
export function useKeptText(revisionId: number, lang: DocLang, serverText: string): KeptText {
  const key = buildKeptTextKey(useLoginId(), revisionId, lang);
  const [kept, setKept] = useState(() => readInTab(key));
  const isOnServer = kept !== null && kept === serverText;

  useEffect(() => {
    if (isOnServer) removeInTab(key);
  }, [isOnServer, key]);

  function forget() {
    removeInTab(key);
    setKept(null);
  }

  return {
    text: pickOfferedText(kept, serverText),
    keep: (source) => keepInTab(key, source),
    discard: forget,
    handleSaved(source) {
      if (kept !== null && source === kept) forget();
    },
  };
}
