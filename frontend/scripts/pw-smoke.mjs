// End-to-end smoke for the one-language loop (phase 1, T18) — eight steps on one shared state, system Chrome, data-testid locators.
// Needs: backend on :8787 (fresh sqlite, AUTH_MODE=dev, APP_SYSADMINS=dev.admin) and frontend on :3787. See scripts/README.md.
// Run: node frontend/scripts/pw-smoke.mjs   (BASE_URL, HEADED=1)
import { mkdirSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { deflateSync } from "node:zlib";

import { chromium } from "playwright-core";

const BASE_URL = (process.env.BASE_URL ?? "http://localhost:3787").replace(/\/$/, "");
const REPO_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const SHOT_DIR = join(REPO_ROOT, ".dev", "smoke");
const SHOTS = process.env.SHOTS === "1"; // SHOTS=1: also keep a screenshot of each step's screen in .dev/smoke/shots (for reports)
const TIMEOUT_MS = 15_000;
const SAVE_TIMEOUT_MS = 25_000; // autosave waits 3 s of quiet, then the request
const RUN_TAG = String(Date.now() % 1_000_000);
const DOC_TITLE = "Smoke SOP " + RUN_TAG;
const DOC_NO = "SOP-SMK-" + RUN_TAG;
const TEAM_MARK = "TAB-B-EDIT";
const LOCAL_MARK = "TAB-A-EDIT";

// ---------- a tiny PNG without dependencies (zlib + CRC32, like backend tests/images.py make_png) ----------

const CRC_TABLE = Array.from({ length: 256 }, (_, n) => {
  let c = n;
  for (let k = 0; k < 8; k += 1) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
  return c >>> 0;
});

function crc32(buffer) {
  let crc = 0xffffffff;
  for (const byte of buffer) crc = CRC_TABLE[(crc ^ byte) & 0xff] ^ (crc >>> 8);
  return (crc ^ 0xffffffff) >>> 0;
}

function pngChunk(kind, body) {
  const length = Buffer.alloc(4);
  length.writeUInt32BE(body.length);
  const typed = Buffer.concat([Buffer.from(kind, "ascii"), body]);
  const crc = Buffer.alloc(4);
  crc.writeUInt32BE(crc32(typed));
  return Buffer.concat([length, typed, crc]);
}

function makePng(width, height) {
  const header = Buffer.alloc(13);
  header.writeUInt32BE(width, 0);
  header.writeUInt32BE(height, 4);
  header.set([8, 2, 0, 0, 0], 8); // 8-bit RGB, no interlace
  const row = Buffer.concat([Buffer.from([0]), Buffer.from(Array.from({ length: width }, () => [0xff, 0x00, 0x00]).flat())]);
  const pixels = Buffer.concat(Array.from({ length: height }, () => row));
  return Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    pngChunk("IHDR", header),
    pngChunk("IDAT", deflateSync(pixels)),
    pngChunk("IEND", Buffer.alloc(0)),
  ]);
}

const TEMP_DIR = mkdtempSync(join(tmpdir(), "smde-smoke-"));
const ICON_FILE = join(TEMP_DIR, "goggles.png");
const IMAGE_FILE = join(TEMP_DIR, "figure.png");
writeFileSync(ICON_FILE, makePng(16, 16));
writeFileSync(IMAGE_FILE, makePng(32, 32));

// ---------- helpers ----------

const state = { browser: null, contexts: [], page: null, docId: 0, rev1: 0, rev2: 0 };

function byId(page, id) {
  return page.getByTestId(id);
}

async function openUser(loginId) {
  const context = await state.browser.newContext({ viewport: { width: 1600, height: 1000 }, acceptDownloads: true });
  await context.addInitScript(
    ([user]) => {
      window.localStorage.setItem("smde.devUser", user);
      window.localStorage.setItem("smde.lang", "en"); // the checks below read the English messages
    },
    [loginId],
  );
  await context.grantPermissions(["clipboard-read", "clipboard-write"], { origin: BASE_URL });
  context.setDefaultTimeout(TIMEOUT_MS);
  state.contexts.push(context);
  return context;
}

