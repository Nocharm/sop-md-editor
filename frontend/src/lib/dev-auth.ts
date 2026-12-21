// dev 모드(Keycloak 없음) 사용자 고르기 — 시드 사용자 목록과 선택값 저장. 값은 backend app/dev_users.py DEV_USERS와 같다.
// 출처: sop-archivist frontend/src/lib/dev-auth.ts (2026-12-21 복사 후 수정 — 사용자 넷, 저장 키 smde.devUser)

export interface LocalUser {
  loginId: string;
  name: string;
}

export const LOCAL_USERS: readonly LocalUser[] = [
  { loginId: "dev.admin", name: "Dev Admin" },
  { loginId: "qa.lead", name: "QA Lead" },
  { loginId: "qa.member", name: "QA Member" },
  { loginId: "prod.member", name: "Production Member" },
];

const STORAGE_KEY = "smde.devUser";
const DEFAULT_DEV_USER = "dev.admin"; // 저장값이 없으면 관리자 — 첫 화면에서 바로 모든 것을 볼 수 있게

export function readDevUser(): string {
  if (typeof window === "undefined") return DEFAULT_DEV_USER;
  return window.localStorage.getItem(STORAGE_KEY) ?? DEFAULT_DEV_USER;
}

export function writeDevUser(loginId: string): void {
  window.localStorage.setItem(STORAGE_KEY, loginId);
}
