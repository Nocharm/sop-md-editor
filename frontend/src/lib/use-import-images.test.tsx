// 그림 일꾼 시험 — 기한(Worker를 죽임) · 기한을 넘긴 그림은 탭이 기억해 다시 열어도 저절로 다시 하지 않음 · 올리기 실패는 바꾸기 실패와 다름 · 화면을 떠나면 끊음 · 어느 상태에서든 포기.
import { act, useState } from "react";
import { describe, expect, it, vi } from "vitest";

import { clickTestId, findTestId, installDomHarness, json, listCalls, renderUi, settle, stubApi } from "@/test-utils/dom-harness";
import { makeImportView } from "@/test-utils/import-fixtures";

import type { ImportImage, ImportView } from "./api-imports";
import type { ConvertResult } from "./metafile";
import { useImportImages } from "./use-import-images";

installDomHarness();

const EMF: ImportImage = { asset_id: "a-emf", kind: "emf", needs_png: true, width_mm: 30, url: "/x" };
const PNG = { png: new Blob(["png"], { type: "image/png" }) };

type Convert = (bytes: ArrayBuffer, kind: ImportImage["kind"], signal?: AbortSignal) => Promise<ConvertResult>;

function Host({ images, onView, convert, deadlineMs }: { images: ImportImage[]; onView: (view: ImportView) => void; convert: Convert; deadlineMs: number }) {
  const work = useImportImages(1, images, onView, convert, deadlineMs);
  return (
    <div>
      <output data-testid="status">{JSON.stringify(work.statuses)}</output>
      <output data-testid="failures">{JSON.stringify(work.failures)}</output>
      <output data-testid="redrawn">{work.redrawnCount}</output>
      <button data-testid="retry" onClick={() => work.retry("a-emf")} />
      <button data-testid="skip" onClick={() => void work.skip("a-emf")} />
    </div>
  );
}

function Page({ convert, onView = vi.fn(), deadlineMs = 15000 }: { convert: Convert; onView?: (view: ImportView) => void; deadlineMs?: number }) {
  const [isShown, setIsShown] = useState(true);
  return (
    <>
      <button data-testid="leave" onClick={() => setIsShown(false)} />
      <button data-testid="return" onClick={() => setIsShown(true)} />
      {isShown ? <Host images={[EMF]} onView={onView} convert={convert} deadlineMs={deadlineMs} /> : null}
    </>
  );
}

const read = (id: string) => findTestId(id).textContent;
const never: Convert = (_bytes, _kind, signal) => new Promise((resolve) => signal?.addEventListener("abort", () => resolve({ failure: "aborted" })));
const baseRoutes = { "GET /api/imports/1/images/a-emf": () => new Response(new Uint8Array([1, 2])) };

describe("useImportImages", () => {
  it("stops a picture at the deadline, says it timed out, and remembers it in this tab", async () => {
    stubApi(baseRoutes);
    await renderUi(<Page convert={never} deadlineMs={20} />);
    await act(async () => new Promise((resolve) => setTimeout(resolve, 60)));
    expect(JSON.parse(read("status") ?? "{}")).toEqual({ "a-emf": "failed" });
    expect(JSON.parse(read("failures") ?? "{}")).toEqual({ "a-emf": "timeout" });
    expect(window.sessionStorage.getItem("smde.importImageTimeout.1.1")).toBe('["a-emf"]');
  });

  it("does not try a picture that already timed out again when the screen is opened again", async () => {
    stubApi(baseRoutes);
    window.sessionStorage.setItem("smde.importImageTimeout.1.1", '["a-emf"]');
    const convert = vi.fn(never);
    await renderUi(<Page convert={convert} />);
    await settle();
    expect(convert).not.toHaveBeenCalled();
    expect(JSON.parse(read("status") ?? "{}")).toEqual({ "a-emf": "failed" });
    expect(JSON.parse(read("failures") ?? "{}")).toEqual({ "a-emf": "timeout" });
  });

  it("tries again only when asked, and forgets the timeout then", async () => {
    stubApi({ ...baseRoutes, "PUT /api/imports/1/images/a-emf": () => json(200, makeImportView()) });
    window.sessionStorage.setItem("smde.importImageTimeout.1.1", '["a-emf"]');
    const convert = vi.fn(async () => PNG);
    await renderUi(<Page convert={convert} />);
    await clickTestId("retry");
    await settle();
    expect(convert).toHaveBeenCalledOnce();
    expect(window.sessionStorage.getItem("smde.importImageTimeout.1.1")).toBeNull();
  });

  it("kills the running conversion when the screen is left", async () => {
    stubApi(baseRoutes);
    let signal: AbortSignal | undefined;
    await renderUi(
      <Page
        convert={(_bytes, _kind, given) => {
          signal = given;
          return never(_bytes, _kind, given);
        }}
      />,
    );
    await settle();
    expect(signal?.aborted).toBe(false);
    await clickTestId("leave");
    expect(signal?.aborted).toBe(true);
  });

  it("does not take a conversion that was cut by leaving for a failed picture", async () => {
    stubApi(baseRoutes);
    await renderUi(<Page convert={never} />);
    await settle();
    await clickTestId("leave");
    await clickTestId("return");
    await settle();
    expect(JSON.parse(read("status") ?? "{}")["a-emf"]).toBe("converting"); // 다시 처음부터 — 실패로 치지 않는다
  });

  it("calls a refused upload an upload failure with the server's reason, not a failed picture — and does not touch the memory of timeouts", async () => {
    const refusal = () => json(422, { detail: { code: "image_invalid" } });
    stubApi({ ...baseRoutes, "PUT /api/imports/1/images/a-emf": refusal, "GET /api/imports/1": () => json(200, makeImportView({ images: [EMF], images_pending: 1 })) });
    await renderUi(<Page convert={async () => PNG} />);
    await settle();
    expect(JSON.parse(read("status") ?? "{}")).toEqual({ "a-emf": "upload_failed" });
    expect(window.sessionStorage.getItem("smde.importImageTimeout.1.1")).toBeNull();
  });

  it("reads the import again when the upload answer is lost, and counts the picture as done if the server got it", async () => {
    const onView = vi.fn();
    const fetchMock = stubApi({
      ...baseRoutes,
      "PUT /api/imports/1/images/a-emf": () => json(502, { detail: "bad gateway" }),
      "GET /api/imports/1": () => json(200, makeImportView({ images: [], images_pending: 0 })), // 서버는 이미 받았다
    });
    await renderUi(<Page convert={async () => PNG} onView={onView} />);
    await settle();
    expect(listCalls(fetchMock)).toContain("GET /api/imports/1");
    expect(onView).toHaveBeenCalledOnce();
    expect(JSON.parse(read("status") ?? "{}")).toEqual({});
    expect(read("redrawn")).toBe("1");
  });

  it("lets the person give a picture up while it is still converting, and kills that conversion", async () => {
    let signal: AbortSignal | undefined;
    const onView = vi.fn();
    stubApi({ ...baseRoutes, "DELETE /api/imports/1/images/a-emf": () => json(200, makeImportView({ images: [], images_pending: 0 })) });
    await renderUi(
      <Page
        onView={onView}
        convert={(_bytes, _kind, given) => {
          signal = given;
          return never(_bytes, _kind, given);
        }}
      />,
    );
    await settle();
    await clickTestId("skip");
    expect(signal?.aborted).toBe(true);
    expect(onView).toHaveBeenCalledOnce();
  });
});