function assert(condition, message) {
  if (!condition) throw new Error(message);
}

function editorUrl(revisionId) {
  return BASE_URL + "/documents/" + state.docId + "/revisions/" + revisionId;
}

async function readServerSource(context, loginId, revisionId) {
  const response = await context.request.get(BASE_URL + "/api/revisions/" + revisionId + "/sources/ko", { headers: { "X-Dev-User": loginId } });
  assert(response.ok(), "GET source " + revisionId + " answered " + response.status());
  return (await response.json()).source;
}

async function waitSaveState(page, wanted, timeout = SAVE_TIMEOUT_MS) {
  await page.waitForFunction(
    (states) => {
      const element = document.querySelector('[data-testid="editor-save-status"]');
      return element !== null && states.includes(element.getAttribute("data-state"));
    },
    wanted,
    { timeout },
  );
}

// after an edit: the status must leave "idle" (the edit was seen) and come back to "idle" (Saved)
async function waitSavedAfterEdit(page) {
  await waitSaveState(page, ["dirty", "saving", "saving-dirty"], 5_000);
  await waitSaveState(page, ["idle"]);
}

async function waitAttribute(page, testId, attribute, value, timeout = TIMEOUT_MS) {
  await page.waitForFunction(
    ([id, name, wanted]) => document.querySelector('[data-testid="' + id + '"]')?.getAttribute(name) === wanted,
    [testId, attribute, value],
    { timeout },
  );
}

async function shoot(page, label) {
  if (!SHOTS || page.isClosed()) return;
  mkdirSync(join(SHOT_DIR, "shots"), { recursive: true });
  await page.screenshot({ path: join(SHOT_DIR, "shots", label + ".png") });
}

async function focusEditorEnd(page) {
  await byId(page, "editor-source").locator(".cm-content").click();
  await page.keyboard.press("ControlOrMeta+End");
}

async function readEditorText(page) {
  return byId(page, "editor-source").locator(".cm-content").innerText();
}

async function openEditor(page, revisionId) {
  await page.goto(editorUrl(revisionId));
  await byId(page, "editor-source").waitFor();
  await byId(page, "revision-state").waitFor();
}

async function selectHeading(page, level, text) {
  await byId(page, "insert-heading").selectOption(String(level));
  await page.keyboard.type(text);
}

// ---------- steps ----------

async function step1NewDocument() {
  const context = await openUser("qa.member");
  state.qa = context;
  const page = await context.newPage();
  state.page = page;
  await page.goto(BASE_URL + "/");
  await byId(page, "new-doc-open").click();
  await byId(page, "new-doc-modal").waitFor();
  await page.waitForFunction(() => (document.querySelector('[data-testid="new-doc-kind"]')?.options.length ?? 0) > 1);
  await byId(page, "new-doc-kind").selectOption({ label: "SOP" });
  await byId(page, "new-doc-lang-ko").check();
  await byId(page, "new-doc-title").fill(DOC_TITLE);
  await byId(page, "new-doc-submit").click();
  await page.waitForURL(/\/documents\/\d+\/revisions\/\d+/);
  const found = /\/documents\/(\d+)\/revisions\/(\d+)/.exec(page.url());
  assert(found, "no document / revision id in " + page.url());
  state.docId = Number(found[1]);
  state.rev1 = Number(found[2]);
  await byId(page, "editor-source").waitFor();
  await waitAttribute(page, "revision-state", "data-state", "draft");
  await byId(page, "rail-me").click(); // dev 사용자 고르기는 왼쪽 막대의 "나" 메뉴 안
  const devUser = await byId(page, "rail-dev-user").inputValue();
  await page.keyboard.press("Escape");
  await byId(page, "rail-me-menu").waitFor({ state: "detached" });
  assert(devUser === "qa.member", "dev user is " + devUser);
  const source = await readServerSource(context, "qa.member", state.rev1);
  assert(source.includes(DOC_TITLE), "the new source does not carry the title");
}

