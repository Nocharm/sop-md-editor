// 화면 언어의 문구 — t(key, args). 언어는 이 브라우저의 저장값(screen-lang.ts, 기본 en)을 외부 저장소로 읽어 effect 없이 하이드레이션 뒤 맞춘다. 바꾸는 것은 설정이다(me-store.ts changePreferences).
// 출처: sop-archivist frontend/src/lib/i18n.tsx (2026-12-21 복사 후 줄임)
"use client";

import { createContext, useContext, useSyncExternalStore, type ReactNode } from "react";

import { MESSAGES, type Lang, type Translate } from "./i18n-messages";
import { langChoice } from "./screen-lang";

export type { Lang, Translate } from "./i18n-messages";

/** 문구의 {변수}를 값으로 바꾼다. 한 번에 — 하나씩 바꾸면 끼운 값 안의 {글}(판단 상자의 꼴)을 다음 변수로 읽는다. 함수 치환은 값의 $&·$'를 패턴으로 읽지 않게 */
export function interpolateMessage(template: string, args: Record<string, string | number> = {}): string {
  return template.replace(/\{([A-Za-z0-9_]+)\}/g, (whole, name: string) => (Object.hasOwn(args, name) ? String(args[name]) : whole));
}

/** React 밖(CodeMirror 확장)에서 지금 화면 언어로 — 편집기 확장은 만들 때 한 번 짜여 화면 언어가 바뀌어도 다시 짜지 않는다 */
export function formatMessage(key: string, args?: Record<string, string | number>): string {
  const lang = typeof window === "undefined" ? langChoice.fallback : langChoice.read();
  return interpolateMessage(MESSAGES[lang][key] ?? key, args);
}

interface I18nValue {
  lang: Lang;
  t: Translate;
}

const I18nContext = createContext<I18nValue | null>(null);

interface I18nProviderProps {
  children: ReactNode;
}

export function I18nProvider({ children }: I18nProviderProps) {
  const lang = useSyncExternalStore(langChoice.subscribe, langChoice.read, () => langChoice.fallback);
  const t: Translate = (key, args) => interpolateMessage(MESSAGES[lang][key] ?? key, args);
  return <I18nContext.Provider value={{ lang, t }}>{children}</I18nContext.Provider>;
}

function useI18n(): I18nValue {
  const value = useContext(I18nContext);
  if (!value) throw new Error("useT/useLang must be used within I18nProvider");
  return value;
}

export function useT(): Translate {
  return useI18n().t;
}

export function useLang(): [Lang] {
  return [useI18n().lang];
}
