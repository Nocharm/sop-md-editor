// 떠 있는 메뉴 시험 — Tab으로 판 밖에 나가면 닫고, 판 안에서 옮기면 그대로, 항목이 닫으면 포커스를 연 단추로(그 항목이 연 창이 닫힌 뒤 포커스가 body로 가지 않게).
import { act } from "react";
import { describe, expect, it } from "vitest";

import { clickTestId, findTestId, hasTestId, installDomHarness, renderUi } from "@/test-utils/dom-harness";

import { Menu } from "./menu";

installDomHarness();

function Probe() {
  return (
    <div>
      <Menu
        testId="probe-menu"
        label="Probe"
        trigger={(props) => (
          <button type="button" {...props} data-testid="probe-trigger">
            open
          </button>
        )}
      >
        {(close) => (
          <>
            <button type="button" data-testid="probe-first">
              first
            </button>
            <button type="button" data-testid="probe-item" onClick={close}>
              item
            </button>
          </>
        )}
      </Menu>
      <button type="button" data-testid="probe-outside">
        outside
      </button>
    </div>
  );
}

async function moveFocus(id: string) {
  await act(async () => {
    findTestId(id).focus();
  });
}

describe("Menu", () => {
  it("closes when the focus leaves the menu (Tab past the last item)", async () => {
    await renderUi(<Probe />);
    await clickTestId("probe-trigger");
    await moveFocus("probe-item");
    await moveFocus("probe-outside");
    expect(hasTestId("probe-menu")).toBe(false);
    expect(document.activeElement).toBe(findTestId("probe-outside"));
  });

  it("stays open while the focus moves inside it", async () => {
    await renderUi(<Probe />);
    await clickTestId("probe-trigger");
    await moveFocus("probe-trigger");
    await moveFocus("probe-first");
    await moveFocus("probe-item");
    expect(hasTestId("probe-menu")).toBe(true);
  });

  it("stays open when the focus goes nowhere (a press on empty space, or Safari)", async () => {
    await renderUi(<Probe />);
    await clickTestId("probe-trigger");
    await moveFocus("probe-item");
    await act(async () => {
      findTestId("probe-item").blur(); // relatedTarget 없음 — 바깥 누름이 맡는다
    });
    expect(hasTestId("probe-menu")).toBe(true);
  });

  it("gives the focus back to the trigger when an item closes it with the focus on the page (Safari does not focus pressed buttons)", async () => {
    await renderUi(<Probe />);
    await clickTestId("probe-trigger");
    (document.activeElement as HTMLElement | null)?.blur();
    await clickTestId("probe-item");
    expect(document.activeElement).toBe(findTestId("probe-trigger"));
  });

  it("gives the focus back to the trigger when an item closes it", async () => {
    await renderUi(<Probe />);
    await clickTestId("probe-trigger");
    await moveFocus("probe-item");
    await clickTestId("probe-item");
    expect(hasTestId("probe-menu")).toBe(false);
    expect(document.activeElement).toBe(findTestId("probe-trigger"));
  });
});