async function step2InsertBlocks() {
  const page = state.page;
  await focusEditorEnd(page);
  await selectHeading(page, 1, "5 Records");
  await focusEditorEnd(page);
  await selectHeading(page, 2, "5.1 General rules");
  // Why box from the toolbar, then type inside it; the icon goes into the same line, inside the box
  await byId(page, "insert-why").click();
  await page.keyboard.type("Goggles protect the eyes. ");
  // icon: picker -> register (provisional) -> inserted as :icon[goggles] at the cursor
  await byId(page, "insert-icon").click();
  await byId(page, "icon-picker").waitFor();
  await byId(page, "icon-register-open").click();
  await byId(page, "icon-register").waitFor();
  await byId(page, "icon-register-key").fill("goggles");
  await byId(page, "icon-register-name-ko").fill("보안경");
  await byId(page, "icon-register-name-en").fill("Goggles");
  await byId(page, "icon-register-file").setInputFiles(ICON_FILE);
  await byId(page, "icon-register-submit").click();
  await byId(page, "icon-register").waitFor({ state: "detached" });
  await focusEditorEnd(page);
  // 2x3 table with a merged body cell (the grid refuses a merge across header and body)
  await byId(page, "insert-table").click();
  await byId(page, "table-grid").waitFor();
  await byId(page, "table-grid-rows").fill("2");
  await byId(page, "table-grid-cols").fill("3");
  await byId(page, "table-grid-create").click();
  await byId(page, "table-grid-cell-1-0").click();
  await byId(page, "table-grid-cell-1-1").click({ modifiers: ["Shift"] });
  await byId(page, "table-grid-merge").click();
  assert((await byId(page, "table-grid-merge-refused").count()) === 0, "the grid refused the merge");
  await byId(page, "table-grid-cell-0-0").fill("Head A");
  await byId(page, "table-grid-cell-0-1").fill("Head B");
  await byId(page, "table-grid-cell-0-2").fill("Head C");
  await byId(page, "table-grid-cell-1-0").fill("Merged body");
  await byId(page, "table-grid-cell-1-2").fill("Body C");
  await byId(page, "table-grid-apply").click();
  await byId(page, "table-grid").waitFor({ state: "detached" });
  await focusEditorEnd(page);
  // figure: upload as the document's asset — the picture helper sits in the "+ Insert" menu
  await byId(page, "insert-more").click();
  await byId(page, "insert-image").click();
  await byId(page, "image-dialog").waitFor();
  await byId(page, "image-dialog-file").setInputFiles(IMAGE_FILE);
  await byId(page, "image-dialog-caption").fill("Smoke figure");
  await byId(page, "image-dialog-submit").click();
  await byId(page, "image-dialog").waitFor({ state: "detached" });

  await waitSaveState(page, ["idle"]);
  const saved = await readServerSource(state.qa, "qa.member", state.rev1);
  for (const needle of ["# 5 Records", "## 5.1 General rules", "::: why", "Goggles protect the eyes.", ":icon[goggles]", "(asset:", "Merged body"]) {
    assert(saved.includes(needle), "the saved source lacks: " + needle);
  }
  const preview = byId(page, "preview-pane");
  await preview.locator('td[colspan="2"]').first().waitFor();
  await preview.locator(".md-box-why").first().waitFor();
  // the box holds its text and icon only: the table and the figure come after the closing :::
  await preview.locator('.md-box-why img.md-icon[data-icon-key="goggles"]').first().waitFor();
  assert((await preview.locator(".md-box-why table, .md-box-why img.md-img").count()) === 0, "the table or the figure ended up inside the Why box (box not closed)");
  for (const selector of ['img.md-icon[data-icon-key="goggles"]', "img.md-img"]) {
    await page.waitForFunction(
      (css) => {
        const image = document.querySelector('[data-testid="preview-pane"] ' + css);
        return image !== null && image.complete && image.naturalWidth > 0;
      },
      selector,
    );
  }
}

