// 관리의 칸들 — 차례 · 주소 · 그림. 첫 화면의 카드와 칸 화면이 같은 목록을 쓴다. versions만 카드 없이 제목 옆의 버전으로 연다(설계 S41).
import type { IconName } from "@/components/ui/icons";

export const ADMIN_AREAS = ["usage", "icons", "templates", "backups", "directory", "mail", "ai", "equis", "versions"] as const;
export type AdminArea = (typeof ADMIN_AREAS)[number];

export const AREA_ICONS: Record<AdminArea, IconName> = { usage: "chart", icons: "symbol", templates: "template", backups: "database", directory: "people", mail: "mail", ai: "translate", equis: "link", versions: "clock" };

/** 모르는 이름이면 첫 화면이다 */
export function parseAdminArea(value: string | null): AdminArea | null {
  return ADMIN_AREAS.find((area) => area === value) ?? null;
}

export function buildAdminHref(area: AdminArea, extra: Record<string, string> = {}): string {
  return `/admin?${new URLSearchParams({ area, ...extra }).toString()}`;
}
