// 화면 언어 — 저장(localStorage smde.lang, 기본 en)과 t(key, args). 저장값은 외부 저장소로 읽어 effect 없이 하이드레이션 뒤 맞춘다.
// 출처: sop-archivist frontend/src/lib/i18n.tsx (2026-12-21 복사 후 줄임)
"use client";

import { createContext, useContext, useSyncExternalStore, type ReactNode } from "react";

import { MESSAGES, type Lang, type Translate } from "./i18n-messages";

export type { Lang, Translate } from "./i18n-messages";

const STORAGE_KEY = "smde.lang";
const DEFAULT_LANG: Lang = "en";
const listeners = new Set<() => void>();

function readLang(): Lang {
  return window.localStorage.getItem(STORAGE_KEY) === "ko" ? "ko" : DEFAULT_LANG;
}

function subscribeLang(listener: () => void): () => void {
  document.documentElement.lang = readLang(); // 구독 때 한 번 — 첫 화면의 <html lang>을 저장값에 맞춘다
  listeners.add(listener);
  return () => listeners.delete(listener);
}

function writeLang(lang: Lang): void {
  window.localStorage.setItem(STORAGE_KEY, lang);
  document.documentElement.lang = lang;
  listeners.forEach((listener) => listener());
}

/** 문구의 {변수}를 값으로 바꾼다. 한 번에 — 하나씩 바꾸면 끼운 값 안의 {글}(판단 상자의 꼴)을 다음 변수로 읽는다. 함수 치환은 값의 $&·$'를 패턴으로 읽지 않게 */
export function interpolateMessage(template: string, args: Record<string, string | number> = {}): string {
  return template.replace(/\{([A-Za-z0-9_]+)\}/g, (whole, name: string) => (Object.hasOwn(args, name) ? String(args[name]) : whole));
}

/** React 밖(CodeMirror 확장)에서 지금 화면 언어로 — 편집기 확장은 만들 때 한 번 짜여 화면 언어가 바뀌어도 다시 짜지 않는다 */
export function formatMessage(key: string, args?: Record<string, string | number>): string {
  const lang = typeof window === "undefined" ? DEFAULT_LANG : readLang();
  return interpolateMessage(MESSAGES[lang][key] ?? key, args);
}

interface I18nValue {
  lang: Lang;
  setLang: (lang: Lang) => void;
  t: Translate;
}

const I18nContext = createContext<I18nValue | null>(null);

interface I18nProviderProps {
  children: ReactNode;
}

export function I18nProvider({ children }: I18nProviderProps) {
  const lang = useSyncExternalStore(subscribeLang, readLang, () => DEFAULT_LANG);
  const t: Translate = (key, args) => interpolateMessage(MESSAGES[lang][key] ?? key, args);
  return <I18nContext.Provider value={{ lang, setLang: writeLang, t }}>{children}</I18nContext.Provider>;
}

function useI18n(): I18nValue {
  const value = useContext(I18nContext);
  if (!value) throw new Error("useT/useLang must be used within I18nProvider");
  return value;
}

export function useT(): Translate {
  return useI18n().t;
}

export function useLang(): [Lang, (lang: Lang) => void] {
  const { lang, setLang } = useI18n();
  return [lang, setLang];
}
