// 인증 모드는 backend가 런타임에 알려 준다 — 빌드 상수로 박으면 모드를 바꿀 때마다 이미지를 다시 구워야 한다.
// 출처: sop-archivist frontend/src/lib/auth-mode.ts (2026-12-21 복사 후 수정 — 캐시를 뺐다)

export type AuthMode = "dev" | "keycloak";

export interface AuthModeInfo {
  mode: AuthMode;
  keycloakIssuer: string;
  keycloakClientId: string;
}

// 모드를 못 읽었을 때 인증이 열리면 안 되므로 가장 엄격한 모드로 떨어진다
const FALLBACK: AuthModeInfo = { mode: "keycloak", keycloakIssuer: "", keycloakClientId: "" };

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

export async function fetchAuthMode(): Promise<AuthModeInfo> {
  try {
    const response = await fetch("/api/auth/mode", { cache: "no-store" });
    if (!response.ok) return FALLBACK;
    const body: unknown = await response.json();
    if (!isRecord(body) || (body.mode !== "dev" && body.mode !== "keycloak")) return FALLBACK;
    return {
      mode: body.mode,
      keycloakIssuer: typeof body.keycloakIssuer === "string" ? body.keycloakIssuer : "",
      keycloakClientId: typeof body.keycloakClientId === "string" ? body.keycloakClientId : "",
    };
  } catch {
    return FALLBACK;
  }
}
