// 닫기 훅 시험 — 열린 동안 바깥 누름 · Escape면 닫고(까닭과 함께), 안쪽 누름은 그대로, 닫힌 동안은 듣지 않는다.
import { act, useRef } from "react";
import { describe, expect, it, vi } from "vitest";

import { findTestId, installDomHarness, renderUi } from "@/test-utils/dom-harness";

import { useDismiss, type DismissReason } from "./use-dismiss";

installDomHarness();

interface ProbeProps {
  isOpen: boolean;
  onClose: (reason: DismissReason) => void;
}

function Probe({ isOpen, onClose }: ProbeProps) {
  const ref = useRef<HTMLDivElement | null>(null);
  useDismiss(ref, isOpen, onClose);
  return (
    <div>
      <div ref={ref} data-testid="inside">
        <button type="button" data-testid="inside-button">in</button>
      </div>
      <button type="button" data-testid="outside">out</button>
    </div>
  );
}

async function pressPointer(id: string) {
  await act(async () => {
    findTestId(id).dispatchEvent(new MouseEvent("pointerdown", { bubbles: true }));
  });
}

async function pressKey(key: string) {
  await act(async () => {
    document.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true }));
  });
}

describe("useDismiss", () => {
  it("closes on a press outside", async () => {
    const onClose = vi.fn();
    await renderUi(<Probe isOpen onClose={onClose} />);
    await pressPointer("outside");
    expect(onClose).toHaveBeenCalledWith("outside");
  });

  it("stays open on a press inside", async () => {
    const onClose = vi.fn();
    await renderUi(<Probe isOpen onClose={onClose} />);
    await pressPointer("inside-button");
    expect(onClose).not.toHaveBeenCalled();
  });

  it("closes on Escape", async () => {
    const onClose = vi.fn();
    await renderUi(<Probe isOpen onClose={onClose} />);
    await pressKey("Escape");
    expect(onClose).toHaveBeenCalledWith("escape");
  });

  it("leaves an Escape another widget already handled (CodeMirror closing its own popup)", async () => {
    const onClose = vi.fn();
    await renderUi(<Probe isOpen onClose={onClose} />);
    findTestId("outside").addEventListener("keydown", (event) => event.preventDefault());
    await act(async () => {
      findTestId("outside").dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true }));
    });
    expect(onClose).not.toHaveBeenCalled();
  });

  it("ignores other keys", async () => {
    const onClose = vi.fn();
    await renderUi(<Probe isOpen onClose={onClose} />);
    await pressKey("Enter");
    expect(onClose).not.toHaveBeenCalled();
  });

  it("does not listen while closed", async () => {
    const onClose = vi.fn();
    await renderUi(<Probe isOpen={false} onClose={onClose} />);
    await pressPointer("outside");
    await pressKey("Escape");
    expect(onClose).not.toHaveBeenCalled();
  });
});
