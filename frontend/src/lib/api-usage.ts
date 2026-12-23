// 사용량 대시보드의 API와 응답 꼴 — 계약 docs/architecture/usage-api.md, backend app/usage/schemas.py 그대로. 시스템 관리자만(403 not_admin).
import { apiFetch } from "./api";
import type { ReviewPerson } from "./api-review";

export type UsageDays = 7 | 30 | 90;
export type UsageFeature = "write" | "comment" | "translate" | "check" | "suggest" | "pdf" | "flow" | "word";
export type UsageTileName = "people" | "documents" | "confirmed" | "pdfs";

export interface UsageTile {
  count: number;
  before: number | null; // 바로 앞의 같은 길이 — 기록이 거기까지 닿지 않으면 null이고, 그때는 견주지 않는다
  series: number[]; // 오래된 것부터 — 점마다 그날까지 series_days일의 수, 점 사이는 series_step일
}

export interface UsageDepartment {
  dept_code: string | null; // null = 부서가 없거나 직원 표에 없는 사람들
  name: string;
  name_ko: string;
  people: number;
}

export interface UsagePerson {
  person: ReviewPerson;
  last_at: string;
  documents: number; // 글을 저장한 문서의 수
  writes: number;
  comments: number;
  activity: number[]; // 최근 14일 — 오래된 날부터, 0(없음) ~ 3(많음)
}

export interface StuckDocument {
  document: { id: number; doc_no: string | null; title: string; kind: string };
  revision_id: number;
  touched_at: string;
  days: number;
}

export interface Usage {
  days: UsageDays;
  dept_code: string | null;
  start: string; // YYYY-MM-DD(KST)
  end: string; // 오늘
  since: string | null; // 처음 센 날 — null이면 아직 센 것이 없다
  series_days: number;
  series_step: number;
  tiles: Record<UsageTileName, UsageTile>;
  daily: { day: string; people: number }[];
  features: { key: UsageFeature; uses: number; people: number }[]; // 많이 쓴 것부터, 쓰지 않은 기능도 0으로
  departments: UsageDepartment[];
  persons: UsagePerson[]; // 마지막에 쓴 사람부터
  stuck: { count: number; documents: StuckDocument[] }; // 오래된 것부터 열까지, count는 모두
}

/** deptCode는 그 부서와 아래 부서, 비우면 모두 */
export function getUsage(days: UsageDays, deptCode: string): Promise<Usage> {
  const query = new URLSearchParams({ days: String(days) });
  if (deptCode) query.set("dept", deptCode);
  return apiFetch<Usage>(`/api/admin/usage?${query.toString()}`);
}
