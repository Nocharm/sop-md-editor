// 링크가 갈 수 있는 곳을 편집기에 알린다 — 미리보기 답이 새로 오거나 화면 언어가 바뀔 때(올려놓으면 보이는 말도 그 언어로). effect는 여기에만 둔다.
"use client";

import type { EditorView } from "@codemirror/view";
import { useEffect } from "react";

import { setLinkPlaces } from "./cm-doc-links";
import type { Lang } from "./i18n-messages";
import type { LinkPlaces } from "./link-model";

export function useDocLinks(view: EditorView | null, places: LinkPlaces, uiLang: Lang): void {
  useEffect(() => {
    view?.dispatch({ effects: setLinkPlaces.of(places) });
  }, [view, places, uiLang]);
}
