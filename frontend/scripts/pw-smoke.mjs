// End-to-end smoke — the one-language loop (phase 1, steps 1-8), the two languages (phase 2, steps 9-11), the Backups tab (step 12), the Directory sync tab (step 13), the review round (phase 3, steps 14-17), the flowchart (phase 4, steps 18-22), the Word import (phase 5, steps 23-26), the AI (phase 6, steps 27-30) and the tutorial (steps 31-32) on one shared state, system Chrome, data-testid locators.
// Needs: backend on :8787 (fresh sqlite, AUTH_MODE=dev, APP_SYSADMINS=dev.admin) and frontend on :3787. See scripts/README.md.
// Step 12 also needs the backend started with APP_BACKUP_DIR=./smoke-backups (relative to backend/).
// Step 13 also needs the fake HR server (backend/scripts/fake_hr_server.py, port 9787) and the backend started with N8N_HR_URL=http://127.0.0.1:9787/webhook/hr N8N_HR_TOKEN=fake-hr-token (HR_SYNC_ENABLED stays off).
// Steps 14-17 also need the fake SMTP server (backend/scripts/fake_smtp_server.py, port 9788, --out ./smoke-mail) and the backend started with SMTP_HOST=127.0.0.1 SMTP_PORT=9788 MAIL_FROM=sop@example.test MAIL_DOMAIN=example.test APP_PUBLIC_URL=http://localhost:3787 — step 14 reads the request mail from that folder (SMOKE_MAIL_DIR overrides the folder).
// Steps 18-22 follow one new document (dev.admin writes, qa.member reviews) and need no extra setup: 18 draws, 19 moves boxes and prints, 20 pairs two languages, 21 reviews a box, 22 freezes, publishes and compares (the open round's follow-up makes 22 confirm the freeze warning).
// Steps 23-26 need no extra setup: before step 23 (or 26) the script runs backend/scripts/make_import_samples.py with the python of backend/.venv (SMOKE_PYTHON overrides) into .dev/smoke/import-samples — five synthetic Word files and the PDF of the SOP, the same bytes every run. 23 imports the SOP and links its unknown icon to the goggles of steps 2 and 8, 24 imports a WI with the same icon, 25 follows 23's document (original Word pane, its PDF, the two compared large, the freeze that waits for "Check finished"), 26 refuses three files. The numbers 6 and 7 (IMPORT_MUST_*) are pinned by backend/tests/imports/test_samples.py.
// Steps 27-30 follow one new document (dev.admin writes both languages) and need the fake company AI (backend/scripts/fake_ai_server.py, port 9789, FAKE_AI_URL overrides) and the backend started with AI_ENABLED=true AI_BASE_URL=http://127.0.0.1:9789/v1 AI_MODEL=fake — without them step 27 fails and says so. 28 and 29 continue 27; 30 turns the fake AI to 503 and back. 28 reads PDF text through backend/.venv (pypdf; SMOKE_PYTHON overrides). The icon goggles of steps 2 and 8 is used.
// Steps 31-32 need no extra setup: qa.lead does the author tutorial and prod.member the reviewer one, each on their own practice document.
// Run: node frontend/scripts/pw-smoke.mjs   (BASE_URL, HEADED=1, SHOTS=1 keeps one picture per step and the flowchart PDFs in .dev/smoke/shots)
import { spawnSync } from "node:child_process";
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
const ONLY = (process.env.ONLY ?? "").split(",").filter(Boolean).map(Number); // ONLY=31,32: just these steps — only the ones that follow no earlier step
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

// the editor draws only the lines near its view — a tall window draws them all
async function readEditorText(page) {
  const size = page.viewportSize();
  await page.setViewportSize({ width: size.width, height: 6000 });
  await page.waitForTimeout(200);
  const text = await byId(page, "editor-source").locator(".cm-content").innerText();
  await page.setViewportSize(size);
  return text;
}

// the line of the source with this text, scrolled into view
async function findEditorLine(page, text) {
  const source = byId(page, "editor-source");
  const line = source.locator(".cm-line", { hasText: text }).first();
  for (let top = 0; (await line.count()) === 0; top += 300) {
    const isEnd = await source.locator(".cm-scroller").evaluate((box, y) => {
      box.scrollTop = y;
      return box.scrollTop + box.clientHeight >= box.scrollHeight - 1;
    }, top);
    await page.waitForTimeout(80);
    if (isEnd && (await line.count()) === 0) throw new Error("the source has no line with " + text);
  }
  return line;
}

// the headings of the preview as a person reads them ("5.1 General rules") — the number is the one the server counted, the source has none
function readClauses(page) {
  return byId(page, "preview-pane").locator(".md-clause").evaluateAll((rows) => rows.map((row) => Array.from(row.children, (part) => part.textContent.trim()).join(" ")));
}

