// 화면 시험 도우미 — 진짜 React(jsdom)에 그리고, fetch를 "METHOD /경로" 표로 갈음하고, data-testid로 누르고 채운다. 시험 파일에서만 부른다.
import { act, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, vi } from "vitest";

import { I18nProvider } from "@/lib/i18n";
import { forgetImportDrafts } from "@/lib/import-draft";
import { forgetKeptAnswers } from "@/lib/kept-answers";
import { forgetKeptTexts } from "@/lib/kept-text";
import { forgetLastSaves } from "@/lib/last-saves";
import { forgetListView } from "@/lib/list-view";
import { forgetMe } from "@/lib/me-store";
import { useLoginId } from "@/lib/signed-in-user";
import { forgetUnsentWork } from "@/lib/unsent-work";
import { useTabTextWarning } from "@/lib/use-leave-warning";

type Route = (init: RequestInit | undefined) => Response | Promise<Response>;

let root: Root | null = null;
let host: HTMLDivElement | null = null;

export function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status });
}

/** "METHOD /path" → 답. 표에 없는 요청은 시험을 깨뜨린다. 호출 차례는 fetchMock.mock.calls에 남는다 */
export function stubApi(routes: Record<string, Route>) {
  const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
    const key = `${init?.method ?? "GET"} ${String(input)}`;
    const route = routes[key];
    if (!route) throw new Error(`no stub for ${key}`);
    return route(init);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

export function listCalls(fetchMock: ReturnType<typeof stubApi>): string[] {
  return fetchMock.mock.calls.map(([input, init]) => `${init?.method ?? "GET"} ${String(input)}`);
}

export async function settle(): Promise<void> {
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
}

export async function renderUi(node: ReactNode): Promise<HTMLDivElement> {
  const created = document.createElement("div");
  document.body.append(created);
  host = created;
  await act(async () => {
    root = createRoot(created);
    root.render(<I18nProvider>{node}</I18nProvider>);
  });
  await settle();
  return created;
}

/** 인증 층이 앱 전체에 거는 물음만 — 창을 닫을 때를 보는 시험이 화면을 이 안에 그린다(인증 층이 정말 거는지는 auth-provider.test가 본다) */
export function AuthLayer({ children }: { children: ReactNode }) {
  useTabTextWarning(useLoginId());
  return children;
}

/** 창(<dialog>)은 화면 안에 그려지므로 문서 전체에서 찾는다 */
export function findTestId<T extends HTMLElement = HTMLElement>(id: string): T {
  const element = document.querySelector<T>(`[data-testid="${id}"]`);
  if (!element) throw new Error(`${id} is not on the screen`);
  return element;
}

export function hasTestId(id: string): boolean {
  return document.querySelector(`[data-testid="${id}"]`) !== null;
}

export function readTestId(id: string): string | null {
  return document.querySelector(`[data-testid="${id}"]`)?.textContent ?? null;
}

export async function clickTestId(id: string): Promise<void> {
  const element = findTestId(id);
  await act(async () => {
    element.click();
  });
  await settle();
}

/** React가 듣는 입력 사건으로 값을 바꾼다 — 값 setter를 거쳐야 React가 바뀜을 본다 */
export async function changeValue(id: string, value: string): Promise<void> {
  const element = findTestId<HTMLInputElement | HTMLTextAreaElement>(id);
  Object.getOwnPropertyDescriptor(Object.getPrototypeOf(element) as object, "value")?.set?.call(element, value);
  await act(async () => {
    element.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await settle();
}

/** <select>의 값을 바꾼다 — React는 select의 바뀜을 change 사건으로 듣는다(글 입력의 input이 아니라) */
export async function changeSelect(id: string, value: string): Promise<void> {
  const element = findTestId<HTMLSelectElement>(id);
  await act(async () => {
    element.value = value;
    element.dispatchEvent(new Event("change", { bubbles: true }));
  });
  await settle();
}

/** 창을 닫거나 새로 고치려 한다 — 브라우저가 "떠날까요?"를 물으면 true */
export function isAskedOnClose(): boolean {
  const event = new Event("beforeunload", { cancelable: true });
  window.dispatchEvent(event);
  return event.defaultPrevented;
}

/** beforeEach · afterEach를 건다 — 시험 파일 맨 위(describe 밖)에서 한 번 */
const dialogOpeners = new WeakMap<HTMLDialogElement, Element | null>();
const realFocus = HTMLElement.prototype.focus; // 모듈을 읽을 때 한 번 — 매 시험 다시 감싸지 않게

// 모달이 열린 동안 바깥은 inert — 브라우저처럼 바깥 요소의 focus()는 아무 일도 하지 않는다(창을 닫기 전에 원문에 포커스를 주면 먹지 않는 것을 시험이 본다)
function focusUnlessInert(this: HTMLElement, options?: FocusOptions): void {
  const modal = document.querySelector("dialog[open]");
  if (modal && !modal.contains(this)) return;
  realFocus.call(this, options);
}

/**
 * jsdom에는 <dialog>.showModal · close가 없을 수 있다 — 열림만 표시하고, 브라우저처럼 모달을 닫을 때 열 때 포커스가 있던 곳으로 돌린다.
 * 돌려주기와 바깥 inert를 흉내 내야 "창이 닫힌 뒤 원문에 포커스"가 실제로 먹는지 시험이 본다.
 */
export function installDialogPolyfill(): void {
  HTMLElement.prototype.focus = focusUnlessInert;
  // 늘 바꿔 끼운다 — jsdom에 열기만 있고 닫기가 없으면 둘이 짝이 맞지 않는다
  HTMLDialogElement.prototype.showModal = function showModal(this: HTMLDialogElement) {
    dialogOpeners.set(this, document.activeElement);
    this.setAttribute("open", "");
  };
  HTMLDialogElement.prototype.close = function close(this: HTMLDialogElement) {
    this.removeAttribute("open");
    const opener = dialogOpeners.get(this);
    dialogOpeners.delete(this);
    if (opener instanceof HTMLElement && opener.isConnected) opener.focus();
  };
}

export function installDomHarness(): void {
  beforeEach(() => {
    Reflect.set(globalThis, "IS_REACT_ACT_ENVIRONMENT", true); // React가 act 밖 갱신을 경고하게
    window.localStorage.clear();
    window.sessionStorage.clear(); // 저장하지 못해 남긴 글(smde.keptText.*) · 보내지 않은 검토 글이 다음 시험으로 넘어가지 않게
    forgetKeptTexts();
    forgetUnsentWork();
    forgetImportDrafts();
    forgetLastSaves();
    forgetMe();
    forgetKeptAnswers();
    forgetListView();
    installDialogPolyfill();
  });
  afterEach(async () => {
    await act(async () => root?.unmount());
    root = null;
    host?.remove();
    host = null;
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
    document.body.replaceChildren();
  });
}
