// 인증 모드를 부팅 때 한 번 읽는 공용 훅 — effect는 여기에만 둔다. 모드를 알기 전에는 null.
"use client";

import { useEffect, useState } from "react";

import { fetchAuthMode, type AuthModeInfo } from "./auth-mode";

export function useAuthModeLoader(): AuthModeInfo | null {
  const [info, setInfo] = useState<AuthModeInfo | null>(null);
  useEffect(() => {
    let isCurrent = true; // 언마운트 뒤에 온 답은 버린다
    void fetchAuthMode().then((loaded) => {
      if (isCurrent) setInfo(loaded);
    });
    return () => {
      isCurrent = false;
    };
  }, []);
  return info;
}
