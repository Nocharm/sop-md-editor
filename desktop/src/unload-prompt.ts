// The leave-or-stay question when the web app refuses to unload (unsaved edits): Electron cancels such a close, quit or load without a word unless will-prevent-unload is handled, where a browser would ask. Pure: no electron import.
import { formatMessage, type AppLang } from "./messages";

export const UNLOAD_LEAVE = 0; // button index of Leave
export const UNLOAD_STAY = 1; // button index of Stay — also the answer to Esc and to closing the box

export interface UnloadPrompt {
  type: "question";
  title: string;
  message: string;
  detail: string;
  buttons: string[];
  defaultId: number;
  cancelId: number;
  noLink: true;
}

/** Options for dialog.showMessageBoxSync — Stay is the default, so a stray Enter keeps the edits */
export function buildUnloadPrompt(lang: AppLang): UnloadPrompt {
  const buttons: string[] = [];
  buttons[UNLOAD_LEAVE] = formatMessage(lang, "unload.leave");
  buttons[UNLOAD_STAY] = formatMessage(lang, "unload.stay");
  return {
    type: "question",
    title: formatMessage(lang, "unload.title"),
    message: formatMessage(lang, "unload.message"),
    detail: formatMessage(lang, "unload.detail"),
    buttons,
    defaultId: UNLOAD_STAY,
    cancelId: UNLOAD_STAY,
    noLink: true,
  };
}

/** Only an explicit Leave lets the page go */
export function shouldLeavePage(response: number): boolean {
  return response === UNLOAD_LEAVE;
}
