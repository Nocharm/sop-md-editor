// 지금 로그인한 사람의 로그인 아이디 — keycloak 모드에서 인증 층(AuthProvider)이 꽂는다. dev 모드 · 인증 층 밖(시험)은 고른 dev 사용자.
// 이 탭에 남기는 글의 주인을 가르는 데만 쓴다 — 누가 무엇을 할 수 있는지는 서버가 정한다(GET /api/me · actions).
import type { User } from "oidc-client-ts";
import { createContext, useContext } from "react";

import { readDevUser } from "./dev-auth";

export const LoginIdContext = createContext<string | null>(null);

/** 토큰의 로그인 아이디 — backend가 신원으로 보는 칸(preferred_username)과 같다. ID 토큰에 그 칸이 없는 realm이면 사람마다 하나인 sub */
export function readLoginId({ profile }: Pick<User, "profile">): string {
  return profile.preferred_username || profile.sub;
}

export function useLoginId(): string {
  return useContext(LoginIdContext) ?? readDevUser();
}
