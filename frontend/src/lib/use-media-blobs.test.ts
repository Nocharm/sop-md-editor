// 미리보기 그림 받기 시험 — 주소마다 한 번 인증 헤더로 받아 PNG는 object URL · SVG는 data: URL을 꽂고, 못 받은 그림은 표시, 끝나면 놓는다.
// 답은 Content-Type 머리로 종류를 준다 — jsdom의 Blob을 Response 본문에 넣으면 Node가 "[object Blob]" 글로 바꿔 종류를 잃는다.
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
    status === 200 ? new Response("png", { status, headers: { "Content-Type": "image/png" } }) : new Response("{}", { status }),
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

  it("gives an SVG a data: URL, not a blob: URL that would carry the app's origin, and revokes only blob: URLs", async () => {
    const svg = "<svg xmlns='http://www.w3.org/2000/svg'/>";
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>(async (input) =>
        new Response(String(input).includes("vector") ? svg : "png", {
          status: 200,
          headers: { "Content-Type": String(input).includes("vector") ? "image/svg+xml" : "image/png" },
        }),
      ),
    );
    const loader = createMediaLoader();
    const root = makeRoot('<img class="md-icon" data-icon-key="vector" alt="v"><img class="md-icon" data-icon-key="mark" alt="m">');
    loader.fill(root);
    // FileReader가 끝나는 때는 틱 수로 정해지지 않는다 — 두 그림이 꽂힐 때까지 기다린다
    await vi.waitFor(() => expect(readSources(root)).toEqual([`data:image/svg+xml;base64,${btoa(svg)}`, "blob:test/1"]));
    expect(createObjectURL).toHaveBeenCalledTimes(1);
    loader.dispose();
    expect(revokeObjectURL.mock.calls.map(([url]) => url)).toEqual(["blob:test/1"]);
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

describe("createMediaLoader — reload", () => {
  it("fetches only that picture again, puts the new object URL on its images and lets go of the old one", async () => {
    const fetchMock = stubPictures();
    const loader = createMediaLoader();
    const root = makeRoot('<p><img class="md-img" data-asset-id="a1" alt="x"><img class="md-img" data-asset-id="a2" alt="y"></p>');
    loader.fill(root);
    await settle();
    expect(readSources(root)).toEqual(["blob:test/1", "blob:test/2"]);
    loader.reload("/api/assets/a1");
    await settle();
    expect(fetchMock.mock.calls.map(([input]) => String(input))).toEqual(["/api/assets/a1", "/api/assets/a2", "/api/assets/a1"]);
    expect(readSources(root)).toEqual(["blob:test/3", "blob:test/2"]);
    expect(revokeObjectURL).toHaveBeenCalledWith("blob:test/1");
    expect(revokeObjectURL).not.toHaveBeenCalledWith("blob:test/2");
  });

  it("does not let the late answer of an older fetch cover the newer one, and lets that older URL go", async () => {
    const answers: ((response: Response) => void)[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(() => new Promise<Response>((resolve) => answers.push(resolve))),
    );
    const loader = createMediaLoader();
    const root = makeRoot('<img class="md-img" data-asset-id="a1" alt="x">');
    loader.fill(root); // 첫 받기
    loader.reload("/api/assets/a1"); // 그림이 바뀌었다 — 둘째 받기
    const png = () => new Response("png", { status: 200, headers: { "Content-Type": "image/png" } });
    answers[1](png()); // 새 것이 먼저 온다
    await settle();
    expect(readSources(root)).toEqual(["blob:test/1"]);
    answers[0](png()); // 옛 것이 늦게 온다
    await settle();
    expect(readSources(root)).toEqual(["blob:test/1"]);
    expect(revokeObjectURL).toHaveBeenCalledWith("blob:test/2");
  });

  it("clears the failed mark once the picture arrives", async () => {
    let ok = false;
    vi.stubGlobal("fetch", vi.fn(async () => (ok ? new Response("png", { status: 200, headers: { "Content-Type": "image/png" } }) : new Response("{}", { status: 404 }))));
    const loader = createMediaLoader();
    const root = makeRoot('<img class="md-img" data-asset-id="a1" alt="x">');
    loader.fill(root);
    await settle();
    expect(root.querySelector("img")?.classList.contains("md-media-failed")).toBe(true);
    ok = true;
    loader.reload("/api/assets/a1");
    await settle();
    expect(root.querySelector("img")?.classList.contains("md-media-failed")).toBe(false);
    expect(readSources(root)).toEqual(["blob:test/1"]);
  });
});
