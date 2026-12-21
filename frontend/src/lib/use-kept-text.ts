// 다시 로그인 전 남긴 글을 편집 화면 하나에서 — 열 때 한 번 읽고, 서버 글과 같으면 지운다(effect는 공용 훅에만). 버리기 · 같은 글 저장도 지운다.
"use client";

import { useEffect, useState } from "react";

import type { DocLang } from "./api-documents";
import { pickOfferedText, readKeptText, removeKeptText } from "./kept-text";

export interface KeptText {
  text: string | null; // 서버 글과 다른 남긴 글, 없으면 null
  discard: () => void;
  handleSaved: (source: string) => void; // 저장이 받아들여진 글 — 남긴 글과 같으면 이제 서버에 있다
}

/** 다른 판 · 언어 · 서버 글로 바뀌면 부르는 쪽(SourceEditor)이 key로 새로 마운트한다 — 열 때 한 번만 읽는다 */
export function useKeptText(revisionId: number, lang: DocLang, serverText: string): KeptText {
  const [kept, setKept] = useState(() => readKeptText(revisionId, lang));
  const isOnServer = kept !== null && kept === serverText;

  useEffect(() => {
    if (isOnServer) removeKeptText(revisionId, lang);
  }, [isOnServer, revisionId, lang]);

  function forget() {
    removeKeptText(revisionId, lang);
    setKept(null);
  }

  return {
    text: pickOfferedText(kept, serverText),
    discard: forget,
    handleSaved(source) {
      if (kept !== null && source === kept) forget();
    },
  };
}
