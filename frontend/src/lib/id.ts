// 안전한 고유 id 생성 — 평문 HTTP(원격 IP)에서는 crypto.randomUUID가 없어 getRandomValues로 폴백한다.
// 출처: sop-archivist frontend/src/lib/id.ts (2026-12-21 복사)
export function genId(): string {
  const c = globalThis.crypto;
  if (typeof c?.randomUUID === "function") {
    return c.randomUUID();
  }
  const bytes = c.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}