async function step3Renumber() {
  const page = state.page;
  await focusEditorEnd(page);
  await selectHeading(page, 2, "9.9 Wrong number");
  await byId(page, "check-pill").click();
  const issue = byId(page, "check-panel").getByText(/Out of order/);
  await issue.first().waitFor();
  await byId(page, "renumber-run").click();
  // pressing outside closes the checks panel: open it again so "hidden" means the check went away, not the panel
  await byId(page, "check-panel").waitFor({ state: "detached" });
  await byId(page, "check-pill").click();
  await byId(page, "check-panel").waitFor();
  await issue.first().waitFor({ state: "hidden" });
  const text = await readEditorText(page);
  assert(!text.includes("9.9"), "the wrong number is still in the source");
  assert(text.includes("5.2 Wrong number"), "the heading was not renumbered to 5.2");
  await waitSavedAfterEdit(page);
}

async function step4Conflict() {
  const pageA = state.page;
  const pageB = await state.qa.newPage();
  try {
    await openEditor(pageB, state.rev1);
    await focusEditorEnd(pageB);
    await pageB.keyboard.press("Enter");
    await pageB.keyboard.press("Enter");
    await pageB.keyboard.type(TEAM_MARK);
    await waitSavedAfterEdit(pageB);
    assert((await readServerSource(state.qa, "qa.member", state.rev1)).includes(TEAM_MARK), "the second tab's edit did not reach the server");

    await focusEditorEnd(pageA);
    await pageA.keyboard.press("Enter");
    await pageA.keyboard.press("Enter");
    await pageA.keyboard.type(LOCAL_MARK);
    await byId(pageA, "editor-conflict").waitFor({ timeout: SAVE_TIMEOUT_MS });
    await waitAttribute(pageA, "editor-save-status", "data-state", "conflict");
    await byId(pageA, "editor-conflict-copy").click();
    await byId(pageA, "editor-conflict-copy-result").waitFor();
    await shoot(pageA, "4a-conflict-banner");
    const copied = await pageA.evaluate(() => navigator.clipboard.readText()).catch(() => null); // null: the browser refused reading back; the result line above is then the check
    assert(copied === null || copied.includes(LOCAL_MARK), "the copied text is not the local editor text");
    await byId(pageA, "editor-conflict-reload").click();
    await byId(pageA, "editor-conflict-confirm").waitFor();
    await byId(pageA, "editor-conflict-confirm-ok").click();
    await byId(pageA, "editor-conflict").waitFor({ state: "detached" });
    await waitSaveState(pageA, ["idle"]);
    await byId(pageA, "editor-source").locator(".cm-content").getByText(TEAM_MARK).waitFor();
    assert(!(await readEditorText(pageA)).includes(LOCAL_MARK), "the discarded local edit is still shown");
  } finally {
    await pageB.close();
  }
}

async function step5ReadOnlyOtherUser() {
  const context = await openUser("prod.member");
  const page = await context.newPage();
  state.page = page;
  await openEditor(page, state.rev1);
  await waitAttribute(page, "editor-save-status", "data-state", "readonly");
  const reason = await byId(page, "editor-readonly-reason").innerText();
  assert(/Only the author/.test(reason), "unexpected read-only reason: " + reason);
  assert(await byId(page, "insert-why").isDisabled(), "the insert toolbar is still enabled");
  assert(await byId(page, "renumber-run").isDisabled(), "Renumber is still enabled");
  assert((await byId(page, "revision-action-freeze").count()) === 0, "a non-author is offered Freeze");
  assert((await readEditorText(page)).includes(TEAM_MARK), "the read-only view does not show the saved source");
  await shoot(page, "5a-read-only-view");
  await context.close();
  state.page = (await state.qa.pages()).find((candidate) => !candidate.isClosed()) ?? state.page;
}

