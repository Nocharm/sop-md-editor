// 창 시험 — 부모가 창을 거둘 때 먼저 닫는다(close). 열린 채 DOM에서 빠지면 브라우저가 연 단추로 포커스를 돌려주지 않고 body에 둔다.
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";

import { clickTestId, hasTestId, installDomHarness, renderUi } from "@/test-utils/dom-harness";

import { Modal } from "./modal";

installDomHarness();

function Probe() {
  const [isOpen, setIsOpen] = useState(true);
  return (
    <>
      <button type="button" data-testid="probe-open" onClick={() => setIsOpen(true)}>
        open
      </button>
      {isOpen ? (
        <Modal title="Probe" testId="probe-modal" onClose={() => setIsOpen(false)}>
          body
        </Modal>
      ) : null}
    </>
  );
}

describe("Modal", () => {
  it("closes the dialog before it leaves the page, so the browser returns the focus to the opener", async () => {
    const closed = vi.spyOn(HTMLDialogElement.prototype, "close");
    await renderUi(<Probe />);
    expect(hasTestId("probe-modal")).toBe(true);
    await clickTestId("probe-modal-close");
    expect(hasTestId("probe-modal")).toBe(false);
    expect(closed).toHaveBeenCalledTimes(1);
    closed.mockRestore();
  });
});
