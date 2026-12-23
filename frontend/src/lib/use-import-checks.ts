// 대조하며 본 것(import-checks.ts)을 화면에서 — 같은 브라우저의 다른 탭에서 표시해도 따라온다. 편집 화면이 연 언어의 version은 useSeenVersion이 적는다.
"use client";

import { useEffect, useRef, useSyncExternalStore } from "react";

import type { DocLang } from "./api-documents";
import { buildChecksKey, forgetImportChecks, NOTHING_SEEN, readImportSeen, setImportCheck, setSeenVersion, subscribeImportChecks, type ImportSeen } from "./import-checks";
import { useLoginId } from "./signed-in-user";

export interface ImportChecks {
  seen: ImportSeen;
  set: (id: string, isSeen: boolean) => void;
  forget: () => void;
}

function subscribe(listener: () => void): () => void {
  window.addEventListener("storage", listener);
  const stop = subscribeImportChecks(listener);
  return () => {
    window.removeEventListener("storage", listener);
    stop();
  };
}

export function useImportChecks(importId: number): ImportChecks {
  const key = buildChecksKey(useLoginId(), importId);
  const seen = useSyncExternalStore(
    subscribe,
    () => readImportSeen(key),
    () => NOTHING_SEEN,
  );
  return { seen, set: (id, isSeen) => setImportCheck(key, id, isSeen), forget: () => forgetImportChecks(key) };
}

export interface SeenVersion {
  /** 이 편집기의 글을 서버가 이 version으로 받았다 — 제가 고친 글이라 본 것이다. 떠난 뒤에 온 답에도 부른다 */
  accept: (version: number) => void;
  /** 언어마다 이 사람이 본 version — 열어 본 적 없는 언어는 없다 */
  read: () => ImportSeen["versions"];
}

/**
 * 편집 화면이 연 원문 하나 — 열면 그 version을 본 것으로 적는다. importId는 대조를 기다리는 들여오기, 아니면 null(적지 않는다). 판을 다시 읽는 것은 본 것이 아니다: 남이 고친 글과 새로 더한 언어는
 * 열어야 본 것이 된다.
 */
export function useSeenVersion(importId: number | null, lang: DocLang, openedVersion: number): SeenVersion {
  const loginId = useLoginId();
  const key = importId === null ? null : buildChecksKey(loginId, importId);
  const latest = useRef(openedVersion);
  useEffect(() => {
    if (key !== null) setSeenVersion(key, lang, latest.current);
  }, [key, lang]);
  return {
    accept(version) {
      latest.current = version;
      if (key !== null) setSeenVersion(key, lang, version);
    },
    read: () => (key === null ? {} : readImportSeen(key).versions),
  };
}