async function step6PdfDraft() {
  const page = state.page;
  const [download] = await Promise.all([page.waitForEvent("download", { timeout: 60_000 }), byId(page, "pdf-download").click()]);
  const name = download.suggestedFilename();
  assert(name.includes("_DRAFT"), "the PDF file name has no _DRAFT: " + name);
  const path = await download.path();
  assert(path !== null, "the download has no file");
  const head = readFileSync(path).subarray(0, 5).toString("latin1");
  assert(head === "%PDF-", "the file does not start with %PDF: " + JSON.stringify(head));
}

async function fillFrontMatter(page) {
  // line 2 is doc_no: "" and line 6 is rev: "" in the skeleton — type before the closing quote
  await byId(page, "editor-source").locator(".cm-content").click();
  await page.keyboard.press("ControlOrMeta+Home");
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("End");
  await page.keyboard.press("ArrowLeft");
  await page.keyboard.type(DOC_NO);
  for (let step = 0; step < 4; step += 1) await page.keyboard.press("ArrowDown");
  await page.keyboard.press("End");
  await page.keyboard.press("ArrowLeft");
  await page.keyboard.type("1");
  await waitSavedAfterEdit(page);
  const saved = await readServerSource(state.qa, "qa.member", state.rev1);
  assert(saved.includes('doc_no: "' + DOC_NO + '"') && /rev: "1"/.test(saved), "the front matter was not filled as intended");
}

async function clickFreeze(page) {
  await byId(page, "revision-action-freeze").click();
  const handle = await page.waitForFunction(() => {
    if (document.querySelector('[data-testid="freeze-blocked"]')) return "blocked";
    return document.querySelector('[data-testid="revision-state"]')?.getAttribute("data-state") === "frozen" ? "frozen" : false;
  });
  return handle.jsonValue();
}

async function step7FreezePublishNextCompare() {
  const page = state.page;
  let outcome = await clickFreeze(page);
  if (outcome === "blocked") {
    await shoot(page, "7a-freeze-blocked");
    const blockers = await byId(page, "freeze-blocked").innerText();
    console.log("  freeze blocked, fixing the document header: " + blockers.replace(/\s+/g, " ").slice(0, 200));
    await byId(page, "freeze-blocked-item-0").click(); // closes the dialog and puts the cursor on that line
    await byId(page, "freeze-blocked").waitFor({ state: "detached" });
    await fillFrontMatter(page);
    outcome = await clickFreeze(page);
    if (outcome !== "frozen") {
      throw new Error("still blocked after filling doc_no and rev: " + (await byId(page, "freeze-blocked").innerText()).replace(/\s+/g, " ").slice(0, 300));
    }
  }
  await waitAttribute(page, "revision-state", "data-state", "frozen");
  await byId(page, "editor-source").waitFor();
  await waitAttribute(page, "editor-save-status", "data-state", "readonly");
  const frozenReason = await byId(page, "editor-readonly-reason").innerText();
  assert(/Frozen/.test(frozenReason), "unexpected frozen reason: " + frozenReason);
  assert(await byId(page, "insert-why").isDisabled(), "the insert toolbar is enabled on a frozen revision");

  await byId(page, "revision-action-publish").click();
  await byId(page, "publish-dialog").waitFor();
  await byId(page, "publish-approved-on").fill("2026-12-01");
  await byId(page, "publish-effective-on").fill("2026-12-15");
  await byId(page, "publish-confirm").click();
  await waitAttribute(page, "revision-state", "data-state", "published");
  await byId(page, "published-banner").waitFor();
  // the state change re-renders the preview: the figure and the icon must still load (not a revoked blob URL)
  for (const selector of ['img.md-icon[data-icon-key="goggles"]', "img.md-img"]) {
    await page.waitForFunction(
      (css) => {
        const image = document.querySelector('[data-testid="preview-pane"] ' + css);
        return image !== null && image.complete && image.naturalWidth > 0;
      },
      selector,
      { timeout: TIMEOUT_MS },
    );
  }
  await shoot(page, "7b-published");

  await byId(page, "revision-action-open_next").click();
  await page.waitForURL((url) => /\/revisions\/\d+/.test(url.pathname) && !url.pathname.endsWith("/revisions/" + state.rev1));
  state.rev2 = Number(/\/revisions\/(\d+)/.exec(page.url())[1]);
  await waitAttribute(page, "revision-state", "data-state", "draft");
  await byId(page, "editor-source").waitFor();

  await page.goto(BASE_URL + "/documents/" + state.docId + "/compare?lang=ko&old=rev-" + state.rev1 + "&new=rev-" + state.rev2);
  await byId(page, "compare-old-label").waitFor();
  const folded = page.locator('[data-testid^="compare-folded-"]');
  await folded.first().waitFor();
  const visibleBefore = await page.locator('[data-testid^="compare-block-"]').count();
  const statuses = await page.locator('[data-testid^="compare-block-"]').evaluateAll((nodes) => nodes.map((node) => node.getAttribute("data-status")));
  assert(statuses.every((status) => status === "same"), "revision 1 and its copy differ: " + statuses.join(","));
  await folded.first().click();
  await page.waitForFunction((before) => document.querySelectorAll('[data-testid^="compare-block-"]').length > before, visibleBefore);
}

