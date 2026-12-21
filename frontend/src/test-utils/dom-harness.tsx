// 화면 시험 도우미 — 진짜 React(jsdom)에 그리고, fetch를 "METHOD /경로" 표로 갈음하고, data-testid로 누르고 채운다. 시험 파일에서만 부른다.
import { act, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, vi } from "vitest";

import { I18nProvider } from "@/lib/i18n";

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

/** beforeEach · afterEach를 건다 — 시험 파일 맨 위(describe 밖)에서 한 번 */
export function installDomHarness(): void {
  beforeEach(() => {
    Reflect.set(globalThis, "IS_REACT_ACT_ENVIRONMENT", true); // React가 act 밖 갱신을 경고하게
    window.localStorage.clear();
    window.sessionStorage.clear(); // 다시 로그인 전 남긴 글(smde.keptText.*)이 다음 시험으로 넘어가지 않게
    // jsdom에는 <dialog>.showModal이 없을 수 있다 — 창은 열림만 표시한다
    HTMLDialogElement.prototype.showModal ??= function showModal(this: HTMLDialogElement) {
      this.setAttribute("open", "");
    };
    HTMLDialogElement.prototype.close ??= function close(this: HTMLDialogElement) {
      this.removeAttribute("open"); // Modal이 거두기 전에 닫는다 — 닫힘만 표시한다
    };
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
