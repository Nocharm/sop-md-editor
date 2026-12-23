// 백엔드 REST 호출 공용 래퍼 — 인증 헤더 선택 · 오류 본문 해석(ApiError) · describeApiError. 화면별 API 함수는 이 위에 얹는다.
// 출처: sop-archivist frontend/src/lib/api.ts · api-errors.ts (2026-12-21 복사 후 줄임 — 갱신 · 연습 대역 · 서버 오류 알림을 뺐다)
// 경로는 `/api`부터 적는다(`apiFetch("/api/me")`). 개발 서버는 next.config rewrites, 서버는 nginx가 backend로 넘긴다.

import { readDevUser } from "./dev-auth";
import type { Translate } from "./i18n-messages";
import { MESSAGES } from "./i18n-messages";

/** 오류 응답. status 0은 서버에 닿지 못한 네트워크 오류, code는 업무 규칙 거절({detail: {code, …}})일 때만 있다 */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string | null,
    readonly context: Record<string, unknown>,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

/** keycloak 모드에서 인증 층이 꽂는 토큰 공급자. 꽂혀 있으면 X-Dev-User를 보내지 않는다 */
export type TokenSource = () => Promise<string | null>;
/** 401을 받았을 때 조용한 갱신(prompt=none)으로 새 토큰을 받는 함수. 못 받으면 null */
export type TokenRenewer = () => Promise<string | null>;

let tokenSource: TokenSource | null = null;
let tokenRenewer: TokenRenewer | null = null;
let renewal: Promise<string | null> | null = null;

export function setTokenSource(source: TokenSource | null): void {
  tokenSource = source;
}

export function setTokenRenewer(renewer: TokenRenewer | null): void {
  tokenRenewer = renewer;
}

// 함께 401을 받은 요청들이 갱신을 한 번만 하게 같은 약속을 나눠 쓴다. 갱신이 던지면 토큰 없음으로 본다(원래 401을 그대로 보인다)
function renewToken(): Promise<string | null> {
  if (!tokenRenewer) return Promise.resolve(null);
  renewal ??= tokenRenewer()
    .catch((error: unknown) => {
      // 오류 이름만 남긴다 — 메시지 · 토큰에는 Keycloak 답이나 토큰 글이 실릴 수 있다
      console.warn("auth: the silent token renewal failed", { error: error instanceof Error ? error.name : typeof error });
      return null;
    })
    .finally(() => {
      renewal = null;
    });
  return renewal;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

interface ErrorBody {
  code: string | null;
  context: Record<string, unknown>;
  summary: string;
}

// FastAPI는 {detail: {code, …}}(업무 규칙) · {detail: "문장"} · {detail: [{msg, …}]}(422 검증)를 준다. JSON이 아니면(프록시 오류) 요약을 비운다
function parseErrorBody(bodyText: string): ErrorBody {
  try {
    const parsed: unknown = JSON.parse(bodyText);
    const detail = isRecord(parsed) ? parsed.detail : undefined;
    if (isRecord(detail) && !Array.isArray(detail) && typeof detail.code === "string") {
      const { code, ...context } = detail;
      return { code: String(code), context, summary: String(code) };
    }
    if (typeof detail === "string") return { code: null, context: {}, summary: detail };
    if (Array.isArray(detail)) {
      const messages = detail.flatMap((item: unknown) => (isRecord(item) && typeof item.msg === "string" ? [item.msg] : []));
      return { code: null, context: {}, summary: messages.join("; ") };
    }
  } catch {
    // JSON 아님 — 본문을 오류 글에 싣지 않는다(원문 글자가 섞일 수 있다)
  }
  return { code: null, context: {}, summary: "" };
}

// 요청 한 번. 네트워크 실패는 status 0 ApiError로, 호출자가 일부러 끊은 요청(AbortError)은 그대로 던진다
async function fetchOnce(path: string, init: RequestInit | undefined, token: string | null): Promise<Response> {
  const method = init?.method ?? "GET";
  // Headers로 읽어 호출자가 넘긴 객체 · 배열 · Headers를 다 받고 이름 대소문자를 한 칸으로 본다
  const headers = new Headers(init?.headers);
  // multipart 같은 비문자열 본문은 브라우저가 Content-Type을 정해야 하므로 문자열 본문에만 JSON을 선언한다
  if (typeof init?.body === "string" && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  if (tokenSource) {
    const bearer = token ?? (await tokenSource());
    if (bearer) headers.set("Authorization", `Bearer ${bearer}`);
  } else if (!headers.has("X-Dev-User")) {
    // 요청마다 읽는다 — 모듈 변수에 캐시하면 사용자를 바꾼 직후 첫 요청이 이전 사용자로 나간다
    headers.set("X-Dev-User", readDevUser());
  }
  try {
    return await fetch(path, { ...init, headers });
  } catch (error) {
    // 호출자가 일부러 취소한 요청은 오류가 아니다(jsdom은 DOMException이 Error가 아니라 이름으로 본다)
    if (isRecord(error) && error.name === "AbortError") throw error;
    throw new ApiError(0, null, {}, `API ${method} ${path} failed: network error`);
  }
}

async function sendRequest(path: string, init?: RequestInit): Promise<Response> {
  const method = init?.method ?? "GET";
  let response = await fetchOnce(path, init, null);
  // 토큰이 낡아 401이면 조용히 한 번 갱신해 다시 보낸다 — 두 번째 401은 그대로 답이다(로그인 화면으로 보내는 일은 인증 층이 한다)
  if (response.status === 401 && tokenSource && tokenRenewer) {
    const renewed = await renewToken();
    if (renewed) response = await fetchOnce(path, init, renewed);
  }
  if (!response.ok) {
    const { code, context, summary } = parseErrorBody(await response.text().catch(() => ""));
    throw new ApiError(response.status, code, context, `API ${method} ${path} failed: ${response.status}${summary ? ` - ${summary}` : ""}`);
  }
  return response;
}

/** JSON을 받는 호출. 204는 undefined(호출자가 T를 void로 둔다) */
export async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await sendRequest(path, init);
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

// filename*=UTF-8''…(퍼센트 인코딩)을 먼저, 없으면 filename="…", 둘 다 없으면 null
function readDispositionFileName(header: string | null): string | null {
  if (!header) return null;
  const encoded = /filename\*\s*=\s*UTF-8''([^;]+)/i.exec(header);
  if (encoded) {
    try {
      return decodeURIComponent(encoded[1].trim());
    } catch {
      // 깨진 인코딩 — 아래 ASCII 이름으로 넘어간다
    }
  }
  const plain = /filename\s*=\s*"([^"]*)"/i.exec(header);
  return plain ? plain[1] : null;
}

