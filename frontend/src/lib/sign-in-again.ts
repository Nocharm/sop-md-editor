// 다시 로그인 — keycloak 모드에서 인증 층(AuthProvider)이 꽂는다. dev 모드 · 인증 층 밖(시험)은 null이라 단추를 그리지 않는다.
// 세션이 끝나 조용한 갱신도 실패하면 저장이 401로 끝난다 — 편집 화면이 글을 남긴 뒤 이것을 부른다.
import { createContext, useContext } from "react";

export type SignInAgain = () => Promise<void>;

export const SignInAgainContext = createContext<SignInAgain | null>(null);

export function useSignInAgain(): SignInAgain | null {
  return useContext(SignInAgainContext);
}
