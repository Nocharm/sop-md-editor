// context-menu 시험 — 앱 창 오른쪽 클릭 메뉴: 글을 쓰는 칸이면 편집 항목(켜짐은 editFlags), 페이지에서 고른 글이면 복사만, 그 밖은 없음, 이동 · 링크 · 검사 항목은 없음, 문구는 en · ko.
import { describe, expect, it } from "vitest";

import { buildContextMenuTemplate, type ContextMenuTarget, type EditFlags } from "../src/context-menu";

const ALL_ON: EditFlags = { canUndo: true, canRedo: true, canCut: true, canCopy: true, canPaste: true, canSelectAll: true };
const ALL_OFF: EditFlags = { canUndo: false, canRedo: false, canCut: false, canCopy: false, canPaste: false, canSelectAll: false };
const EDIT_ROLES = ["undo", "redo", "cut", "copy", "paste", "selectAll"];

function makeTarget(overrides: Partial<ContextMenuTarget> = {}): ContextMenuTarget {
  return { isEditable: false, selectionText: "", editFlags: ALL_OFF, ...overrides };
}

/** Electron sends more than the menu reads — a link or an image under the cursor must not add an item */
function addPageDetails(target: ContextMenuTarget): ContextMenuTarget {
  const params = {
    ...target,
    linkURL: "http://10.0.0.5:8080/documents/7",
    linkText: "SOP-001",
    srcURL: "http://10.0.0.5:8080/logo.png",
    mediaType: "image",
    pageURL: "http://10.0.0.5:8080/",
  };
  return params;
}

describe("buildContextMenuTemplate", () => {
  it("offers the edit items in a field the person types in, in the Windows order", () => {
    expect(buildContextMenuTemplate(makeTarget({ isEditable: true, editFlags: ALL_ON }), "en")).toEqual([
      { role: "undo", label: "Undo", enabled: true },
      { role: "redo", label: "Redo", enabled: true },
      { type: "separator" },
      { role: "cut", label: "Cut", enabled: true },
      { role: "copy", label: "Copy", enabled: true },
      { role: "paste", label: "Paste", enabled: true },
      { role: "selectAll", label: "Select all", enabled: true },
    ]);
  });

  it("turns each edit item on only when the page says it can", () => {
    const roleByFlag: Record<keyof EditFlags, string> = { canUndo: "undo", canRedo: "redo", canCut: "cut", canCopy: "copy", canPaste: "paste", canSelectAll: "selectAll" };
    for (const [flag, role] of Object.entries(roleByFlag)) {
      const items = buildContextMenuTemplate(makeTarget({ isEditable: true, editFlags: { ...ALL_OFF, [flag]: true } }), "en");
      const enabledRoles = items.flatMap((item) => ("role" in item && item.enabled ? [item.role] : []));
      expect(enabledRoles, flag).toEqual([role]);
    }
  });

  it("still shows the edit items, greyed out, in a field where nothing can be done yet", () => {
    const items = buildContextMenuTemplate(makeTarget({ isEditable: true }), "en");
    expect(items).toHaveLength(7);
    expect(items.filter((item) => "role" in item && item.enabled)).toEqual([]);
  });

  it("offers only Copy for text selected on the page", () => {
    const target = makeTarget({ selectionText: "Step 1. Scope", editFlags: { ...ALL_OFF, canCopy: true, canSelectAll: true } });
    expect(buildContextMenuTemplate(target, "en")).toEqual([{ role: "copy", label: "Copy", enabled: true }]);
    expect(buildContextMenuTemplate(addPageDetails(target), "en")).toEqual([{ role: "copy", label: "Copy", enabled: true }]);
  });

  it("offers nothing on the bare page, a link or an image", () => {
    const targets = [makeTarget(), makeTarget({ editFlags: ALL_ON }), addPageDetails(makeTarget({ editFlags: { ...ALL_OFF, canSelectAll: true } }))];
    for (const target of targets) expect(buildContextMenuTemplate(target, "en")).toEqual([]);
  });

  it("never offers an item that navigates, opens a link or inspects", () => {
    const targets = [addPageDetails(makeTarget({ isEditable: true, editFlags: ALL_ON })), addPageDetails(makeTarget({ selectionText: "SOP-001", editFlags: ALL_ON }))];
    for (const target of targets) {
      for (const item of buildContextMenuTemplate(target, "en")) {
        if ("type" in item) {
          expect(item).toEqual({ type: "separator" });
          continue;
        }
        expect(Object.keys(item).sort()).toEqual(["enabled", "label", "role"]); // no click, no submenu, no link or inspect item
        expect(EDIT_ROLES).toContain(item.role);
      }
    }
  });

  it("speaks Korean on a Korean Windows", () => {
    const labels = buildContextMenuTemplate(makeTarget({ isEditable: true, editFlags: ALL_ON }), "ko").flatMap((item) => ("label" in item ? [item.label] : []));
    expect(labels).toEqual(["실행 취소", "다시 실행", "잘라내기", "복사", "붙여넣기", "모두 선택"]);
    expect(buildContextMenuTemplate(makeTarget({ selectionText: "1. 목적", editFlags: { ...ALL_OFF, canCopy: true } }), "ko")).toEqual([
      { role: "copy", label: "복사", enabled: true },
    ]);
  });
});
