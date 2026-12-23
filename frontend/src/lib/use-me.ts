// 로그인한 사람(GET /api/me)을 읽는 공용 훅 — effect는 여기에만 둔다.
"use client";

import { useEffect, useState } from "react";

import { apiFetch } from "./api";

export interface Me {
  login_id: string;
  name: string;
  korean_name: string;
  department: string;
  is_sysadmin: boolean;
  auth_mode: "dev" | "keycloak";
  is_equis_on?: boolean; // EQUIS 조회가 켜진 서버인가
  equis_url?: string | null; // EQUIS 첫 화면
}

interface MeState {
  me: Me | null;
  error: unknown;
}

export function useMe(): MeState & { reload: () => void } {
  const [state, setState] = useState<MeState>({ me: null, error: null });
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    let isCurrent = true; // 늦게 온 답이 새 요청의 결과를 덮지 않게
    apiFetch<Me>("/api/me").then(
      (me) => {
        if (isCurrent) setState({ me, error: null });
      },
      (error: unknown) => {
        if (isCurrent) setState({ me: null, error });
      },
    );
    return () => {
      isCurrent = false;
    };
  }, [reloadKey]);

  return { ...state, reload: () => setReloadKey((key) => key + 1) };
}
