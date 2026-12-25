// 로그인한 사람과 그 사람의 설정 — API 호출과 꼴(docs/architecture/me-api.md). 화면은 직접 부르지 않고 me-store.ts를 거친다.
import type { AccentId } from "./accent";
import { apiFetch } from "./api";
import type { DocLang } from "./api-documents";
import type { PracticeRole } from "./api-practice";
import type { AuthMode } from "./auth-mode";
import type { Lang } from "./i18n-messages";
import type { TextSize } from "./text-size";

/** 하던 튜토리얼 — 장면이 무엇인지는 tutorial-scenes.ts */
export interface TutorialPlace {
  role: PracticeRole;
  lang: DocLang; // 주로 쓰는 언어
  document_id: number;
  revision_id: number;
  scene: number; // 1부터
  is_paused: boolean; // 그만두었다 — 연습 문서를 열어도 카드가 서지 않는다
}

export interface Preferences {
  lang: Lang | null; // 화면 언어 — null이면 아직 고르지 않았다
  accent: AccentId;
  text_size: TextSize;
  has_line_numbers: boolean;
  is_cursor_followed: boolean;
  new_doc_kind: string | null; // 새 문서에 먼저 골라 둘 것 — null이면 SOP · 화면 언어 · 내 부서
  new_doc_lang: DocLang | null;
  new_doc_dept: string | null;
  is_comment_mail_on: boolean;
  is_due_mail_on: boolean;
  is_tutorial_card_on: boolean; // 첫 화면의 튜토리얼 카드
  tutorial: TutorialPlace | null;
}

export type PreferenceChange = Partial<Preferences>;

export interface Me {
  login_id: string;
  name: string;
  korean_name: string;
  department: string;
  korean_dept: string;
  is_sysadmin: boolean;
  auth_mode: AuthMode;
  is_equis_on?: boolean; // EQUIS 조회가 켜진 서버인가
  equis_url?: string | null; // EQUIS 첫 화면
  preferences?: Preferences; // 이 칸이 없는 서버(배포가 바뀌는 사이)면 이 브라우저에 둔 것으로 그린다
}

export function getMe(): Promise<Me> {
  return apiFetch<Me>("/api/me");
}

/** 바꿀 칸만 보내고 설정 모두를 받는다 — 422면 하나도 바뀌지 않았다. keepalive: 바꾸자마자 창을 닫아도 간다 */
export function savePreferences(change: PreferenceChange): Promise<Preferences> {
  return apiFetch<Preferences>("/api/me/preferences", { method: "PATCH", body: JSON.stringify(change), keepalive: true });
}
