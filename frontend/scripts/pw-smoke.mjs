// End-to-end smoke — the one-language loop (phase 1, steps 1-8), the two languages (phase 2, steps 9-11), the Backups tab (step 12), the Directory sync tab (step 13) and the review round (phase 3, steps 14-17) on one shared state, system Chrome, data-testid locators.
// Needs: backend on :8787 (fresh sqlite, AUTH_MODE=dev, APP_SYSADMINS=dev.admin) and frontend on :3787. See scripts/README.md.
// Step 12 also needs the backend started with APP_BACKUP_DIR=./smoke-backups (relative to backend/).
// Step 13 also needs the fake HR server (backend/scripts/fake_hr_server.py, port 9787) and the backend started with N8N_HR_URL=http://127.0.0.1:9787/webhook/hr N8N_HR_TOKEN=fake-hr-token (HR_SYNC_ENABLED stays off).
// Steps 14-17 also need the fake SMTP server (backend/scripts/fake_smtp_server.py, port 9788, --out ./smoke-mail) and the backend started with SMTP_HOST=127.0.0.1 SMTP_PORT=9788 MAIL_FROM=sop@example.test MAIL_DOMAIN=example.test APP_PUBLIC_URL=http://localhost:3787 — step 14 reads the request mail from that folder (SMOKE_MAIL_DIR overrides the folder).
// Run: node frontend/scripts/pw-smoke.mjs   (BASE_URL, HEADED=1)
import { existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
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

async function readServerSource(context, loginId, revisionId, lang = "ko") {
  const response = await context.request.get(BASE_URL + "/api/revisions/" + revisionId + "/sources/" + lang, { headers: { "X-Dev-User": loginId } });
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

// ---------- phase 2: two languages ----------

const BLOCK_MARKER_RE = /\{#(b-[a-z0-9]+)(?: \.ai-draft)?\}/g; // 초안 표시(D73)가 든 표지도 같은 id
const EN_CHAPTERS = { "목적": "Purpose", "적용 범위": "Scope", "책임": "Responsibilities", "절차": "Procedures" }; // the SOP template names (backend templates/defaults/sop.json)
const NUMBER_MARK = " 30 min"; // a number only the English text has: the pair check warns, it does not block
const EN_ONLY_TEXT = "English only paragraph.";

function readBlockMarkers(text) {
  return [...text.matchAll(BLOCK_MARKER_RE)].map((match) => match[1]);
}

function readUrlParam(page, name) {
  return new URL(page.url()).searchParams.get(name);
}

async function readPairLine(context, from, to, line) {
  const query = "?from=" + from + "&to=" + to + "&line=" + line;
  const response = await context.request.get(BASE_URL + "/api/revisions/" + state.rev2 + "/pair-line" + query, { headers: { "X-Dev-User": "qa.member" } });
  assert(response.ok(), "GET pair-line answered " + response.status());
  return response.json();
}

// a paste over the whole text (select all + insert) — the editor autosaves it like typing, the server adds missing block markers
async function replaceEditorText(page, text) {
  await byId(page, "editor-source").locator(".cm-content").click();
  await page.keyboard.press("ControlOrMeta+A");
  await page.keyboard.insertText(text);
  await waitSavedAfterEdit(page);
}

function setRev(text, rev) {
  return text.replace(/^rev: .*$/m, 'rev: "' + rev + '"');
}

async function openLangTab(page, lang) {
  await byId(page, "lang-tab-" + lang).click();
  await page.waitForURL((url) => url.searchParams.get("lang") === lang && /\/revisions\/\d+$/.test(url.pathname));
  await waitAttribute(page, "lang-tab-" + lang, "aria-current", "page");
  await byId(page, "editor-source").waitFor();
}

async function step9AddLanguage() {
  const page = await state.qa.newPage();
  state.page = page;
  await openEditor(page, state.rev2);
  await waitAttribute(page, "lang-tab-ko", "aria-current", "page");
  assert((await byId(page, "lang-tab-pairs").count()) === 0, "the pairs tab shows on a one-language revision");
  await byId(page, "lang-add-en").click();
  await page.waitForURL((url) => url.searchParams.get("lang") === "en");
  await waitAttribute(page, "lang-tab-en", "aria-current", "page");
  await byId(page, "editor-source").waitFor();
  assert((await byId(page, "editor-lang").innerText()).includes("English"), "the editor does not say English");
  assert((await byId(page, "lang-add-en").count()) === 0, "English can still be added");
  const en = await readServerSource(state.qa, "qa.member", state.rev2, "en");
  const ko = await readServerSource(state.qa, "qa.member", state.rev2, "ko");
  assert(/^lang: "?en"?$/m.test(en), "the copy is not marked lang en");
  const markers = readBlockMarkers(ko);
  assert(markers.length > 0 && JSON.stringify(readBlockMarkers(en)) === JSON.stringify(markers), "the English copy does not keep the Korean block markers in order");
  // the cursor on the first chapter heading, then Alt+L: the Korean editor opens at the partner line
  const enLine = en.split("\n").findIndex((line) => line.startsWith("# 1 "));
  assert(enLine > 0, "no chapter heading in the English copy");
  await byId(page, "editor-source").locator(".cm-line", { hasText: "목적" }).first().click();
  await page.keyboard.press("Alt+KeyL");
  await page.waitForURL((url) => url.searchParams.get("lang") === "ko");
  await waitAttribute(page, "lang-tab-ko", "aria-current", "page");
  const pair = await readPairLine(state.qa, "en", "ko", enLine);
  assert(pair.found && Number(readUrlParam(page, "line")) === pair.line, "Alt+L opened line " + readUrlParam(page, "line") + ", the pair line is " + pair.line);
  assert(!(await readEditorText(page)).includes("¬"), "Alt+L typed a character");
}

async function step10PairView() {
  const page = state.page;
  await openLangTab(page, "en");
  // a number only in English: click the line, stand right after TAB-B-EDIT (before the block marker) and type
  await byId(page, "editor-source").locator(".cm-line", { hasText: TEAM_MARK }).first().click();
  await page.keyboard.press("Home");
  for (let step = 0; step < TEAM_MARK.length; step += 1) await page.keyboard.press("ArrowRight");
  await page.keyboard.type(NUMBER_MARK);
  await waitSavedAfterEdit(page);
  assert((await readServerSource(state.qa, "qa.member", state.rev2, "en")).includes(TEAM_MARK + NUMBER_MARK), "the English edit did not reach the server");

  await byId(page, "lang-tab-pairs").click();
  await page.waitForURL((url) => url.pathname.endsWith("/revisions/" + state.rev2 + "/pairs"));
  await byId(page, "pairs-table").waitFor();
  const countText = await byId(page, "pairs-count").innerText();
  const count = Number(/\d+/.exec(countText)?.[0] ?? "0");
  assert(count >= 1, "no row needs a look: " + countText);
  // step through the mismatched rows until the number difference (other rows warn about untranslated text)
  let selected = -1;
  for (let step = 0; step < count && selected < 0; step += 1) {
    await byId(page, "pairs-next").click();
    const row = page.locator('[data-testid^="pairs-row-"][data-selected="true"]');
    await row.waitFor();
    const index = Number((await row.getAttribute("data-testid")).replace("pairs-row-", ""));
    const issues = await byId(page, "pairs-issues-" + index).innerText();
    if (/Some numbers do not match/.test(issues)) selected = index;
  }
  assert(selected >= 0, "pairs-next never reached the row with the number difference");
  await shoot(page, "10a-pair-view-number");
  await byId(page, "pairs-cell-" + selected + "-en").dblclick();
  await page.waitForURL((url) => url.searchParams.get("lang") === "en" && /\/revisions\/\d+$/.test(url.pathname));
  await byId(page, "editor-source").waitFor();
  const opened = Number(readUrlParam(page, "line"));
  const en = await readServerSource(state.qa, "qa.member", state.rev2, "en");
  assert(en.split("\n")[opened]?.includes(TEAM_MARK + NUMBER_MARK), "the double-click opened line " + opened + ", not the changed paragraph");
}

async function step11TwoSetPdf() {
  const page = state.page;
  // English: translate the chapter names (a copied language keeps the Korean ones until translated), bump Rev., one paragraph only English has
  const en = await readServerSource(state.qa, "qa.member", state.rev2, "en");
  let translated = setRev(en, "2");
  for (const [ko, enName] of Object.entries(EN_CHAPTERS)) translated = translated.replace(new RegExp("^(# \\d+ )" + ko + "( |$)", "m"), "$1" + enName + "$2");
  translated = translated.replace(/\s*$/, "\n\n" + EN_ONLY_TEXT + "\n");
  await replaceEditorText(page, translated);
  const savedEn = await readServerSource(state.qa, "qa.member", state.rev2, "en");
  assert(/^# 1 Purpose/m.test(savedEn) && new RegExp(EN_ONLY_TEXT.replace(".", "\\.") + " \\{#b-").test(savedEn), "the English text was not saved with its new block marker");
  // Korean: the same Rev.
  await openLangTab(page, "ko");
  await replaceEditorText(page, setRev(await readServerSource(state.qa, "qa.member", state.rev2, "ko"), "2"));

  let outcome = await clickFreeze(page);
  assert(outcome === "blocked", "the freeze went through although Korean lacks a block");
  await shoot(page, "11a-freeze-blocked-pair");
  const items = byId(page, "freeze-blocked").locator('[data-testid^="freeze-blocked-item-"]');
  const texts = await items.allInnerTexts();
  const missing = texts.findIndex((text) => text.includes("한국어") && /Missing here/.test(text));
  assert(missing >= 0, "the blocked list has no Korean pair_missing: " + texts.join(" | "));
  assert(texts.length === 1, "something else blocks the freeze too: " + texts.join(" | "));
  await items.nth(missing).click();
  await byId(page, "freeze-blocked").waitFor({ state: "detached" });
  await page.waitForURL((url) => url.searchParams.get("lang") === "ko");
  await byId(page, "editor-source").waitFor();
  // the check pill offers the fix: a copy of the English block to translate
  await byId(page, "check-pill").click();
  await byId(page, "check-panel").waitFor();
  const checkTexts = await byId(page, "check-panel").locator('[data-testid^="check-item-"]').allInnerTexts();
  const fixIndex = checkTexts.findIndex((text) => /Missing here/.test(text));
  assert(fixIndex >= 0, "the Korean checks have no pair_missing: " + checkTexts.join(" | "));
  await byId(page, "check-fix-" + fixIndex).click();
  await waitSavedAfterEdit(page);
  assert((await readServerSource(state.qa, "qa.member", state.rev2, "ko")).includes(EN_ONLY_TEXT), "the fix did not put the copy into the Korean text");

  outcome = await clickFreeze(page);
  if (outcome !== "frozen") throw new Error("still blocked after the fix: " + (await byId(page, "freeze-blocked").innerText()).replace(/\s+/g, " ").slice(0, 300));
  await waitAttribute(page, "revision-state", "data-state", "frozen");
  const [download] = await Promise.all([page.waitForEvent("download", { timeout: 60_000 }), byId(page, "pdf-download").click()]);
  const name = download.suggestedFilename();
  assert(/_en-ko\.pdf$/.test(name) && !name.includes("_DRAFT"), "the two-language PDF name is " + name);
  const response = await state.qa.request.get(BASE_URL + "/api/revisions/" + state.rev2 + "/pdf", { headers: { "X-Dev-User": "qa.member" } });
  assert(response.ok(), "GET pdf answered " + response.status());
  const body = await response.body();
  assert(body.subarray(0, 5).toString("latin1") === "%PDF-", "the PDF from the API does not start with %PDF");
  if (SHOTS) writeFileSync(join(SHOT_DIR, "shots", "11-two-set.pdf"), body);
}

// ---------- the Backups tab (pilot prep P2) ----------

const SMOKE_DUMP_NAME = "sop-md-editor_20261222-060000.dump";
const SMOKE_DUMP_BYTES = Buffer.concat([Buffer.from("smoke dump bytes "), Buffer.from([0, 1, 255, 254]), Buffer.from(" 0123456789")]); // not valid UTF-8, so a text round trip would break it

async function step12AdminBackups() {
  // the backend reads backend/smoke-backups (APP_BACKUP_DIR=./smoke-backups); a fresh heartbeat (.alive-sop-md-editor, backend app/backups.py ALIVE_FILE) makes the sidecar look alive for the next 120 s
  const folder = join(REPO_ROOT, "backend", "smoke-backups");
  mkdirSync(folder, { recursive: true });
  writeFileSync(join(folder, ".alive-sop-md-editor"), "");
  writeFileSync(join(folder, SMOKE_DUMP_NAME), SMOKE_DUMP_BYTES);

  const context = await openUser("dev.admin");
  const page = await context.newPage();
  state.page = page;
  await page.goto(BASE_URL + "/admin");
  await byId(page, "admin-tab-backups").click();
  await waitAttribute(page, "backups-state", "data-state", "ready");
  const row = byId(page, "backups-row-" + SMOKE_DUMP_NAME);
  await row.waitFor();
  // size and time are checked in their own spans — the row text also holds the file name, which contains 2026
  const sizeText = (await byId(page, "backups-size-" + SMOKE_DUMP_NAME).innerText()).trim();
  assert(sizeText === SMOKE_DUMP_BYTES.length + " B", "the dump row size is " + JSON.stringify(sizeText) + ", expected " + SMOKE_DUMP_BYTES.length + " B");
  const timeText = (await byId(page, "backups-time-" + SMOKE_DUMP_NAME).innerText()).trim();
  assert(/\d{4}/.test(timeText) && /\d{1,2}:\d{2}/.test(timeText), "the dump row time is " + JSON.stringify(timeText) + ", expected a date and a time");

  const [download] = await Promise.all([page.waitForEvent("download", { timeout: TIMEOUT_MS }), byId(page, "backups-download-" + SMOKE_DUMP_NAME).click()]);
  assert(download.suggestedFilename() === SMOKE_DUMP_NAME, "the downloaded file is named " + download.suggestedFilename());
  const received = readFileSync(await download.path());
  assert(received.equals(SMOKE_DUMP_BYTES), "the downloaded bytes differ from the dump (" + received.length + " vs " + SMOKE_DUMP_BYTES.length + ")");

  await byId(page, "backups-run").click();
  const pending = byId(page, "backups-pending");
  await pending.waitFor();
  assert((await pending.getAttribute("data-stage")) === "waiting", "no sidecar picks the request up, so it must be waiting");
  assert(await byId(page, "backups-run").isDisabled(), "Back up now stays enabled while a request is pending");
  const response = await context.request.get(BASE_URL + "/api/admin/backups", { headers: { "X-Dev-User": "dev.admin" } });
  const listed = await response.json();
  assert(listed.pending?.stage === "waiting", "the server does not list the request as waiting: " + JSON.stringify(listed.pending));
}

// ---------- the Directory sync tab (pilot prep P4) ----------

async function step13AdminDirectorySync() {
  const context = await openUser("dev.admin");
  const page = await context.newPage();
  state.page = page;
  await page.goto(BASE_URL + "/admin");
  await byId(page, "admin-tab-directory").click();
  await waitAttribute(page, "directory-configured", "data-configured", "true"); // the backend got N8N_HR_URL and N8N_HR_TOKEN
  assert((await byId(page, "directory-enabled").getAttribute("data-enabled")) === "false", "HR_SYNC_ENABLED must stay off for the smoke");

  await byId(page, "directory-preview-run").click();
  await byId(page, "directory-preview-created").waitFor();
  const previewPeople = (await byId(page, "directory-preview-created").innerText()).trim();
  const previewDepartments = (await byId(page, "directory-preview-departments_created").innerText()).trim();
  assert(previewPeople === "8", "the preview shows " + previewPeople + " new people, expected 8 (fake HR normal scenario)");
  assert(previewDepartments === "4", "the preview shows " + previewDepartments + " new departments, expected 4");

  // the next orphans read after the click is the one the sync triggers (registered before the click so it cannot be missed)
  const orphansAfterSync = page.waitForResponse((response) => response.request().method() === "GET" && new URL(response.url()).pathname === "/api/admin/hr-sync/orphans", { timeout: TIMEOUT_MS });
  await byId(page, "directory-sync-run").click();
  // fresh DB + normal fake scenario: the preview has no deactivations and no department deletions, so Sync now must not ask
  await page.waitForSelector('[data-testid="directory-result"], [data-testid="directory-confirm"]');
  assert((await byId(page, "directory-confirm").count()) === 0, "a confirm opened although the preview showed no deactivations and no department deletions");
  await byId(page, "directory-result").waitFor();
  assert((await byId(page, "directory-result").getAttribute("data-aborted")) === "false", "the sync stopped: " + (await byId(page, "directory-result").innerText()));
  const created = (await byId(page, "directory-result-created").innerText()).trim();
  assert(created === "8", "the sync created " + created + " people, expected 8");

  const topRun = byId(page, "directory-run-0");
  await topRun.waitFor();
  assert((await topRun.getAttribute("data-trigger")) === "manual" && (await topRun.getAttribute("data-outcome")) === "success", "the top run row is not a manual success: " + (await topRun.innerText()));

  const found = await context.request.get(BASE_URL + "/api/directory/employees?q=hr.alpha", { headers: { "X-Dev-User": "dev.admin" } });
  assert(found.ok(), "GET /api/directory/employees answered " + found.status());
  assert(JSON.stringify(await found.json()).includes("hr.alpha"), "hr.alpha is not in the directory after the sync");

  const orphansResponse = await orphansAfterSync;
  const orphansBody = await orphansResponse.json();
  assert(Array.isArray(orphansBody) && orphansBody.length === 0, "the orphans read after the sync is not empty: " + JSON.stringify(orphansBody).slice(0, 200)); // every document's department still exists
  await byId(page, "directory-orphans-empty").waitFor();
}

// ---------- phase 3: review (steps 14-17) — one new document that dev.admin owns and qa.member reviews ----------

const MAIL_DIR = process.env.SMOKE_MAIL_DIR ? resolve(process.env.SMOKE_MAIL_DIR) : join(REPO_ROOT, "backend", "smoke-mail"); // the fake SMTP server's --out folder (backend/scripts/fake_smtp_server.py)
const MAIL_WAIT_MS = 40_000; // the backend sends from a 15 s loop
const REVIEW_TITLE = "Review SOP " + RUN_TAG;
const REVIEW_DOC_NO = "SOP-RVW-" + RUN_TAG;
const REVIEW_SENTENCE = "Wash hands with **warm** water before gowning."; // a bold run inside the sentence the suggestion picks one word from
const REVIEW_SECOND = "Record the result in the logbook.";
const REVIEW_REPLACEMENT = "dressing";
const review = { docId: 0, revId: 0, dueOn: "", admin: null, adminPage: null, qa: null, suggestionId: 0, commentId: 0, generalId: 0 };

function formatKstDate(daysFromNow) {
  return new Date(Date.now() + daysFromNow * 86_400_000).toLocaleDateString("en-CA", { timeZone: "Asia/Seoul" }); // en-CA prints YYYY-MM-DD
}

function reviewEditorUrl() {
  return BASE_URL + "/documents/" + review.docId + "/revisions/" + review.revId;
}

async function readApi(context, loginId, path) {
  const response = await context.request.get(BASE_URL + path, { headers: { "X-Dev-User": loginId } });
  assert(response.ok(), "GET " + path + " answered " + response.status());
  return response.json();
}

function readReviewThreads(context, loginId) {
  return readApi(context, loginId, "/api/revisions/" + review.revId + "/review/threads").then((view) => view.threads);
}

// the mail files hold bytes as the server sent them: headers with RFC 2047 words, a quoted-printable (or base64) UTF-8 body
function decodeQuoted(text) {
  return Buffer.from(text.replace(/=\r?\n/g, "").replace(/=([0-9A-F]{2})/gi, (_, hex) => String.fromCharCode(parseInt(hex, 16))), "latin1").toString("utf8");
}

function decodeHeader(text) {
  return text
    .replace(/(=\?utf-8\?[bq]\?[^?]*\?=)\s+(?==\?utf-8\?)/gi, "$1") // words that were folded apart join back
    .replace(/=\?utf-8\?([bq])\?([^?]*)\?=/gi, (_, kind, data) => (kind.toLowerCase() === "b" ? Buffer.from(data, "base64").toString("utf8") : decodeQuoted(data.replace(/_/g, " "))));
}

function parseMail(raw) {
  const text = raw.toString("latin1");
  const split = /\r?\n\r?\n/.exec(text);
  const head = split ? text.slice(0, split.index) : text;
  const body = split ? text.slice(split.index + split[0].length) : "";
  const headers = new Map();
  for (const line of head.replace(/\r?\n[ \t]+/g, " ").split(/\r?\n/)) {
    const colon = line.indexOf(":");
    if (colon > 0) headers.set(line.slice(0, colon).toLowerCase(), line.slice(colon + 1).trim());
  }
  const encoding = (headers.get("content-transfer-encoding") ?? "").toLowerCase();
  const decoded = encoding === "quoted-printable" ? decodeQuoted(body) : encoding === "base64" ? Buffer.from(body, "base64").toString("utf8") : Buffer.from(body, "latin1").toString("utf8");
  const to = (headers.get("x-envelope-to") ?? headers.get("to") ?? "").replace(/^<|>$/g, ""); // the envelope address comes as <a@b>
  return { to, subject: decodeHeader(headers.get("subject") ?? ""), body: decoded };
}

function readMails() {
  if (!existsSync(MAIL_DIR)) return [];
  return readdirSync(MAIL_DIR)
    .filter((name) => name.endsWith(".eml"))
    .sort()
    .map((name) => ({ name, ...parseMail(readFileSync(join(MAIL_DIR, name))) }));
}

async function waitForMail(isWanted) {
  const deadline = Date.now() + MAIL_WAIT_MS;
  for (;;) {
    const found = readMails().filter(isWanted);
    if (found.length > 0) return found;
    if (Date.now() > deadline) {
      const hint = existsSync(MAIL_DIR) ? "the folder " + MAIL_DIR + " holds " + readMails().length + " other mail(s)" : "there is no folder " + MAIL_DIR + " — is the fake SMTP server running with --out ./smoke-mail (see scripts/README.md)?";
      throw new Error("no review request mail for " + REVIEW_TITLE + " within " + MAIL_WAIT_MS / 1000 + " s: " + hint);
    }
    await new Promise((resolveWait) => setTimeout(resolveWait, 500));
  }
}

// a real mouse drag over one word of the review document (a double click would not test the anchor the way a reviewer's hand does)
async function dragSelectWord(page, word) {
  const box = await page.evaluate((needle) => {
    const root = document.querySelector('[data-testid="review-doc"]');
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const at = node.data.indexOf(needle);
      if (at < 0) continue;
      node.parentElement.scrollIntoView({ block: "center" });
      const range = document.createRange();
      range.setStart(node, at);
      range.setEnd(node, at + needle.length);
      const rect = range.getBoundingClientRect(); // measured after the scroll
      return { left: rect.left, right: rect.right, y: rect.top + rect.height / 2 };
    }
    return null;
  }, word);
  assert(box !== null, "the review document has no text " + JSON.stringify(word));
  await page.mouse.move(box.left + 0.5, box.y);
  await page.mouse.down();
  await page.mouse.move((box.left + box.right) / 2, box.y, { steps: 5 });
  await page.mouse.move(box.right - 0.5, box.y, { steps: 5 });
  await page.mouse.up();
  const picked = await page.evaluate(() => window.getSelection()?.toString() ?? "");
  assert(picked === word, "the drag picked " + JSON.stringify(picked) + ", expected " + JSON.stringify(word));
}

async function waitThreadCards(page, count) {
  await page.waitForFunction((wanted) => document.querySelectorAll("article[data-thread-id]").length === wanted, count);
}

async function step14ReviewRound() {
  const context = await openUser("dev.admin");
  review.admin = context;
  const page = await context.newPage();
  review.adminPage = page;
  state.page = page;
  await page.goto(BASE_URL + "/");
  await byId(page, "new-doc-open").click();
  await byId(page, "new-doc-modal").waitFor();
  await page.waitForFunction(() => (document.querySelector('[data-testid="new-doc-kind"]')?.options.length ?? 0) > 1);
  await byId(page, "new-doc-kind").selectOption({ label: "SOP" });
  await byId(page, "new-doc-lang-ko").check();
  await byId(page, "new-doc-title").fill(REVIEW_TITLE);
  await byId(page, "new-doc-submit").click();
  await page.waitForURL(/\/documents\/\d+\/revisions\/\d+/);
  const found = /\/documents\/(\d+)\/revisions\/(\d+)/.exec(page.url());
  assert(found, "no document / revision id in " + page.url());
  review.docId = Number(found[1]);
  review.revId = Number(found[2]);
  await byId(page, "editor-source").waitFor();
  await waitAttribute(page, "revision-state", "data-state", "draft");

  // header filled (step 17 freezes this document) and two paragraphs: one with a bold run inside the sentence, one plain
  const source = await readServerSource(context, "dev.admin", review.revId);
  const filled = source.replace(/^doc_no: ""/m, 'doc_no: "' + REVIEW_DOC_NO + '"').replace(/^rev: ""/m, 'rev: "1"');
  assert(filled.includes(REVIEW_DOC_NO) && /^rev: "1"/m.test(filled), "the skeleton has no empty doc_no / rev line to fill");
  await replaceEditorText(page, filled.replace(/\s*$/, "") + "\n\n## 4.1 Gowning\n\n" + REVIEW_SENTENCE + "\n\n" + REVIEW_SECOND + "\n");
  const saved = await readServerSource(context, "dev.admin", review.revId);
  assert(saved.includes("**warm** water before gowning.") && saved.includes(REVIEW_SECOND), "the review paragraphs were not saved");

  // round dialog: find qa.member by name, due date, message left as the default text -> save as a draft
  review.dueOn = formatKstDate(3);
  await byId(page, "revision-more").click();
  await byId(page, "round-open-menu").click();
  await byId(page, "round-dialog").waitFor();
  await byId(page, "round-reviewer-search").fill("qa.member");
  await byId(page, "round-reviewer-option-qa.member").click();
  await byId(page, "round-reviewer-qa.member").waitFor();
  await byId(page, "round-due").fill(review.dueOn);
  await byId(page, "round-save-draft").click();
  await byId(page, "round-dialog").waitFor({ state: "detached" });
  await waitAttribute(page, "review-round-chip", "data-state", "draft");
  await shoot(page, "14a-round-draft");

  // send it from the round summary of the comments column
  await byId(page, "editor-round-chip").click();
  await byId(page, "round-send").click();
  await waitAttribute(page, "review-round-chip", "data-state", "open");
  const chip = await byId(page, "editor-round-chip").innerText();
  assert(/R1/.test(chip), "the round chip does not say R1: " + chip);
  const overview = await readApi(context, "dev.admin", "/api/revisions/" + review.revId + "/review");
  assert(overview.rounds[0]?.no === 1 && overview.rounds[0].state === "open" && overview.rounds[0].due_on === review.dueOn, "the server round is " + JSON.stringify(overview.rounds[0]));
  assert(overview.rounds[0].reviewers.map((entry) => entry.person.login_id).join() === "qa.member", "the reviewer is not qa.member");

  // one request mail for qa.member: this review's title in the subject, the review page link and the due date in the body
  const mails = await waitForMail((mail) => mail.subject.includes(REVIEW_TITLE) && /^qa\.member@/.test(mail.to));
  assert(mails.length === 1, "expected one request mail for qa.member, found " + mails.length);
  const link = "/documents/" + review.docId + "/revisions/" + review.revId + "/review";
  assert(mails[0].body.includes(link), "the mail body has no link to " + link + ": " + mails[0].body.slice(0, 300));
  assert(mails[0].body.includes(review.dueOn), "the mail body does not say the due date " + review.dueOn);
}

async function step15ReviewComment() {
  const context = await openUser("qa.member");
  review.qa = context;
  const page = await context.newPage();
  state.page = page;
  await page.goto(BASE_URL + "/");
  await byId(page, "review-request-" + review.revId).click(); // the home "Review requests" row
  await page.waitForURL((url) => url.pathname === "/documents/" + review.docId + "/revisions/" + review.revId + "/review");
  await byId(page, "review-doc").getByText("Wash hands with").first().waitFor();
  await byId(page, "review-guide").waitFor();

  // a suggestion on one word of the sentence that holds the bold run
  await dragSelectWord(page, "gowning");
  await byId(page, "review-toolbar").waitFor();
  await byId(page, "review-toolbar-suggest").click();
  assert((await byId(page, "review-compose-quote").innerText()).trim() === "gowning", "the suggestion form does not quote the picked word");
  await byId(page, "review-compose-suggestion").fill(REVIEW_REPLACEMENT);
  await byId(page, "review-compose-submit").click();
  await byId(page, "review-compose").waitFor({ state: "detached" });
  await waitThreadCards(page, 1);

  // a comment on a word of the other paragraph
  await dragSelectWord(page, "logbook");
  await byId(page, "review-toolbar").waitFor();
  await byId(page, "review-toolbar-comment").click();
  await byId(page, "review-compose-body").fill("Name the logbook in full.");
  await byId(page, "review-compose-submit").click();
  await byId(page, "review-compose").waitFor({ state: "detached" });
  await waitThreadCards(page, 2);

  // a comment on the whole document
  await byId(page, "review-general-add").click();
  await byId(page, "review-compose-body").fill("Add the revision history.");
  await byId(page, "review-compose-submit").click();
  await byId(page, "review-compose").waitFor({ state: "detached" });
  await waitThreadCards(page, 3);
  await shoot(page, "15a-three-cards");

  const threads = await readReviewThreads(context, "qa.member");
  const suggestion = threads.find((thread) => thread.kind === "suggestion");
  const comment = threads.find((thread) => thread.kind === "comment" && thread.quote === "logbook");
  const general = threads.find((thread) => thread.kind === "comment" && thread.anchor.state === "general");
  assert(threads.length === 3 && suggestion && comment && general, "the server threads are " + JSON.stringify(threads.map((thread) => [thread.kind, thread.quote, thread.anchor.state])));
  assert(suggestion.quote === "gowning" && suggestion.suggestion_text === REVIEW_REPLACEMENT && suggestion.anchor.state === "ok", "the suggestion is " + JSON.stringify([suggestion.quote, suggestion.suggestion_text, suggestion.anchor.state]));
  assert(comment.anchor.state === "ok", "the comment anchor is " + comment.anchor.state);
  review.suggestionId = suggestion.id;
  review.commentId = comment.id;
  review.generalId = general.id;
  for (const id of [suggestion.id, comment.id, general.id]) await byId(page, "review-card-" + id).waitFor();
}

async function step16ReviewAccept() {
  const page = review.adminPage;
  state.page = page;
  const context = review.admin;
  await page.goto(reviewEditorUrl());
  await byId(page, "editor-source").waitFor();
  await byId(page, "revision-state").waitFor();
  await byId(page, "editor-side-threads").click();
  await page.waitForFunction(() => document.querySelector('[data-testid="editor-thread-count"]')?.textContent?.trim() === "3");
  const card = (id) => "review-card-" + id;
  const sourceNow = () => readServerSource(context, "dev.admin", review.revId);

  // type one character at the end and accept at once: the accept saves what was typed first, so both must be in the text and on the server
  await focusEditorEnd(page);
  await page.keyboard.press("Enter");
  await page.keyboard.press("Enter");
  await page.keyboard.type("Z");
  await byId(page, "review-action-accept-" + review.suggestionId).click();
  await waitAttribute(page, card(review.suggestionId), "data-state", "accepted");
  await waitSaveState(page, ["idle"]);
  let editor = byId(page, "editor-source").locator(".cm-content");
  await editor.getByText(REVIEW_REPLACEMENT).first().waitFor();
  let text = await readEditorText(page);
  assert(text.includes(REVIEW_REPLACEMENT) && text.includes("Z") && !text.includes("gowning"), "the editor text lacks the accepted suggestion or the typed letter");
  let server = await sourceNow();
  assert(server.includes("**warm** water before " + REVIEW_REPLACEMENT + ".") && /\nZ/.test(server) && !server.includes("gowning"), "the server source lacks the accepted suggestion or the typed letter");
  await shoot(page, "16a-accepted");

  // take it back: the original word is in the text and on the server again, the card is open, the typed letter stayed
  await byId(page, "review-action-unaccept-" + review.suggestionId).click();
  await waitAttribute(page, card(review.suggestionId), "data-state", "open");
  await waitSaveState(page, ["idle"]);
  await editor.getByText("gowning").first().waitFor();
  text = await readEditorText(page);
  assert(text.includes("gowning") && !text.includes(REVIEW_REPLACEMENT) && text.includes("Z"), "the editor text did not go back to the original word");
  server = await sourceNow();
  assert(server.includes("before gowning.") && !server.includes(REVIEW_REPLACEMENT) && /\nZ/.test(server), "the server source did not go back to the original word");

  // accept again, then close one comment
  await byId(page, "review-action-accept-" + review.suggestionId).click();
  await waitAttribute(page, card(review.suggestionId), "data-state", "accepted");
  await waitSaveState(page, ["idle"]);
  assert((await sourceNow()).includes("before " + REVIEW_REPLACEMENT + "."), "the second accept did not reach the server");
  await byId(page, "review-action-resolve-" + review.commentId).click();
  await waitAttribute(page, card(review.commentId), "data-state", "resolved");
  const threads = await readReviewThreads(context, "dev.admin");
  const states = Object.fromEntries(threads.map((thread) => [thread.id, thread.state]));
  assert(states[review.suggestionId] === "accepted" && states[review.commentId] === "resolved" && states[review.generalId] === "open", "the thread states are " + JSON.stringify(states));
}

async function step17ReviewFreezeWarning() {
  const page = review.adminPage;
  state.page = page;
  await byId(page, "revision-action-freeze").click();
  const handle = await page.waitForFunction(() => {
    if (document.querySelector('[data-testid="freeze-open-threads-dialog"]')) return "warning";
    if (document.querySelector('[data-testid="freeze-blocked"]')) return "blocked";
    return document.querySelector('[data-testid="revision-state"]')?.getAttribute("data-state") === "frozen" ? "frozen" : false;
  });
  const outcome = await handle.jsonValue();
  if (outcome === "blocked") throw new Error("the freeze is blocked by the checks: " + (await byId(page, "freeze-blocked").innerText()).replace(/\s+/g, " ").slice(0, 300));
  assert(outcome === "warning", "the freeze went through without asking about the open comment");
  await page.waitForFunction(() => document.querySelector('[data-testid="freeze-open-threads-count"]')?.textContent?.trim() === "1");
  await shoot(page, "17a-freeze-open-comments");
  await byId(page, "freeze-open-threads-confirm").click();
  await waitAttribute(page, "revision-state", "data-state", "frozen");

  // the freeze event keeps the ids of the comments left open, and the open round closed because of it
  const events = await readApi(review.admin, "dev.admin", "/api/revisions/" + review.revId + "/events");
  const freeze = events.find((event) => event.kind === "freeze");
  assert(freeze, "no freeze event: " + JSON.stringify(events.map((event) => event.kind)));
  assert(JSON.stringify(freeze.payload.open_thread_ids) === JSON.stringify([review.generalId]), "the freeze event lists " + JSON.stringify(freeze.payload.open_thread_ids) + ", expected [" + review.generalId + "]");
  const overview = await readApi(review.admin, "dev.admin", "/api/revisions/" + review.revId + "/review");
  assert(overview.rounds[0]?.state === "closed" && overview.rounds[0].closed_reason === "frozen", "the round is " + JSON.stringify([overview.rounds[0]?.state, overview.rounds[0]?.closed_reason]));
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
  [9, "add-language", step9AddLanguage],
  [10, "pair-view", step10PairView],
  [11, "two-set-pdf", step11TwoSetPdf],
  [12, "admin-backups", step12AdminBackups],
  [13, "admin-directory-sync", step13AdminDirectorySync],
  [14, "review-round", step14ReviewRound],
  [15, "review-comment", step15ReviewComment],
  [16, "review-accept", step16ReviewAccept],
  [17, "review-freeze-warning", step17ReviewFreezeWarning],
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
