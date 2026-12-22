// Right-click menu of the app window: the edit items in a field the person types in, Copy for text selected on the page, nothing elsewhere. Only Electron's edit roles, so no item navigates, opens a link or inspects. Pure: no electron import — Electron's ContextMenuParams fits ContextMenuTarget and the items fit MenuItemConstructorOptions.
import { MESSAGES, type AppLang, type MessageKey } from "./messages";

/** What the renderer says it can do where the person right-clicked (the part of Electron's EditFlags the menu reads) */
export interface EditFlags {
  canUndo: boolean;
  canRedo: boolean;
  canCut: boolean;
  canCopy: boolean;
  canPaste: boolean;
  canSelectAll: boolean;
}

/** Where the person right-clicked (the part of Electron's ContextMenuParams the menu reads) */
export interface ContextMenuTarget {
  isEditable: boolean;
  selectionText: string;
  editFlags: EditFlags;
}

export type EditRole = "undo" | "redo" | "cut" | "copy" | "paste" | "selectAll";

export interface EditMenuItem {
  role: EditRole;
  label: string;
  enabled: boolean;
}

export interface SeparatorMenuItem {
  type: "separator";
}

export type ContextMenuItem = EditMenuItem | SeparatorMenuItem;

interface EditCommand {
  role: EditRole;
  labelKey: MessageKey;
  flag: keyof EditFlags;
}

const COPY: EditCommand = { role: "copy", labelKey: "edit.copy", flag: "canCopy" };

// The Windows order (Notepad, Chromium): undo · redo, then the clipboard, then select all
const FIELD_MENU: ReadonlyArray<EditCommand | "separator"> = [
  { role: "undo", labelKey: "edit.undo", flag: "canUndo" },
  { role: "redo", labelKey: "edit.redo", flag: "canRedo" },
  "separator",
  { role: "cut", labelKey: "edit.cut", flag: "canCut" },
  COPY,
  { role: "paste", labelKey: "edit.paste", flag: "canPaste" },
  { role: "selectAll", labelKey: "edit.select-all", flag: "canSelectAll" },
];

function buildEditItem(command: EditCommand, flags: EditFlags, lang: AppLang): EditMenuItem {
  return { role: command.role, label: MESSAGES[lang][command.labelKey], enabled: flags[command.flag] };
}

/** The items for one right-click — empty means no menu (a link, an image or the bare page) */
export function buildContextMenuTemplate(target: ContextMenuTarget, lang: AppLang): ContextMenuItem[] {
  // Items the page cannot do right now stay greyed out rather than gone, as in Windows' own menus
  if (target.isEditable) return FIELD_MENU.map((line) => (line === "separator" ? { type: "separator" } : buildEditItem(line, target.editFlags, lang)));
  if (target.selectionText !== "") return [buildEditItem(COPY, target.editFlags, lang)];
  return [];
}