async function step8AdminPromoteIcon() {
  const context = await openUser("dev.admin");
  const page = await context.newPage();
  state.page = page;
  await page.goto(BASE_URL + "/admin");
  await byId(page, "admin-tab-icons").click();
  await byId(page, "icon-promote-goggles").click();
  await byId(page, "icon-promote-goggles").waitFor({ state: "detached" });
  await byId(page, "admin-icons-status").selectOption("official");
  const row = byId(page, "admin-icon-goggles");
  await row.waitFor();
  assert(/Official/.test(await row.innerText()), "goggles is not shown as Official: " + (await row.innerText()));
  const response = await context.request.get(BASE_URL + "/api/icons", { headers: { "X-Dev-User": "dev.admin" } });
  const icons = await response.json();
  assert(icons.find((icon) => icon.key === "goggles")?.status === "official", "the server does not list goggles as official");
}

const STEPS = [
  [1, "new-document", step1NewDocument],
  [2, "insert-blocks", step2InsertBlocks],
  [3, "renumber", step3Renumber],
  [4, "conflict", step4Conflict],
  [5, "read-only-other-user", step5ReadOnlyOtherUser],
  [6, "pdf-draft", step6PdfDraft],
  [7, "freeze-publish-next-compare", step7FreezePublishNextCompare],
  [8, "admin-promote-icon", step8AdminPromoteIcon],
];

async function main() {
  state.browser = await chromium.launch({ channel: "chrome", headless: process.env.HEADED !== "1" });
  let failed = false;
  try {
    for (const [number, name, run] of STEPS) {
      try {
        await run();
        console.log("ok " + number + " " + name);
        if (state.page) await shoot(state.page, number + "-" + name);
      } catch (error) {
        failed = true;
        console.log("FAIL " + number + " " + name + ": " + (error instanceof Error ? error.message : String(error)));
        mkdirSync(SHOT_DIR, { recursive: true });
        const shot = join(SHOT_DIR, number + "-" + name + ".png");
        if (state.page && !state.page.isClosed()) {
          await state.page.screenshot({ path: shot, fullPage: true }).then(
            () => console.log("  screenshot " + shot),
            (shotError) => console.log("  no screenshot: " + shotError.message),
          );
        }
        break;
      }
    }
  } finally {
    await state.browser.close();
  }
  if (failed) process.exitCode = 1;
}

await main();
