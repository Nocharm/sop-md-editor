// 이 탭에 로그인한 사람이 바뀌면 앞사람이 쓴 글(다시 로그인 전 친 원문 · 그리던 흐름도 · 쓰다 만 의견)을 지운다 — 인증 층이 부른다. effect는 여기에만 둔다.
"use client";

import { useEffect } from "react";

import { forgetOthersImportDrafts } from "./import-draft";
import { forgetOthersFlows } from "./kept-flow";
import { forgetOthersText } from "./kept-text";
import { forgetOthersWork } from "./unsent-work";

/** 로그인한 사람을 알 때마다(부팅 · 다시 로그인). null이면 아직 모른다 — 누가 올지 모르니 아무것도 지우지 않는다 */
export function useForgetOthers(loginId: string | null): void {
  useEffect(() => {
    if (loginId === null) return;
    forgetOthersText(loginId);
    forgetOthersFlows(loginId);
    forgetOthersWork(loginId);
    forgetOthersImportDrafts(loginId);
  }, [loginId]);
}
