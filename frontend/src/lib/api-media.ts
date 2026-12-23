// 아이콘 사전 · 문서 그림 API 호출과 응답 꼴 — backend app/media/router.py(IconOut · AssetOut · 올리기 칸 이름) 그대로.
// 올리기는 multipart라 Content-Type을 브라우저가 정한다(apiFetch는 문자열 본문에만 JSON을 선언한다).
import { apiFetch } from "./api";

export type IconStatus = "official" | "provisional" | "merged";

/** 사전 한 줄 — merged는 merged_into(끝의 정식 아이콘) 그림으로 그려진다 */
export interface IconEntry {
  key: string;
  name_ko: string;
  name_en: string;
  status: IconStatus;
  merged_into: string | null;
  created_by: string;
  created_by_name: string; // 직원 표에 없으면 빈 글
}

export interface AssetEntry {
  id: string;
  media_type: string;
  filename: string;
  size: number;
}

export interface NewIcon {
  key: string;
  nameKo: string;
  nameEn: string;
  file: File;
}

export function listIcons(): Promise<IconEntry[]> {
  return apiFetch<IconEntry[]>("/api/icons");
}

/** 누구나 임시(provisional)로 올린다 — 키 꼴 · 크기 · 그림 종류 · 같은 키는 서버가 본다 */
export function createIcon({ key, nameKo, nameEn, file }: NewIcon): Promise<IconEntry> {
  const form = new FormData();
  form.append("key", key);
  form.append("name_ko", nameKo);
  form.append("name_en", nameEn);
  form.append("file", file);
  return apiFetch<IconEntry>("/api/icons", { method: "POST", body: form });
}

/** 그 문서 draft 판 원문의 작성자만 올린다(아니면 403 not_author) — 원문에는 asset:<id>만 적는다 */
export function createAsset(documentId: number, file: File): Promise<AssetEntry> {
  const form = new FormData();
  form.append("file", file);
  return apiFetch<AssetEntry>(`/api/documents/${documentId}/assets`, { method: "POST", body: form });
}
