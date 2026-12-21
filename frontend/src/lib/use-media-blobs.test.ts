// 미리보기 그림 받기 시험 — 주소마다 한 번 인증 헤더로 받아 object URL을 꽂고, 못 받은 그림은 표시, 끝나면 놓는다.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { createMediaLoader } from "./use-media-blobs";

let urlCount = 0;
const createObjectURL = vi.fn(() => {
  urlCount += 1;
  return `blob:test/${urlCount}`;
});
const revokeObjectURL = vi.fn();

function makeRoot(html: string): HTMLElement {
  const root = document.createElement("div");
  root.innerHTML = html;
  document.body.append(root);
  return root;
}

function stubPictures(status = 200) {
  const fetchMock = vi.fn<typeof fetch>(async () =>
    status === 200 ? new Response(new Blob(["png"], { type: "image/png" }), { status }) : new Response("{}", { status }),
  );
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

async function settle() {
  await new Promise((resolve) => setTimeout(resolve, 0));
}

function readSources(root: HTMLElement): (string | null)[] {
  return Array.from(root.querySelectorAll("img"), (img) => img.getAttribute("src"));
}

const realUrl = { create: URL.createObjectURL, revoke: URL.revokeObjectURL }; // jsdom에는 없을 수 있다 — 시험 뒤 그대로 돌려놓는다

beforeEach(() => {
  urlCount = 0;
  createObjectURL.mockClear();
  revokeObjectURL.mockClear();
  URL.createObjectURL = createObjectURL;
  URL.revokeObjectURL = revokeObjectURL;
});

afterEach(() => {
  URL.createObjectURL = realUrl.create;
  URL.revokeObjectURL = realUrl.revoke;
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  document.body.replaceChildren();
});

describe("createMediaLoader", () => {
  it("loads each picture address once with the auth header and puts the object URL on every image", async () => {
    const fetchMock = stubPictures();
    const loader = createMediaLoader();
    const root = makeRoot(
      '<p><img class="md-img" data-asset-id="a 1" alt="x"><img class="md-icon" data-icon-key="goggles" alt="g"><img class="md-img" data-asset-id="a 1" alt="y"></p>',
    );
    loader.fill(root);
    await settle();

    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual(["/api/assets/a%201", "/api/icons/goggles/image"]);
    expect(new Headers(fetchMock.mock.calls[0][1]?.headers).get("X-Dev-User")).not.toBeNull();
    expect(readSources(root)).toEqual(["blob:test/1", "blob:test/2", "blob:test/1"]);

    root.innerHTML = '<img class="md-img" data-asset-id="a 1" alt="again">';
    loader.fill(root);
    expect(readSources(root)).toEqual(["blob:test/1"]);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("leaves images the server did not mark alone", async () => {
    const fetchMock = stubPictures();
    const root = makeRoot('<img class="md-other" data-icon-key="x" alt="x"><img alt="plain">');
    createMediaLoader().fill(root);
    await settle();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("marks a picture it could not load and does not ask for it again", async () => {
    const fetchMock = stubPictures(404);
    vi.spyOn(console, "warn").mockImplementation(() => {});
    const loader = createMediaLoader();
    const root = makeRoot('<img class="md-img" data-asset-id="gone" alt="x">');
    loader.fill(root);
    await settle();
    expect(root.querySelector("img")?.classList.contains("md-media-failed")).toBe(true);

    root.innerHTML = '<img class="md-img" data-asset-id="gone" alt="x">';
    loader.fill(root);
    expect(root.querySelector("img")?.classList.contains("md-media-failed")).toBe(true);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("revokes its object URLs on dispose and lets go of answers that come after", async () => {
    stubPictures();
    const loader = createMediaLoader();
    const root = makeRoot('<img class="md-img" data-asset-id="a1" alt="x">');
    loader.fill(root);
    await settle();
    loader.fill(makeRoot('<img class="md-img" data-asset-id="a2" alt="x">'));
    loader.dispose();
    await settle();

    expect(revokeObjectURL.mock.calls.map(([url]) => url).sort()).toEqual(["blob:test/1", "blob:test/2"]);
  });

  it("hands a loaded address to other readers and tells subscribers when it lands", async () => {
    const fetchMock = stubPictures();
    const loader = createMediaLoader();
    const listener = vi.fn();
    loader.subscribe(listener);
    expect(loader.getUrl("/api/icons/goggles/image")).toBeUndefined();

    loader.request("/api/icons/goggles/image");
    loader.request("/api/icons/goggles/image");
    await settle();
    expect(loader.getUrl("/api/icons/goggles/image")).toBe("blob:test/1");
    expect(listener).toHaveBeenCalledTimes(1);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("works again after dispose — React runs effects twice in development", async () => {
    const fetchMock = stubPictures();
    const loader = createMediaLoader();
    loader.fill(makeRoot('<img class="md-img" data-asset-id="a1" alt="x">'));
    await settle();
    loader.dispose();
    const root = makeRoot('<img class="md-img" data-asset-id="a1" alt="x">');
    loader.fill(root);
    await settle();
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(readSources(root)).toEqual(["blob:test/2"]);
  });
});