/** 파일 내려받기(PDF 등) — 인증 헤더가 필요해 <a href>로는 받지 못한다. 서버가 지은 저장 이름이 없으면 fileName은 null */
export async function apiFetchBlob(path: string, init?: RequestInit): Promise<{ blob: Blob; fileName: string | null }> {
  const response = await sendRequest(path, init);
  return { blob: await response.blob(), fileName: readDispositionFileName(response.headers.get("Content-Disposition")) };
}

/** 같은 서버의 공개 글 파일 하나(윈도우 앱의 업데이트 목록) — API가 아니라 인증을 싣지 않는다. 없거나 닿지 못하면 null: 있으면 더 보일 뿐인 것에만 쓴다 */
export async function fetchPublicText(path: string): Promise<string | null> {
  try {
    const response = await fetch(path, { cache: "no-store" });
    return response.ok ? await response.text() : null;
  } catch {
    return null;
  }
}

function hasMessage(key: string): boolean {
  return key in MESSAGES.en;
}

// 까닭(reason)마다 따로 쓴 문구가 있으면 그것 — 없는 까닭(글로 된 사유 등)은 코드 문구로
function pickRuleKey(error: ApiError): string | null {
  const { reason } = error.context;
  if (typeof reason === "string" && hasMessage(`rule.${error.code}.${reason}`)) return `rule.${error.code}.${reason}`;
  return hasMessage(`rule.${error.code}`) ? `rule.${error.code}` : null;
}

/** 오류를 사람이 읽는 문구로: rule.<code>.<reason> → rule.<code> → (네트워크) error.network → status.<n> → error.generic. 서버 원문은 보이지 않는다 */
export function describeApiError(error: unknown, t: Translate): string {
  if (!(error instanceof ApiError)) return t("error.network");
  const ruleKey = error.code !== null ? pickRuleKey(error) : null;
  if (ruleKey !== null) {
    const args: Record<string, string | number> = {};
    for (const [name, value] of Object.entries(error.context)) {
      if (typeof value === "string" || typeof value === "number") args[name] = value;
    }
    return t(ruleKey, args);
  }
  if (error.status === 0) return t("error.network");
  if (hasMessage(`status.${error.status}`)) return t(`status.${error.status}`);
  return t("error.generic");
}
