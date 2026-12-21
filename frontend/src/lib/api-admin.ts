// 관리자 API 호출과 응답 꼴 — backend app/templates/router.py(RuleSetOut · RuleSetIn)와 app/media/router.py(promote · merge). 아이콘 목록은 api-media의 listIcons를 쓴다.
import { apiFetch } from "./api";
import type { IconEntry } from "./api-media";

/** 종류 하나의 규칙 판 하나 — 얼린 판은 고치지 않고 새 판을 더한다 */
export interface RuleSetEntry {
  id: number;
  kind: string;
  version: number;
  rules: Record<string, unknown>;
  skeleton: Record<string, string>;
  created_by: string;
  created_at: string;
}

export interface RuleSetInput {
  rules: Record<string, unknown>;
  skeleton: Record<string, unknown>;
}

export function listRuleSets(): Promise<RuleSetEntry[]> {
  return apiFetch<RuleSetEntry[]>("/api/admin/templates");
}

/** 규칙이 틀리면 422 rules_invalid(context.path · context.message) */
export function createRuleSetVersion(kind: string, input: RuleSetInput): Promise<RuleSetEntry> {
  return apiFetch<RuleSetEntry>(`/api/admin/templates/${encodeURIComponent(kind)}/versions`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

/** 임시 아이콘을 정식으로 — 임시가 아니면 409 icon_not_provisional */
export function promoteIcon(key: string): Promise<IconEntry> {
  return apiFetch<IconEntry>(`/api/admin/icons/${encodeURIComponent(key)}/promote`, { method: "POST" });
}

/** 임시 아이콘을 정식 아이콘 `into`에 합친다 — 대상이 정식이 아니면 icon_not_official, 자기 자신이면 icon_merge_self */
export function mergeIcon(key: string, into: string): Promise<IconEntry> {
  return apiFetch<IconEntry>(`/api/admin/icons/${encodeURIComponent(key)}/merge`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ into }),
  });
}