async function waitClauses(page, expected) {
  const deadline = Date.now() + TIMEOUT_MS;
  let shown = [];
  while (Date.now() < deadline) {
    shown = await readClauses(page);
    if (expected.every((text) => shown.includes(text))) return;
    await page.waitForTimeout(150);
  }
  throw new Error("the preview shows " + shown.join(" | ") + ", expected " + expected.join(" | "));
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

/** The form of a blank SOP in Korean. The smoke reads the English screen, so English is the language that is picked already */
async function submitBlankSop(page, title) {
  await byId(page, "new-doc-kind-SOP").click();
  await byId(page, "new-doc-lang-ko").click();
  await byId(page, "new-doc-title").fill(title);
  await byId(page, "new-doc-submit").click();
}

/** From the document list: New document → blank */
async function createBlankSop(page, title) {
  await byId(page, "new-doc-open").click();
  await submitBlankSop(page, title);
}

// ---------- steps ----------

async function step1NewDocument() {
  const context = await openUser("qa.member");
  state.qa = context;
  const page = await context.newPage();
  state.page = page;
  await page.goto(BASE_URL + "/");
  await createBlankSop(page, DOC_TITLE);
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
  await selectHeading(page, 1, "Records");
  await focusEditorEnd(page);
  await selectHeading(page, 2, "General rules");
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
  for (const needle of ["# Records", "## General rules", "::: why", "Goggles protect the eyes.", ":icon[goggles]", "(asset:", "Merged body"]) {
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

async function step3Numbers() {
  const page = state.page;
  await focusEditorEnd(page);
  await selectHeading(page, 2, "Last clause");
  await waitClauses(page, ["5 Records", "5.1 General rules", "5.2 Last clause"]);
  // a link to a clause: its label is the number of the clause
  await focusEditorEnd(page);
  await page.keyboard.press("Enter");
  await page.keyboard.press("Enter");
  await page.keyboard.type("See ");
  await byId(page, "insert-link").click();
  await byId(page, "doc-link-search").fill("General");
  await page.keyboard.press("Enter");
  await byId(page, "doc-link-picker").waitFor({ state: "detached" });
  const link = byId(page, "preview-pane").locator("a.md-ref");
  await link.getByText("5.1", { exact: true }).waitFor();
  // a clause in the middle: the numbers after it move by themselves
  await (await findEditorLine(page, "General rules")).click();
  await page.keyboard.press("Home");
  await page.keyboard.type("## New clause");
  await page.keyboard.press("Enter");
  await page.keyboard.press("Enter");
  await waitClauses(page, ["5 Records", "5.1 New clause", "5.2 General rules", "5.3 Last clause"]);
  await link.getByText("5.2", { exact: true }).waitFor(); // the link goes with its clause
  await shoot(page, "3a-numbers-moved");
  await link.click();
  await waitActiveLine(page, "General rules");

  // a number typed by hand: one check for the document, and its fix takes the number away
  await focusEditorEnd(page);
  await selectHeading(page, 2, "9.9 Typed number");
  await byId(page, "check-pill").click();
  const typed = byId(page, "check-panel").locator('[data-testid^="check-item-"]', { hasText: /numbers are automatic/ });
  await typed.first().waitFor();
  const index = ((await typed.first().getAttribute("data-testid")) ?? "").replace("check-item-", "");
  await byId(page, "check-fix-" + index).click();
  await waitSavedAfterEdit(page);
  await typed.first().waitFor({ state: "hidden" });
  await waitClauses(page, ["5.4 Typed number"]);
  assert(!(await readEditorText(page)).includes("9.9"), "the typed number is still in the source");
  const saved = await readServerSource(state.qa, "qa.member", state.rev1);
  assert(!/^#+ \d/m.test(saved), "the saved source carries a clause number");
  assert(/^See \[5\.2\]\(#b-[a-z0-9]+\)/m.test(saved), "the saved link does not carry the new number of its clause");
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
    await findEditorLine(pageA, TEAM_MARK);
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
  assert((await byId(page, "insert-toolbar").count()) === 0, "a reader is offered the insert toolbar"); // the reason stands in its place
  assert((await byId(page, "revision-action-freeze").count()) === 0, "a non-author is offered Confirm revision");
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
  assert(/Confirmed/.test(frozenReason), "unexpected frozen reason: " + frozenReason);
  assert((await byId(page, "insert-toolbar").count()) === 0 && (await byId(page, "editor-readonly-reason").isVisible()), "a frozen revision still offers the insert toolbar, or does not say why it cannot be edited");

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
  await byId(page, "next-revision-rev").waitFor();
  assert((await byId(page, "next-revision-rev").inputValue()) === "2", "the next Rev. is not offered as 2");
  await byId(page, "next-revision-confirm").click();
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
  assert(statuses[0] === "changed" && statuses.slice(1).every((status) => status === "same"), "revision 1 and its copy differ in more than the Rev.: " + statuses.join(","));
  await folded.first().click();
  await page.waitForFunction((before) => document.querySelectorAll('[data-testid^="compare-block-"]').length > before, visibleBefore);
}

async function step8AdminPromoteIcon() {
  const context = await openUser("dev.admin");
  const page = await context.newPage();
  state.page = page;
  await page.goto(BASE_URL + "/admin");
  await byId(page, "admin-open-icons").click();
  const tile = byId(page, "admin-icon-goggles");
  await tile.hover(); // the decision takes the place of the key while the tile is pointed at
  await byId(page, "icon-promote-goggles").click();
  await byId(page, "icon-promote-goggles").waitFor({ state: "detached" });
  await byId(page, "admin-icons-status-official").click();
  await tile.waitFor();
  assert((await tile.getAttribute("data-status")) === "official", "goggles is not shown as official: " + (await tile.innerText())); // official is the normal state, so it has no chip
  const response = await context.request.get(BASE_URL + "/api/icons", { headers: { "X-Dev-User": "dev.admin" } });
  const icons = await response.json();
  assert(icons.find((icon) => icon.key === "goggles")?.status === "official", "the server does not list goggles as official");
}

// ---------- phase 2: two languages ----------

const BLOCK_MARKER_RE = /\{#(b-[a-z0-9]+)(?: \.(?:ai-draft|no-number)){0,2}\}/g; // 초안(D73) · 번호 없음(S9) 표시가 든 표지도 같은 id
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

function hasRev(text, rev) {
  return new RegExp('^rev: "' + rev + '"$', "m").test(text);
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
  const enLine = en.split("\n").findIndex((line) => line.startsWith("# "));
  assert(enLine > 0, "no chapter heading in the English copy");
  await (await findEditorLine(page, "목적")).click();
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
  await (await findEditorLine(page, TEAM_MARK)).click();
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
    if (/Number mismatch/.test(issues)) selected = index;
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
  // English: translate the chapter names (a copied language keeps the Korean ones until translated), one paragraph only English has. Rev. 2 is already there: step 7 gave it when it opened this revision
  const en = await readServerSource(state.qa, "qa.member", state.rev2, "en");
  assert(hasRev(en, "2"), "the English text does not carry the new Rev.");
  let translated = en;
  for (const [ko, enName] of Object.entries(EN_CHAPTERS)) translated = translated.replace(new RegExp("^# " + ko + "( |$)", "m"), "# " + enName + "$1");
  translated = translated.replace(/\s*$/, "\n\n" + EN_ONLY_TEXT + "\n");
  await replaceEditorText(page, translated);
  const savedEn = await readServerSource(state.qa, "qa.member", state.rev2, "en");
  assert(/^# Purpose/m.test(savedEn) && new RegExp(EN_ONLY_TEXT.replace(".", "\\.") + " \\{#b-").test(savedEn), "the English text was not saved with its new block marker");
  await openLangTab(page, "ko");
  assert(hasRev(await readServerSource(state.qa, "qa.member", state.rev2, "ko"), "2"), "the Korean text does not carry the new Rev.");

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
  await byId(page, "admin-open-backups").click();
  await waitAttribute(page, "backups-state", "data-state", "ready");
  const row = byId(page, "backups-row-" + SMOKE_DUMP_NAME);
  await row.waitFor();
  // size and time are checked in their own spans — the row text also holds the file name, which contains 2026
  const sizeText = (await byId(page, "backups-size-" + SMOKE_DUMP_NAME).innerText()).trim();
  assert(sizeText === SMOKE_DUMP_BYTES.length + " B", "the dump row size is " + JSON.stringify(sizeText) + ", expected " + SMOKE_DUMP_BYTES.length + " B");
  const time = byId(page, "backups-time-" + SMOKE_DUMP_NAME); // "Today 06:00", the whole date in the tooltip
  const [timeText, wholeTime] = [(await time.innerText()).trim(), await time.getAttribute("title")];
  assert(/\d{2}:\d{2}$/.test(timeText) && /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$/.test(wholeTime ?? ""), "the dump row time is " + JSON.stringify([timeText, wholeTime]) + ", expected a time and a whole date in the tooltip");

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
  await byId(page, "admin-open-directory").click();
  await waitAttribute(page, "directory-configured", "data-configured", "true"); // the backend got N8N_HR_URL and N8N_HR_TOKEN
  assert((await byId(page, "directory-enabled").getAttribute("data-enabled")) === "false", "HR_SYNC_ENABLED must stay off for the smoke");

  await byId(page, "directory-preview-run").click();
  await byId(page, "directory-preview-created").waitFor();
  const previewPeople = (await byId(page, "directory-preview-created").innerText()).trim();
  const previewDepartments = (await byId(page, "directory-preview-departments_created").innerText()).trim();
  assert(previewPeople === "+8", "the preview shows " + previewPeople + " new people, expected +8 (fake HR normal scenario)");
  assert(previewDepartments === "+4", "the preview shows " + previewDepartments + " new departments, expected +4");

  // the next orphans read after the click is the one the sync triggers (registered before the click so it cannot be missed)
  const orphansAfterSync = page.waitForResponse((response) => response.request().method() === "GET" && new URL(response.url()).pathname === "/api/admin/hr-sync/orphans", { timeout: TIMEOUT_MS });
  await byId(page, "directory-sync-run").click();
  // fresh DB + normal fake scenario: the preview has no deactivations and no department deletions, so Sync now must not ask
  await page.waitForSelector('[data-testid="directory-result"], [data-testid="directory-confirm"]');
  assert((await byId(page, "directory-confirm").count()) === 0, "a confirm opened although the preview showed no deactivations and no department deletions");
  await byId(page, "directory-result").waitFor();
  assert((await byId(page, "directory-result").getAttribute("data-aborted")) === "false", "the sync stopped: " + (await byId(page, "directory-result").innerText()));
  const created = (await byId(page, "directory-result-created").innerText()).trim();
  assert(created === "+8", "the sync created " + created + " people, expected +8");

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
  await createBlankSop(page, REVIEW_TITLE);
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
  await replaceEditorText(page, filled.replace(/\s*$/, "") + "\n\n## Gowning\n\n" + REVIEW_SENTENCE + "\n\n" + REVIEW_SECOND + "\n");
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
  await byId(page, "todo-review-" + review.revId).click(); // the "Review request" card of "My tasks" on the home page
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

// ---------- phase 4: flowcharts (steps 18-22) — one new document that dev.admin writes and qa.member reviews ----------

const FLOW_TITLE = "Flow SOP " + RUN_TAG;
const FLOW_DOC_NO = "SOP-FLW-" + RUN_TAG;
const FLOW_TEXT = { process: "시료 칭량", decision: "기준에 적합한가?", added: "기록 보관", suggested: "시료 정밀 칭량", changed: "공정 종료" };
const FLOW_ANSWER_YES = "예";
const FLOW_ANSWER_NO = "아니오";
const FLOW_EN_TEXT = { n1: "Start", n2: "Weigh the sample", n3: "End", n4: "Within the limit?", "예": "Yes", "아니오": "No" }; // by box id, and by the Korean answer: the English copy of the drawing
const FLOW_PREVIEW_SVG = '[data-testid="preview-pane"] .md-flow-figure > svg.md-flow'; // the server's drawing in the preview (backend app/dialect/html.py)
const flow = { docId: 0, revId: 0, rev2: 0, admin: null, page: null, cells: null };

function flowEditorUrl(revisionId, lang = null) {
  return BASE_URL + "/documents/" + flow.docId + "/revisions/" + revisionId + (lang ? "?lang=" + lang : "");
}

function readFlowSource(lang = "ko", revisionId = flow.revId) {
  return readServerSource(flow.admin, "dev.admin", revisionId, lang);
}

async function postApi(context, loginId, path, data) {
  const response = await context.request.post(BASE_URL + path, { headers: { "X-Dev-User": loginId }, data });
  assert(response.ok(), "POST " + path + " answered " + response.status());
  return response.json();
}

// the first mermaid fence of a source: its lines and where they sit
function readFence(source) {
  const lines = source.split("\n");
  const open = lines.findIndex((line) => /^\s*```mermaid\s*$/.test(line));
  assert(open >= 0, "the source has no mermaid fence");
  const close = lines.findIndex((line, index) => index > open && /^\s*```\s*$/.test(line));
  assert(close > open, "the mermaid fence is not closed");
  return { open, close, text: lines.slice(open, close + 1).join("\n") };
}

// what the server reads from the fence of a source (the same parse the drawing window opens with)
async function readFlowGraph(source) {
  const parsed = await postApi(flow.admin, "dev.admin", "/api/dialect/flowcharts/parse", { markdown: readFence(source).text });
  assert(parsed.issues.filter((issue) => issue.severity === "block").length === 0, "the server cannot read the flowchart: " + JSON.stringify(parsed.issues));
  return parsed.graph;
}

function sameCells(left, right) {
  const sorted = (cells) => JSON.stringify(Object.entries(cells).sort(([a], [b]) => a.localeCompare(b)));
  return sorted(left) === sorted(right);
}

function summarizeShape(graph) {
  return JSON.stringify({ direction: graph.direction, boxes: graph.boxes.map(({ id, kind, row, col }) => [id, kind, row, col]), arrows: graph.arrows.map(({ source, target }) => [source, target]) });
}

// the dialog redraws 150 ms after the last edit: busy goes up at once and comes down with the new drawing
async function waitFlowDrawn(page) {
  await page.waitForFunction(() => document.querySelector('[data-testid="flow-canvas"]')?.getAttribute("aria-busy") === "false");
}

// a long text wraps into several <text> lines with no space between them in textContent, so the compare drops all spaces
async function waitBoxText(page, boxId, text) {
  await page.waitForFunction(
    ([id, wanted]) => (document.querySelector('[data-testid="flow-box-' + id + '"]')?.textContent ?? "").replace(/\s+/g, "").includes(wanted),
    [boxId, text.replace(/\s+/g, "")],
  );
}

async function waitFlowBoxes(page, ids) {
  await byId(page, "flow-canvas").waitFor();
  for (const id of ids) await byId(page, "flow-box-" + id).waitFor();
  await waitFlowDrawn(page);
}

async function readFlowCells(page) {
  return page.locator('[data-testid^="flow-box-n"]').evaluateAll((nodes) =>
    Object.fromEntries(nodes.map((node) => [node.getAttribute("data-testid").replace("flow-box-", ""), [Number(node.getAttribute("data-row")), Number(node.getAttribute("data-col"))]])),
  );
}

// a real mouse drag from the middle of one element to a point (the box to its own spot, a handle to another box)
async function dragBetween(page, fromBox, to, steps = 15) {
  await page.mouse.move(fromBox.x + fromBox.width / 2, fromBox.y + fromBox.height / 2);
  await page.mouse.down();
  await page.mouse.move(to.x, to.y, { steps });
}

// The server lays out the drawing from a table of character widths (backend app/dialect/flowchart/text.py: Hangul 0.865 em at 9 pt) and never sees the
// browser's font. So the browser's own width of each text must match that table, and the text must fit the shape — a decision box is a diamond, not its frame.
async function measureFlowTexts(page) {
  return page.evaluate(async (selector) => {
    await document.fonts.ready;
    const FONT_SIZE = 9;
    const HANGUL_EM = 0.865;
    const LINE_HEIGHT = 12;
    const result = { boxes: 0, texts: 0, wide: [], outside: [] };
    for (const group of document.querySelectorAll(selector + " g.md-flow-box")) {
      result.boxes += 1;
      const shape = group.firstElementChild;
      const frame = shape.getBBox();
      const texts = [...group.querySelectorAll("text")];
      const widest = Math.max(...texts.map((text) => text.getComputedTextLength()));
      for (const text of texts) {
        result.texts += 1;
        const hangul = /^[가-힣]+/.exec(text.textContent ?? "")?.[0].length ?? 0;
        if (hangul > 0) {
          const actual = text.getSubStringLength(0, hangul);
          const planned = hangul * HANGUL_EM * FONT_SIZE;
          if (Math.abs(actual - planned) > planned * 0.03) result.wide.push(text.textContent + " is " + actual.toFixed(1) + " wide, the server planned " + planned.toFixed(1));
        }
      }
      const share = shape.tagName === "rect" ? Math.max(widest / frame.width, (texts.length * LINE_HEIGHT) / frame.height) : widest / frame.width + (texts.length * LINE_HEIGHT) / frame.height; // a text block fits a diamond when w/W + h/H <= 1
      if (share > 1) result.outside.push(texts.map((text) => text.textContent).join(" ") + " takes " + share.toFixed(2) + " of its " + shape.tagName);
    }
    return result;
  }, FLOW_PREVIEW_SVG);
}

async function expectTextsInsideBoxes(page, boxCount) {
  await page.locator(FLOW_PREVIEW_SVG).first().waitFor();
  const measured = await measureFlowTexts(page);
  assert(measured.boxes === boxCount, "the preview draws " + measured.boxes + " boxes, expected " + boxCount);
  assert(measured.texts >= boxCount && measured.wide.length === 0, "the browser's font does not match the server's width table: " + measured.wide.join(" | "));
  assert(measured.outside.length === 0, "a text does not fit its box: " + measured.outside.join(" | "));
}

// the preview drawing: press twice on an empty corner to open the drawing window on it
async function openFlowFromPreview(page) {
  const figure = page.locator(FLOW_PREVIEW_SVG).first();
  await figure.waitFor();
  const frame = await figure.boundingBox();
  await figure.dblclick({ position: { x: Math.max(frame.width - 4, 1), y: 4 } });
  await byId(page, "flow-dialog").waitFor();
}

async function readCheckTexts(page) {
  if ((await byId(page, "check-panel").count()) === 0) await byId(page, "check-pill").click();
  await byId(page, "check-panel").waitFor();
  return byId(page, "check-panel").locator('[data-testid^="check-item-"]').allInnerTexts();
}

// the server checks the other language's saved text: wait until the list says it
async function waitCheckTexts(page, isWanted, label) {
  const deadline = Date.now() + SAVE_TIMEOUT_MS;
  let texts = [];
  for (;;) {
    texts = await readCheckTexts(page);
    if (isWanted(texts)) return texts;
    if (Date.now() > deadline) throw new Error("the checks never showed " + label + ": " + texts.join(" | "));
    await page.waitForTimeout(400);
  }
}

async function step18FlowchartDraw() {
  const context = await openUser("dev.admin");
  flow.admin = context;
  const page = await context.newPage();
  flow.page = page;
  state.page = page;
  await page.goto(BASE_URL + "/");
  await createBlankSop(page, FLOW_TITLE);
  await page.waitForURL(/\/documents\/\d+\/revisions\/\d+/);
  const found = /\/documents\/(\d+)\/revisions\/(\d+)/.exec(page.url());
  assert(found, "no document / revision id in " + page.url());
  flow.docId = Number(found[1]);
  flow.revId = Number(found[2]);
  await byId(page, "editor-source").waitFor();
  await waitAttribute(page, "revision-state", "data-state", "draft");
  // the header is filled now: step 22 freezes this document
  const skeleton = await readFlowSource();
  const filled = skeleton.replace(/^doc_no: ""/m, 'doc_no: "' + FLOW_DOC_NO + '"').replace(/^rev: ""/m, 'rev: "1"');
  assert(filled.includes(FLOW_DOC_NO) && /^rev: "1"/m.test(filled), "the skeleton has no empty doc_no / rev line to fill");
  await replaceEditorText(page, filled);

  // the cursor at the end of a heading line, then the + Insert menu: a new drawing starts as start -> process -> end
  await (await findEditorLine(page, "목적")).click();
  await page.keyboard.press("End");
  await byId(page, "insert-flowchart").click();
  await byId(page, "flow-dialog").waitFor();
  await waitFlowBoxes(page, ["n1", "n2", "n3"]);
  assert((await page.locator('[data-testid^="flow-line-"]').count()) === 2, "a new drawing does not start with two arrows");

  // text of the process box through the right column, then a decision box
  await byId(page, "flow-box-n2").click();
  await byId(page, "flow-box-text").fill(FLOW_TEXT.process);
  await waitBoxText(page, "n2", FLOW_TEXT.process);
  await byId(page, "flow-add-decision").click();
  await byId(page, "flow-box-text").fill(FLOW_TEXT.decision);
  await waitAttribute(page, "flow-box-n4", "data-kind", "decision");
  await waitBoxText(page, "n4", FLOW_TEXT.decision);
  await waitFlowDrawn(page);

  // connect by dragging from the left handle of the process box onto the decision box: one more line
  const lines = page.locator('[data-testid^="flow-line-"]');
  const before = await lines.count();
  await byId(page, "flow-box-n2").hover(); // the handles show on hover
  const handle = await byId(page, "flow-handle-n2-left").boundingBox();
  const target = await byId(page, "flow-box-n4").boundingBox();
  await dragBetween(page, handle, { x: target.x + target.width / 2, y: target.y + target.height / 2 });
  await page.mouse.up();
  await page.waitForFunction((wanted) => document.querySelectorAll('[data-testid^="flow-line-"]').length === wanted, before + 1);
  await waitFlowDrawn(page);

  // connect from the right column: the decision box -> end box and back to the process box, each answer written on the arrow
  await byId(page, "flow-box-n4").click();
  await byId(page, "flow-connect-target").selectOption("n3");
  await byId(page, "flow-connect").click();
  await byId(page, "flow-arrow-text-0").fill(FLOW_ANSWER_YES);
  await byId(page, "flow-connect-target").selectOption("n2");
  await byId(page, "flow-connect").click();
  await byId(page, "flow-arrow-text-1").fill(FLOW_ANSWER_NO);
  await waitFlowDrawn(page);
  assert((await lines.count()) === 5, "the drawing has " + (await lines.count()) + " lines, expected 5");
  await shoot(page, "18a-flow-dialog");

  await byId(page, "flow-apply").click();
  await byId(page, "flow-dialog").waitFor({ state: "detached" });
  await waitSavedAfterEdit(page);
  const source = await readFlowSource();
  assert(source.includes("```mermaid") && !/^\s*%% grid /m.test(source), "the source has no fence, or a grid line although nothing was moved by hand");
  const graph = await readFlowGraph(source);
  const texts = Object.fromEntries(graph.boxes.map((box) => [box.id, box.text]));
  assert(graph.boxes.length === 4 && graph.arrows.length === 5, "the server reads " + graph.boxes.length + " boxes and " + graph.arrows.length + " arrows");
  assert(texts.n2 === FLOW_TEXT.process && texts.n4 === FLOW_TEXT.decision && graph.boxes.find(({ id }) => id === "n4")?.kind === "decision", "the box texts are " + JSON.stringify(texts));
  assert(JSON.stringify(graph.arrows.filter(({ source: from }) => from === "n4").map(({ target: to, text }) => [to, text])) === JSON.stringify([["n3", FLOW_ANSWER_YES], ["n2", FLOW_ANSWER_NO]]), "the decision arrows are " + JSON.stringify(graph.arrows));
  assert(graph.arrows.some(({ source: from, target: to }) => from === "n2" && to === "n4"), "the dragged arrow n2 -> n4 is not in the source");
  await expectTextsInsideBoxes(page, 4);
  await shoot(page, "18b-flow-preview");
}

async function step19FlowchartMovePdf() {
  const page = flow.page;
  state.page = page;
  await openFlowFromPreview(page);
  await waitFlowBoxes(page, ["n1", "n2", "n3", "n4"]);
  const first = await readFlowCells(page);

  // press-and-drag the decision box to the left of the first column: a new column opens there (the drop mark shows), the other boxes move right
  const boxes = await page.locator('[data-testid^="flow-box-n"]').evaluateAll((nodes) => nodes.map((node) => node.getBoundingClientRect().left));
  const decision = await byId(page, "flow-box-n4").boundingBox();
  await dragBetween(page, decision, { x: Math.min(...boxes) - 20, y: decision.y + decision.height / 2 }); // the drop spot follows the middle of the dragged box
  await byId(page, "flow-drop-mark").waitFor({ state: "attached" });
  await shoot(page, "19a-flow-drop-mark");
  await page.mouse.up();
  await page.waitForFunction(() => document.querySelector('[data-testid="flow-box-n4"]')?.getAttribute("data-col") === "1");
  await waitFlowDrawn(page);
  const dropped = await readFlowCells(page);
  assert(dropped.n4[1] === 1 && dropped.n1[1] > first.n1[1], "the drop did not open a column at the left: " + JSON.stringify([first, dropped]));

  // one box by the arrow key: the start box moves one column to the right
  await byId(page, "flow-box-n1").click();
  const before = Number(await byId(page, "flow-box-n1").getAttribute("data-col"));
  assert((await page.evaluate(() => document.activeElement?.closest(".react-flow__node")?.getAttribute("data-id") ?? "")) === "n1", "the start box does not hold the focus");
  await page.keyboard.press("ArrowRight");
  await page.waitForFunction((was) => Number(document.querySelector('[data-testid="flow-box-n1"]')?.getAttribute("data-col")) !== was, before);
  await waitFlowDrawn(page);
  const moved = await readFlowCells(page);

  await byId(page, "flow-apply").click();
  await byId(page, "flow-dialog").waitFor({ state: "detached" });
  await waitSavedAfterEdit(page);
  const source = await readFlowSource();
  assert(/^\s*%% grid /m.test(source), "no grid line in the source after the boxes were moved");
  const graph = await readFlowGraph(source);
  flow.cells = Object.fromEntries(graph.boxes.map(({ id, row, col }) => [id, [row, col]]));
  assert(sameCells(flow.cells, moved), "the grid line " + JSON.stringify(flow.cells) + " is not the layout of the window " + JSON.stringify(moved));
  await expectTextsInsideBoxes(page, 4);

  // open it again: the same cells; closing with no edit asks nothing
  await openFlowFromPreview(page);
  await waitFlowBoxes(page, ["n1", "n2", "n3", "n4"]);
  const reopened = await readFlowCells(page);
  assert(sameCells(reopened, flow.cells), "the cells after opening again are " + JSON.stringify(reopened) + ", saved " + JSON.stringify(flow.cells));
  await byId(page, "flow-cancel").click();
  await byId(page, "flow-dialog").waitFor({ state: "detached" });

  const [download] = await Promise.all([page.waitForEvent("download", { timeout: 60_000 }), byId(page, "pdf-download").click()]);
  assert(download.suggestedFilename().includes("_DRAFT"), "the PDF file name has no _DRAFT: " + download.suggestedFilename());
  const bytes = readFileSync(await download.path());
  assert(bytes.subarray(0, 5).toString("latin1") === "%PDF-", "the draft PDF does not start with %PDF");
  if (SHOTS) {
    mkdirSync(join(SHOT_DIR, "shots"), { recursive: true });
    writeFileSync(join(SHOT_DIR, "shots", "19b-flowchart-draft.pdf"), bytes);
  }
}

async function step20FlowchartPair() {
  const page = flow.page;
  state.page = page;
  await page.goto(flowEditorUrl(flow.revId));
  await byId(page, "editor-source").waitFor();
  await byId(page, "lang-add-en").click();
  await page.waitForURL((url) => url.searchParams.get("lang") === "en");
  await waitAttribute(page, "lang-tab-en", "aria-current", "page");
  await byId(page, "editor-source").waitFor();

  // English: the copy holds the Korean texts - translate the boxes, the answers and the chapter names (the template checks them), like step 11
  const copy = await readFlowSource("en");
  const korean = await readFlowGraph(copy);
  const english = { boxes: {}, answers: {} };
  let translated = copy;
  for (const box of korean.boxes) {
    english.boxes[box.id] = FLOW_EN_TEXT[box.id];
    assert(english.boxes[box.id], "no English text for the box " + box.id);
    translated = translated.split('"' + box.text + '"').join('"' + english.boxes[box.id] + '"');
  }
  for (const answer of [FLOW_ANSWER_YES, FLOW_ANSWER_NO]) translated = translated.split('"' + answer + '"').join('"' + FLOW_EN_TEXT[answer] + '"');
  for (const [ko, enName] of Object.entries(EN_CHAPTERS)) translated = translated.replace(new RegExp("^# " + ko + "( |$)", "m"), "# " + enName + "$1");
  await replaceEditorText(page, translated);
  const englishGraph = await readFlowGraph(await readFlowSource("en"));
  assert(summarizeShape(englishGraph) === summarizeShape(korean) && englishGraph.boxes.every(({ id, text }) => text === english.boxes[id]), "the English drawing is " + JSON.stringify(englishGraph.boxes));

  // Korean: one more box through the drawing window
  await openLangTab(page, "ko");
  await openFlowFromPreview(page);
  await waitFlowBoxes(page, ["n1", "n2", "n3", "n4"]);
  await byId(page, "flow-add-process").click();
  await byId(page, "flow-box-text").fill(FLOW_TEXT.added);
  await waitBoxText(page, "n5", FLOW_TEXT.added);
  await waitFlowDrawn(page);
  await byId(page, "flow-apply").click();
  await byId(page, "flow-dialog").waitFor({ state: "detached" });
  await waitSavedAfterEdit(page);
  assert((await readFlowGraph(await readFlowSource("ko"))).boxes.length === 5, "the Korean drawing has no fifth box");

  // English: the pair check blocks, the fix takes the Korean shape and keeps every English text
  await openLangTab(page, "en");
  const blocked = await waitCheckTexts(page, (texts) => texts.some((text) => /Flowchart box mismatch/.test(text)), "the differing boxes");
  const fixIndex = blocked.findIndex((text) => /Flowchart box mismatch/.test(text));
  await shoot(page, "20a-pair-flowchart-boxes");
  await byId(page, "check-fix-" + fixIndex).click(); // the English side loses no text of its own, so there is nothing to ask
  await waitSavedAfterEdit(page);
  const fixed = await readFlowGraph(await readFlowSource("en"));
  assert(fixed.boxes.length === 5 && summarizeShape(fixed) === summarizeShape(await readFlowGraph(await readFlowSource("ko"))), "the fix did not take the Korean shape: " + summarizeShape(fixed));
  for (const [id, text] of Object.entries(english.boxes)) assert(fixed.boxes.find((box) => box.id === id)?.text === text, "the fix changed the English text of " + id);
  assert(fixed.boxes.find(({ id }) => id === "n5")?.text === FLOW_TEXT.added, "the new box carries " + JSON.stringify(fixed.boxes.find(({ id }) => id === "n5")?.text) + ", expected the Korean text");
  // which answer goes where matters more than which answers there are: a swapped Yes and No is the worst mistake of this fix (D49)
  const answers = fixed.arrows.filter(({ source: from }) => from === "n4").map(({ target: to, text }) => [to, text]);
  assert(JSON.stringify(answers) === JSON.stringify([["n3", FLOW_EN_TEXT["예"]], ["n2", FLOW_EN_TEXT["아니오"]]]), "the English answers changed or moved to another arrow: " + JSON.stringify(fixed.arrows));

  // the checks now say the one untranslated box, and no longer the shape
  const after = await waitCheckTexts(page, (texts) => !texts.some((text) => /Flowchart box mismatch/.test(text)) && texts.some((text) => /Same flowchart text in both languages/.test(text)), "the untranslated box only");
  const same = after.find((text) => /Same flowchart text in both languages/.test(text));
  assert(same.includes(FLOW_TEXT.added), "the same-text check does not name the new box: " + same);
  assert(!same.includes(FLOW_EN_TEXT.n2) && !same.includes(FLOW_EN_TEXT.n4), "the same-text check names a translated box: " + same);
  await shoot(page, "20b-pair-flowchart-text");
}

async function step21FlowchartReview() {
  const page = flow.page;
  state.page = page;
  await page.goto(flowEditorUrl(flow.revId, "ko"));
  await byId(page, "editor-source").waitFor();
  await byId(page, "revision-state").waitFor();
  const dueOn = formatKstDate(3);
  await byId(page, "revision-more").click();
  await byId(page, "round-open-menu").click();
  await byId(page, "round-dialog").waitFor();
  await byId(page, "round-reviewer-search").fill("qa.member");
  await byId(page, "round-reviewer-option-qa.member").click();
  await byId(page, "round-reviewer-qa.member").waitFor();
  await byId(page, "round-due").fill(dueOn);
  await byId(page, "round-save-draft").click();
  await byId(page, "round-dialog").waitFor({ state: "detached" });
  await byId(page, "editor-round-chip").click();
  await byId(page, "round-send").click();
  await waitAttribute(page, "review-round-chip", "data-state", "open");

  // the reviewer presses a box of the drawing: the whole text of the box is picked, and the tool offers a suggestion
  const context = await openUser("qa.member");
  const reviewer = await context.newPage();
  state.page = reviewer; // a failure here is on the reviewer's screen
  await reviewer.goto(BASE_URL + "/documents/" + flow.docId + "/revisions/" + flow.revId + "/review?lang=ko");
  await byId(reviewer, "review-doc").waitFor();
  const box = byId(reviewer, "review-doc").locator("g.md-flow-box").filter({ hasText: FLOW_TEXT.process });
  await box.first().waitFor();
  await box.first().click();
  await reviewer.waitForFunction((wanted) => (window.getSelection()?.toString() ?? "").replace(/\s+/g, " ").trim() === wanted, FLOW_TEXT.process);
  await byId(reviewer, "review-toolbar").waitFor();
  await byId(reviewer, "review-toolbar-suggest").click();
  assert((await byId(reviewer, "review-compose-quote").innerText()).replace(/\s+/g, " ").trim() === FLOW_TEXT.process, "the suggestion form does not quote the whole box text");
  await byId(reviewer, "review-compose").locator("textarea").first().fill(FLOW_TEXT.suggested);
  await shoot(reviewer, "21a-flow-box-suggest");
  await byId(reviewer, "review-compose-submit").click();
  await byId(reviewer, "review-compose").waitFor({ state: "detached" });
  await waitThreadCards(reviewer, 1);
  const threads = (await readApi(context, "qa.member", "/api/revisions/" + flow.revId + "/review/threads")).threads;
  assert(threads.length === 1 && threads[0].kind === "suggestion" && threads[0].quote === FLOW_TEXT.process && threads[0].suggestion_text === FLOW_TEXT.suggested && threads[0].anchor.state === "ok", "the server thread is " + JSON.stringify(threads.map((thread) => [thread.kind, thread.quote, thread.suggestion_text, thread.anchor.state])));
  await context.close();

  // the author can comment too now that a round is open — two presses on the drawing still open the drawing window, not the comment tool
  state.page = page;
  await byId(page, "editor-side-preview").click();
  await openFlowFromPreview(page);
  assert((await byId(page, "review-toolbar").count()) === 0, "the comment tool opened over the drawing window");
  await byId(page, "flow-cancel").click();
  await byId(page, "flow-dialog").waitFor({ state: "detached" });
  assert((await byId(page, "review-toolbar").count()) === 0, "the comment tool opened after the drawing window closed");

  // the author takes it: only that box's text changes, the shape (cells, arrows) stays
  const beforeSource = await readFlowSource();
  const beforeGraph = await readFlowGraph(beforeSource);
  await page.goto(flowEditorUrl(flow.revId, "ko"));
  await byId(page, "editor-source").waitFor();
  await byId(page, "editor-side-threads").click();
  await page.waitForFunction(() => document.querySelector('[data-testid="editor-thread-count"]')?.textContent?.trim() === "1");
  await byId(page, "review-action-accept-" + threads[0].id).click();
  await waitAttribute(page, "review-card-" + threads[0].id, "data-state", "accepted");
  await waitSaveState(page, ["idle"]);
  const afterSource = await readFlowSource();
  const afterGraph = await readFlowGraph(afterSource);
  assert(summarizeShape(afterGraph) === summarizeShape(beforeGraph), "the accepted suggestion changed the shape: " + summarizeShape(afterGraph));
  assert(JSON.stringify(afterGraph.arrows) === JSON.stringify(beforeGraph.arrows), "the accepted suggestion changed an arrow text");
  const changedBoxes = afterGraph.boxes.filter((after, index) => after.text !== beforeGraph.boxes[index].text).map(({ id, text }) => [id, text]);
  assert(JSON.stringify(changedBoxes) === JSON.stringify([["n2", FLOW_TEXT.suggested]]), "the changed box texts are " + JSON.stringify(changedBoxes));
  assert(readFence(afterSource).text.split("\n").filter((line, index) => line !== readFence(beforeSource).text.split("\n")[index]).length === 1, "more than one line of the fence changed");
  await findEditorLine(page, FLOW_TEXT.suggested);
  await shoot(page, "21b-flow-box-accepted");
}

// the freeze asks about the open comment (the follow-up the accepted suggestion opened on the English side) and may block: either way the end is the frozen state
async function freezeFlowRevision(page) {
  await byId(page, "revision-action-freeze").click();
  const read = () =>
    page.waitForFunction(() => {
      if (document.querySelector('[data-testid="freeze-open-threads-dialog"]')) return "warning";
      if (document.querySelector('[data-testid="freeze-blocked"]')) return "blocked";
      return document.querySelector('[data-testid="revision-state"]')?.getAttribute("data-state") === "frozen" ? "frozen" : false;
    });
  let outcome = await (await read()).jsonValue();
  assert(outcome === "warning", "the freeze did not ask about the follow-up the accepted suggestion opened on the English side (D37): " + outcome);
  await byId(page, "freeze-open-threads-confirm").click();
  outcome = await (await page.waitForFunction(() => (document.querySelector('[data-testid="freeze-blocked"]') ? "blocked" : document.querySelector('[data-testid="revision-state"]')?.getAttribute("data-state") === "frozen" ? "frozen" : false))).jsonValue();
  if (outcome === "blocked") throw new Error("the freeze is blocked by the checks: " + (await byId(page, "freeze-blocked").innerText()).replace(/\s+/g, " ").slice(0, 400));
  await waitAttribute(page, "revision-state", "data-state", "frozen");
}

async function step22FlowchartFreezeCompare() {
  const page = flow.page;
  state.page = page;
  await freezeFlowRevision(page);
  const [download] = await Promise.all([page.waitForEvent("download", { timeout: 60_000 }), byId(page, "pdf-download").click()]);
  const name = download.suggestedFilename();
  assert(/_en-ko\.pdf$/.test(name) && !name.includes("_DRAFT"), "the two-language PDF name is " + name);
  const response = await flow.admin.request.get(BASE_URL + "/api/revisions/" + flow.revId + "/pdf", { headers: { "X-Dev-User": "dev.admin" } });
  assert(response.ok(), "GET pdf answered " + response.status());
  const body = await response.body();
  assert(body.subarray(0, 5).toString("latin1") === "%PDF-", "the PDF from the API does not start with %PDF");
  if (SHOTS) {
    mkdirSync(join(SHOT_DIR, "shots"), { recursive: true });
    writeFileSync(join(SHOT_DIR, "shots", "22a-flowchart-two-set.pdf"), body);
  }

  await byId(page, "revision-action-publish").click();
  await byId(page, "publish-dialog").waitFor();
  await byId(page, "publish-approved-on").fill("2026-12-01");
  await byId(page, "publish-effective-on").fill("2026-12-15");
  await byId(page, "publish-confirm").click();
  await waitAttribute(page, "revision-state", "data-state", "published");
  await byId(page, "revision-action-open_next").click();
  await byId(page, "next-revision-confirm").click();
  await page.waitForURL((url) => /\/revisions\/\d+/.test(url.pathname) && !url.pathname.endsWith("/revisions/" + flow.revId));
  flow.rev2 = Number(/\/revisions\/(\d+)/.exec(page.url())[1]);
  await waitAttribute(page, "revision-state", "data-state", "draft");

  // next revision: the text of one box changes (Korean), nothing else
  await page.goto(flowEditorUrl(flow.rev2, "ko"));
  await byId(page, "editor-source").waitFor();
  await openFlowFromPreview(page);
  await waitFlowBoxes(page, ["n1", "n2", "n3", "n4", "n5"]);
  await byId(page, "flow-box-n3").click();
  await byId(page, "flow-box-text").fill(FLOW_TEXT.changed);
  await waitBoxText(page, "n3", FLOW_TEXT.changed);
  await waitFlowDrawn(page);
  await byId(page, "flow-apply").click();
  await byId(page, "flow-dialog").waitFor({ state: "detached" });
  await waitSavedAfterEdit(page);
  const nextGraph = await readFlowGraph(await readFlowSource("ko", flow.rev2));
  assert(nextGraph.boxes.find(({ id }) => id === "n3")?.text === FLOW_TEXT.changed, "the next revision does not carry the changed box text");

  // the server's compare: one changed box on each side, nothing added or removed, not a layout-only change
  const compared = await readApi(flow.admin, "dev.admin", "/api/compare?lang=ko&old=rev-" + flow.revId + "&new=rev-" + flow.rev2);
  const marked = compared.blocks.filter((block) => (block.old_marks?.length ?? 0) > 0 || (block.new_marks?.length ?? 0) > 0);
  assert(marked.length === 1, "the compare marks " + marked.length + " blocks, expected the one flowchart");
  for (const marks of [marked[0].old_marks, marked[0].new_marks]) {
    assert(marks.length === 1 && marks[0].kind === "changed" && marks[0].part === "box", "the marks are " + JSON.stringify(marks));
  }
  assert(marked[0].layout_only === false && marked[0].new_marks[0].text.includes(FLOW_TEXT.changed), "the compare block is " + JSON.stringify([marked[0].layout_only, marked[0].new_marks]));

  // the compare screen (preview mode): the same box is marked on both drawings (the mark classes: backend app/dialect/flowchart/svg.py, colors in compare.css)
  await page.goto(BASE_URL + "/documents/" + flow.docId + "/compare?lang=ko&old=rev-" + flow.revId + "&new=rev-" + flow.rev2);
  await byId(page, "compare-old-label").waitFor();
  await byId(page, "compare-mode-preview").click();
  const legend = page.locator('[data-testid^="compare-flow-legend-"]');
  await legend.first().waitFor();
  assert((await legend.count()) === 1, "the compare screen shows " + (await legend.count()) + " flowchart legends");
  const index = (await legend.first().getAttribute("data-testid")).replace("compare-flow-legend-", "");
  for (const side of ["old", "new"]) {
    const cell = byId(page, "compare-" + side + "-" + index);
    await cell.locator("svg.md-flow").first().waitFor();
    assert((await cell.locator("g.md-flow-box.md-flow-changed").count()) === 1, "the " + side + " drawing has " + (await cell.locator("g.md-flow-box.md-flow-changed").count()) + " changed boxes, expected 1");
    assert((await cell.locator(".md-flow-added, .md-flow-removed").count()) === 0, "the " + side + " drawing marks an added or removed part");
  }
  assert((await byId(page, "compare-new-" + index).locator("g.md-flow-box.md-flow-changed").textContent()).replace(/\s+/g, "").includes(FLOW_TEXT.changed.replace(/\s+/g, "")), "the marked box on the new side is not the changed one");
  await shoot(page, "22b-flow-compare-marks");
}

// ---------- the AI steps (phase 6, steps 27-30) ----------
// They follow one new document of dev.admin (the author of both languages) and need the fake company AI (backend/scripts/fake_ai_server.py, port 9789) and a backend
// started with AI_ENABLED=true AI_BASE_URL=http://127.0.0.1:9789/v1 AI_MODEL=fake. The icon goggles comes from steps 2 and 8 (an unknown icon would block the freeze).
// The document is written with the words the fake AI knows (its word table), so every draft goes in: an unknown Korean word is kept and the draft is refused as "language".
// backend/tests/ai/test_smoke_document.py runs this same document through the same API, so a change here goes there too.

const AI_TITLE = "AI Smoke " + RUN_TAG;
const AI_DOC_NO = "SOP-AIF-" + RUN_TAG;
const FAKE_AI_URL = (process.env.FAKE_AI_URL ?? "http://127.0.0.1:9789").replace(/\/$/, ""); // only its /_mode is used from here: the backend asks the model itself
const AI_RUN_TIMEOUT_MS = 60_000; // a run waits for the backend, which waits for the model (one retry of a refused call pauses 1 s)
const CONFIRM_HOLD_WAIT_MS = 500; // the pair table ignores an Enter within 0.4 s of the focus arriving (frontend lib/pairs-model.ts CONFIRM_HOLD_MS) so that a held key cannot confirm unread drafts
const AI_FIRST = "원료를 30분 동안 칭량한다.";
const AI_EDITED = "원료를 20분 동안 칭량한다."; // the Korean paragraph that changes after + English: the English copy keeps the old Korean one
const AI_EXTRA = ["전원을 확인한다.", "원료를 보관한다."]; // step 30: two paragraphs only Korean has
const AI_DRAFT_COUNT = 6; // paragraph, two list items, table, paragraph, flowchart — the four chapter names are renamed without AI and carry no mark
const AI_BODIES = {
  "# 목적": AI_FIRST,
  "# 적용 범위": "- :icon[goggles] 보안경을 착용한다.\n- 장갑을 착용한다.",
  "# 책임": "| 목적 | 범위 | 책임 |\n|---|---|---|\n| 원료 || 장갑 |\n| 전원 | 설치 | 칭량 |",
  "# 절차": '전원을 끈다.\n\n```mermaid\nflowchart TD\n    n1(["절차"])\n    n2["원료 칭량"]\n    n3(["기록한다"])\n    n1 --> n2\n    n2 --> n3\n```',
};
const ai = { admin: null, page: null, docId: 0, revId: 0 };

async function setFakeAiMode(mode) {
  let response;
  try {
    response = await fetch(FAKE_AI_URL + "/_mode", { method: "POST", body: JSON.stringify({ mode }) });
  } catch (error) {
    throw new Error("the fake AI server does not answer at " + FAKE_AI_URL + " (" + (error instanceof Error ? error.message : String(error)) + "): start it from backend/ with: .venv/bin/python -m scripts.fake_ai_server --port 9789 (scripts/README.md)");
  }
  assert(response.ok, "the fake AI server refused the scene " + mode + " with " + response.status);
}

function aiEditorUrl(lang) {
  return BASE_URL + "/documents/" + ai.docId + "/revisions/" + ai.revId + "?lang=" + lang;
}

function aiPairsUrl() {
  return BASE_URL + "/documents/" + ai.docId + "/revisions/" + ai.revId + "/pairs";
}

function readAiState() {
  return readApi(ai.admin, "dev.admin", "/api/ai/revisions/" + ai.revId);
}

async function readAiRows() {
  return (await readApi(ai.admin, "dev.admin", "/api/revisions/" + ai.revId + "/pairs")).rows;
}

function readAiSource(lang) {
  return readServerSource(ai.admin, "dev.admin", ai.revId, lang);
}

function countAiDrafts(rows) {
  return rows.filter((row) => row.en?.is_draft).length;
}

async function readAiDraftBlocks(lang = "en") {
  return (await readAiState()).drafts.find((entry) => entry.lang === lang)?.blocks ?? 0;
}

async function openAiPairs(page) {
  await page.goto(aiPairsUrl());
  await byId(page, "pairs-table").waitFor();
}

async function goToPairs(page) {
  await byId(page, "lang-tab-pairs").click();
  await page.waitForURL((url) => url.pathname.endsWith("/revisions/" + ai.revId + "/pairs"));
  await byId(page, "pairs-table").waitFor();
}

// a run ends with "Finished" / "Stopped - ..." in the progress line, or with the reason in the error line — the error comes back as "error: <reason>"
async function waitAiRunEnd(page) {
  const handle = await page.waitForFunction(
    () => {
      const error = document.querySelector('[data-testid="pairs-ai-error"]')?.textContent;
      if (error) return "error: " + error;
      const progress = document.querySelector('[data-testid="pairs-ai-progress"]')?.textContent ?? "";
      return /Finished\s*$|Stopped - /.test(progress) ? progress : false;
    },
    undefined,
    { timeout: AI_RUN_TIMEOUT_MS },
  );
  const outcome = await handle.jsonValue();
  assert(!outcome.startsWith("error: ") && /Finished\s*$/.test(outcome), "the AI run did not finish: " + outcome);
  const [, done, total] = /(\d+) \/ (\d+)/.exec(outcome) ?? [];
  assert(done !== undefined && done === total, "the run says " + outcome + ", not all of it is done");
  return { done: Number(done), total: Number(total) };
}

// the freeze may ask first (the window of open comments, kept text and the AI numbers — it never blocks), then answers with the blocking checks or freezes.
// It returns the windows it saw, each as what it held, so a step can demand the window it expects and fail on any other
async function freezeThroughNotices(page) {
  await byId(page, "revision-action-freeze").click();
  const notices = [];
  for (;;) {
    const handle = await page.waitForFunction(() => {
      if (document.querySelector('[data-testid="freeze-open-threads-dialog"]')) return "notice";
      if (document.querySelector('[data-testid="freeze-blocked"]')) return "blocked";
      return document.querySelector('[data-testid="revision-state"]')?.getAttribute("data-state") === "frozen" ? "frozen" : false;
    });
    const outcome = await handle.jsonValue();
    if (outcome !== "notice") return { outcome, notices };
    notices.push({
      ai: (await byId(page, "freeze-ai").count()) > 0 ? await byId(page, "freeze-ai").innerText() : null,
      isAiUnread: (await byId(page, "freeze-ai-unread").count()) > 0,
      hasKeptText: (await byId(page, "freeze-kept-text").count()) > 0,
      hasThreads: (await byId(page, "freeze-open-threads-count").count()) > 0,
    });
    await byId(page, "freeze-open-threads-confirm").click();
    await byId(page, "freeze-open-threads-dialog").waitFor({ state: "detached" });
  }
}

// the text of a PDF through pypdf of the backend's own virtual environment (node has no PDF reader; the fonts of the PDF are subsets, so the bytes hold no readable text)
function readPdfText(bytes) {
  const python = process.env.SMOKE_PYTHON ?? [join(REPO_ROOT, "backend", ".venv", "bin", "python"), join(REPO_ROOT, "backend", ".venv", "Scripts", "python.exe")].find((path) => existsSync(path));
  assert(python, "no Python to read the PDF text: set SMOKE_PYTHON to the python of backend/.venv (it has pypdf)");
  const script = "import io, sys\nfrom pypdf import PdfReader\nreader = PdfReader(io.BytesIO(sys.stdin.buffer.read()))\nsys.stdout.buffer.write('\\n'.join(page.extract_text() for page in reader.pages).encode('utf-8'))";
  const result = spawnSync(python, ["-I", "-c", script], { input: bytes, maxBuffer: 64 * 1024 * 1024 });
  assert(result.status === 0, "reading the PDF text failed: " + String(result.stderr).slice(0, 300));
  return result.stdout.toString("utf8");
}

async function readAiPdfText() {
  const response = await ai.admin.request.get(BASE_URL + "/api/revisions/" + ai.revId + "/pdf", { headers: { "X-Dev-User": "dev.admin" } });
  assert(response.ok(), "GET pdf answered " + response.status());
  const body = await response.body();
  assert(body.subarray(0, 5).toString("latin1") === "%PDF-", "the PDF does not start with %PDF");
  return readPdfText(body);
}

// each table line as its cells: a text cell is T, the merge marks and the divider stay — the shape of the table without its words
function readTableShapes(source) {
  return source
    .split("\n")
    .filter((line) => line.startsWith("|"))
    .map((line) => line.split("|").map((cell) => (cell.trim() === "" || cell.trim() === "^^" || /^:?-{3,}:?$/.test(cell.trim()) ? cell.trim() : "T")).join("|"));
}

function readIcons(source) {
  return source.match(/:icon\[[a-z0-9-]+\]/g) ?? [];
}

async function readSelectedRow(page) {
  return page.evaluate(() => {
    const row = document.querySelector('[data-testid^="pairs-row-"][data-selected="true"]');
    if (!row) return null;
    return { index: Number(row.getAttribute("data-testid").replace("pairs-row-", "")), hasDraft: row.querySelector('[data-testid^="pairs-draft-"]') !== null, isFocused: document.activeElement === row };
  });
}

async function readDraftsToConfirm(page) {
  return Number(await byId(page, "pairs-look-draft").getAttribute("data-count"));
}

// the page shows a confirmation at once and takes it back if the server refuses — so the server's own count is read until it says the same
async function waitServerDrafts(page, wanted) {
  const deadline = Date.now() + 10000;
  for (;;) {
    const count = countAiDrafts(await readAiRows());
    if (count === wanted || Date.now() > deadline) return count;
    await page.waitForTimeout(200);
  }
}

async function waitDraftsToConfirm(page, wanted) {
  await page.waitForFunction(
    (count) => document.querySelector('[data-testid="pairs-look-draft"]')?.getAttribute("data-count") === String(count),
    wanted,
  );
}

// ai-draft: write a new document with every kind of block, add English, change one Korean paragraph, make the drafts, and look at what the AI put in and what it did not touch
async function step27AiDraft() {
  await setFakeAiMode("normal"); // the scene a run needs, and the first sign when the fake server is not there
  const context = await openUser("dev.admin");
  ai.admin = context;
  const page = await context.newPage();
  ai.page = page;
  state.page = page;
  await page.goto(BASE_URL + "/");
  await createBlankSop(page, AI_TITLE);
  await page.waitForURL(/\/documents\/\d+\/revisions\/\d+/);
  const found = /\/documents\/(\d+)\/revisions\/(\d+)/.exec(page.url());
  assert(found, "no document / revision id in " + page.url());
  ai.docId = Number(found[1]);
  ai.revId = Number(found[2]);
  await byId(page, "editor-source").waitFor();
  await waitAttribute(page, "revision-state", "data-state", "draft");
  assert((await readAiState()).is_on, "AI is off on this backend: start it with AI_ENABLED=true AI_BASE_URL=" + FAKE_AI_URL + "/v1 AI_MODEL=fake (scripts/README.md) — steps 27-30 need it");

  // the Korean document: the header filled for the freeze, a body under each chapter of the template
  const skeleton = await readAiSource("ko");
  let filled = skeleton.replace(/^doc_no: ""/m, 'doc_no: "' + AI_DOC_NO + '"').replace(/^rev: ""/m, 'rev: "1"');
  assert(filled.includes(AI_DOC_NO) && /^rev: "1"/m.test(filled), "the skeleton has no empty doc_no / rev line to fill");
  for (const [heading, body] of Object.entries(AI_BODIES)) {
    const line = filled.split("\n").find((text) => text === heading || text.startsWith(heading + " {#b-")); // a saved heading carries its marker
    assert(line, "the skeleton has no chapter " + heading);
    filled = filled.replace(line + "\n", () => line + "\n\n" + body + "\n");
  }
  await replaceEditorText(page, filled);
  const korean = await readAiSource("ko");
  for (const needle of [AI_FIRST, ":icon[goggles]", "| 원료 || 장갑 |", "mermaid"]) assert(korean.includes(needle), "the saved Korean text lacks: " + needle);
  const markers = readBlockMarkers(korean);
  assert(markers.length === AI_DRAFT_COUNT + 4, "the Korean text has " + markers.length + " block markers, expected " + (AI_DRAFT_COUNT + 4));

  // + English: the copy of the Korean words, then one Korean paragraph changes — the English side keeps the old Korean words
  await byId(page, "lang-add-en").click();
  await page.waitForURL((url) => url.searchParams.get("lang") === "en");
  await waitAttribute(page, "lang-tab-en", "aria-current", "page");
  await byId(page, "editor-source").waitFor();
  assert(JSON.stringify(readBlockMarkers(await readAiSource("en"))) === JSON.stringify(markers), "the English copy does not keep the Korean block markers in order");
  await openLangTab(page, "ko");
  await replaceEditorText(page, korean.replace(AI_FIRST, AI_EDITED));
  assert((await readAiSource("ko")).includes(AI_EDITED), "the Korean edit did not reach the server");

  // without any AI the check already says the English side holds Korean words that are not the Korean text any more
  await openLangTab(page, "en");
  await waitCheckTexts(page, (texts) => texts.some((text) => /does not appear to be in this document's language/.test(text)), "the wrong-language warning");
  const idle = await readAiState();
  assert(idle.check.suspects === 0 && idle.check.seen === 0, "the AI has been asked something before anyone pressed a button: " + JSON.stringify(idle.check));

  // the drafts: the button counts the blocks to make, the run counts them off
  await goToPairs(page);
  const make = byId(page, "pairs-ai-draft-en");
  await make.waitFor();
  const wanted = await readAiDraftBlocks("en");
  assert(wanted === AI_DRAFT_COUNT + 4 && new RegExp("Suggest EN " + wanted + "\\b").test(await make.innerText()), "the button says " + (await make.innerText()) + ", the server counts " + wanted + " blocks to make");
  const koreanBefore = await readAiSource("ko"); // what people wrote: a draft goes into the English text only
  await make.click();
  const { done, total } = await waitAiRunEnd(page);
  assert(done === wanted && total === wanted, "the run counted " + done + " / " + total + ", expected " + wanted);
  assert((await byId(page, "pairs-ai-failed").count()) === 0 && (await byId(page, "pairs-ai-draft-en").count()) === 0, "something was not made, or the button is still offered");
  await waitDraftsToConfirm(page, AI_DRAFT_COUNT);
  await shoot(page, "27a-ai-drafts");

  // the English text: marks on the six blocks only, the chapter names renamed without a mark, and the shape of every block the same as its pair
  const english = await readAiSource("en");
  const koreanNow = await readAiSource("ko");
  assert((english.match(/\.ai-draft\}/g) ?? []).length === AI_DRAFT_COUNT, "the English text carries " + (english.match(/\.ai-draft\}/g) ?? []).length + " draft marks, expected " + AI_DRAFT_COUNT);
  const headings = english.split("\n").filter((line) => line.startsWith("# "));
  assert(headings.map((line) => line.replace(/^# /, "").replace(/ \{#.*$/, "")).join("|") === Object.values(EN_CHAPTERS).join("|"), "the chapter names are " + headings.join(" | "));
  assert(headings.every((line) => !line.includes(".ai-draft")), "a chapter name carries a draft mark: " + headings.join(" | "));
  assert(koreanNow === koreanBefore, "the drafts changed the Korean text, which people wrote");
  assert(JSON.stringify(readBlockMarkers(english)) === JSON.stringify(readBlockMarkers(koreanNow)), "the block markers of the two languages differ");
  assert(JSON.stringify(readTableShapes(english)) === JSON.stringify(readTableShapes(koreanNow)) && english.includes("| raw material || gloves |"), "the table changed its shape: " + JSON.stringify(readTableShapes(english)));
  assert(JSON.stringify(readIcons(english)) === JSON.stringify(readIcons(koreanNow)) && readIcons(english).length === 1, "the icons are " + JSON.stringify(readIcons(english)));
  const koreanGraph = await readFlowGraph(koreanNow);
  const englishGraph = await readFlowGraph(english);
  assert(summarizeShape(englishGraph) === summarizeShape(koreanGraph), "the flowchart changed its boxes or arrows: " + summarizeShape(englishGraph));
  assert(englishGraph.boxes.every(({ text }) => !/[가-힣]/.test(text)) && englishGraph.boxes.some(({ text }) => text === "raw material weighing"), "the flowchart texts are " + JSON.stringify(englishGraph.boxes.map(({ text }) => text)));
  const rows = await readAiRows();
  assert(countAiDrafts(rows) === AI_DRAFT_COUNT && (await readAiDraftBlocks("en")) === 0, "the rows say " + countAiDrafts(rows) + " drafts, the server " + (await readAiDraftBlocks("en")) + " blocks left to make");

  // the English editor: the checks that block are the six marks and nothing else, and the freeze stops at them
  await openLangTab(page, "en");
  const blockers = await waitCheckTexts(page, (texts) => texts.filter((text) => /^\s*Blocking/.test(text)).length === AI_DRAFT_COUNT, "the six draft marks as blocking checks");
  const blocking = blockers.filter((text) => /^\s*Blocking/.test(text));
  assert(blocking.every((text) => /Machine translation not confirmed/.test(text)), "a check other than the draft mark blocks: " + blocking.join(" | "));
  assert(/Blocking\s*6/.test(await byId(page, "check-count-block").innerText()), "the pill does not count six blocking checks");
  const { outcome, notices } = await freezeThroughNotices(page);
  assert(notices.length === 0, "a window came before the freeze of a document nobody asked the AI about: " + JSON.stringify(notices));
  assert(outcome === "blocked", "the freeze did not stop at the draft marks: " + outcome);
  const stops = await byId(page, "freeze-blocked").locator('[data-testid^="freeze-blocked-item-"]').allInnerTexts();
  assert(stops.length === AI_DRAFT_COUNT && stops.every((text) => /Machine translation not confirmed/.test(text)), "the freeze stops at: " + stops.join(" | "));
  await shoot(page, "27b-freeze-blocked-drafts");
  await byId(page, "freeze-blocked-close").click();
  await byId(page, "freeze-blocked").waitFor({ state: "detached" });
}

// ai-confirm: one Enter confirms one row and moves on, a chapter is confirmed in one question, and what is left is none; the mark is gone from the text and from the PDF
async function step28AiConfirm() {
  const page = ai.page;
  state.page = page;
  await openAiPairs(page);
  await waitDraftsToConfirm(page, AI_DRAFT_COUNT); // the tile counts once the state arrived: a count read before is 0
  const left = await readDraftsToConfirm(page);
  assert(left === AI_DRAFT_COUNT, "the pairs page offers " + left + " drafts to confirm, expected " + AI_DRAFT_COUNT);

  // the tile "Suggested" goes to the first draft and focuses its row; a single Enter confirms that row and moves on to the next draft row (a held key would run on)
  await byId(page, "pairs-look-draft").click();
  await page.waitForFunction(() => {
    const row = document.querySelector('[data-testid^="pairs-row-"][data-selected="true"]');
    return row !== null && row.querySelector('[data-testid^="pairs-draft-"]') !== null && document.activeElement === row;
  });
  const first = await readSelectedRow(page);
  const markedPdf = await readAiPdfText(); // read while every mark is still in the text: the PDF must not print it
  assert(!/ai-draft/i.test(markedPdf) && /weighing/.test(markedPdf), "the PDF made from the marked text shows a draft mark, or has no drafted word: " + markedPdf.slice(0, 200));
  await page.waitForTimeout(CONFIRM_HOLD_WAIT_MS);
  await page.keyboard.press("Enter");
  await waitDraftsToConfirm(page, left - 1);
  await byId(page, "pairs-draft-" + first.index + "-en").waitFor({ state: "detached" });
  const second = await readSelectedRow(page);
  assert(second !== null && second.index > first.index && second.hasDraft && second.isFocused, "after the Enter the selected row is " + JSON.stringify(second) + ", the next draft row is after row " + first.index);
  const afterEnter = await waitServerDrafts(page, left - 1);
  assert(afterEnter === left - 1, "one Enter confirmed " + (left - afterEnter) + " rows");
  await shoot(page, "28a-one-enter");

  // the same with the mouse: the button stands where the chip stood, and the press reaches it
  await byId(page, "pairs-row-" + second.index).hover();
  await byId(page, "pairs-confirm-" + second.index + "-en").click();
  await byId(page, "pairs-draft-" + second.index + "-en").waitFor({ state: "detached" });
  const afterClick = await waitServerDrafts(page, left - 2);
  assert(afterClick === left - 2, "one press of the button confirmed " + (afterEnter - afterClick) + " rows");

  // the chapters: each chapter title row has "Confirm chapter (n)", the question names how many, one yes confirms those and no others
  for (let round = 0; round < 8; round += 1) {
    const buttons = page.locator('[data-testid="pairs-table"] [data-testid^="pairs-chapter-"]');
    if ((await buttons.count()) === 0) break;
    const button = buttons.first();
    const testId = await button.getAttribute("data-testid");
    const index = testId.replace("pairs-chapter-", "");
    const named = Number(/\((\d+)\)/.exec(await button.innerText())?.[1] ?? "0");
    const before = countAiDrafts(await readAiRows());
    const title = (await readAiRows())[Number(index)].block_id; // the block marker of the chapter title: rows carry it as their chapter
    await button.click();
    await byId(page, "pairs-ask-" + index).waitFor();
    await byId(page, "pairs-ask-yes-" + index).click();
    await waitDraftsToConfirm(page, before - named); // the button itself is gone as soon as the question opens
    const after = await waitServerDrafts(page, before - named);
    assert(named > 0 && after === before - named, "the chapter question named " + named + " drafts, the rows went from " + before + " to " + after);
    const left = (await readAiRows()).filter((row) => row.chapter === title && row.en?.is_draft).length;
    assert(left === 0, "the confirmed chapter " + title + " still holds " + left + " drafts");
  }
  assert((await page.locator('[data-testid="pairs-table"] [data-testid^="pairs-chapter-"]').count()) === 0, "a chapter still offers a confirmation after nine questions");
  await waitDraftsToConfirm(page, 0);
  await shoot(page, "28b-nothing-left");

  // the server's word: no draft left in the rows or in the text, one saved record of the run, and no mark on the PDF
  const rows = await readAiRows();
  const english = await readAiSource("en");
  assert(countAiDrafts(rows) === 0 && !english.includes("ai-draft") && (await readAiDraftBlocks("en")) === 0, "drafts are left: " + countAiDrafts(rows) + " rows, " + (english.match(/ai-draft/g) ?? []).length + " marks");
  const records = await readApi(ai.admin, "dev.admin", "/api/revisions/" + ai.revId + "/sources/en/snapshots");
  const reasons = records.filter((record) => record.reason === "ai_draft").length;
  assert(reasons === 1, "the saved records of the English text hold " + reasons + " records of the reason ai_draft, expected one for the one run");
  const text = await readAiPdfText();
  assert(!/ai-draft/i.test(text), "the PDF shows the draft mark");
  assert(/weighing/.test(text), "the PDF has no English drafted word (does pypdf read this PDF?): " + text.slice(0, 200));
}

// ai-check: a unit that differs is a rule warning without any AI; "Check translations" marks the pair; the pill counts it apart; "No issue" closes it; a changed Korean text is a pair AI has not seen
async function step29AiCheck() {
  const page = ai.page;
  state.page = page;
  await setFakeAiMode("normal");
  await page.goto(aiEditorUrl("en"));
  await byId(page, "editor-source").waitFor();
  const english = await readAiSource("en");
  assert(english.includes("20 minutes"), "the English text has no 20 minutes: the draft of step 27 is missing");
  await replaceEditorText(page, english.replace("20 minutes", "20 hours"));
  await waitCheckTexts(page, (texts) => texts.some((text) => /Unit mismatch/.test(text)), "the unit warning");
  const before = await readAiState();
  assert(before.check.suspects === 0 && before.check.seen === 0 && (await byId(page, "check-count-suspect").count()) === 0, "the AI marked something before it was asked: " + JSON.stringify(before.check));

  await goToPairs(page);
  const check = byId(page, "pairs-ai-check");
  await check.waitFor();
  assert(Number(/\d+/.exec(await check.innerText())?.[0]) === before.check.batches.flat().length, "the button counts " + (await check.innerText()) + ", the server has " + before.check.batches.flat().length + " pairs not seen");
  await check.click();
  await waitAiRunEnd(page);
  const marked = page.locator('[data-testid^="pairs-row-"][data-suspect="open"]');
  await marked.first().waitFor();
  assert((await marked.count()) === 1, "AI marks " + (await marked.count()) + " pairs, expected the one with 20 hours / 20분");
  const index = (await marked.first().getAttribute("data-testid")).replace("pairs-row-", "");
  assert((await byId(page, "pairs-suspect-" + index).getAttribute("data-verdict")) === "meaning" && (await byId(page, "pairs-suspect-note-" + index).innerText()).length > 0, "the suspect line has no verdict or no reason");
  assert((await byId(page, "pairs-suspect-words-" + index).innerText()).includes("20 hours"), "the suspect does not name 20 hours: " + (await byId(page, "pairs-suspect-words-" + index).innerText()));
  assert((await byId(page, "pairs-ai-check-summary").getAttribute("data-suspects")) === "1" && (await byId(page, "pairs-ai-check-note").count()) === 1, "the summary does not count one suspect, or lacks the note that an unmarked pair is not confirmed");
  await shoot(page, "29a-ai-suspect");
  const seen = (await readAiState()).check;
  assert(seen.suspects === 1 && seen.unseen === 0, "the server counts " + JSON.stringify(seen));

  // the pill of the English editor counts the suspect on its own, next to blocking and warnings
  await openLangTab(page, "en");
  await byId(page, "check-count-suspect").waitFor();
  assert(/Look again\s*1/.test(await byId(page, "check-count-suspect").innerText()), "the pill says " + (await byId(page, "check-count-suspect").innerText()));
  await shoot(page, "29b-pill-suspect");

  // "No issue" on the pair closes the suspect: the line stays (to undo it), the pill and the server count none
  await goToPairs(page);
  await byId(page, "pairs-suspect-dismiss-" + index).click();
  await page.waitForFunction((row) => document.querySelector('[data-testid="pairs-row-' + row + '"]')?.getAttribute("data-suspect") === "dismissed", index);
  const closed = (await readAiState()).check;
  assert(closed.suspects === 0 && closed.seen === seen.seen, "after No problem the server counts " + JSON.stringify(closed));
  await openLangTab(page, "en");
  await waitCheckTexts(page, (texts) => texts.some((text) => /Unit mismatch/.test(text)), "the unit warning (the checks are read)");
  assert((await byId(page, "check-count-suspect").count()) === 0, "the pill still counts a suspect after No problem");

  // a change to the Korean text makes the pair one AI has not seen: the closed suspect does not hold for the new words
  await openLangTab(page, "ko");
  const korean = await readAiSource("ko");
  assert(korean.includes("동안"), "the Korean text has no 동안 to change");
  await replaceEditorText(page, korean.replace("동안", "안에"));
  const changed = (await readAiState()).check;
  assert(changed.unseen === closed.unseen + 1 && changed.seen === closed.seen - 1, "after the Korean edit the server counts " + JSON.stringify(changed) + ", before " + JSON.stringify(closed));
  await goToPairs(page);
  await byId(page, "pairs-ai-check-summary").waitFor();
  const summary = await byId(page, "pairs-ai-check-summary").innerText();
  assert(new RegExp("Not checked " + changed.unseen + "\\b").test(summary), "the summary says: " + summary);
}

// ai-down: with the model refusing, the reason shows and the run stops; saving, confirming a draft that is in, the PDF and the freeze work as before. The scene goes back to normal at the end
async function step30AiDown() {
  const page = ai.page;
  state.page = page;
  try {
    await setFakeAiMode("normal");
    await page.goto(aiEditorUrl("ko"));
    await byId(page, "editor-source").waitFor();
    const korean = await readAiSource("ko");
    await replaceEditorText(page, korean.replace(/\s*$/, "\n\n" + AI_EXTRA[0] + "\n\n" + AI_EXTRA[1] + "\n"));
    const rows = await readAiRows();
    const lacking = rows.flatMap((row, index) => (row.en === null ? [index] : []));
    assert(lacking.length === 2, "English lacks " + lacking.length + " paragraphs, expected the two just added");
    const [made, refused] = lacking;
    assert(rows[made].ko.html.includes("전원을 확인한다") && rows[refused].ko.html.includes("원료를 보관한다"), "the two new rows are not in the order they were written");

    // one draft while the model answers: it stays, to be confirmed later
    await openAiPairs(page);
    await byId(page, "pairs-make-" + made).click();
    const first = await waitAiRunEnd(page);
    assert(first.done === 1 && first.total === 1, "the single draft counted " + first.done + " / " + first.total);
    await byId(page, "pairs-draft-" + made + "-en").waitFor();

    // the model refuses: the next draft says why and stops, nothing is put in, no run goes on
    await setFakeAiMode("503");
    await byId(page, "pairs-make-" + refused).click();
    await byId(page, "pairs-ai-error").waitFor({ timeout: AI_RUN_TIMEOUT_MS });
    const reason = await byId(page, "pairs-ai-error").innerText();
    assert(/in-house translator/.test(reason), "the reason of the refused draft reads: " + reason);
    assert((await byId(page, "pairs-ai-stop").count()) === 0, "a run still goes on after the model refused");
    assert((await readAiRows())[refused].en === null, "a draft was put in although the model refused");
    await shoot(page, "30a-ai-down");

    // the model is still down: the report says what is left and leads to the draft, which is read large and confirmed with Enter
    await byId(page, "lang-tab-report").click();
    await byId(page, "report-summary").waitFor();
    assert((await byId(page, "report-summary").getAttribute("data-headline")) === "blocked" && (await byId(page, "report-count-block").innerText()) === "2", "the report counts " + (await byId(page, "report-count-block").innerText()) + " blocking problems, expected the missing paragraph and the draft");
    assert((await byId(page, "report-cell-pair_missing-0-ko").innerText()).includes(AI_EXTRA[1]), "the report does not show the paragraph without English");
    await shoot(page, "30b-report");
    await byId(page, "report-open-drafts").click();
    await byId(page, "draft-panel").waitFor();
    assert((await byId(page, "draft-source").innerText()).includes(AI_EXTRA[0]) && (await byId(page, "draft-piece-0").inputValue()).includes("power"), "the draft screen does not show the paragraph in both languages");
    await shoot(page, "30c-draft");
    await page.waitForTimeout(500); // a key pressed right after the draft came up is not heard: nobody has read it yet
    await page.keyboard.press("Enter");
    await byId(page, "drafts-done").waitFor();
    await byId(page, "drafts-to-pairs").click();
    await byId(page, "pairs-row-" + made).waitFor();
    // what was confirmed is saved, the English text can be edited, the PDF is made
    assert(countAiDrafts(await readAiRows()) === 0 && (await readAiDraftBlocks("en")) === 1, "after the confirmation " + countAiDrafts(await readAiRows()) + " drafts are in and " + (await readAiDraftBlocks("en")) + " blocks wait for a draft (expected 0 and 1)");
    await openLangTab(page, "en");
    const english = await readAiSource("en");
    assert(english.includes("power을 Check."), "the confirmed draft is not in the English text");
    await replaceEditorText(page, english.replace("power을 Check.", "Check the power."));
    assert((await readAiSource("en")).includes("Check the power."), "the English edit was not saved while the model is down");
    assert(!(await readAiPdfText()).includes("ai-draft"), "the PDF shows the draft mark");

    // the second paragraph has no English yet: the missing-block fix puts in a copy to translate by hand, and the freeze goes through (the notice about pairs AI has not seen only tells)
    const texts = await waitCheckTexts(page, (items) => items.some((text) => /Missing here/.test(text)), "the missing paragraph");
    await byId(page, "check-fix-" + texts.findIndex((text) => /Missing here/.test(text))).click();
    await waitSavedAfterEdit(page);
    assert((await readAiSource("en")).includes(AI_EXTRA[1]), "the fix did not put the copy into the English text");
    const { outcome, notices } = await freezeThroughNotices(page);
    if (outcome === "blocked") throw new Error("the freeze is blocked although the model is down: " + (await byId(page, "freeze-blocked").innerText()).replace(/\s+/g, " ").slice(0, 400));
    // exactly the AI window: two pairs not seen, no unread numbers, no kept text, no open comments
    assert(notices.length === 1 && notices[0].ai !== null && /Paragraphs not checked: 2\b/.test(notices[0].ai) && !notices[0].isAiUnread && !notices[0].hasKeptText && !notices[0].hasThreads, "the window before the freeze is " + JSON.stringify(notices));
    await waitAttribute(page, "revision-state", "data-state", "frozen");
    await shoot(page, "30d-frozen-while-down");
  } finally {
    await setFakeAiMode("normal").catch((error) => console.log("  could not put the fake AI back to normal: " + (error instanceof Error ? error.message : String(error))));
  }
}

// ---------- phase 5: Word import (steps 23-26) ----------
// The files come from backend/scripts/make_import_samples.py (synthetic, the same bytes every run); its numbers are pinned in backend/tests/imports/test_samples.py, which this block repeats.
const IMPORT_SAMPLE_DIR = join(SHOT_DIR, "import-samples");
const IMPORT_FILES = {
  sop: "SYNTHETIC_SOP-IMP-0101_tank-operation.docx",
  print: "SYNTHETIC_SOP-IMP-0101_tank-operation.pdf", // the same document as Word would print it, six pages
  wi: "SYNTHETIC_WI-IMP-0201_balance-setup.docx",
  oldDoc: "SYNTHETIC_refused_old-doc.docx",
  empty: "SYNTHETIC_refused_no-text.docx",
  huge: "SYNTHETIC_refused_26mib.docx",
};
const IMPORT_MUST_BEFORE_PNG = 6; // step tables whose head row was dropped (MUST_BEFORE_PNG in test_samples.py)
const IMPORT_MUST_AFTER_PNG = 7; // plus the EMF the browser redrew as a PNG (MUST_AFTER_PNG)
const IMPORT_ICON_KEY = "goggles"; // made in steps 2 and 8
const IMPORT_CONVERT_TIMEOUT_MS = 45_000; // the EMF is drawn in a Web Worker and uploaded as a PNG
const wordImport = { context: null, page: null, importId: 0, docId: 0, revId: 0, doc2Id: 0, rev2Id: 0, iconSha: "" };
let importSamplesMade = false;

function findBackendPython() {
  const python = process.env.SMOKE_PYTHON ?? [join(REPO_ROOT, "backend", ".venv", "bin", "python"), join(REPO_ROOT, "backend", ".venv", "Scripts", "python.exe")].find((path) => existsSync(path));
  assert(python, "no Python to make the Word samples: set SMOKE_PYTHON to the python of backend/.venv");
  return python;
}

// run once before the first Word step; a plain run (no -I: the module is found from the backend folder)
function makeImportSamples() {
  if (importSamplesMade) return;
  const result = spawnSync(findBackendPython(), ["-m", "scripts.make_import_samples", "--out", IMPORT_SAMPLE_DIR], { cwd: join(REPO_ROOT, "backend") });
  assert(result.status === 0, "making the Word samples failed: " + String(result.stderr).slice(0, 400));
  for (const name of Object.values(IMPORT_FILES)) assert(existsSync(join(IMPORT_SAMPLE_DIR, name)), "the sample " + name + " was not written");
  importSamplesMade = true;
}

async function openWordTab(page) {
  await page.goto(BASE_URL + "/");
  await byId(page, "new-doc-open").click();
  await byId(page, "new-doc-mode-word").click();
  await byId(page, "import-dropzone").waitFor();
}

async function chooseSample(page, name) {
  await byId(page, "import-file-input").setInputFiles(join(IMPORT_SAMPLE_DIR, name)); // the screen reads the bytes the moment a file is chosen
  await byId(page, "import-file").waitFor();
}

async function uploadSampleToPreview(page, name) {
  await chooseSample(page, name);
  await byId(page, "import-read").click();
  await page.waitForURL(/\/import\/\d+$/, { timeout: SAVE_TIMEOUT_MS });
  await byId(page, "import-layout-select").waitFor();
  return Number(/\/import\/(\d+)$/.exec(page.url())[1]);
}

async function postSampleFile(context, loginId, name) {
  const buffer = readFileSync(join(IMPORT_SAMPLE_DIR, name));
  const response = await context.request.post(BASE_URL + "/api/imports", { headers: { "X-Dev-User": loginId }, multipart: { file: { name, mimeType: "application/octet-stream", buffer } } });
  return { status: response.status(), detail: (await response.json().catch(() => ({}))).detail ?? null };
}

// the browser turns the EMF into a PNG in a worker and uploads it: the create button waits for that, then the report gains the redrawn picture
async function waitEmfConverted(page, expectedMust) {
  const outcome = await page.waitForFunction(
    () => {
      if (document.querySelector('[data-testid^="import-image-"][data-status="failed"], [data-testid^="import-image-"][data-status="upload_failed"]')) return "failed";
      return document.querySelector('[data-testid="import-create-waiting"]') === null && document.querySelector('[data-testid="import-images"]') === null ? "done" : false;
    },
    undefined,
    { timeout: IMPORT_CONVERT_TIMEOUT_MS },
  );
  assert((await outcome.jsonValue()) === "done", "the browser could not turn the EMF into a PNG");
  await page.waitForFunction((count) => new RegExp("\\(" + count + "\\)").test(document.querySelector('[data-testid="import-report-must-count"]')?.textContent ?? ""), expectedMust, { timeout: TIMEOUT_MS });
}

// every picture in the preview has decoded, and the one the EMF became (looked up by its asset id from the API) is among them
async function expectPreviewPicturesDrawn(page, emfAssetId) {
  await page.waitForFunction(
    (assetId) => {
      const images = Array.from(document.querySelectorAll('[data-testid="import-preview"] img'));
      const emf = images.find((image) => image.getAttribute("data-asset-id") === assetId);
      return emf !== undefined && images.length >= 3 && images.every((image) => image.complete && image.naturalWidth > 0);
    },
    emfAssetId,
    { timeout: TIMEOUT_MS },
  );
}

// the icon list of the menu comes from its own request
async function waitIconListed(page) {
  await page.waitForFunction((key) => Array.from(document.querySelectorAll('[data-testid="import-icon-0-pick"] option')).some((option) => option.value === key), IMPORT_ICON_KEY, { timeout: TIMEOUT_MS });
}

async function readImportView(context, importId) {
  return readApi(context, "dev.admin", "/api/imports/" + importId);
}

// the block checks of both sources as the server counts them for the preview (the same function the freeze runs)
async function readBlockingCodes(context, loginId, revisionId, lang) {
  const source = await readServerSource(context, loginId, revisionId, lang);
  const response = await context.request.post(BASE_URL + "/api/revisions/" + revisionId + "/preview", { headers: { "X-Dev-User": loginId }, data: { lang, source } });
  assert(response.ok(), "POST preview answered " + response.status());
  return (await response.json()).checks.filter((issue) => issue.severity === "block").map((issue) => issue.code);
}

function readSourceBody(source) {
  const end = source.indexOf("\n---\n", 4);
  assert(end > 0, "the source has no front matter end");
  return source.slice(end + 5).replace(/\s\{#b-\w+(?: \.(?:ai-draft|no-number)){0,2}\}/g, "").trim();
}

async function step23WordImport() {
  makeImportSamples();
  const context = await openUser("dev.admin");
  wordImport.context = context;
  const page = await context.newPage();
  state.page = page;
  wordImport.page = page;
  await openWordTab(page);
  wordImport.importId = await uploadSampleToPreview(page, IMPORT_FILES.sop);

  // the arrangement the app guessed, and what it asks you to check
  assert((await byId(page, "import-layout-select").inputValue()) === "sets_ko_en", "the arrangement is " + (await byId(page, "import-layout-select").inputValue()) + ", expected sets_ko_en");
  assert((await byId(page, "import-layout-origin").innerText()).includes("Guessed automatically"), "the arrangement is not shown as guessed");
  await byId(page, "import-lang-ko").waitFor();
  await byId(page, "import-lang-en").waitFor();
  assert(/Blocking 0/.test(await byId(page, "import-checks-ko").innerText()) && /Blocking 0/.test(await byId(page, "import-checks-en").innerText()), "the languages are not paired without blocking: " + (await byId(page, "import-checks").innerText()).replace(/\s+/g, " "));

  // the EMF becomes a PNG, the preview draws it, and the redrawn picture is one more thing to check
  await waitEmfConverted(page, IMPORT_MUST_AFTER_PNG);
  const view = await readImportView(context, wordImport.importId);
  const emf = view.images.find((image) => image.kind === "emf");
  assert(emf && emf.needs_png === false && view.images_pending === 0, "the server still waits for a PNG: " + JSON.stringify(view.images));
  await expectPreviewPicturesDrawn(page, emf.asset_id);
  const codes = await byId(page, "import-report").locator('[data-level="must"]').evaluateAll((items) => items.map((item) => item.getAttribute("data-code")));
  assert(codes.length === IMPORT_MUST_AFTER_PNG && codes.filter((code) => code === "step_head_dropped").length === IMPORT_MUST_BEFORE_PNG && codes.filter((code) => code === "image_redrawn").length === 1, "the must-check items are " + codes.join(","));
  await shoot(page, "23a-import-preview");

  // only Korean: one language tab; back: two again, the same things to check
  await byId(page, "import-layout-select").selectOption("ko_only");
  await byId(page, "import-lang-en").waitFor({ state: "detached" });
  await byId(page, "import-lang-ko").waitFor();
  assert((await byId(page, "import-layout-origin").innerText()).includes("Chosen by you"), "the arrangement is not shown as chosen");
  await byId(page, "import-layout-select").selectOption("sets_ko_en");
  await byId(page, "import-lang-en").waitFor();
  await byId(page, "import-lang-ko").waitFor();
  await byId(page, "import-rereading").waitFor({ state: "detached" });
  await page.waitForFunction((count) => new RegExp("\\(" + count + "\\)").test(document.querySelector('[data-testid="import-report-must-count"]')?.textContent ?? ""), IMPORT_MUST_AFTER_PNG, { timeout: TIMEOUT_MS });

  // the unknown icon (two uses: one per language) is linked to the goggles of step 8
  await byId(page, "import-icon-0").waitFor();
  assert((await byId(page, "import-icon-0").getAttribute("data-from-alias")) === "false", "the icon is already linked before anybody linked it");
  await byId(page, "import-icon-0-link").check();
  await waitIconListed(page);
  await byId(page, "import-icon-0-pick").selectOption(IMPORT_ICON_KEY);
  await byId(page, "import-icon-0-apply").click();
  await byId(page, "import-icon-0-saved").waitFor();
  const linked = await readImportView(context, wordImport.importId);
  wordImport.iconSha = linked.icons[0].sha256;
  assert(JSON.stringify(linked.icons[0].choice) === JSON.stringify({ action: "link", key: IMPORT_ICON_KEY }) && linked.icons[0].from_alias === false, "the server holds the icon choice " + JSON.stringify(linked.icons[0]));
  await shoot(page, "23b-import-icon-linked");

  // make it: the editor opens with the draft chip, both language tabs and no pair blocking
  await byId(page, "import-create").click();
  await page.waitForURL(/\/documents\/\d+\/revisions\/\d+/, { timeout: SAVE_TIMEOUT_MS });
  const found = /\/documents\/(\d+)\/revisions\/(\d+)/.exec(page.url());
  wordImport.docId = Number(found[1]);
  wordImport.revId = Number(found[2]);
  await byId(page, "editor-source").waitFor();
  await byId(page, "imported-chip").waitFor();
  await byId(page, "lang-tab-ko").waitFor();
  await byId(page, "lang-tab-en").waitFor();
  for (const lang of ["ko", "en"]) {
    const blocking = await readBlockingCodes(context, "dev.admin", wordImport.revId, lang);
    assert(blocking.length === 0, "the " + lang + " source blocks on " + blocking.join(",") + " (the pair check must have no block for a fully translated Word file)");
  }
  const korean = await readServerSource(context, "dev.admin", wordImport.revId, "ko");
  const english = await readServerSource(context, "dev.admin", wordImport.revId, "en");
  assert(korean.includes(":icon[" + IMPORT_ICON_KEY + "]") && english.includes(":icon[" + IMPORT_ICON_KEY + "]"), "the linked icon is not in both sources");
  assert(/^### 장비 상태 확인$/m.test(readSourceBody(korean)) && /^### Check the equipment$/m.test(readSourceBody(english)), "clause 5.1.1 is not a heading in both sources");
  assert(![korean, english].some((text) => /^#+ \d/m.test(text)), "a source carries the clause numbers of the Word file");
  await openLangTab(page, "ko");
  await waitClauses(page, ["5.1 준비", "5.1.1 장비 상태 확인", "5.2.2 기록"]); // counted by the app, the same as in the Word file
  const after = await readImportView(context, wordImport.importId);
  assert(after.state === "created" && after.document_id === wordImport.docId, "the import is " + after.state);
}

// a second file with the same icon: the icon is already picked, said to be linked before; part title, chapter and letters come out as the dialect
async function step24WordImportAlias() {
  const context = await openUser("dev.admin");
  const page = await context.newPage();
  state.page = page;
  await openWordTab(page);
  const importId = await uploadSampleToPreview(page, IMPORT_FILES.wi);
  assert((await byId(page, "import-layout-select").inputValue()) === "ko_only", "the work instruction is not read as one language");
  await byId(page, "import-icons-linked").waitFor();
  const card = byId(page, "import-icon-0");
  await card.waitFor();
  assert((await card.getAttribute("data-from-alias")) === "true", "the icon is not shown as linked before");
  assert((await byId(page, "import-icon-0-linked-key").innerText()).trim() === IMPORT_ICON_KEY, "the icon is linked to " + (await byId(page, "import-icon-0-linked-key").innerText()));
  assert(/Linked before/.test(await byId(page, "import-icon-0-alias-note").innerText()), "the card does not say it was linked before");
  await waitIconListed(page); // a menu whose list has not come yet shows no value
  assert((await byId(page, "import-icon-0-pick").inputValue()) === IMPORT_ICON_KEY, "the icon is not preselected");
  const view = await readImportView(context, importId);
  assert(view.icons.length === 1 && view.icons[0].from_alias === true && view.icons[0].sha256 === wordImport.iconSha && JSON.stringify(view.icons[0].choice) === JSON.stringify({ action: "link", key: IMPORT_ICON_KEY }), "the server's icon list is " + JSON.stringify(view.icons));
  await shoot(page, "24a-import-alias");

  await byId(page, "import-create").click();
  await page.waitForURL(/\/documents\/\d+\/revisions\/\d+/, { timeout: SAVE_TIMEOUT_MS });
  const found = /\/documents\/(\d+)\/revisions\/(\d+)/.exec(page.url());
  wordImport.doc2Id = Number(found[1]);
  wordImport.rev2Id = Number(found[2]);
  await byId(page, "editor-source").waitFor();
  const source = await readServerSource(context, "dev.admin", wordImport.rev2Id);
  const body = readSourceBody(source);
  assert(/^# Instruction\n\n# 준비/.test(body), "the work instruction does not start with its part title and its first chapter: " + JSON.stringify(body.slice(0, 80)));
  assert(/^# Instruction \{#b-\w+ \.no-number\}$/m.test(source), "the part title, which has no number in Word, is not marked: " + JSON.stringify(source.split("\n").filter((line) => line.startsWith("#"))));
  await waitClauses(page, ["1 준비"]); // the same number as in the Word file: the part title above it takes none
  assert((await byId(page, "preview-pane").locator("h1", { hasText: "Instruction" }).count()) === 1 && !(await readClauses(page)).some((text) => text.includes("Instruction")), "the preview does not show the part title without a number");
  assert(/^1\. :icon\[goggles\] /m.test(body) && /^ {3}1\. 움직이지 않으면 관리자에게 알린다\./m.test(body) && /^2\. 문을 닫는다\./m.test(body), "the letters A, A-1, B are not a two-level list: " + JSON.stringify(body));
}

async function readFrameBox(frameElement) {
  const box = await frameElement.boundingBox();
  assert(box, "the original frame has no box");
  return box;
}

// poll: the picked paragraph is drawn and fully inside the frame (the frame scrolls to it)
async function waitPickedInside(page, expectedText) {
  const frame = page.frameLocator('[data-testid="original-frame"]');
  const frameElement = byId(page, "original-frame");
  const deadline = Date.now() + TIMEOUT_MS;
  let last = "no picked paragraph";
  while (Date.now() < deadline) {
    const picked = frame.locator(".original-picked");
    if ((await picked.count()) > 0) {
      const text = ((await picked.first().innerText()) ?? "").replace(/\s+/g, " ");
      const box = await picked.first().boundingBox();
      const outer = await readFrameBox(frameElement);
      last = JSON.stringify({ text: text.slice(0, 60), box, outer });
      if (text.includes(expectedText) && box && box.y >= outer.y - 1 && box.y + box.height <= outer.y + outer.height + 1 && box.x >= outer.x - 1) return;
    }
    await page.waitForTimeout(150);
  }
  throw new Error("the picked paragraph is not shown inside the original frame (" + last + ")");
}

// "Check finished" → the question about the unmarked items → "Finish anyway"
async function finishImportCheck(page) {
  await byId(page, "import-check-finish").click();
  await byId(page, "import-check-ask").waitFor();
  await byId(page, "import-check-confirm").click();
}

async function readActiveLine(page) {
  return byId(page, "editor-source").locator(".cm-activeLine").first().innerText();
}

async function waitActiveLine(page, text) {
  await page.waitForFunction((wanted) => (document.querySelector('[data-testid="editor-source"] .cm-activeLine')?.textContent ?? "").includes(wanted), text, { timeout: TIMEOUT_MS });
}

// the original Word beside the source: the cursor's paragraph is picked, a press on another paragraph moves the cursor, the freeze waits for "Check finished"
// the sheet is really painted: something dark stands on it, not only an empty canvas
async function waitPaperDrawn(page, number) {
  await page.waitForFunction(
    (id) => {
      const canvas = document.querySelector('[data-testid="' + id + '"] canvas');
      if (!canvas || canvas.width === 0) return false;
      const { data } = canvas.getContext("2d").getImageData(0, 0, canvas.width, canvas.height);
      for (let at = 0; at < data.length; at += 4) if (data[at] + data[at + 1] + data[at + 2] < 200 && data[at + 3] > 200) return true;
      return false;
    },
    "print-page-" + number,
    { timeout: SAVE_TIMEOUT_MS },
  );
}

// the mark on the paper stands in view, for the paragraph itself (data-near would be the one before it)
async function waitPaperMarked(page) {
  const handle = await page.waitForFunction(
    () => {
      const mark = document.querySelector('[data-testid="print-mark"]');
      const pane = document.querySelector('[data-testid="print-scroller"]')?.getBoundingClientRect();
      const sheet = mark?.closest('[data-testid^="print-page-"]');
      if (!mark || !pane || !sheet || mark.hasAttribute("data-near")) return false;
      const [box, paper] = [mark.getBoundingClientRect(), sheet.getBoundingClientRect()];
      if (box.top < pane.top || box.bottom > pane.bottom) return false;
      return { sheet: sheet.getAttribute("data-testid"), x: box.left - paper.left + 12, y: box.top - paper.top + box.height / 2 };
    },
    undefined,
    { timeout: TIMEOUT_MS },
  );
  return handle.jsonValue();
}

// the PDF of the original: attached in the pane, drawn, followed and pressed like the Word view — then compared large beside the preview
async function checkPaperOfOriginal(page, other) {
  const source = byId(page, "editor-source").locator(".cm-line");
  assert(await byId(page, "editor-side-print").isDisabled(), "the PDF tab can be pressed without a PDF");
  await byId(page, "print-choose").waitFor();
  await byId(page, "print-file-input").setInputFiles(join(IMPORT_SAMPLE_DIR, IMPORT_FILES.print));
  await waitPaperDrawn(page, 1);
  await waitAttribute(page, "print-pane", "data-traced", "true", SAVE_TIMEOUT_MS);
  assert((await byId(page, "print-misfit").count()) === 0 && (await byId(page, "print-trace-error").count()) === 0, "the paper is not taken for this document");
  assert(/\/ 6$/.test(await byId(page, "print-page-count").innerText()), "the pages are counted as " + (await byId(page, "print-page-count").innerText()));

  // the cursor -> its paragraph on the paper; a press on the paper -> the cursor
  const heading = "장비 상태 확인"; // clause 5.1.1, by its words: the paper prints the number, the source text may leave it to the app
  await source.filter({ hasText: heading }).first().click();
  const clause = await waitPaperMarked(page);
  assert(clause.sheet === "print-page-2", "clause 5.1.1 is marked on " + clause.sheet);
  await waitPaperDrawn(page, 2);
  await shoot(page, "25d-original-paper");
  await source.filter({ hasText: other }).first().click();
  await waitPaperMarked(page);
  await byId(page, clause.sheet).click({ position: { x: clause.x, y: clause.y } });
  await waitActiveLine(page, heading);

  // large: the original where the source text was, the preview beside it; a press on either marks both, and they scroll together
  await byId(page, "original-compare").click();
  assert((await byId(page, "print-scroller").isVisible()) && (await byId(page, "preview-pane").isVisible()) && !(await byId(page, "editor-source").isVisible()), "the original and the preview do not stand side by side");
  assert(await byId(page, "insert-heading").isDisabled(), "a heading can be inserted into text nobody sees");
  await byId(page, "preview-pane").getByText(other).first().click();
  await page.waitForFunction((text) => document.querySelector('[data-testid="preview-pane"] [data-compared]')?.textContent?.includes(text), other, { timeout: TIMEOUT_MS });
  await waitPaperMarked(page);
  await shoot(page, "25e-compare-large");
  await page.waitForTimeout(700); // right after a press the two sides do not pull each other
  const before = await byId(page, "preview-pane").evaluate((pane) => pane.scrollTop);
  await byId(page, "print-scroller").hover();
  await page.mouse.wheel(0, 900);
  await page.waitForFunction((top) => Math.abs(document.querySelector('[data-testid="preview-pane"]').scrollTop - top) > 40, before, { timeout: TIMEOUT_MS });
  await byId(page, "original-compare").click();
  await byId(page, "editor-source").locator(".cm-content").waitFor({ state: "visible" });
  assert(!(await byId(page, "insert-heading").isDisabled()) && (await page.locator("[data-compared]").count()) === 0, "the editor did not come back as it was");
  await byId(page, "editor-side-word").click();
  await byId(page, "original-frame").waitFor({ state: "visible" });
}

async function step25WordOriginal() {
  assert(wordImport.revId > 0, "step 23 has not made the imported document");
  const context = await openUser("dev.admin"); // a new browser: nothing of this document has been opened here yet
  const page = await context.newPage();
  state.page = page;
  await page.goto(BASE_URL + "/documents/" + wordImport.docId + "/revisions/" + wordImport.revId + "?lang=ko");
  await byId(page, "editor-source").waitFor();
  await byId(page, "imported-chip").waitFor();
  await byId(page, "editor-side-word").click();
  await byId(page, "original-frame").waitFor();
  await waitAttribute(page, "original-pane", "aria-busy", "false");

  // the cursor on the line of clause 5.1.1 -> that paragraph of the original, inside the frame
  await (await findEditorLine(page, "### 장비 상태 확인")).click();
  await waitPickedInside(page, "5.1.1"); // the original keeps the number Word shows
  await shoot(page, "25a-original-picked");

  // a real mouse press on another paragraph of the original -> the cursor goes to that line of the source
  const other = "아래 순서로 확인한다.";
  await page.frameLocator('[data-testid="original-frame"]').locator("p", { hasText: other }).first().click();
  await waitActiveLine(page, other);
  await waitPickedInside(page, other);
  assert((await readActiveLine(page)).includes(other), "the cursor is on " + JSON.stringify(await readActiveLine(page)));
  await checkPaperOfOriginal(page, other);

  // the freeze stops at the unchecked import, and its entry opens the check list
  const outcome = await clickFreeze(page);
  assert(outcome === "blocked", "the freeze of an unchecked Word draft ended " + outcome);
  const stops = await byId(page, "freeze-blocked").locator('[data-testid^="freeze-blocked-item-"]').allInnerTexts();
  const waiting = stops.findIndex((text) => /not compared with the original/.test(text));
  assert(waiting >= 0, "the freeze does not stop at the unchecked import: " + stops.join(" | "));
  await shoot(page, "25b-freeze-blocked-import");
  await byId(page, "freeze-blocked-item-" + waiting).click();
  await byId(page, "freeze-blocked").waitFor({ state: "detached" });
  await byId(page, "import-check").waitFor();
  assert((await byId(page, "import-check-toggle").getAttribute("aria-expanded")) === "true", "pressing the blocking entry did not open the check list"); // the folded line is there anyway — the list is what the entry promises
  await byId(page, "import-check-list").waitFor();

  // finishing without having marked the items asks once; "Keep checking" goes back
  await byId(page, "import-check-finish").click();
  await byId(page, "import-check-ask").waitFor();
  assert((await byId(page, "import-check-ask").innerText()).includes("Must-check items not checked: " + IMPORT_MUST_AFTER_PNG), "the question is " + (await byId(page, "import-check-ask").innerText()));
  await byId(page, "import-check-cancel").click();
  await byId(page, "import-check-ask").waitFor({ state: "detached" });

  // only Korean was opened in this browser: "Finish anyway" is refused until the English text has been opened too
  await finishImportCheck(page);
  await byId(page, "import-check-open-unseen").waitFor({ timeout: SAVE_TIMEOUT_MS });
  assert(/English/.test(await byId(page, "import-check-failure").innerText()), "the refusal is " + (await byId(page, "import-check-failure").innerText()));
  assert((await readApi(context, "dev.admin", "/api/revisions/" + wordImport.revId)).imported.is_confirmed === false, "a language nobody opened was taken as compared");
  await shoot(page, "25c-language-not-opened");
  await byId(page, "import-check-open-unseen").click();
  await page.waitForFunction(() => new URL(location.href).searchParams.get("lang") === "en", undefined, { timeout: TIMEOUT_MS });
  await byId(page, "import-check-list").waitFor(); // the list stays open across the languages
  await waitAttribute(page, "lang-tab-en", "aria-current", "page");
  await finishImportCheck(page);
  await byId(page, "imported-chip").waitFor({ state: "detached" });
  const revision = await readApi(context, "dev.admin", "/api/revisions/" + wordImport.revId);
  assert(revision.imported && revision.imported.is_confirmed === true && revision.imported.confirmed_by, "the revision's import state is " + JSON.stringify(revision.imported));

  // the import was the only thing in the way: the freeze goes through
  const freeze = await context.request.post(BASE_URL + "/api/revisions/" + wordImport.revId + "/freeze", { headers: { "X-Dev-User": "dev.admin" } });
  assert(freeze.ok(), "the compared draft does not freeze: " + freeze.status() + " " + (await freeze.text()).slice(0, 300));
}

// three files the server refuses: each has its own words (the API code and the screen), and the new-document window stays usable
async function step26WordImportRefused() {
  makeImportSamples();
  const context = await openUser("dev.admin");
  const page = await context.newPage();
  state.page = page;
  await openWordTab(page);
  const words = [];

  // an old .doc with a .docx name: the screen cannot tell, the server can
  await chooseSample(page, IMPORT_FILES.oldDoc);
  await byId(page, "import-read").click();
  await byId(page, "import-read-error").waitFor();
  const oldText = (await byId(page, "import-read-error").innerText()).trim();
  assert(/Old Word file \(\.doc\)/.test(oldText), "the old .doc is answered with " + JSON.stringify(oldText));
  const oldApi = await postSampleFile(context, "dev.admin", IMPORT_FILES.oldDoc);
  assert(oldApi.status === 422 && oldApi.detail?.code === "import_not_docx" && oldApi.detail?.reason === "doc", "the API answers " + JSON.stringify(oldApi));
  words.push(oldText);
  await shoot(page, "26a-refused-old-doc");

  // a docx with no text
  await chooseSample(page, IMPORT_FILES.empty);
  await byId(page, "import-read").click();
  await page.waitForFunction((before) => (document.querySelector('[data-testid="import-read-error"]')?.textContent ?? "").trim() !== before, oldText, { timeout: SAVE_TIMEOUT_MS });
  const emptyText = (await byId(page, "import-read-error").innerText()).trim();
  assert(/No text in the file/.test(emptyText), "the empty docx is answered with " + JSON.stringify(emptyText));
  const emptyApi = await postSampleFile(context, "dev.admin", IMPORT_FILES.empty);
  assert(emptyApi.status === 422 && emptyApi.detail?.code === "import_empty", "the API answers " + JSON.stringify(emptyApi));
  words.push(emptyText);

  // more than 25 MB: the screen stops it before any upload, the server says the same when asked directly
  await chooseSample(page, IMPORT_FILES.huge);
  await byId(page, "import-file-problem").waitFor();
  const hugeText = (await byId(page, "import-file-problem").innerText()).trim();
  assert(/larger than 25 MB/.test(hugeText), "the big file is answered with " + JSON.stringify(hugeText));
  assert(await byId(page, "import-read").isDisabled(), "a file over the limit can be read");
  const hugeApi = await postSampleFile(context, "dev.admin", IMPORT_FILES.huge);
  assert(hugeApi.status === 422 && hugeApi.detail?.code === "import_too_large" && hugeApi.detail?.reason === "file" && hugeApi.detail?.max === 25, "the API answers " + JSON.stringify(hugeApi));
  words.push(hugeText);
  assert(new Set(words).size === 3, "the three refusals do not have their own words: " + JSON.stringify(words));
  await shoot(page, "26b-refused-too-large");

  // the screen is still there: change to a blank document and make one
  await byId(page, "new-doc-mode-blank").click();
  await submitBlankSop(page, "Refused " + RUN_TAG);
  await page.waitForURL(/\/documents\/\d+\/revisions\/\d+/);
  await byId(page, "editor-source").waitFor();
}

// ---------- the tutorial ----------

async function waitTutorial(page, step, timeout = SAVE_TIMEOUT_MS) {
  await page.waitForFunction((wanted) => document.querySelector('[data-testid="tutorial-card"]')?.getAttribute("data-step") === wanted, step, { timeout }).catch(async () => {
    const shown = await page.evaluate(() => document.querySelector('[data-testid="tutorial-card"]')?.getAttribute("data-step") ?? "no card");
    throw new Error("the tutorial shows " + shown + ", expected " + step + " at " + page.url());
  });
}

async function nextTutorial(page, step) {
  await byId(page, "tutorial-next").click();
  await waitTutorial(page, step);
}

// the ten scenes of the author on the real editor: every step moves on by the work itself, and the document stays out of the list
async function step31TutorialAuthor() {
  const context = await openUser("qa.lead");
  const page = await context.newPage();
  state.page = page;
  await context.request.patch(BASE_URL + "/api/me/preferences", { headers: { "X-Dev-User": "qa.lead" }, data: { is_tutorial_card_on: true } }); // so the step can run again on the same DB
  await page.goto(BASE_URL + "/");
  await byId(page, "tutorial-start-author").click();
  await waitTutorial(page, "look-source");
  await nextTutorial(page, "look-preview");
  await nextTutorial(page, "look-threads");
  await nextTutorial(page, "look-checks");

  await nextTutorial(page, "write-type");
  await byId(page, "editor-source").locator(".cm-guide").first().click();
  await page.keyboard.type("Level the balance first.");
  await waitTutorial(page, "write-look");

  await nextTutorial(page, "number-insert");
  await byId(page, "insert-heading").selectOption("2");
  await waitTutorial(page, "number-name");
  await page.keyboard.type("Leveling");
  await waitTutorial(page, "number-look");
  await waitClauses(page, ["5.2 Leveling", "5.3 Zero check"]);

  await nextTutorial(page, "table-open");
  await byId(page, "insert-table").click();
  await waitTutorial(page, "table-fill"); // the card stands inside the window, where it can be pressed
  assert(await byId(page, "table-grid").locator('[data-testid="tutorial-card"]').isVisible(), "the card is not inside the open window");
  await byId(page, "table-grid-create").click();
  await byId(page, "table-grid-cell-0-0").fill("Reading");
  await byId(page, "table-grid-cell-0-1").fill("Value");
  await byId(page, "table-grid-apply").click();
  await waitTutorial(page, "table-width");
  await page.waitForFunction(() => document.querySelectorAll("[data-delimiter-line]").length === 2, undefined, { timeout: TIMEOUT_MS }); // the preview with the new table
  const border = page.locator('[data-delimiter-line]:last-of-type [role="separator"]').first();
  await border.scrollIntoViewIfNeeded();
  const at = await border.boundingBox();
  await page.mouse.move(at.x + at.width / 2, at.y + 12);
  await page.mouse.down();
  await page.mouse.move(at.x + 70, at.y + 12, { steps: 6 });
  await page.mouse.up();

  await waitTutorial(page, "link-open");
  await byId(page, "insert-link").click();
  await waitTutorial(page, "link-pick");
  await byId(page, "doc-link-option-b-rdy1").click();
  await waitTutorial(page, "link-look");

  await nextTutorial(page, "check-open");
  await byId(page, "check-pill").click();
  await waitTutorial(page, "check-fix");
  const typed = byId(page, "check-panel").locator('[data-code="typed_numbers"]');
  await typed.hover();
  await typed.locator('[data-testid^="check-fix-"]').click();
  await waitTutorial(page, "check-look");

  await nextTutorial(page, "langs-switch");
  await page.keyboard.press("Alt+KeyL");
  await waitTutorial(page, "langs-number");
  await byId(page, "editor-source").locator(".cm-line", { hasText: "분석용 저울 5대" }).dblclick({ position: { x: 5, y: 5 } }); // the cursor to the line, then the number by keys
  await page.keyboard.press("Home");
  for (let step = 0; step < "품질관리팀의 분석용 저울 ".length; step += 1) await page.keyboard.press("ArrowRight");
  await page.keyboard.press("Delete");
  await page.keyboard.type("4");
  await waitTutorial(page, "langs-copy");
  await byId(page, "check-pill").click();
  const missing = byId(page, "check-panel").locator('[data-code="pair_missing"]');
  for (let left = await missing.count(); left > 0; left = await missing.count()) {
    await missing.first().hover();
    await missing.first().locator('[data-testid^="check-fix-"]').click();
    await page.waitForFunction((before) => document.querySelectorAll('[data-testid="check-panel"] [data-code="pair_missing"]').length < before, left, { timeout: TIMEOUT_MS });
  }

  await waitTutorial(page, "drafts-open");
  await byId(page, "check-open-drafts").click();
  await waitTutorial(page, "drafts-confirm");
  while ((await byId(page, "drafts-done").count()) === 0) {
    await page.waitForTimeout(600); // the screen does not hear an Enter within 0.4 s of the focus
    await page.keyboard.press("Enter");
  }
  await waitTutorial(page, "drafts-look");

  await nextTutorial(page, "threads-open");
  await byId(page, "editor-side-threads").click();
  await waitTutorial(page, "threads-accept");
  await page.locator('[data-kind="suggestion"] [data-testid^="review-action-accept-"]').click();
  await waitTutorial(page, "threads-reply");
  const comment = page.locator('[data-kind="comment"][data-state="open"]');
  await comment.click();
  await comment.locator('[data-testid^="review-reply-input-"]').fill("Yes, all three.");
  await comment.locator('[data-testid^="review-action-resolve-"]').click();

  await waitTutorial(page, "confirm-confirm");
  await byId(page, "revision-action-freeze").click();
  await byId(page, "freeze-open-threads-confirm").click(); // the follow-up in the other language is still open
  await waitTutorial(page, "confirm-pdf", 45_000); // the freeze typesets the PDF
  const [download] = await Promise.all([page.waitForEvent("download"), byId(page, "pdf-download").click()]);
  assert(/^SOP-PRACTICE_.*_en-ko\.pdf$/.test(download.suggestedFilename()), "the PDF is called " + download.suggestedFilename());
  await waitTutorial(page, "confirm-publish");
  await nextTutorial(page, "confirm-end");
  await shoot(page, "31a-tutorial-end");
  await byId(page, "tutorial-finish").click();
  await byId(page, "docs-header").waitFor();
  assert((await byId(page, "tutorial-start").count()) === 0, "the card came back after the tutorial");
  const rows = await readApi(context, "qa.lead", "/api/documents");
  assert(rows.every((row) => row.doc_no !== "SOP-PRACTICE"), "the practice document is in the document list");
}

async function dragOver(page, target) {
  const box = await target.boundingBox();
  await page.mouse.move(box.x + 3, box.y + box.height / 2);
  await page.mouse.down();
  await page.mouse.move(box.x + 120, box.y + box.height / 2, { steps: 8 });
  await page.mouse.up();
}

async function postReview(page, tool, body, suggestion = null) {
  await byId(page, "review-toolbar-" + tool).click();
  if (suggestion !== null) await byId(page, "review-compose-suggestion").fill(suggestion);
  await byId(page, "review-compose-body").fill(body);
  await byId(page, "review-compose-submit").click();
}

// the three scenes of the reviewer on the review screen, started from the help menu — nobody else gets a task or a mail
async function step32TutorialReviewer() {
  const context = await openUser("prod.member");
  const page = await context.newPage();
  state.page = page;
  await page.goto(BASE_URL + "/");
  await byId(page, "rail-help").click();
  await byId(page, "rail-tutorial-reviewer").click();
  await waitTutorial(page, "comment-pick");
  const doc = byId(page, "review-doc");
  await dragOver(page, doc.locator('[data-block-id="b-wgt2"]'));
  await waitTutorial(page, "comment-write");
  await postReview(page, "comment", "Do we record all three readings?");

  await waitTutorial(page, "suggest-pick");
  await dragOver(page, doc.locator('[data-block-id="b-rdy3"]'));
  await waitTutorial(page, "suggest-write");
  await postReview(page, "suggest", "", "Wipe the pan with a soft brush");

  await waitTutorial(page, "finish-pick");
  await doc.locator('[data-block-id="b-out2"] .md-flow-box').nth(1).click();
  await waitTutorial(page, "finish-write");
  await postReview(page, "comment", "How many times?");
  await waitTutorial(page, "finish-done");
  await byId(page, "review-done").click();
  await waitTutorial(page, "finish-end");
  const mine = await readApi(context, "prod.member", "/api/me/todos");
  assert(mine.every((todo) => todo.document.doc_no !== "SOP-PRACTICE"), "the practice review is in the person's tasks");
  assert(readMails().every((mail) => !/SOP-PRACTICE|practice:partner/.test(JSON.stringify(mail))), "a mail about a practice document went out");
  await byId(page, "tutorial-finish").click();
  await byId(page, "docs-header").waitFor();
}

const STEPS = [
  [1, "new-document", step1NewDocument],
  [2, "insert-blocks", step2InsertBlocks],
  [3, "numbers", step3Numbers],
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
  [18, "flowchart-draw", step18FlowchartDraw],
  [19, "flowchart-move-pdf", step19FlowchartMovePdf],
  [20, "flowchart-pair", step20FlowchartPair],
  [21, "flowchart-review", step21FlowchartReview],
  [22, "flowchart-freeze-compare", step22FlowchartFreezeCompare],
  [23, "word-import", step23WordImport],
  [24, "word-import-alias", step24WordImportAlias],
  [25, "word-original", step25WordOriginal],
  [26, "word-import-refused", step26WordImportRefused],
  [27, "ai-draft", step27AiDraft],
  [28, "ai-confirm", step28AiConfirm],
  [29, "ai-check", step29AiCheck],
  [30, "ai-down", step30AiDown],
  [31, "tutorial-author", step31TutorialAuthor],
  [32, "tutorial-reviewer", step32TutorialReviewer],
];

async function main() {
  state.browser = await chromium.launch({ channel: "chrome", headless: process.env.HEADED !== "1" });
  let failed = false;
  try {
    for (const [number, name, run] of STEPS.filter(([number]) => ONLY.length === 0 || ONLY.includes(number))) {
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
