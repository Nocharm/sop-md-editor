// 로그아웃 — keycloak 모드에서 인증 층(AuthProvider)이 꽂는다. dev 모드 · 인증 층 밖(시험)은 null이라 단추를 그리지 않는다.
import { createContext, useContext } from "react";

export type SignOut = () => Promise<void>;

export const SignOutContext = createContext<SignOut | null>(null);

export function useSignOut(): SignOut | null {
  return useContext(SignOutContext);
}
